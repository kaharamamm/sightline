"""Build the local Sightline index from a clone of the GRID hackathon data.

Layout (all local, never committed: it is derived from licensed data)::

    <index>/games.parquet                 one row per valid game (from meta/)
    <index>/<table>/<series_id>.parquet   rounds, players, positions, casts, kills, items, plants

Series are independent, so the build runs in parallel and resumes where it stopped.
"""
from __future__ import annotations

import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from .grid import parse_series, round_clock

TABLES = ("rounds", "players", "positions", "casts", "kills", "items", "plants")
MAX_WORKERS = 4  # the PC is shared; see the README


def low_priority() -> None:
    try:
        import psutil
        p = psutil.Process()
        p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except Exception:
        pass


def read_meta(data_dir: Path) -> list[dict]:
    series = {r["series_id"]: r for r in csv.DictReader(open(data_dir / "val" / "series.csv", encoding="utf-8"))}
    games = []
    for r in csv.DictReader(open(data_dir / "meta" / "games.csv", encoding="utf-8")):
        if r["title"] != "val" or r["session_valid"] != "True" or r["finished"] != "True":
            continue
        s = series.get(r["series_id"], {})
        games.append({
            "series_id": r["series_id"], "game_id": r["game_id"], "game_number": int(r["game_number"]),
            "map": r["map"], "patch": r["patch"], "started_at": r["started_at"], "event": s.get("event", ""),
            "stage": s.get("stage", ""), "team1_id": r["team1_id"], "team1": r["team1_name"],
            "team2_id": r["team2_id"], "team2": r["team2_name"], "winner_id": r["winner_team_id"],
            "team1_score": int(r["team1_score"] or 0), "team2_score": int(r["team2_score"] or 0),
        })
    return games


LIST_COLS = {"op_holders", "odin_holders", "op_end", "odin_end"}


def _write(table: str, out: Path, sid: str, cols: dict) -> None:
    (out / table).mkdir(parents=True, exist_ok=True)
    tmp = out / table / f"{sid}.parquet.tmp"
    cols = {k: (pa.array(v, type=pa.list_(pa.string())) if k in LIST_COLS else v) for k, v in cols.items()}
    pq.write_table(pa.table(cols), tmp, compression="zstd")
    tmp.replace(out / table / f"{sid}.parquet")


def _rows_to_cols(rows: list[dict], keys: list[str]) -> dict:
    return {k: [r.get(k) for r in rows] for k in keys}


def build_series(data_dir: Path, out: Path, sid: str, valid_games: set[str]) -> str:
    games = parse_series(data_dir / "val" / f"events_{sid}_grid.jsonl.zst",
                         data_dir / "val-ability-supplements" / f"{sid}.jsonl.zst")
    acc = {t: [] for t in TABLES}
    pos_parts = []
    for gid, g in games.items():
        if gid not in valid_games:
            continue
        for r in g.rounds:
            for tid, tr in r["teams"].items():
                acc["rounds"].append({
                    "game_id": gid, "round": r["round"], "team_id": tid, "team": tr["name"], "side": tr["side"],
                    "won": r.get("winner") == tid, "loadout": tr["loadout"],
                    "op_holders": tr["op_holders"], "odin_holders": tr["odin_holders"],
                    "op_end": tr.get("op_end", []), "odin_end": tr.get("odin_end", []),
                    "plant_s": (r["t_plant"] - r["t_action"]) if r.get("t_plant") else None,
                })
        for pid, p in g.players.items():
            acc["players"].append({"game_id": gid, "player_id": pid, **p})
        P = g.pos
        if P["ts"]:
            rnd = np.asarray(P["round"], np.int16)
            ts = np.asarray(P["ts"], np.float64)
            t, ph = round_clock(g.rounds, rnd, ts)
            pos_parts.append({"game_id": np.full(len(ts), gid, dtype=object), "round": rnd,
                              "t": t.astype(np.float32), "phase": ph, "player_id": np.asarray(P["player"], dtype=object),
                              "x": np.asarray(P["x"], np.float32), "y": np.asarray(P["y"], np.float32)})
        for name in ("casts", "kills", "items", "plants"):
            rows = getattr(g, name)
            if not rows:
                continue
            t, ph = round_clock(g.rounds, np.asarray([r["round"] for r in rows]), np.asarray([r["ts"] for r in rows]))
            for row, ti, pi in zip(rows, t, ph):
                row = dict(row, game_id=gid, t=None if np.isnan(ti) else round(float(ti), 2), phase=int(pi))
                row.pop("ts", None)
                acc[name].append(row)

    keys = {
        "rounds": ["game_id", "round", "team_id", "team", "side", "won", "loadout", "op_holders", "odin_holders", "op_end", "odin_end", "plant_s"],
        "players": ["game_id", "player_id", "name", "team_id", "team", "agent"],
        "casts": ["game_id", "round", "t", "phase", "player", "ability", "slot", "x", "y", "z", "dx", "dy", "dz", "quality", "in_grid"],
        "kills": ["game_id", "round", "t", "phase", "killer", "victim", "weapon", "kx", "ky", "vx", "vy"],
        "items": ["game_id", "round", "t", "phase", "player", "item", "action"],
        "plants": ["game_id", "round", "t", "phase", "player", "x", "y"],
    }
    for name, k in keys.items():
        _write(name, out, sid, _rows_to_cols(acc[name], k))
    if pos_parts:
        cols = {k: np.concatenate([p[k] for p in pos_parts]) for k in pos_parts[0]}
    else:
        cols = {k: [] for k in ("game_id", "round", "t", "phase", "player_id", "x", "y")}
    _write("positions", out, sid, cols)   # written last: its presence marks the series as done
    return f"{len(games)} games"


def _job(args):
    low_priority()
    data_dir, out, sid, valid = args
    t0 = time.time()
    try:
        return sid, build_series(data_dir, out, sid, valid) + f" in {time.time() - t0:.0f}s"
    except Exception as exc:
        return sid, f"FAILED {exc!r}"


def _busy(pattern: str | None) -> bool:
    """True while a process whose command line matches ``pattern`` is running."""
    if not pattern:
        return False
    import re
    rx = re.compile(pattern, re.I)
    for p in psutil.process_iter(["cmdline"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
            if "--pause-while" not in cmd and rx.search(cmd):   # never count ourselves
                return True
        except (psutil.Error, TypeError):
            continue
    return False


def build_index(data_dir: Path, out: Path, maps=(), teams=(), limit=0, workers=MAX_WORKERS, log=print,
                pause_while: str | None = None) -> None:
    """Build missing series. With ``pause_while`` (a regex on process command lines) no new
    series is started while a matching process runs, so a shared machine's timed jobs keep
    their CPU; running series finish first."""
    low_priority()
    out.mkdir(parents=True, exist_ok=True)
    games = read_meta(data_dir)
    pq.write_table(pa.Table.from_pylist(games), out / "games.parquet")
    sel = [g for g in games if (not maps or g["map"] in maps) and (not teams or g["team1"] in teams or g["team2"] in teams)]
    valid: dict[str, set] = {}
    for g in games:                      # keep every valid game of a selected series
        valid.setdefault(g["series_id"], set()).add(g["game_id"])
    todo = sorted({g["series_id"] for g in sel} - {p.stem.split(".")[0] for p in (out / "positions").glob("*.parquet")})
    if limit:
        todo = todo[:limit]
    log(f"{len(todo)} series to build ({len(sel)} games selected)")
    workers = max(1, min(MAX_WORKERS, workers))
    queue, running, done = list(todo), set(), 0
    paused = False
    with ProcessPoolExecutor(workers) as pool:
        while queue or running:
            busy = _busy(pause_while)
            if busy != paused:
                paused = busy
                log("paused: a matching process is running" if busy else "resumed")
                sys.stdout.flush()
            while queue and len(running) < workers and not busy:
                s = queue.pop(0)
                running.add(pool.submit(_job, (data_dir, out, s, valid[s])))
            if not running:
                time.sleep(20)
                continue
            fin = next(as_completed(running))
            running.discard(fin)
            done += 1
            sid, msg = fin.result()
            log(f"[{done}/{len(todo)}] {sid}: {msg}")
            sys.stdout.flush()
    compact(out, log)


def compact(out: Path, log=print) -> None:
    """Merge the per-series files of each table into one sorted file (``all/<table>.parquet``).

    Queries then open 7 files instead of thousands. The per-series files stay: they mark
    finished series so a later build only adds what is new.
    """
    import duckdb
    (out / "all").mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    for t in TABLES:
        src = (out / t / "*.parquet").as_posix()
        if not list((out / t).glob("*.parquet")):
            continue
        order = "game_id, round, t" if t not in ("rounds", "players") else "game_id"
        tmp = out / "all" / f"{t}.parquet.tmp"
        con.execute(f"COPY (SELECT * FROM read_parquet('{src}', union_by_name=true) ORDER BY {order}) "
                    f"TO '{tmp.as_posix()}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 200000)")
        tmp.replace(out / "all" / f"{t}.parquet")
    log("compacted index tables")
