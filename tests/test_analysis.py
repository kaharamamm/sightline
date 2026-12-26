"""Analysis and API on the synthetic index (tests/synthetic.py), whose answers are known."""
import csv
import io
import json
import math
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from sightline import export
from sightline.analysis.findings import COUNTER_SETUP, findings
from sightline.analysis.operator import operator
from sightline.analysis.outlines import build_outlines, floor_mask
from sightline.analysis.setups import setups
from sightline.analysis.store import Store
from sightline.ingest.build import compact
from sightline.server import app as server_app
from sightline.server import queries
from sightline.server.app import create_app

from synthetic import make_index

T1 = "1"


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    idx = make_index(tmp_path_factory.mktemp("index"))
    build_outlines(idx, log=lambda *_: None)
    return idx


@pytest.fixture(scope="module")
def store(index):
    return Store(index)


def test_setup_found_with_evidence_and_baseline(store):
    s = setups(store, T1, "testmap", "defender")
    assert s["rounds"] == 36 and s["maps"] == 3
    top = s["setups"][0]
    assert top["rounds"] == 30                      # 5 of every 6 defence rounds
    assert abs(top["x"] - 2000) < 100 and abs(top["y"] - 2000) < 100
    assert top["abilities"][0]["id"] == "trapwire"
    assert top["players"][0]["name"].startswith("T1-p1")
    assert top["buy_phase"] == top["casts"]
    assert top["league_share"] == 0.0               # nobody else sets it there
    assert len(top["refs"]) == 30


def test_last_n_maps_filter(store):
    s = setups(store, T1, "testmap", "defender", last=1)
    assert s["rounds"] == 12 and s["setups"][0]["rounds"] == 10
    assert s["setups"][0]["league_share"] == 0.0    # the baseline is not narrowed


def test_operator_profile(store):
    o = operator(store, T1, "testmap", "defender")
    assert (o["rounds_with"], o["rounds"]) == (18, 36)
    assert o["by_player"][0] == ("T1-p2", 18)
    assert o["mid_round_pickups"] == 0              # always bought, never picked up
    assert len(o["kills"]) == 18
    early = o["holds"]["20-40"]["holds"][0]
    assert abs(early["x"]) < 300 and abs(early["y"] - 2500) < 300


def test_findings(store):
    f = findings(store, T1, "testmap")
    kinds = {x["kind"] for x in f["findings"]}
    assert {"setup", "operator", "plants"} <= kinds
    setup = next(x for x in f["findings"] if x["kind"] == "setup")
    assert (setup["n"], setup["of"]) == (30, 36)
    plants = next(x for x in f["findings"] if x["kind"] == "plants")
    assert (plants["n"], plants["of"]) == (18, 27)
    assert all(x["of"] >= 12 for x in f["findings"])


def test_advice_fits_the_side(store):
    """Their attack is our defence: nobody "commits" against a setup of the attacking team, and the half
    to build a lead on is the one in which they play their weaker side."""
    seen = set()
    for team in (T1, "2", "3"):
        for f in findings(store, team, "testmap")["findings"]:
            seen.add((f["kind"], f.get("side")))
            if f["kind"] == "setup" and f["side"] == "attacker":
                assert "commit" not in f["counter"]
            if f["kind"] == "side":
                ours = "attack" if f["title"] == "Stronger on attack" else "defence"
                assert f"lead on your {ours} half" in f["counter"]
    assert ("setup", "defender") in seen
    assert {side for _, side in COUNTER_SETUP} == {"defender", "attacker"}


def change(index, table, where, edit):
    """Rewrite one table of a made-up index: ``edit`` gets the rows that match and returns the new ones."""
    paths = [index / "games.parquet"] if table == "games" else (index / table).glob("*.parquet")
    for path in paths:
        with path.open("rb") as f:
            t = pq.ParquetFile(f).read()
        rows = t.to_pylist()
        hit = [r for r in rows if where(r)]
        pq.write_table(pa.Table.from_pylist([r for r in rows if not where(r)] + edit(hit), schema=t.schema), path)


@pytest.fixture
def varied_index(tmp_path):
    idx = make_index(tmp_path / "index")
    change(idx, "players", lambda r: r["game_id"] == "g1" and r["player_id"] == "T1-p1",
           lambda rows: [dict(r, player_id="T1-new", name="T1-new", agent="killjoy") for r in rows])
    change(idx, "casts", lambda r: r["game_id"] == "g1" and r["player"] == "T1-p1",
           lambda rows: [dict(r, player="T1-new", ability="turret") for r in rows])
    change(idx, "positions", lambda r: r["game_id"] == "g1" and r["player_id"] == "T1-p1",
           lambda rows: [dict(r, player_id="T1-new") for r in rows])
    change(idx, "players", lambda r: r["game_id"] == "g1" and r["player_id"] == "T2-p1",
           lambda rows: [dict(r, agent="killjoy") for r in rows])
    change(idx, "players", lambda r: r["game_id"] == "g4" and r["player_id"] == "T3-p1",
           lambda rows: [dict(r, agent="killjoy") for r in rows])
    change(idx, "casts", lambda r: r["game_id"] == "g2" and r["player"] == "T2-p1",
           lambda rows: [dict(r, ability="spycam" if r["round"] <= 6 else "trapwire",
                              x=2000.0, y=2000.0) for r in rows] +
                        [dict(r, player="T2-p2", ability="trapwire", x=2000.0, y=2000.0)
                         for r in rows if r["round"] <= 6])
    return idx


def test_setup_eligible_rounds_and_baseline(varied_index):
    store = Store(varied_index)
    comp = "cypher,jett,omen,sage,sova"
    for kwargs in ({"agent": "cypher"}, {"player": "T1-p1"}, {"comp": comp}):
        result = setups(store, T1, "testmap", **kwargs)
        assert (result["maps"], result["rounds"], result["casts"]) == (2, 24, 20)
        assert result["setups"][0]["share"] == 20 / 24
    result = setups(store, T1, "testmap", agent="cypher", player="T1-p1", comp=comp, ability="trapwire")
    assert result["setups"][0]["league_rounds"] == 36
    assert result["setups"][0]["league_share"] == 5 / 36
    result = setups(store, "2", "testmap", agent="cypher", ability="trapwire", opponent="1", round_type="full",
                    patch="1.0")
    assert (result["setups"][0]["league_rounds"], result["setups"][0]["league_share"]) == (11, 0.0)
    both = setups(store, T1, "testmap", agent="cypher", ability="spycam")
    assert both["rounds"] == 24 and both["casts"] == 0
    assert setups(store, T1, "testmap", ability="recon-bolt")["casts"] == 0
    assert setups(store, T1, "testmap", cats=("recon",), ability="trapwire")["casts"] == 0
    assert setups(store, T1, "testmap", cats=(), ability="trapwire")["casts"] == 0
    assert setups(store, T1, "testmap", comp="cypher,jett")["rounds"] == 0


def test_agent_and_player_together_mean_this_player_on_this_agent(varied_index):
    """In g1 the player is on another agent and a teammate is on this one: that map must not count."""
    change(varied_index, "players", lambda r: r["game_id"] == "g1" and r["player_id"] in ("T1-p2", "T1-p3"),
           lambda rows: [dict(r, agent="omen" if r["player_id"] == "T1-p2" else "jett") for r in rows])
    store = Store(varied_index)
    assert setups(store, T1, "testmap", agent="jett")["rounds"] == 36
    assert setups(store, T1, "testmap", agent="jett", player="T1-p2")["rounds"] == 24
    profile = operator(store, T1, "testmap", agent="jett", player="T1-p2")
    assert (profile["maps"], profile["rounds"], profile["rounds_with"]) == (2, 24, 12)


def test_filter_metadata_counts_and_patch_order(varied_index):
    change(varied_index, "games", lambda r: True,
           lambda rows: [dict(r, patch={"g1": "10.09", "g2": "10.10", "g3": "9.11", "g4": "99.0"}[r["game_id"]])
                         for r in rows])
    assert queries.filters(Store(varied_index), T1, "testmap")["patches"] == [
        {"id": "10.10", "maps": 1}, {"id": "10.09", "maps": 1}, {"id": "9.11", "maps": 1}]
    change(varied_index, "rounds", lambda r: r["game_id"] == "g3", lambda rows: [])
    change(varied_index, "players", lambda r: r["game_id"] == "g2" and r["player_id"] == "T1-p5",
           lambda rows: [dict(r, agent="") for r in rows])
    change(varied_index, "players", lambda r: r["game_id"] == "g2" and r["player_id"] == "T1-p2",
           lambda rows: rows + [dict(r, player_id="T1-extra", name="T1-extra") for r in rows])
    change(varied_index, "casts", lambda r: r["game_id"] == "g2" and r["player"] == "T1-p1",
           lambda rows: rows + rows[:1] + [dict(r, ability="recon-bolt") for r in rows[:3]] +
                        [dict(r, ability="lockdown") for r in rows[:2]])
    f = queries.filters(Store(varied_index), T1, "testmap")
    assert f["patches"] == [{"id": "10.10", "maps": 1}, {"id": "10.09", "maps": 1}]
    assert f["agents"] == [{"id": a, "maps": 2} for a in ("jett", "omen", "sova")] + [
        {"id": a, "maps": 1} for a in ("cypher", "killjoy", "sage")]
    assert f["comps"] == [
        {"id": "cypher,jett,omen,sova", "agents": ["cypher", "jett", "omen", "sova"], "maps": 1},
        {"id": "jett,killjoy,omen,sage,sova", "agents": ["jett", "killjoy", "omen", "sage", "sova"], "maps": 1}]
    assert f["abilities"] == [{"id": "trapwire", "name": "Trapwire", "category": "placeable", "rounds": 10},
                              {"id": "turret", "name": "Turret", "category": "placeable", "rounds": 10},
                              {"id": "recon-bolt", "name": "Recon Bolt", "category": "recon", "rounds": 3}]
    assert next(p for p in f["players"] if p["id"] == "T1-p5")["agents"] == ["sage"]
    assert next(p for p in f["players"] if p["id"] == "T1-p1")["maps"] == 1


def test_unknown_composition_has_no_agents(varied_index):
    change(varied_index, "players", lambda r: r["game_id"] == "g1" and r["team_id"] == T1,
           lambda rows: [dict(r, agent=None if i == 0 else "  " if i == 1 else "")
                         for i, r in enumerate(rows)])
    f = queries.filters(Store(varied_index), T1, "testmap")
    assert {c["id"]: (c["agents"], c["maps"]) for c in f["comps"]} == {
        "": ([], 1), "cypher,jett,omen,sage,sova": (["cypher", "jett", "omen", "sage", "sova"], 2)}
    assert next(p for p in f["players"] if p["id"] == "T1-new")["agents"] == []


def test_operator_filters_holders_kills_pickups_and_weapon(varied_index):
    change(varied_index, "players", lambda r: r["game_id"] == "g1" and r["player_id"] == "T1-p2",
           lambda rows: [dict(r, agent="raze") for r in rows])
    change(varied_index, "rounds", lambda r: r["game_id"] == "g1" and r["team_id"] == T1 and r["round"] in (2, 4, 8, 10),
           lambda rows: [dict(r, op_holders=r["op_holders"] + (["T1-new"] if r["round"] == 2 else []),
                              op_end=r["op_end"] + (["T1-new"] if r["round"] in (2, 4) else []),
                              odin_holders=["T1-new"] if r["round"] == 8 else [],
                              odin_end=["T1-new"] if r["round"] in (8, 10) else []) for r in rows])
    change(varied_index, "kills", lambda r: r["game_id"] == "g1" and r["round"] in (6, 10),
           lambda rows: rows + [dict(r, killer="T1-new", weapon="operator" if r["round"] == 6 else "odin")
                                for r in rows])
    store = Store(varied_index)
    profile = operator(store, T1, "testmap")
    assert dict(profile["by_agent"]) == {"jett": 12, "raze": 6, "killjoy": 1}
    new = operator(store, T1, "testmap", agent="killjoy", player="T1-new")
    assert (new["rounds"], new["rounds_with"], new["mid_round_pickups"]) == (12, 1, 2)
    assert new["by_player"] == [("T1-new", 1)] and new["by_agent"] == [("killjoy", 1)]
    assert len(new["kills"]) == 1 and new["holds"]["0-20"]["rounds"] == 1
    jett = operator(store, T1, "testmap", agent="jett")
    assert (jett["rounds"], jett["rounds_with"], len(jett["kills"])) == (24, 12, 12)
    assert operator(store, T1, "testmap", player="T1-new", comp="cypher,jett,omen,sage,sova")["rounds"] == 0
    odin = operator(store, T1, "testmap", weapon="odin", player="T1-new")
    assert (odin["rounds"], odin["rounds_with"], odin["mid_round_pickups"], len(odin["kills"])) == (12, 1, 1, 1)
    change(varied_index, "players", lambda r: r["game_id"] == "g1" and r["player_id"] == "T1-new",
           lambda rows: [dict(r, agent="") for r in rows])
    assert "" not in dict(operator(Store(varied_index), T1, "testmap")["by_agent"])


def test_filter_api_and_cache(varied_index):
    c = TestClient(create_app(varied_index))
    base = {"team": T1, "map": "testmap"}
    comp = "cypher,jett,omen,sage,sova"
    assert c.get("/api/setups", params=base).json()["rounds"] == 36
    params = {**base, "comp": comp, "ability": "trapwire", "agent": "cypher", "player": "T1-p1"}
    result = c.get("/api/setups", params=params).json()
    assert result["rounds"] == 24 and result["casts"] == 20
    csv_result = c.get("/api/setups.csv", params=params)
    row = next(csv.DictReader(io.StringIO(csv_text(csv_result))))
    assert (row["rounds"], row["total_rounds"]) == ("20", "24")
    assert c.get("/api/setups", params={**params, "ability": "turret"}).json()["casts"] == 0
    empty_csv = c.get("/api/setups.csv", params={**params, "ability": "turret"})
    assert empty_csv.status_code == 200 and not list(csv.DictReader(io.StringIO(csv_text(empty_csv))))
    assert c.get("/api/setups", params={**base, "comp": "jett,killjoy,omen,sage,sova"}).json()["rounds"] == 12
    assert c.get("/api/setups", params={**base, "comp": "", "ability": ""}).json()["rounds"] == 36
    assert c.get("/api/operator", params={**base, "weapon": "vandal"}).status_code == 422
    assert c.get("/api/operator", params={**base, "agent": "cypher"}).json()["rounds_with"] == 0
    assert c.get("/api/operator", params={**base, "player": "T1-p2"}).json()["rounds_with"] == 18
    assert c.get("/api/operator", params={**base, "comp": comp}).json()["rounds"] == 24
    assert c.get("/api/operator", params={**base, "weapon": "odin"}).json()["rounds_with"] == 0
    assert c.get("/api/operator", params={**base, "weapon": "", "agent": "", "player": "", "comp": ""}).json()["rounds_with"] == 18


def test_a_dead_holder_holds_nothing(tmp_path):
    """The feed keeps reporting a dead player where they fell; that is not an Operator hold."""
    idx = make_index(tmp_path / "index")
    change(idx, "kills", lambda r: r["game_id"] == "g1" and r["round"] == 2,
           lambda rows: [dict(r, killer="T2-p1", victim="T1-p2", weapon="vandal", t=15.0) for r in rows])
    holds = operator(Store(idx), T1, "testmap", "defender")["holds"]
    assert holds["0-20"]["rounds"] == 18 and holds["20-40"]["rounds"] == 17


def test_setup_finding_gives_the_player_their_own_count(tmp_path):
    """Two players share a spot: the count is the team's, not the first player's."""
    idx = make_index(tmp_path / "index")
    change(idx, "casts", lambda r: r["player"] == "T1-p1" and r["round"] % 3 == 0,
           lambda rows: [dict(r, player="T1-p5") for r in rows])
    f = next(x for x in findings(Store(idx), T1, "testmap")["findings"] if x["kind"] == "setup")
    mine = setups(Store(idx), T1, "testmap", "defender")["setups"][0]["players"][0]
    assert (f["n"], f["of"]) == (30, 36) and mine["rounds"] < 30
    assert f"most often {mine['name']}, {mine['rounds']} rounds" in f["text"] and "in 30 of 36" in f["text"]


def test_no_baseline_is_not_a_baseline_of_zero(tmp_path):
    idx = make_index(tmp_path / "index")
    change(idx, "casts", lambda r: not r["player"].startswith("T1"), lambda rows: [])
    s = setups(Store(idx), T1, "testmap", "defender")["setups"][0]
    assert s["league_share"] == 0 and s["league_rounds"] > 0        # others played here and never did it
    change(idx, "rounds", lambda r: r["team_id"] != T1, lambda rows: [])
    change(idx, "casts", lambda r: r["round"] % 2 == 0, lambda rows: [])
    s = setups(Store(idx), T1, "testmap", "defender")["setups"][0]
    assert "league_share" not in s and s["share"] < 0.6
    assert not [x for x in findings(Store(idx), T1, "testmap")["findings"] if x["kind"] == "setup"]


def test_nothing_is_stated_from_fewer_than_twelve_plants(tmp_path):
    idx = make_index(tmp_path / "index")
    change(idx, "plants", lambda r: r["player"].startswith("T1"), lambda rows: rows[:5])     # 5 in each of 2 series
    assert not {"plants", "tempo"} & {x["kind"] for x in findings(Store(idx), T1, "testmap")["findings"]}


def test_compacted_index_gives_same_answers(tmp_path):
    idx = make_index(tmp_path / "index")
    before = setups(Store(idx), T1, "testmap", "defender", baseline=False)["setups"][0]["rounds"]
    compact(idx, log=lambda *_: None)
    assert (idx / "all" / "positions.parquet").exists()
    after = setups(Store(idx), T1, "testmap", "defender", baseline=False)["setups"][0]["rounds"]
    assert before == after == 30


def test_floor_far_outside_the_map_is_left_out():
    H = np.zeros((600, 200), np.float32)
    H[10:110, 10:110] = 50          # the map
    H[130:145, 20:40] = 50          # a separate area next to it stays
    H[550:565, 20:40] = 50          # where the game parks players, 176 m away
    mask = floor_mask(H)
    assert mask[60, 60] and mask[137, 30] and not mask[500:].any()


def test_outline_turned_attackers_down(index):
    o = json.loads((index / "outlines" / "testmap.json").read_text())
    assert o["paths"]
    f = o["frame"]

    def screen(p):                                  # the board's own transform (app.js frameOf)
        wx, wy = p[0] - f["cx"], p[1] - f["cy"]
        return (wx * math.cos(f["rot"]) - wy * math.sin(f["rot"])) * f["s"], \
            -(wx * math.sin(f["rot"]) + wy * math.cos(f["rot"])) * f["s"]

    (ax, ay), (dx, dy) = screen(o["spawns"]["attacker"]), screen(o["spawns"]["defender"])
    assert ay > dy and abs(ax - dx) < 1e-6          # attackers straight below defenders on screen


def test_api(index):
    c = TestClient(create_app(index))
    teams = {t["name"]: t for t in c.get("/api/teams").json()}
    assert set(teams) == {"T1", "T2"}               # T3 has only 2 maps; the list needs 3
    pool = c.get("/api/pool", params={"team": T1}).json()
    assert pool["maps"][0]["maps"] == 3
    s = c.get("/api/setups", params={"team": T1, "map": "testmap"}).json()
    assert s["setups"][0]["rounds"] == 30 and s["team"] == "T1"
    o = c.get("/api/outline/testmap").json()
    assert o["sites"] and o["spawns"]
    r = c.get("/api/round", params={"game": "g1", "round": 2}).json()
    assert len(r["tracks"]) == 10 and r["casts"] and r["kills"]
    assert c.get("/api/findings", params={"team": T1, "map": "testmap"}).status_code == 200
    assert c.get("/api/round", params={"game": "nope", "round": 1}).status_code == 404


def csv_text(response):
    """The body of a CSV download, checked to start with the mark Excel needs for UTF-8."""
    assert response.content.startswith(b"\xef\xbb\xbf")
    return response.content.decode("utf-8-sig")


def test_setups_csv_rows_are_aggregates_and_escape_text(store):
    result = setups(store, T1, "testmap", "defender")
    spot = result["setups"][0]
    spot["abilities"] = [{"name": '=HYPERLINK("https://example.test", "x")', "rounds": 30},
                         {"name": "Safe, name", "rounds": 3}]
    spot["players"] = [{"name": " \t+formula\nline", "rounds": 30}]
    rows = list(csv.DictReader(io.StringIO(server_app.setups_csv(result))))
    assert len(rows) == 1
    assert list(rows[0]) == ["spot", "abilities", "players", "rounds", "total_rounds", "share",
                             "league_share", "median_time_seconds"]
    row = rows[0]
    assert row["spot"] == "1" and row["rounds"] == "30" and row["total_rounds"] == "36"
    assert float(row["share"]) == round(spot["share"], 4) and float(row["league_share"]) == 0
    assert float(row["median_time_seconds"]) == -5
    assert row["abilities"] == "'=HYPERLINK(\"https://example.test\", \"x\") (30); Safe, name (3)"
    assert row["players"] == "' \t+formula\nline (30)"
    assert all(key not in row for key in ("x", "y", "points", "refs", "game_id"))


def test_setups_csv_one_row_per_spot_in_order(store):
    result = setups(store, T1, "testmap", "defender")
    spot = result["setups"][0]
    result["setups"].append({**spot, "rounds": 3, "share": 3 / result["rounds"]})
    rows = list(csv.DictReader(io.StringIO(server_app.setups_csv(result))))
    assert [(row["spot"], row["rounds"], row["total_rounds"]) for row in rows] == [("1", "30", "36"),
                                                                                     ("2", "3", "36")]


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "-cmd", "@cmd", "\tcmd", "\rcmd", "\ncmd", "  =cmd"])
def test_setups_csv_protects_formula_prefixes(text):
    result = {"rounds": 3, "setups": [{"abilities": [{"name": text, "rounds": 3}],
                                       "players": [{"name": text, "rounds": 3}], "rounds": 3,
                                       "share": 1, "median_t": None}]}
    row = next(csv.DictReader(io.StringIO(server_app.setups_csv(result))))
    assert row["abilities"].startswith("'" + text)
    assert row["players"].startswith("'" + text)
    assert row["league_share"] == row["median_time_seconds"] == ""


def test_setups_csv_api_filters_and_shared_cache(index, monkeypatch):
    calls = []
    original = server_app.setups

    @wraps(original)
    def counted(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(server_app, "setups", counted)
    c = TestClient(create_app(index))
    params = {"team": T1, "map": "testmap", "side": "defender", "window": "setup", "cats": "placeable",
              "round_type": "full", "patch": "1.0", "agent": "cypher", "player": "T1-p1",
              "baseline": "false", "last": 1}
    response = c.get("/api/setups.csv", params=params)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="sightline-T1-testmap-defender.csv"'
    data = c.get("/api/setups", params=params).json()
    rows = list(csv.DictReader(io.StringIO(csv_text(response))))
    assert len(calls) == 1
    assert rows == list(csv.DictReader(io.StringIO(server_app.setups_csv(data))))
    assert rows[0]["rounds"] == "9" and rows[0]["total_rounds"] == "11"
    assert rows[0]["league_share"] == ""

    empty_params = {**params, "window": "late"}
    assert not c.get("/api/setups", params=empty_params).json()["setups"]
    empty = c.get("/api/setups.csv", params=empty_params)
    assert len(calls) == 2 and list(csv.DictReader(io.StringIO(csv_text(empty)))) == []
    assert csv_text(empty).startswith("spot,abilities,players,rounds,total_rounds,share,league_share,median_time_seconds")
    assert c.get("/api/setups.csv", params={"team": "missing", "map": "testmap"}).status_code == 404


def test_setups_csv_default_baseline_and_safe_filename(index, monkeypatch):
    c = TestClient(create_app(index))
    default = c.get("/api/setups.csv", params={"team": T1, "map": "testmap"})
    row = next(csv.DictReader(io.StringIO(csv_text(default))))
    assert row["abilities"] == "Trapwire (30)" and row["players"] == "T1-p1 (Cypher) (30)"
    assert row["rounds"] == "30" and row["total_rounds"] == "36" and float(row["league_share"]) == 0
    monkeypatch.setattr(server_app.queries, "team_name", lambda *_: 'T1"\r\nX-Test: bad/../')
    response = c.get("/api/setups.csv", params={"team": T1, "map": "testmap", "side": "defender"})
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="sightline-T1-X-Test-bad-testmap-defender.csv"'


def test_export_demo_has_results_but_no_event_data(index, tmp_path, monkeypatch):
    monkeypatch.setattr(export, "ProcessPoolExecutor", ThreadPoolExecutor)
    out = tmp_path / "demo"
    info = export.export_demo(index, out, ["T1", "T2"], rounds=1)
    assert info["teams"] == 2 and info["rounds"] == 1

    page = (out / "index.html").read_text(encoding="utf-8")
    assert 'name="sightline-data"' in page and '"/static/' not in page and "GRID eSports GmbH" in page
    assert "isn't endorsed by Riot Games" in page and "__VERSION__" not in page and (out / "static" / "LICENSE.txt").exists()
    assert (out / "404.html").exists() and "noindex" in (out / "_headers").read_text(encoding="utf-8")
    board = json.loads((out / "data" / T1 / "testmap" / "defender-setup.json").read_text(encoding="utf-8"))
    top = board["placeable|"]["setups"][0]
    assert top["rounds"] == 30 and "points" not in top and len(top["refs"]) <= export.MAX_REFS
    ops = json.loads((out / "data" / T1 / "testmap" / "board.json").read_text(encoding="utf-8"))["operator"]
    assert "kills" not in ops["defender|"] and ops["defender|"]["rounds_with"]
    # every value the board offers in a filter has its ready-made answer
    folder = out / "data" / T1 / "testmap"
    flt = json.loads((folder / "board.json").read_text(encoding="utf-8"))["filters"]
    by = {k: json.loads((folder / f"defender-by-{k}.json").read_text(encoding="utf-8"))
          for k in ("agent", "player", "comp", "patch", "ability", "last")}
    op_by = json.loads((folder / "operator-by.json").read_text(encoding="utf-8"))
    for key, plural in (("agent", "agents"), ("player", "players"), ("comp", "comps"), ("patch", "patches")):
        for v in flt[plural]:
            assert f"placeable|{v['id']}" in by[key] and f"defender|{key}|{v['id']}" in op_by
    assert by["ability"]["placeable|trapwire"]["rounds"] == 36 and by["last"] == {}     # only 3 maps: no "last 3"
    assert "defender|weapon|odin" in op_by and not any("kills" in v for v in op_by.values())

    rounds = list((out / "data" / "rounds").glob("*.json"))
    assert len(rounds) == 1                          # only the featured round carries positions
    others = [f for f in (out / "data").rglob("*.json") if f not in rounds]
    assert not any('"tracks"' in f.read_text(encoding="utf-8") for f in others)
    watch = [r for s in board["placeable|"]["setups"] for r in s["refs"] if r.get("watch")]
    assert watch and rounds[0].stem == f"{watch[0]['game_id']}-{watch[0]['round']}"


def test_export_refuses_a_folder_it_did_not_make(index, tmp_path):
    (tmp_path / "mine.txt").write_text("keep")
    with pytest.raises(SystemExit):
        export.export_demo(index, tmp_path, ["T1"])
    assert (tmp_path / "mine.txt").exists()


def test_focus_on_one_map_changes_nothing(index):
    whole, one = Store(index), Store(index)
    one.focus("testmap")
    for side in ("defender", "attacker"):
        assert setups(whole, T1, "testmap", side) == setups(one, T1, "testmap", side)
        assert operator(whole, T1, "testmap", side) == operator(one, T1, "testmap", side)
        for kw in ({"player": "T1-p1"}, {"last": 1}, {"agent": "cypher"}, {"ability": "trapwire"}):   # kept baselines
            assert setups(whole, T1, "testmap", side, **kw) == setups(one, T1, "testmap", side, **kw)
    assert findings(whole, T1, "testmap") == findings(one, T1, "testmap")
