"""A small synthetic index with known habits, in the same layout `sightline build` writes.

Map "testmap", defenders spawn at (0, 5000), attackers at (0, -5000). Teams T1 (id 1), T2 (2),
T3 (3); four games of 24 rounds (team1 defends rounds 1-12). Habits planted for T1:
* its sentinel (T1-p1, cypher) sets a trapwire at (2000, 2000) in the buy phase in every defence
  round except rounds divisible by 6 (so 5 of every 6); other teams set theirs at (-2000, 2000);
* T1-p2 carries an Operator in every even defence round and holds it near (0, 2500);
* T1 plants at (3000, -1000) in 3 of 4 planted attack rounds, everyone else at (-3000, -1000);
* T1 wins defence rounds 1-8 of each half.
"""
from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

S = pa.string()
F = pa.float32()
LIST = pa.list_(pa.string())

SCHEMAS = {
    "rounds": pa.schema([("game_id", S), ("round", pa.int16()), ("team_id", S), ("team", S), ("side", S),
                         ("won", pa.bool_()), ("loadout", pa.int32()), ("op_holders", LIST), ("odin_holders", LIST),
                         ("op_end", LIST), ("odin_end", LIST), ("plant_s", pa.float64())]),
    "players": pa.schema([("game_id", S), ("player_id", S), ("name", S), ("team_id", S), ("team", S), ("agent", S)]),
    "positions": pa.schema([("game_id", S), ("round", pa.int16()), ("t", F), ("phase", pa.int8()),
                            ("player_id", S), ("x", F), ("y", F)]),
    "casts": pa.schema([("game_id", S), ("round", pa.int16()), ("t", pa.float64()), ("phase", pa.int8()),
                        ("player", S), ("ability", S), ("slot", S), ("x", pa.float64()), ("y", pa.float64()),
                        ("z", pa.float64()), ("dx", pa.float64()), ("dy", pa.float64()), ("dz", pa.float64()),
                        ("quality", S), ("in_grid", pa.bool_())]),
    "kills": pa.schema([("game_id", S), ("round", pa.int16()), ("t", pa.float64()), ("phase", pa.int8()),
                        ("killer", S), ("victim", S), ("weapon", S), ("kx", pa.float64()), ("ky", pa.float64()),
                        ("vx", pa.float64()), ("vy", pa.float64())]),
    "items": pa.schema([("game_id", S), ("round", pa.int16()), ("t", pa.float64()), ("phase", pa.int8()),
                        ("player", S), ("item", S), ("action", S)]),
    "plants": pa.schema([("game_id", S), ("round", pa.int16()), ("t", pa.float64()), ("phase", pa.int8()),
                         ("player", S), ("x", pa.float64()), ("y", pa.float64())]),
}

TEAMS = {"1": "T1", "2": "T2", "3": "T3"}
AGENTS = ["cypher", "jett", "sova", "omen", "sage"]
GAMES = [("g1", "s1", "1", "2", "2025-01-01"), ("g2", "s1", "2", "1", "2025-01-02"),
         ("g3", "s2", "1", "3", "2025-01-03"), ("g4", "s3", "2", "3", "2025-01-04")]
DEF_SPAWN, ATK_SPAWN = (0.0, 5000.0), (0.0, -5000.0)


def pid(team, k):
    return f"{TEAMS[team]}-p{k}"


def make_index(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    games = []
    for gid, sid, t1, t2, day in GAMES:
        games.append({"series_id": sid, "game_id": gid, "game_number": 1, "map": "testmap", "patch": "1.0",
                      "started_at": f"{day}T12:00:00Z", "event": "Test League", "stage": "",
                      "team1_id": t1, "team1": TEAMS[t1], "team2_id": t2, "team2": TEAMS[t2],
                      "winner_id": t1, "team1_score": 13, "team2_score": 11})
    pq.write_table(pa.Table.from_pylist(games), out / "games.parquet")

    for gid, sid, t1, t2, _ in GAMES:
        acc = {k: [] for k in SCHEMAS}
        for team in (t1, t2):
            for k in range(1, 6):
                acc["players"].append({"game_id": gid, "player_id": pid(team, k), "name": pid(team, k),
                                       "team_id": team, "team": TEAMS[team], "agent": AGENTS[k - 1]})
        for rnd in range(1, 25):
            defender = t1 if rnd <= 12 else t2
            attacker = t2 if defender == t1 else t1
            half_round = (rnd - 1) % 12 + 1
            planted = half_round % 4 != 0
            for team, side in ((defender, "defender"), (attacker, "attacker")):
                is_t1_def = team == "1" and side == "defender"
                ops = [pid(team, 2)] if is_t1_def and rnd % 2 == 0 else []
                defender_wins = half_round <= 8 if defender == "1" else half_round <= 6
                won = defender_wins if side == "defender" else not defender_wins
                acc["rounds"].append({"game_id": gid, "round": rnd, "team_id": team, "team": TEAMS[team], "side": side,
                                      "won": bool(won), "loadout": 20000 if rnd not in (1, 13) else 4000,
                                      "op_holders": ops, "odin_holders": [], "op_end": ops, "odin_end": [],
                                      "plant_s": 40.0 if planted else None})
                spawn = DEF_SPAWN if side == "defender" else ATK_SPAWN
                for k in range(1, 6):
                    p = pid(team, k)
                    hold = (0.0, 2500.0) if p in ops else (spawn[0] + (k - 3) * 400, spawn[1] * 0.4)
                    for t in [-10.0] + [float(x) for x in range(0, 40, 2)]:
                        f = min(1.0, max(0.0, t / 20))
                        x = spawn[0] + (k - 3) * 200 + (hold[0] - spawn[0] - (k - 3) * 200) * f
                        y = spawn[1] + (hold[1] - spawn[1]) * f
                        x += ((rnd * 7 + k * 3) % 13 - 6) * 45      # spread paths into corridors
                        y += ((rnd * 5 + k) % 9 - 4) * 45
                        acc["positions"].append({"game_id": gid, "round": rnd, "t": t, "phase": 0 if t < 0 else 1,
                                                 "player_id": p, "x": x, "y": y})
                # the sentinel's setup
                if side == "defender" and rnd % 6 != 0:
                    spot = (2000.0, 2000.0) if team == "1" else (-2000.0, 2000.0)
                    acc["casts"].append({"game_id": gid, "round": rnd, "t": -5.0, "phase": 0, "player": pid(team, 1),
                                         "ability": "trapwire", "slot": "c", "x": spot[0] + rnd, "y": spot[1] - rnd,
                                         "z": 0.0, "dx": 1.0, "dy": 0.0, "dz": 0.0, "quality": "ok", "in_grid": False})
            if planted:
                site = (3000.0, -1000.0) if attacker == "1" and half_round % 3 != 0 else (-3000.0, -1000.0)
                acc["plants"].append({"game_id": gid, "round": rnd, "t": 40.0, "phase": 2, "player": pid(attacker, 3),
                                      "x": site[0], "y": site[1]})
            for p in [pid(defender, 2)] if defender == "1" and rnd % 2 == 0 else []:
                acc["kills"].append({"game_id": gid, "round": rnd, "t": 12.0, "phase": 1, "killer": p,
                                     "victim": pid(attacker, 1), "weapon": "operator", "kx": 0.0, "ky": 2500.0,
                                     "vx": 0.0, "vy": 0.0})
        for name, schema in SCHEMAS.items():
            (out / name).mkdir(exist_ok=True)
            pq.write_table(pa.Table.from_pylist(acc[name], schema=schema), out / name / f"{sid}-{gid}.parquet")
    return out
