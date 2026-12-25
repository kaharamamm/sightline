"""Exercise the feed parser using only made-up, temporary JSON-lines files."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import zstandard

from sightline.ingest.grid import parse_series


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