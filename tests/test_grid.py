"""Exercise the feed parser using only made-up, temporary JSON-lines files."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import zstandard

from sightline.ingest.grid import _void_rounds, parse_series


BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def at(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat()


def timestamp(seconds):
    return BASE.timestamp() + seconds


def write_jsonl_zst(path, records):
    data = b"".join(json.dumps(record).encode("utf-8") + b"\n" for record in records)
    path.write_bytes(zstandard.ZstdCompressor().compress(data))


def state(game, round_number, alpha_items=(), beta_items=(), swapped=False):
    def player(pid, agent, items, x, y):
        return {"id": pid, "name": pid.title(), "character": {"id": agent},
                "inventory": {"items": [{"id": item} for item in items]},
                "position": {"x": x, "y": y}}

    return {
        "id": game, "map": {"name": "testmap"}, "segments": [{"sequenceNumber": round_number}],
        "teams": [
            {"id": "alpha", "name": "Alpha", "side": "attacker" if swapped else "defender",
             "loadoutValue": 9000, "players": [player("a", "agent-a", alpha_items, 100, 200)]},
            {"id": "beta", "name": "Beta", "side": "defender" if swapped else "attacker",
             "loadoutValue": 8000, "players": [player("b", "agent-b", beta_items, 300, 400)]},
        ],
    }


@pytest.fixture
def series(tmp_path):
    feed = tmp_path / "events_synthetic_grid.jsonl.zst"
    supplement = tmp_path / "synthetic.jsonl.zst"
    events = []

    def emit(seconds, kind, game_state, **fields):
        event = {"type": kind, "seriesState": {"games": [game_state]}, **fields}
        events.append({"occurredAt": at(seconds), "events": [event]})

    rolled = state("rolled-back", 1, ("operator",))
    first = state("kept", 1, ("operator",), ("odin",))
    end = state("kept", 1, (), ("operator", "odin"))
    second = state("kept", 2, (), ("operator",), swapped=True)

    emit(0, "game-started-round", rolled)
    emit(10, "round-ended-freezetime", rolled, includesFullState=True)
    emit(12, "series-!started-game", rolled, target={"id": "rolled-back"})
    emit(20, "game-started-round", first)
    emit(30, "round-ended-freezetime", first, includesFullState=True)
    emit(35, "player-used-ability", first, id="cast-1", actor={"id": "a"})
    emit(36, "player-used-ability", first, id="no-supplement", actor={"id": "b"})
    emit(40, "player-completed-plantBomb", first, actor={"id": "b"})
    emit(45, "player-killed-player", first,
         actor={"id": "a", "stateDelta": {"round": {"weaponKills": {"operator": 1}}}},
         target={"id": "b"})
    emit(46, "player-dropped-item", first, actor={"id": "a"}, target={"id": "operator"})
    emit(47, "player-pickedUp-item", end, actor={"id": "b"}, target={"id": "operator"})
    emit(48, "player-pickedUp-item", end, actor={"id": "a"}, target={"id": "untracked"})
    emit(50, "team-won-round", end, actor={"id": "alpha"})
    emit(51, "game-ended-round", end, includesFullState=True)
    emit(60, "game-started-round", second)
    emit(70, "round-ended-freezetime", second, includesFullState=True)
    emit(80, "team-won-round", second, actor={"id": "beta"})
    write_jsonl_zst(feed, events)

    interpolated = {"position": {"x": 1, "y": 2, "z": 3}, "view": {"x": 0.1, "y": 0.2, "z": 0.3}}
    nearer = {"offset_ms": -50, "position": {"x": 4, "y": 5, "z": 6},
              "view": {"x": 0.4, "y": 0.5, "z": 0.6}}
    farther = {"offset_ms": 200, "position": {"x": 7, "y": 8, "z": 9},
               "view": {"x": 0.7, "y": 0.8, "z": 0.9}}
    records = [
        {"grid_event_id": "cast-1", "ability": "flash", "slot": "q", "quality": "ok",
         "interpolated": interpolated},
        {"game_id": "kept", "occurred_at": at(25), "player_id": "b", "ability": "trap", "slot": "c",
         "quality": "ok", "interpolated": interpolated},
        {"game_id": "kept", "occurred_at": at(65), "player_id": "a", "ability": "smoke", "slot": "e",
         "quality": "gap_exceeded", "interpolated": interpolated, "frame_before": nearer, "frame_after": farther},
        {"game_id": "kept", "occurred_at": at(19), "player_id": "a", "interpolated": interpolated},
        {"game_id": "rolled-back", "occurred_at": at(5), "player_id": "a", "interpolated": interpolated},
        {"grid_event_id": "no-supplement", "interpolated": None},
    ]
    write_jsonl_zst(supplement, records)
    return feed, supplement


def test_parse_series_feed_and_supplement(series):
    games = parse_series(*series)
    assert set(games) == {"kept"}
    game = games["kept"]
    assert game.map == "testmap"
    assert game.players == {
        "a": {"name": "A", "team_id": "alpha", "team": "Alpha", "agent": "agent-a"},
        "b": {"name": "B", "team_id": "beta", "team": "Beta", "agent": "agent-b"},
    }
    assert game.rounds == [
        {"round": 1, "t_start": timestamp(20), "t_action": timestamp(30), "t_plant": timestamp(40),
         "winner": "alpha", "teams": {
             "alpha": {"side": "defender", "loadout": 9000, "name": "Alpha", "op_holders": ["a"],
                       "odin_holders": []},
             "beta": {"side": "attacker", "loadout": 8000, "name": "Beta", "op_holders": [],
                      "odin_holders": ["b"], "op_end": ["b"], "odin_end": ["b"]},
         }},
        {"round": 2, "t_start": timestamp(60), "t_action": timestamp(70), "t_plant": None,
         "winner": "beta", "teams": {
             "alpha": {"side": "attacker", "loadout": 9000, "name": "Alpha", "op_holders": [],
                       "odin_holders": []},
             "beta": {"side": "defender", "loadout": 8000, "name": "Beta", "op_holders": ["b"],
                      "odin_holders": []},
         }},
    ]
    assert game.plants == [{"round": 1, "ts": timestamp(40), "player": "b", "x": 300, "y": 400}]
    assert game.kills == [{"round": 1, "ts": timestamp(45), "killer": "a", "victim": "b",
                           "weapon": "operator", "kx": 100, "ky": 200, "vx": 300, "vy": 400}]
    assert game.items == [
        {"round": 1, "ts": timestamp(46), "player": "a", "item": "operator", "action": "drop"},
        {"round": 1, "ts": timestamp(47), "player": "b", "item": "operator", "action": "pickup"},
    ]
    assert game.casts == [
        {"round": 1, "ts": timestamp(35), "player": "a", "ability": "flash", "slot": "q",
         "x": 1, "y": 2, "z": 3, "dx": 0.1, "dy": 0.2, "dz": 0.3, "quality": "ok", "in_grid": True},
        {"round": 1, "ts": timestamp(25), "player": "b", "ability": "trap", "slot": "c",
         "x": 1, "y": 2, "z": 3, "dx": 0.1, "dy": 0.2, "dz": 0.3, "quality": "ok", "in_grid": False},
        {"round": 2, "ts": timestamp(65), "player": "a", "ability": "smoke", "slot": "e",
         "x": 4, "y": 5, "z": 6, "dx": 0.4, "dy": 0.5, "dz": 0.6, "quality": "gap_exceeded", "in_grid": False},
    ]
    positions = list(zip(game.pos["round"], game.pos["ts"], game.pos["player"], game.pos["x"], game.pos["y"]))
    assert (1, timestamp(40), "b", 300, 400) in positions
    assert (2, timestamp(70), "a", 100, 200) in positions


def test_parse_series_without_supplement(series, tmp_path):
    feed, _ = series
    assert parse_series(feed)["kept"].casts == []
    assert parse_series(feed, tmp_path / "missing.jsonl.zst")["kept"].casts == []


def test_restarted_and_void_rounds_are_not_counted(tmp_path):
    """Round 1 is restarted after a kill and a won round; round 2 ends without a winner; round 3 is played."""
    events = []

    def emit(seconds, kind, round_number, **fields):
        event = {"id": f"{kind}@{seconds}", "type": kind,
                 "seriesState": {"games": [state("g", round_number)]}, **fields}
        events.append({"occurredAt": at(seconds), "events": [event]})

    def play(start, number, winner=None):
        emit(start, "game-started-round", number)
        emit(start + 10, "round-ended-freezetime", number, includesFullState=True)
        emit(start + 15, "player-used-ability", number, actor={"id": "a"})
        emit(start + 20, "player-killed-player", number, actor={"id": "a"}, target={"id": "b"})
        if winner:
            emit(start + 30, "team-won-round", number, actor={"id": winner})

    play(0, 1, "alpha")
    emit(50, "team-!won-round", 1, actor={"id": "alpha"}, revertedEventId="team-won-round@30")
    emit(50, "player-!killed-player", 1, actor={"id": "a"}, target={"id": "b"},
         revertedEventId="player-killed-player@20")
    emit(50, "game-!started-round", 1, actor={"id": "g"}, target={"id": "round-1"},
         revertedEventId="game-started-round@0")
    play(100, 1, "beta")
    play(200, 2)
    play(300, 3, "alpha")
    # one kill taken back inside a round that stands
    emit(320.5, "player-killed-player", 3, actor={"id": "b"}, target={"id": "a"})
    emit(321, "player-!killed-player", 3, actor={"id": "b"}, target={"id": "a"},
         revertedEventId="player-killed-player@320.5")
    feed, supplement = tmp_path / "events_x_grid.jsonl.zst", tmp_path / "x.jsonl.zst"
    write_jsonl_zst(feed, events)
    where = {"position": {"x": 1, "y": 2}, "view": {"x": 1, "y": 0}}
    write_jsonl_zst(supplement, [
        {"grid_event_id": f"player-used-ability@{t}", "ability": "flash", "interpolated": where} for t in (15, 115, 215, 315)
    ] + [{"game_id": "g", "occurred_at": at(t), "player_id": "b", "ability": "trap", "interpolated": where}
         for t in (5, 105, 205, 305)])

    g = parse_series(feed, supplement)["g"]
    assert [(r["round"], r["winner"], r["t_start"]) for r in g.rounds] == [
        (1, "beta", timestamp(100)), (2, "alpha", timestamp(300))]
    assert [(k["round"], k["ts"], k["killer"]) for k in g.kills] == [
        (1, timestamp(120), "a"), (2, timestamp(320), "a")]
    assert sorted((c["round"], c["ts"], c["ability"]) for c in g.casts) == [
        (1, timestamp(105), "trap"), (1, timestamp(115), "flash"),
        (2, timestamp(305), "trap"), (2, timestamp(315), "flash")]
    assert set(zip(g.pos["round"], g.pos["ts"])) == {
        (1, timestamp(t)) for t in (100, 110, 115, 120, 130)} | {
        (2, timestamp(t)) for t in (300, 310, 315, 320, 320.5, 330)}


def played(winners, switch=12):
    """Rounds of a map from a string: a / b = the winner, - = no winner in the feed."""
    out = []
    for i, w in enumerate(winners):
        sides = ("defender", "attacker") if i < switch else ("attacker", "defender")
        out.append({"round": i + 1, "teams": {t: {"side": s} for t, s in zip("ab", sides)}}
                   | ({"winner": w} if w != "-" else {}))
    return out


@pytest.mark.parametrize("winners, switch, void", [
    ("aaaaaaaaaaaa" "a", 12, set()),                 # 13-0
    ("aaaaaa-aaaaaa" "a", 13, {7}),                  # a void round
    ("aaaaab-aaaaaaa" "a", 14, {6, 7}),              # the officials went back to round 6
    ("aaaaaaaaaaaa" "b-ba", 12, {14}),               # nothing breaks the rules: only the void round goes
    ("aaaaaaaaaaaa" "bb", 12, set()),                # unfinished map without a void round: left alone
])
def test_which_rounds_are_void(winners, switch, void):
    assert _void_rounds(played(winners, switch)) == void


def test_missing_winner_is_filled_in_when_the_score_leaves_one_answer():
    rounds = played("-baaaaaaaaaa" "aa")             # 12-1 without round 1, so a must have won it
    assert _void_rounds(rounds) == set() and rounds[0]["winner"] == "a"
