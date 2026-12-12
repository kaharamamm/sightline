"""Replay one GRID VALORANT series feed (plus its ability supplement) into flat tables.

The feed is a stream of envelopes; each event carries a (usually partial) series
state. We keep a small amount of replay state (current game, round, plant time)
and emit rows:

  rounds    one row per team per round: side, won, loadout, operator holders at buy end
  players   one row per player per game: name, team, agent
  positions every player position seen in any event state, with its timestamp
  casts     ability casts with the supplement's precise position and aim
  kills     killer, victim, weapon and both positions
  items     Operator / Odin pick-ups and drops (possession changes)
  plants    spike plants (site positions)

All times are stored as absolute UNIX seconds (``ts``); ``finish_times`` turns
them into round-relative seconds once every round's start and plant are known.
"""
from __future__ import annotations

import io
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import orjson
import zstandard

TRACKED_ITEMS = {"operator", "odin"}

# phase codes
BUY, LIVE, POSTPLANT = 0, 1, 2


def iter_jsonl_zst(path: Path):
    """Stream a .jsonl.zst file line by line without unpacking it to disk."""
    with open(path, "rb") as raw, io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(raw), 1 << 20) as f:
        for line in f:
            if line.strip():
                yield orjson.loads(line)


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def load_supplement(path: Path) -> tuple[dict, list]:
    """Ability supplement: (casts keyed by GRID event id, casts GRID does not report)."""
    by_event, extra = {}, []
    if not path.exists():
        return by_event, extra
    for rec in iter_jsonl_zst(path):
        if not rec.get("interpolated"):
            continue
        (by_event.__setitem__(rec["grid_event_id"], rec) if rec.get("grid_event_id") else extra.append(rec))
    return by_event, extra


def cast_frame(s: dict) -> dict:
    """Position/aim to trust for a supplement record (its README: on gap_exceeded use the nearer frame)."""
    if s.get("quality") == "gap_exceeded":
        frames = [f for f in (s.get("frame_before"), s.get("frame_after")) if f]
        if frames:
            return min(frames, key=lambda f: abs(f["offset_ms"]))
    return s["interpolated"]


@dataclass
class Game:
    id: str
    map: str | None = None
    rounds: list = field(default_factory=list)          # dicts, one per round
    players: dict = field(default_factory=dict)         # pid -> dict
    pos: dict = field(default_factory=lambda: {k: [] for k in ("round", "ts", "player", "x", "y")})
    casts: list = field(default_factory=list)
    kills: list = field(default_factory=list)
    items: list = field(default_factory=list)
    plants: list = field(default_factory=list)


def _players_in(gstate: dict | None):
    if not gstate:
        return
    for t in gstate.get("teams") or []:
        for p in t.get("players") or []:
            yield t, p


def parse_series(feed: Path, supplement: Path | None = None) -> dict[str, Game]:
    supp, supp_extra = load_supplement(supplement) if supplement else ({}, [])
    games: dict[str, Game] = {}
    rolled_back: set[str] = set()
    cur: Game | None = None
    rnd = 0
    round_start = None

    for env in iter_jsonl_zst(feed):
        now = _ts(env["occurredAt"])
        for ev in env["events"]:
            et = ev["type"]
            gl = (ev.get("seriesState") or {}).get("games") or []
            gstate = gl[-1] if gl else None
            if gstate and gstate.get("id"):
                gid = gstate["id"]
                cur = games.get(gid) or games.setdefault(gid, Game(gid))
                if (gstate.get("map") or {}).get("name"):
                    cur.map = gstate["map"]["name"]
            if et == "series-!started-game":
                rolled_back.add(ev["target"]["id"])
            if cur is None:
                continue

            if et == "game-started-round":
                segs = (gstate or {}).get("segments") or []
                rnd = segs[-1].get("sequenceNumber", rnd + 1) if segs else rnd + 1
                round_start = now
            elif et == "round-ended-freezetime" and ev.get("includesFullState") and gstate:
                rec = {"round": rnd, "t_start": round_start, "t_action": now, "t_plant": None, "teams": {}}
                for t, p in _players_in(gstate):
                    tr = rec["teams"].setdefault(t["id"], {"side": t.get("side"), "loadout": t.get("loadoutValue"),
                                                           "name": t.get("name"), "op_holders": [], "odin_holders": []})
                    cur.players[p["id"]] = {"name": p.get("name"), "team_id": t["id"], "team": t.get("name"),
                                            "agent": (p.get("character") or {}).get("id")}
                    inv = {i["id"] for i in (p.get("inventory") or {}).get("items", [])}
                    if "operator" in inv:
                        tr["op_holders"].append(p["id"])
                    if "odin" in inv:
                        tr["odin_holders"].append(p["id"])
                cur.rounds.append(rec)
            elif et == "player-completed-plantBomb":
                if cur.rounds and cur.rounds[-1]["round"] == rnd:
                    cur.rounds[-1]["t_plant"] = now
                pos = next((p.get("position") for _, p in _players_in(gstate) if p["id"] == ev["actor"]["id"]), None)
                if pos:
                    cur.plants.append({"round": rnd, "ts": now, "player": ev["actor"]["id"], "x": pos["x"], "y": pos["y"]})
            elif et == "team-won-round" and cur.rounds and cur.rounds[-1]["round"] == rnd:
                cur.rounds[-1]["winner"] = ev["actor"]["id"]
            elif et == "game-ended-round" and ev.get("includesFullState") and gstate \
                    and cur.rounds and cur.rounds[-1]["round"] == rnd:
                # who holds an Operator / Odin when the round ends (survivors keep their guns):
                # compared with the freeze-time holders this reveals mid-round pick-ups
                for t, p in _players_in(gstate):
                    tr = cur.rounds[-1]["teams"].get(t["id"])
                    if tr is None:
                        continue
                    inv = {i["id"] for i in (p.get("inventory") or {}).get("items", [])}
                    if "operator" in inv:
                        tr.setdefault("op_end", []).append(p["id"])
                    if "odin" in inv:
                        tr.setdefault("odin_end", []).append(p["id"])

            if rnd > 0 and gstate:
                P = cur.pos
                for _, p in _players_in(gstate):
                    xy = p.get("position")
                    if xy is not None:
                        P["round"].append(rnd); P["ts"].append(now); P["player"].append(p["id"])
                        P["x"].append(xy["x"]); P["y"].append(xy["y"])

            if et == "player-used-ability":
                s = supp.get(ev["id"])
                if s:
                    cur.casts.append(_cast_row(s, rnd, now, ev["actor"]["id"], True))
            elif et == "player-killed-player":
                wk = ((ev["actor"].get("stateDelta") or {}).get("round") or {}).get("weaponKills") or {}
                kp = vp = None
                for _, p in _players_in(gstate):
                    if p["id"] == ev["actor"]["id"]:
                        kp = p.get("position")
                    elif p["id"] == ev["target"]["id"]:
                        vp = p.get("position")
                cur.kills.append({"round": rnd, "ts": now, "killer": ev["actor"]["id"], "victim": ev["target"]["id"],
                                  "weapon": next(iter(wk), None),
                                  "kx": kp and kp["x"], "ky": kp and kp["y"], "vx": vp and vp["x"], "vy": vp and vp["y"]})
            elif et in ("player-pickedUp-item", "player-dropped-item"):
                item = ev["target"]["id"]
                if item in TRACKED_ITEMS:
                    cur.items.append({"round": rnd, "ts": now, "player": ev["actor"]["id"], "item": item,
                                      "action": "pickup" if et == "player-pickedUp-item" else "drop"})

    for gid in rolled_back:
        games.pop(gid, None)

    # casts that GRID itself does not report (mostly buy-phase setups): place them by time
    for s in supp_extra:
        g = games.get(s.get("game_id"))
        if not g or not g.rounds:
            continue
        ts = _ts(s["occurred_at"])
        starts = [r["t_start"] or r["t_action"] for r in g.rounds]
        i = bisect_right(starts, ts) - 1
        if i >= 0:
            g.casts.append(_cast_row(s, g.rounds[i]["round"], ts, s["player_id"], False))
    return games


def _cast_row(s: dict, rnd: int, ts: float, player: str, in_grid: bool) -> dict:
    f = cast_frame(s)
    pos, view = f["position"], f["view"]
    return {"round": rnd, "ts": ts, "player": player, "ability": s.get("ability"), "slot": s.get("slot"),
            "x": pos["x"], "y": pos["y"], "z": pos.get("z"), "dx": view["x"], "dy": view["y"], "dz": view.get("z"),
            "quality": s.get("quality"), "in_grid": in_grid}


def round_clock(rounds: list[dict], rnd: np.ndarray, ts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Round-relative seconds and phase for arrays of (round, ts).

    t < 0 and phase BUY before the buy phase ends; after a plant, t keeps counting
    from the round's action start and phase is POSTPLANT.
    """
    t = np.full(len(ts), np.nan)
    phase = np.full(len(ts), BUY, dtype=np.int8)
    for r in rounds:
        m = rnd == r["round"]
        if not m.any():
            continue
        t[m] = ts[m] - r["t_action"]
        phase[m] = np.where(t[m] < 0, BUY, LIVE)
        if r.get("t_plant"):
            phase[m & (ts >= r["t_plant"])] = POSTPLANT
    return t, phase
