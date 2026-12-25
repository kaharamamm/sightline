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

Officials can restart a round. The feed then takes every event of the old attempt
back with a ``!`` event (``revertedEventId`` names the original) and plays the round
again under the same number. While reading, every attempt therefore has its own key;
``_settle`` drops the attempts and events that were taken back, and rounds that ended
without a winner (void: the score does not count them), and numbers the rest as played.
Sometimes the officials go back one round further and the feed does not say so; the map
then breaks the game's own rules (final score, side switch), which ``_void_rounds`` uses.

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
    attempts: list = field(default_factory=list)        # dicts: feed round number, start, taken back or not
    rounds: list = field(default_factory=list)          # dicts, one per round
    players: dict = field(default_factory=dict)         # pid -> dict
    pos: dict = field(default_factory=lambda: {k: [] for k in ("round", "ts", "player", "x", "y")})
    casts: list = field(default_factory=list)
    kills: list = field(default_factory=list)
    items: list = field(default_factory=list)
    plants: list = field(default_factory=list)


def _start_attempt(g: Game, number: int, ts: float) -> None:
    """A round starts (again): any attempt at this or a later round is no longer the played one."""
    _take_back(g, number)
    g.attempts.append({"number": number, "t_start": ts, "void": False})


def _take_back(g: Game, number: int) -> None:
    for a in g.attempts:
        if a["number"] >= number:
            a["void"] = True


def _by_the_rules(rounds: list[dict]) -> bool:
    """A finished map: 13 won rounds, or two ahead in overtime, and the sides switch after round 12."""
    wins = {t: 0 for r in rounds for t in r["teams"]}
    if len(wins) != 2:
        return False
    for r in rounds:
        wins[r["winner"]] = wins.get(r["winner"], 0) + 1
    low, high = sorted(wins.values())[-2:]
    if not (high == 13 and low <= 11 or high >= 14 and high - low == 2):
        return False
    first = {t: x["side"] for t, x in rounds[0]["teams"].items()}
    return all((x["side"] == first.get(t)) == (i < 12)
               for i, r in enumerate(rounds[:24]) for t, x in r["teams"].items())


def _void_rounds(rounds: list[dict]) -> set[int]:
    """Keys of the rounds that did not count, for rounds in playing order.

    A round without a winner is void. If the map then breaks the rules, one of two things happened:
    the round before it was replayed too, or the round did count and only its winner is missing in
    the feed. Either is accepted only when it is the one way to make the map follow the rules.
    """
    void = {r["round"] for r in rounds if "winner" not in r}
    played = [r for r in rounds if r["round"] not in void]
    if not void or not played or _by_the_rules(played):
        return void
    before = {a["round"] for a, b in zip(rounds, rounds[1:]) if a["round"] not in void and b["round"] in void}
    fits = [k for k in before if _by_the_rules([r for r in played if r["round"] != k])]
    if len(fits) == 1:
        return void | set(fits)
    fits = [(r, t) for r in rounds if r["round"] in void for t in r["teams"]
            if _by_the_rules([dict(x, winner=t) if x is r else x for x in rounds if x is r or x["round"] not in void])]
    if len(fits) == 1:
        fits[0][0]["winner"] = fits[0][1]
        void.discard(fits[0][0]["round"])
    return void


def _settle(g: Game, reverted: set[str]) -> None:
    """Keep what was really played, and turn attempt keys into round numbers."""
    for r in g.rounds:
        if r.pop("winner_event", None) in reverted:
            r.pop("winner", None)
    g.rounds = [r for r in g.rounds
                if r.pop("event", None) not in reverted and not g.attempts[r["round"] - 1]["void"]]
    void = _void_rounds(g.rounds)
    void_numbers = [g.attempts[k - 1]["number"] for k in void]
    number = {k: a["number"] - sum(v < a["number"] for v in void_numbers)
              for k, a in enumerate(g.attempts, 1) if not a["void"] and k not in void}
    g.rounds = [dict(r, round=number[r["round"]]) for r in g.rounds if r["round"] in number]
    for name in ("casts", "kills", "items", "plants"):
        rows = [r for r in getattr(g, name) if r.pop("event", None) not in reverted and r["round"] in number]
        for r in rows:
            r["round"] = number[r["round"]]
        setattr(g, name, rows)
    keep = [i for i, k in enumerate(g.pos["round"]) if k in number]
    g.pos = {k: [v[i] for i in keep] for k, v in g.pos.items()}
    g.pos["round"] = [number[k] for k in g.pos["round"]]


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
    reverted: set[str] = set()
    cur: Game | None = None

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
            if ev.get("revertedEventId"):
                reverted.add(ev["revertedEventId"])
            if "-!" in et:      # an event taken back: its state is an old one, nothing to record
                if et == "game-!started-round":
                    _take_back(cur, int(ev["target"]["id"].rsplit("-", 1)[-1]))
                continue

            if et == "game-started-round" or (et == "round-ended-freezetime" and not cur.attempts):
                segs = (gstate or {}).get("segments") or []
                last = max((a["number"] for a in cur.attempts if not a["void"]), default=0)
                _start_attempt(cur, segs[-1].get("sequenceNumber", last + 1) if segs else last + 1, now)
            rnd = len(cur.attempts)      # key of the current attempt, 0 before the first round
            if et == "round-ended-freezetime" and ev.get("includesFullState") and gstate:
                rec = {"event": ev.get("id"), "round": rnd, "t_start": cur.attempts[rnd - 1]["t_start"], "t_action": now, "t_plant": None, "teams": {}}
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
                    cur.plants.append({"event": ev.get("id"), "round": rnd, "ts": now, "player": ev["actor"]["id"], "x": pos["x"], "y": pos["y"]})
            elif et == "team-won-round" and cur.rounds and cur.rounds[-1]["round"] == rnd:
                cur.rounds[-1]["winner"] = ev["actor"]["id"]
                cur.rounds[-1]["winner_event"] = ev.get("id")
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
                    cur.casts.append(dict(_cast_row(s, rnd, now, ev["actor"]["id"], True), event=ev["id"]))
            elif et == "player-killed-player":
                wk = ((ev["actor"].get("stateDelta") or {}).get("round") or {}).get("weaponKills") or {}
                kp = vp = None
                for _, p in _players_in(gstate):
                    if p["id"] == ev["actor"]["id"]:
                        kp = p.get("position")
                    elif p["id"] == ev["target"]["id"]:
                        vp = p.get("position")
                cur.kills.append({"event": ev.get("id"), "round": rnd, "ts": now, "killer": ev["actor"]["id"], "victim": ev["target"]["id"],
                                  "weapon": next(iter(wk), None),
                                  "kx": kp and kp["x"], "ky": kp and kp["y"], "vx": vp and vp["x"], "vy": vp and vp["y"]})
            elif et in ("player-pickedUp-item", "player-dropped-item"):
                item = ev["target"]["id"]
                if item in TRACKED_ITEMS:
                    cur.items.append({"event": ev.get("id"), "round": rnd, "ts": now, "player": ev["actor"]["id"], "item": item,
                                      "action": "pickup" if et == "player-pickedUp-item" else "drop"})

    for gid in rolled_back:
        games.pop(gid, None)

    # casts that GRID itself does not report (mostly buy-phase setups): place them by time
    for s in supp_extra:
        g = games.get(s.get("game_id"))
        if not g or not g.attempts:
            continue
        ts = _ts(s["occurred_at"])
        i = bisect_right([a["t_start"] for a in g.attempts], ts)
        if i > 0:
            g.casts.append(_cast_row(s, i, ts, s["player_id"], False))
    for g in games.values():
        _settle(g, reverted)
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
