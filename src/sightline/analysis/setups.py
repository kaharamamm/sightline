"""Repeated utility setups: where a team puts the same utility round after round.

Casts of the chosen team, map, side and time window are clustered by position.
Each cluster becomes a setup with its evidence (in how many of the team's
rounds it appears), the abilities and players behind it, the usual aim, and a
league baseline: how often *other* teams have the same kind of utility within
the same radius on that map and side. The difference tells a coach whether a
habit is this opponent's own or simply the common way to play the spot.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np
from scipy.spatial import cKDTree

from . import abilities
from .store import Store

RADIUS = 650.0  # cm: one "spot"
WINDOWS = {
    "setup": "((c.phase = 0 AND c.t >= -45) OR (c.phase = 1 AND c.t < 15))",
    "early": "(c.phase = 1 AND c.t >= 15 AND c.t < 40)",
    "late": "(c.phase = 1 AND c.t >= 40)",
    "postplant": "(c.phase = 2)",
    "all": "TRUE",
}


def _ability_list(cats):
    sel = set()
    for c in cats:
        sel |= abilities.CATEGORIES.get(c, set())
    return sorted(sel)


def cluster(xy: np.ndarray, radius: float = RADIUS) -> np.ndarray:
    """Density-first greedy clustering. Returns a label per point."""
    n = len(xy)
    labels = np.full(n, -1)
    if n == 0:
        return labels
    tree = cKDTree(xy)
    density = np.array([len(x) for x in tree.query_ball_point(xy, radius / 2)])
    centers: list[np.ndarray] = []
    members: list[list[int]] = []
    for i in np.argsort(-density, kind="stable"):
        if centers:
            d = np.hypot(*(np.asarray(centers) - xy[i]).T)
            j = int(np.argmin(d))
            if d[j] <= radius:
                labels[i] = j
                members[j].append(i)
                centers[j] = xy[members[j]].mean(axis=0)
                continue
        labels[i] = len(centers)
        centers.append(xy[i].copy())
        members.append([i])
    return labels


def _casts_sql(store: Store, cats, window, team_cond: str, extra_cond: list[str]):
    ab = _ability_list(cats)
    marks = ",".join("?" * len(ab))
    ability_cond = f"c.ability IN ({marks})" if ab else "FALSE"
    return f"""
        SELECT c.game_id, c.round, c.t, c.phase, c.ability, c.x, c.y, c.dx, c.dy, c.player,
               p.name AS player_name, p.agent, p.team_id, g.series_id, g.game_number, g.started_at, g.patch,
               CASE WHEN g.team1_id = r.team_id THEN g.team2 ELSE g.team1 END AS opponent, r.won
        FROM casts c
        JOIN players p ON p.game_id = c.game_id AND p.player_id = c.player
        JOIN rounds r ON r.game_id = c.game_id AND r.round = c.round AND r.team_id = p.team_id
        JOIN games g ON g.game_id = c.game_id
        WHERE g.map = ? AND r.side = ? AND {WINDOWS.get(window, 'TRUE')} AND {ability_cond}
          AND {team_cond} {''.join(' AND ' + e for e in extra_cond)}
    """, ab


def side_rounds(store: Store, map_name, side, team_cond, cond, params):
    sql = f"""SELECT count(*) AS n, count(DISTINCT r.game_id) AS maps, min(g.started_at) AS first, max(g.started_at) AS last
              FROM rounds r JOIN games g USING (game_id)
              WHERE g.map = ? AND r.side = ? AND {team_cond} {''.join(' AND ' + e for e in cond)}"""
    return store.q(sql, [map_name, side, *params])[0]


def _league(store: Store, team_id, map_name, side, window, cats, round_type, patch, opponent, agent, ability):
    """All other teams' rounds, and where and in which round each of their casts was."""
    key = (team_id, map_name, side, window, cats, round_type, patch, opponent, agent, ability)
    if store.memo is not None and key in store.memo:
        return store.memo[key]
    cond, params = Store.round_filter("r", round_type, patch, opponent=opponent, agent=agent)
    n = side_rounds(store, map_name, side, "r.team_id <> ?", cond, [team_id, *params])["n"]
    for column, value in (("p.agent", agent), ("c.ability", ability)):
        if value:
            cond.append(f"{column} = ?"); params.append(value)
    sql, ab = _casts_sql(store, cats, window, "r.team_id <> ?", cond)
    rows = store.con.execute(f"SELECT x, y, game_id, round, team_id FROM ({sql})",
                             [map_name, side, *ab, team_id, *params]).fetchall()
    tree = cKDTree(np.array([r[:2] for r in rows], float)) if rows else None
    res = (n, tree, [r[2:] for r in rows])
    if store.memo is not None:
        store.memo[key] = res
    return res


def setups(store: Store, team_id: str, map_name: str, side: str = "defender", window: str = "setup",
           cats=("placeable",), round_type=None, patch=None, agent=None, player=None, opponent=None,
           limit: int = 12, baseline: bool = True, last: int | None = None, comp=None, ability=None) -> dict:
    """Cluster eligible casts; the league baseline uses agent, ability, patch, round type and
    opponent, but not the chosen team's composition, player or recent-map limit."""
    cond, params = Store.round_filter("r", round_type, patch, opponent=opponent,
                                      last=last, team_id=team_id, map_name=map_name,
                                      agent=agent, player=player, comp=comp)
    base = side_rounds(store, map_name, side, "r.team_id = ?", cond, [team_id, *params])
    extra = list(cond)
    xp = list(params)
    if agent:
        extra.append("p.agent = ?"); xp.append(agent)
    if player:
        extra.append("p.player_id = ?"); xp.append(player)
    if ability:
        extra.append("c.ability = ?"); xp.append(ability)
    sql, ab = _casts_sql(store, cats, window, "r.team_id = ?", extra)
    # clustering starts from the first of equally dense points, so the order must not vary between runs
    rows = store.q(sql + " ORDER BY g.started_at, c.game_id, c.round, c.t, c.player, c.ability, c.x, c.y",
                   [map_name, side, *ab, team_id, *xp])
    out = {"team_id": team_id, "map": map_name, "side": side, "window": window, "categories": list(cats),
           "rounds": base["n"], "maps": base["maps"], "first": base["first"], "last": base["last"],
           "casts": len(rows), "setups": []}
    if not rows or not base["n"]:
        return out
    xy = np.array([[r["x"], r["y"]] for r in rows], float)
    labels = cluster(xy)
    groups = defaultdict(list)
    for r, lab in zip(rows, labels):
        groups[lab].append(r)

    res = []
    for lab, g in groups.items():
        rk = {(r["game_id"], r["round"]) for r in g}
        ab_rounds = defaultdict(set)
        who_rounds = defaultdict(set)
        for r in g:
            ab_rounds[r["ability"]].add((r["game_id"], r["round"]))
            who_rounds[(r["player_name"], r["agent"])].add((r["game_id"], r["round"]))
        abil = sorted(((a, len(s)) for a, s in ab_rounds.items()), key=lambda x: -x[1])
        who = sorted(((f"{n} ({(a or '?').title()})", len(s)) for (n, a), s in who_rounds.items()), key=lambda x: -x[1])
        pts = np.array([[r["x"], r["y"]] for r in g])
        aim = np.array([[r["dx"] or 0, r["dy"] or 0] for r in g]).sum(axis=0)
        ts = [r["t"] for r in g if r["t"] is not None]
        won = {(r["game_id"], r["round"]): r["won"] for r in g}
        refs = {}
        for r in sorted(g, key=lambda r: r["started_at"], reverse=True):
            k = (r["game_id"], r["round"])
            if k not in refs:
                refs[k] = {"game_id": r["game_id"], "series_id": r["series_id"], "game": r["game_number"],
                           "round": r["round"], "date": r["started_at"][:10], "opponent": r["opponent"],
                           "t": r["t"], "player": r["player_name"], "ability": r["ability"], "won": r["won"]}
        res.append({
            "x": float(pts[:, 0].mean()), "y": float(pts[:, 1].mean()),
            "rounds": len(rk), "share": len(rk) / base["n"],
            "abilities": [{"id": a, "name": abilities.name(a), "rounds": n} for a, n in abil[:4]],
            "players": [{"name": n, "rounds": k} for n, k in who[:3]],
            "aim": math.degrees(math.atan2(aim[1], aim[0])) if aim.any() else None,
            "buy_phase": sum(1 for r in g if r["phase"] == 0), "casts": len(g),
            "median_t": float(np.median(ts)) if ts else None,
            "round_win_rate": sum(won.values()) / len(won),
            "points": pts[:: max(1, len(pts) // 80)].round(0).tolist(),
            "refs": list(refs.values()),
        })
    res.sort(key=lambda s: -s["rounds"])
    # a spot seen in fewer than 3 rounds is noise, not a setup
    res = [s for s in res if s["rounds"] >= 3][:limit]

    if baseline and res:
        n, tree, keys = _league(store, team_id, map_name, side, window, tuple(cats), round_type, patch, opponent,
                                agent, ability)
        if n:               # without other teams' rounds there is no baseline; with rounds but no casts it is 0
            for s in res:
                idx = tree.query_ball_point([s["x"], s["y"]], RADIUS) if tree else []
                s["league_share"] = len({keys[i] for i in idx}) / n
                s["league_rounds"] = n
    out["setups"] = res
    return out
