"""Operator (and Odin) profile of a team on one map and side.

* how often the team carries one out of the buy phase, by round type;
* who carries it, how often the holder changes from one Operator round to the next, and
  how often someone gets one mid-round;
* where the holder stands, alive and before a plant, at 0-20 s, 20-40 s and 40 s+, with each hold's
  share of rounds and how far forward it is (0 = own spawn, 1 = enemy spawn);
* where Operator kills are taken from.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import numpy as np

from .setups import cluster
from .store import Store

WINDOWS = [("0-20", 0, 20), ("20-40", 20, 40), ("40+", 40, 1e9)]
HOLD_RADIUS = 450.0
OFF_MAP_X = -45_000.0   # cm: the game parks players near x = -50,000 for moments, far outside every map


def spawns(store: Store, map_name: str) -> dict:
    """Mean player position at the start of the action phase, per side (all teams)."""
    key = (store.index.as_posix(), map_name)
    if key in _SPAWN_CACHE:
        return _SPAWN_CACHE[key]
    rows = store.q("""
        SELECT r.side, avg(p.x) AS x, avg(p.y) AS y
        FROM positions p
        JOIN players pl ON pl.game_id = p.game_id AND pl.player_id = p.player_id
        JOIN rounds r ON r.game_id = p.game_id AND r.round = p.round AND r.team_id = pl.team_id
        JOIN games g ON g.game_id = p.game_id
        WHERE g.map = ? AND p.phase = 1 AND p.t < 1.5
        GROUP BY r.side""", [map_name])
    res = {r["side"]: (r["x"], r["y"]) for r in rows}
    _SPAWN_CACHE[key] = res
    return res


_SPAWN_CACHE: dict = {}


def forwardness(pt, own, enemy) -> float | None:
    """Position projected on the line from own spawn (0) to enemy spawn (1)."""
    if not own or not enemy:
        return None
    ax, ay = enemy[0] - own[0], enemy[1] - own[1]
    d2 = ax * ax + ay * ay
    if not d2:
        return None
    return float(np.clip(((pt[0] - own[0]) * ax + (pt[1] - own[1]) * ay) / d2, 0, 1))


def operator(store: Store, team_id: str, map_name: str, side: str = "defender", weapon: str = "operator",
             round_type=None, patch=None, opponent=None, last=None, agent=None, player=None, comp=None) -> dict:
    holders_col = "op_holders" if weapon == "operator" else "odin_holders"
    cond, params = Store.round_filter("r", round_type, patch, opponent=opponent,
                                      last=last, team_id=team_id, map_name=map_name,
                                      agent=agent, player=player, comp=comp)
    rounds = store.q(f"""
        SELECT r.game_id, r.round, r.{holders_col} AS holders, r.loadout, r.won, g.started_at, g.series_id,
               g.game_number, CASE WHEN g.team1_id = r.team_id THEN g.team2 ELSE g.team1 END AS opponent
        FROM rounds r JOIN games g USING (game_id)
        WHERE r.team_id = ? AND g.map = ? AND r.side = ? {''.join(' AND ' + c for c in cond)}
        ORDER BY g.started_at, r.game_id, r.round""", [team_id, map_name, side, *params])
    names = {(r["game_id"], r["player_id"]): (r["name"], r["agent"]) for r in store.q(
        "SELECT p.game_id, p.player_id, p.name, p.agent FROM players p JOIN games g USING (game_id) "
        "WHERE p.team_id = ? AND g.map = ?", [team_id, map_name])}
    if agent or player:
        for r in rounds:
            r["holders"] = [h for h in (r["holders"] or [])
                            if (not player or h == player)
                            and (not agent or names.get((r["game_id"], h), (None, None))[1] == agent)]
    n = len(rounds)
    with_op = [r for r in rounds if r["holders"]]
    by_player = Counter()
    by_agent = Counter()
    for r in with_op:
        for h in r["holders"]:
            name, holder_agent = names.get((r["game_id"], h), (h, None))
            by_player[name] += 1
            if holder_agent and holder_agent.strip():
                by_agent[holder_agent] += 1

    # buy rate by round type (from loadout, same thresholds as the filters)
    def rtype(r):
        if r["round"] in (1, 13):
            return "pistol"
        return "eco" if r["loadout"] < 9000 else "half" if r["loadout"] < 18000 else "full"
    by_type = defaultdict(lambda: [0, 0])
    for r in rounds:
        t = rtype(r)
        by_type[t][1] += 1
        by_type[t][0] += bool(r["holders"])

    # changes of holder from one round with an Operator to the next, on the same map
    switches = 0
    prev = None
    for r in rounds:
        if r["holders"]:
            h = frozenset(names.get((r["game_id"], x), (x,))[0] for x in r["holders"])
            if prev is not None and prev[0] == r["game_id"] and h != prev[1]:
                switches += 1
            prev = (r["game_id"], h)
    extra = "".join(" AND " + c for c in cond)
    person_cond, person_params = [], []
    if agent:
        person_cond.append("p.agent = ?"); person_params.append(agent)
    if player:
        person_cond.append("p.player_id = ?"); person_params.append(player)
    person_extra = "".join(" AND " + c for c in person_cond)
    # mid-round pick-ups: holding one at round end without having bought it, or killing with one
    end_col = "op_end" if weapon == "operator" else "odin_end"
    pickup_person = ("JOIN players p ON p.game_id = picked.game_id AND p.player_id = picked.pid "
                     "AND p.team_id = ?" + person_extra) if person_cond else ""
    picked = store.q(f"""
        WITH r AS (
            SELECT r.game_id, r.round, r.{holders_col} AS start, r.{end_col} AS fin
            FROM rounds r JOIN games g USING (game_id)
            WHERE r.team_id = ? AND g.map = ? AND r.side = ? {extra}),
        k AS (
            SELECT DISTINCT k.game_id, k.round, k.killer AS pid FROM kills k
            JOIN r ON r.game_id = k.game_id AND r.round = k.round
            JOIN players p ON p.game_id = k.game_id AND p.player_id = k.killer AND p.team_id = ?
            WHERE k.weapon = ? AND NOT list_contains(r.start, k.killer)),
        e AS (
            SELECT r.game_id, r.round, unnest(r.fin) AS pid FROM r)
        SELECT count(*) AS n FROM (
            SELECT game_id, round, pid FROM k
            UNION
            SELECT e.game_id, e.round, e.pid FROM e JOIN r USING (game_id, round) WHERE NOT list_contains(r.start, e.pid)
        ) picked {pickup_person}
        """, [team_id, map_name, side, *params, team_id, weapon,
              *([team_id, *person_params] if person_cond else [])])
    mid_pickups = picked[0]["n"]

    sp = spawns(store, map_name)
    own, enemy = sp.get(side), sp.get("attacker" if side == "defender" else "defender")
    holds = {}
    keys = [(r["game_id"], r["round"]) for r in with_op]
    if keys:
        store.con.execute("CREATE OR REPLACE TEMP TABLE op_keys (game_id VARCHAR, round SMALLINT, player_id VARCHAR)")
        store.con.executemany("INSERT INTO op_keys VALUES (?, ?, ?)",
                              [(r["game_id"], r["round"], h) for r in with_op for h in r["holders"]])
        pos = store.con.execute("""
            SELECT p.game_id, p.round, p.t, p.x, p.y FROM positions p
            JOIN op_keys k ON k.game_id = p.game_id AND k.round = p.round AND k.player_id = p.player_id
            LEFT JOIN (SELECT game_id, round, victim, min(t) AS t FROM kills GROUP BY ALL) d
              ON d.game_id = p.game_id AND d.round = p.round AND d.victim = p.player_id
            WHERE p.phase = 1 AND p.x > ? AND (d.t IS NULL OR p.t < d.t)  -- the feed keeps dead players where they fell
            ORDER BY p.game_id, p.round, p.t, p.player_id, p.x, p.y""", [OFF_MAP_X]).fetchall()
        for label, lo, hi in WINDOWS:
            sel = [(x, y, g, rd) for g, rd, t, x, y in pos if lo <= t < hi]
            if not sel:
                holds[label] = {"rounds": 0, "holds": []}
                continue
            xy = np.array([[s[0], s[1]] for s in sel])
            lab = cluster(xy, HOLD_RADIUS)
            grp = defaultdict(list)
            for s, l in zip(sel, lab):
                grp[l].append(s)
            rounds_in_window = len({(s[2], s[3]) for s in sel})
            hl = []
            for g in grp.values():
                rk = {(s[2], s[3]) for s in g}
                c = (float(np.mean([s[0] for s in g])), float(np.mean([s[1] for s in g])))
                hl.append({"x": c[0], "y": c[1], "rounds": len(rk), "share": len(rk) / max(1, len(with_op)),
                           "samples": len(g), "forward": forwardness(c, own, enemy)})
            hl.sort(key=lambda h: -h["rounds"])
            holds[label] = {"rounds": rounds_in_window, "holds": hl[:10]}

    kills = store.q(f"""
        SELECT k.kx AS x, k.ky AS y, k.t, k.phase, p.name AS killer, g.started_at, r.round, r.game_id
        FROM kills k JOIN players p ON p.game_id = k.game_id AND p.player_id = k.killer
        JOIN rounds r ON r.game_id = k.game_id AND r.round = k.round AND r.team_id = p.team_id
        JOIN games g ON g.game_id = k.game_id
        WHERE p.team_id = ? AND g.map = ? AND r.side = ? AND k.weapon = ? AND k.kx IS NOT NULL {extra} {person_extra}
        ORDER BY g.started_at, k.game_id, k.round, k.t, k.killer, k.victim""",
                    [team_id, map_name, side, weapon, *params, *person_params])
    return {
        "team_id": team_id, "map": map_name, "side": side, "weapon": weapon, "rounds": n,
        "maps": len({r["game_id"] for r in rounds}),
        "rounds_with": len(with_op), "share": len(with_op) / n if n else 0,
        "by_player": by_player.most_common(), "by_agent": by_agent.most_common(),
        "by_round_type": {k: {"with": v[0], "of": v[1]} for k, v in by_type.items()},
        "switches": switches, "mid_round_pickups": mid_pickups,
        "holds": holds, "kills": kills, "spawns": {k: list(v) for k, v in sp.items()},
    }
