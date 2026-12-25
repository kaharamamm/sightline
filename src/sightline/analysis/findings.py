"""Findings: short, evidence-first statements about one team on one map, each with a counter idea.

Every finding carries its sample (``n`` of ``of`` rounds) and a strength score used
only for ordering. Nothing is stated from fewer than MIN_ROUNDS rounds, and a
habit is only called out when it differs from the league or is frequent enough to
plan around. Counter ideas are deliberately plain: they say what to prepare, not
how to aim.
"""
from __future__ import annotations

import numpy as np

from .operator import operator, spawns
from .setups import cluster, setups
from .store import Store

MIN_ROUNDS = 12

# What to do about a repeated setup. On their defence we attack, on their attack we defend, so the advice differs.
# The data has the caster's spot, not where a smoke lands: the smoke advice must not claim to know the path.
COUNTER_SETUP = {
    ("placeable", "defender"): "Clear it before you commit: bring recon or damage utility for that spot, or attack where it does not reach.",
    ("placeable", "attacker"): "It covers their back: expect a flank or push through there to be spotted. Break it first, or use the flank only to make them turn.",
    ("recon", "defender"): "Expect to be scanned there: delay the approach, or make them use the recon before you move in.",
    ("recon", "attacker"): "Expect a scan before they come: hold off-angles and change position after it.",
    ("smoke", "defender"): "Expect that smoke early: watch one of these rounds for the path it closes, then wait it out or enter another way.",
    ("smoke", "attacker"): "Expect that smoke when they move: watch one of these rounds for the angle it closes, and have a second angle ready.",
}


def _pct(n, d):
    return round(100 * n / d) if d else 0


def _sites(store: Store, map_name: str):
    """Bomb sites estimated from all plants on the map (every team), lettered left to right on the board."""
    rows = store.q("SELECT p.x, p.y FROM plants p JOIN games g USING (game_id) WHERE g.map = ? "
                   "ORDER BY p.game_id, p.round, p.t", [map_name])
    if len(rows) < 10:
        return []
    xy = np.array([[r["x"], r["y"]] for r in rows], float)
    lab = cluster(xy, 1600)
    sites = []
    for l in set(lab):
        pts = xy[lab == l]
        if len(pts) >= max(5, 0.05 * len(xy)):
            sites.append((float(pts[:, 0].mean()), float(pts[:, 1].mean()), len(pts)))
    # letter them left to right as the board draws the map (attackers at the bottom)
    rot = ((store.outline(map_name) or {}).get("frame") or {}).get("rot", 0.0)
    c, sn = np.cos(rot), np.sin(rot)
    sites.sort(key=lambda s: s[0] * c - s[1] * sn)
    return [{"id": "ABC"[i] if len(sites) <= 3 else str(i + 1), "x": s[0], "y": s[1], "plants": s[2]}
            for i, s in enumerate(sites)]


CAT_WORD = {"placeable": "placeable utility", "recon": "recon", "smoke": "smokes"}
NEAR_SITE = 2600.0   # cm
NEAR_SPAWN = 2200.0


def _where(sites, spawn_pts, x, y) -> str:
    """Plain place words for a spot: near a site, near a spawn, or mid-map."""
    if sites:
        s = min(sites, key=lambda s: (s["x"] - x) ** 2 + (s["y"] - y) ** 2)
        if np.hypot(s["x"] - x, s["y"] - y) <= NEAR_SITE:
            return f"near site {s['id']}"
    for side, (sx, sy) in spawn_pts.items():
        if np.hypot(sx - x, sy - y) <= NEAR_SPAWN:
            return "near the attackers' spawn" if side == "attacker" else "near the defenders' spawn"
    return "mid-map"


def _when(t) -> str:
    if t is None:
        return ""
    if t < 0:
        return "in the buy phase"
    if t < 4:
        return "as the round starts"
    return f"about {round(t)} s into the round"


def _nearest(sites, x, y):
    return min(sites, key=lambda s: (s["x"] - x) ** 2 + (s["y"] - y) ** 2)["id"] if sites else None


def findings(store: Store, team_id: str, map_name: str) -> dict:
    out = []
    sites = _sites(store, map_name)

    # ---- 1. side strength
    sides = store.q("""
        SELECT r.side, count(*) AS n, sum(r.won::INT) AS won FROM rounds r JOIN games g USING (game_id)
        WHERE r.team_id = ? AND g.map = ? GROUP BY r.side""", [team_id, map_name])
    league = {r["side"]: r for r in store.q("""
        SELECT r.side, count(*) AS n, sum(r.won::INT) AS won FROM rounds r JOIN games g USING (game_id)
        WHERE g.map = ? GROUP BY r.side""", [map_name])}
    sd = {r["side"]: r for r in sides}
    if all(sd.get(s, {}).get("n", 0) >= MIN_ROUNDS for s in ("defender", "attacker")):
        d, a = sd["defender"], sd["attacker"]
        dr, ar = d["won"] / d["n"], a["won"] / a["n"]
        strong, weak = ("defender", "attacker") if dr >= ar else ("attacker", "defender")
        gap = abs(dr - ar)
        if gap >= 0.08:
            lw = league.get(strong)
            out.append({
                "kind": "side", "strength": gap * 2,
                "title": f"Stronger on {'defence' if strong == 'defender' else 'attack'}",
                "text": f"They win {_pct(sd[strong]['won'], sd[strong]['n'])}% of {'defence' if strong == 'defender' else 'attack'} rounds "
                        f"but {_pct(sd[weak]['won'], sd[weak]['n'])}% on {'defence' if weak == 'defender' else 'attack'}"
                        + (f" (all teams on this map: {_pct(lw['won'], lw['n'])}% of {lw['n']:,} {'defence' if strong == 'defender' else 'attack'} rounds)." if lw else "."),
                "n": sd[strong]["won"], "of": sd[strong]["n"], "rates": {"def": dr, "atk": ar},
                # their weak side is met on our opposite half: weak on defence means our attack rounds are the chance
                "counter": f"Build your lead on your {'defence' if weak == 'attacker' else 'attack'} half, when they {'attack' if weak == 'attacker' else 'defend'}; "
                           "expect the other half to be the harder one.",
            })

    # ---- 2. repeated utility setups (both sides), with the league baseline
    spawn_pts = spawns(store, map_name)
    for side in ("defender", "attacker"):
        side_word = "defence" if side == "defender" else "attack"
        cand = []
        for cats in (("placeable",), ("recon",), ("smoke",)):
            s = setups(store, team_id, map_name, side, "setup", cats, limit=3)
            if s["rounds"] < MIN_ROUNDS:
                continue
            for st in s["setups"][:2]:
                lift = st["share"] - st["league_share"] if "league_share" in st else 0.0
                if st["rounds"] < 6 or not (lift >= 0.10 or st["share"] >= 0.60):
                    continue
                names = " + ".join(a["name"] for a in st["abilities"][:2]
                                   if a["rounds"] >= 0.3 * st["abilities"][0]["rounds"])
                where = _where(sites, spawn_pts, st["x"], st["y"])
                # the count is the whole team's at this spot, so the player gets their own number
                who = st["players"][0]
                text = (f"They use {CAT_WORD[cats[0]]} from the same spot {where} in {st['rounds']} of {s['rounds']} "
                        f"{side_word} rounds, {_when(st['median_t'])}: most often {who['name']}, "
                        f"{who['rounds']} round{'s' if who['rounds'] != 1 else ''}.")
                if "league_share" in st:
                    text += (f" Other teams do so in {_pct(st['league_share'], 1)}% of their "
                             f"{st['league_rounds']:,} {side_word} rounds.")
                cand.append({
                    # placeable sentinel utility is what coaches (and the brief) look at first
                    "kind": "setup", "side": side,
                    "strength": 0.5 * st["share"] + max(0.0, lift) + (0.2 if cats[0] == "placeable" else 0.0),
                    "title": f"{names} {where} on {side_word}",
                    "text": text, "n": st["rounds"], "of": s["rounds"], "lift": lift,
                    "counter": COUNTER_SETUP[cats[0], side],
                    "points": [[st["x"], st["y"]]], "aim": st["aim"], "side_view": side, "cats": cats[0],
                })
        cand.sort(key=lambda f: -f["strength"])
        # keep the side's best placeable setup (if one qualifies), then the strongest other one
        pick = [f for f in cand if f["cats"] == "placeable"][:1]
        pick += [f for f in cand if f not in pick][: 2 - len(pick)]
        out.extend(pick)

    # ---- 3. Operator
    for side in ("defender", "attacker"):
        op = operator(store, team_id, map_name, side)
        if op["rounds"] < MIN_ROUNDS:
            continue
        share = op["share"]
        if share >= 0.35:
            h = (op["holds"].get("0-20") or {}).get("holds") or []
            top = h[0] if h else None
            holder = op["by_player"][0][0] if op["by_player"] else "?"
            fw = top and top["forward"]
            style = "an aggressive, forward" if fw is not None and fw >= 0.45 else "a back" if fw is not None and fw < 0.25 else "a mid-map"
            text = (f"Operator in {op['rounds_with']} of {op['rounds']} {'defence' if side == 'defender' else 'attack'} rounds, "
                    f"mostly {holder} ({op['by_player'][0][1]} rounds).")
            if top:
                text += f" In the first 20 s it is held at {style} spot in {top['rounds']} of those rounds."
            out.append({
                "kind": "operator", "side": side, "strength": share,
                "title": f"Operator team on {'defence' if side == 'defender' else 'attack'}",
                "text": text, "n": op["rounds_with"], "of": op["rounds"],
                "counter": "Do not peek long angles alone: hold close ones, and smoke the Operator's line before you rotate." if side == "attacker"
                else "Smoke or flash the forward angle before you cross it, and be ready to trade the first shot." if fw is not None and fw >= 0.45
                else "Smoke the long lines before you cross them, and look for close-range fights.",
                "points": [[top["x"], top["y"]]] if top else [], "side_view": side,
            })
        elif share <= 0.1 and side == "defender":
            out.append({
                "kind": "operator", "side": side, "strength": 0.3 + (0.1 - share),
                "title": "Rarely play the Operator on defence",
                "text": f"Operator in only {op['rounds_with']} of {op['rounds']} defence rounds.",
                "n": op["rounds_with"], "of": op["rounds"],
                "counter": "Long, open angles are safer than usual here: default and take map control with rifles.",
            })

    # ---- 4. where they plant, and how fast
    plants = store.q("""
        SELECT pl.x, pl.y, pl.t FROM plants pl JOIN players p ON p.game_id = pl.game_id AND p.player_id = pl.player
        JOIN games g ON g.game_id = pl.game_id WHERE p.team_id = ? AND g.map = ?""", [team_id, map_name])
    att = sd.get("attacker", {}).get("n", 0)
    if sites and len(plants) >= MIN_ROUNDS:
        cnt = {}
        for p in plants:
            k = _nearest(sites, p["x"], p["y"])
            cnt[k] = cnt.get(k, 0) + 1
        best = max(cnt, key=cnt.get)
        lp = store.q("SELECT pl.x, pl.y FROM plants pl JOIN games g USING (game_id) WHERE g.map = ?", [map_name])
        lc = sum(1 for p in lp if _nearest(sites, p["x"], p["y"]) == best) / max(1, len(lp))
        share = cnt[best] / len(plants)
        alone = sum(v == cnt[best] for v in cnt.values()) == 1
        if alone and share >= 1 / len(sites) + 0.12:
            out.append({
                "kind": "plants", "strength": share - 1 / len(sites),
                "title": f"Attack leans to site {best}",
                "text": f"{cnt[best]} of their {len(plants)} plants are on site {best} ({_pct(share, 1)}%; all teams: {_pct(lc, 1)}% of {len(lp):,}). "
                        f"They plant in {len(plants)} of {att} attack rounds.",
                "n": cnt[best], "of": len(plants),
                "counter": f"Shade your defence toward site {best} and keep a fast rotate path from the other site.",
                "points": [[s["x"], s["y"]] for s in sites if s["id"] == best], "side_view": "attacker",
            })
        fast = [p for p in plants if p["t"] is not None and p["t"] < 30]
        if len(fast) >= 5 and len(fast) / len(plants) >= 0.3:
            out.append({
                "kind": "tempo", "strength": len(fast) / len(plants),
                "title": "Fast executes",
                "text": f"{len(fast)} of {len(plants)} plants happen in the first 30 s of the round.",
                "n": len(fast), "of": len(plants),
                "counter": "Keep stall utility for the first 30 s, and agree on the retake before the round starts.",
            })

    # ---- 5. buy rounds
    eco = store.q("""
        SELECT count(*) AS n, sum(r.won::INT) AS won FROM rounds r JOIN games g USING (game_id)
        WHERE r.team_id = ? AND g.map = ? AND r.round NOT IN (1, 13) AND r.loadout < 9000""", [team_id, map_name])[0]
    if eco["n"] >= MIN_ROUNDS and eco["won"] / eco["n"] >= 0.3:
        out.append({
            "kind": "eco", "strength": eco["won"] / eco["n"],
            "title": "Dangerous on low buys",
            "text": f"They win {eco['won']} of {eco['n']} rounds bought under 9,000 credits.",
            "n": eco["won"], "of": eco["n"],
            "counter": "On their eco rounds avoid isolated duels; play together and expect stacks or rushes.",
        })

    out.sort(key=lambda f: -f["strength"])
    return {"team_id": team_id, "map": map_name, "sites": sites, "findings": out[:8],
            "rounds": {k: v["n"] for k, v in sd.items()}}
