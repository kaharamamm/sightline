"""Analysis and API on the synthetic index (tests/synthetic.py), whose answers are known."""
import json
import math
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from sightline import export
from sightline.analysis.findings import findings
from sightline.analysis.operator import operator
from sightline.analysis.outlines import build_outlines
from sightline.analysis.setups import setups
from sightline.analysis.store import Store
from sightline.ingest.build import compact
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


def test_compacted_index_gives_same_answers(tmp_path):
    idx = make_index(tmp_path / "index")
    before = setups(Store(idx), T1, "testmap", "defender", baseline=False)["setups"][0]["rounds"]
    compact(idx, log=lambda *_: None)
    assert (idx / "all" / "positions.parquet").exists()
    after = setups(Store(idx), T1, "testmap", "defender", baseline=False)["setups"][0]["rounds"]
    assert before == after == 30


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


def test_export_demo_has_results_but_no_event_data(index, tmp_path, monkeypatch):
    monkeypatch.setattr(export, "ProcessPoolExecutor", ThreadPoolExecutor)
    out = tmp_path / "demo"
    info = export.export_demo(index, out, ["T1", "T2"], rounds=1)
    assert info["teams"] == 2 and info["rounds"] == 1

    page = (out / "index.html").read_text(encoding="utf-8")
    assert 'name="sightline-data"' in page and '"/static/' not in page and "GRID eSports GmbH" in page
    assert (out / "404.html").exists() and "noindex" in (out / "_headers").read_text(encoding="utf-8")
    board = json.loads((out / "data" / T1 / "testmap" / "defender-setup.json").read_text(encoding="utf-8"))
    top = board["placeable|"]["setups"][0]
    assert top["rounds"] == 30 and "points" not in top and len(top["refs"]) <= export.MAX_REFS
    ops = json.loads((out / "data" / T1 / "testmap" / "board.json").read_text(encoding="utf-8"))["operator"]
    assert "kills" not in ops["defender|"] and ops["defender|"]["rounds_with"]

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
    assert findings(whole, T1, "testmap") == findings(one, T1, "testmap")
