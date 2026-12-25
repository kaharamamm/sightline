"""Plain look-ups over the index that the web server and the demo export share."""
from __future__ import annotations

import re

from ..analysis import abilities
from ..analysis.setups import WINDOWS
from ..analysis.store import COMPOSITIONS_SQL, ROUND_TYPES, Store


class NotFound(LookupError):
    """The team, game or round asked for is not in the index."""


def team_name(store: Store, team_id: str) -> str:
    r = store.q("""SELECT name FROM (
                     SELECT team1 AS name, started_at FROM games WHERE team1_id = ?
                     UNION ALL SELECT team2, started_at FROM games WHERE team2_id = ?)
                   ORDER BY started_at DESC LIMIT 1""", [team_id, team_id])
    if not r:
        raise NotFound("unknown team")
    return r[0]["name"]


def teams(store: Store) -> list[dict]:
    return store.q("""
        WITH t AS (SELECT team1_id AS id, team1 AS name, started_at, event, game_id FROM games
                   UNION ALL SELECT team2_id, team2, started_at, event, game_id FROM games),
             built AS (SELECT DISTINCT game_id FROM rounds)
        SELECT id, arg_max(name, started_at) AS name, count(*) AS maps, max(started_at) AS last,
               arg_max(event, started_at) AS event
        FROM t JOIN built USING (game_id) GROUP BY id HAVING count(*) >= 3 ORDER BY name""")


def pool(store: Store, team: str) -> dict:
    rows = store.q("""
        SELECT g.map, count(DISTINCT g.game_id) AS maps,
               count(DISTINCT CASE WHEN g.winner_id = ? THEN g.game_id END) AS wins,
               sum(CASE WHEN r.side = 'defender' THEN 1 ELSE 0 END) AS def_rounds,
               sum(CASE WHEN r.side = 'defender' AND r.won THEN 1 ELSE 0 END) AS def_won,
               sum(CASE WHEN r.side = 'attacker' THEN 1 ELSE 0 END) AS atk_rounds,
               sum(CASE WHEN r.side = 'attacker' AND r.won THEN 1 ELSE 0 END) AS atk_won,
               max(g.started_at) AS last
        FROM rounds r JOIN games g USING (game_id)
        WHERE r.team_id = ? GROUP BY g.map ORDER BY maps DESC, g.map""", [team, team])
    return {"team_id": team, "team": team_name(store, team), "maps": rows}


def filters(store: Store, team: str, map: str) -> dict:
    players = store.q("""
        SELECT p.player_id AS id, arg_max(p.name, g.started_at) AS name,
               coalesce(list_sort(list(DISTINCT p.agent) FILTER (WHERE p.agent IS NOT NULL AND trim(p.agent) <> '')), []) AS agents,
               count(DISTINCT p.game_id) AS maps
        FROM players p JOIN games g USING (game_id)
        JOIN (SELECT DISTINCT game_id, team_id FROM rounds) built USING (game_id, team_id)
        WHERE p.team_id = ? AND g.map = ? GROUP BY p.player_id ORDER BY maps DESC, name, id""", [team, map])
    patches = store.q("""SELECT g.patch AS id, count(DISTINCT g.game_id) AS maps
        FROM games g JOIN (SELECT DISTINCT game_id, team_id FROM rounds) built USING (game_id)
        WHERE built.team_id = ? AND g.map = ? GROUP BY g.patch""", [team, map])
    patches.sort(key=lambda r: [(1, int(part)) if part.isdigit() else (0, part.lower())
                                for part in re.split(r"(\d+)", r["id"] or "")], reverse=True)
    agents = store.q("""SELECT p.agent AS id, count(DISTINCT p.game_id) AS maps
        FROM players p JOIN games g USING (game_id)
        JOIN (SELECT DISTINCT game_id, team_id FROM rounds) built USING (game_id, team_id)
        WHERE p.team_id = ? AND g.map = ? AND p.agent IS NOT NULL AND trim(p.agent) <> ''
        GROUP BY p.agent ORDER BY maps DESC, id""", [team, map])
    comps = store.q(f"""SELECT c.comp AS id, count(DISTINCT c.game_id) AS maps
        FROM ({COMPOSITIONS_SQL}) c JOIN games g USING (game_id)
        JOIN (SELECT DISTINCT game_id, team_id FROM rounds) built USING (game_id, team_id)
        WHERE c.team_id = ? AND g.map = ? GROUP BY c.comp ORDER BY maps DESC, id""", [team, map])
    for comp in comps:
        comp["agents"] = comp["id"].split(",") if comp["id"] else []
    casts = store.q("""SELECT c.ability AS id, count(DISTINCT (c.game_id, c.round)) AS rounds
        FROM casts c JOIN players p ON p.game_id = c.game_id AND p.player_id = c.player
        JOIN rounds r ON r.game_id = c.game_id AND r.round = c.round AND r.team_id = p.team_id
        JOIN games g ON g.game_id = c.game_id
        WHERE p.team_id = ? AND g.map = ? GROUP BY c.ability ORDER BY rounds DESC, id""", [team, map])
    used = [{"id": c["id"], "name": abilities.name(c["id"]), "category": abilities.category(c["id"]),
             "rounds": c["rounds"]} for c in casts if abilities.category(c["id"]) in abilities.CATEGORY_ORDER]
    return {"players": players, "patches": patches, "round_types": list(ROUND_TYPES),
            "windows": list(WINDOWS), "categories": abilities.CATEGORY_ORDER, "agents": agents,
            "comps": comps, "abilities": used}


def round_replay(store: Store, game: str, round: int) -> dict:
    """Everything needed to replay one round on the map."""
    g = store.q("SELECT game_id, map, team1, team2, started_at, series_id, game_number FROM games WHERE game_id = ?", [game])
    if not g:
        raise NotFound("unknown game")
    teams = store.q("SELECT team_id, team, side, won, loadout, op_holders FROM rounds WHERE game_id = ? AND round = ?",
                    [game, round])
    if not teams:
        raise NotFound("unknown round")
    players = store.q("SELECT player_id AS id, name, team_id, agent FROM players WHERE game_id = ?", [game])
    pos = store.con.execute("""
        SELECT player_id, round(t, 2), round(x), round(y) FROM positions
        WHERE game_id = ? AND round = ? AND t IS NOT NULL ORDER BY t""", [game, round]).fetchall()
    track: dict = {}
    for pid, t, x, y in pos:
        track.setdefault(pid, []).append([t, x, y])
    casts = store.q("""SELECT t, player, ability, round(x) AS x, round(y) AS y, dx, dy FROM casts
                       WHERE game_id = ? AND round = ? AND t IS NOT NULL ORDER BY t""", [game, round])
    for c in casts:
        c["name"] = abilities.name(c["ability"])
        c["category"] = abilities.category(c["ability"])
    kills = store.q("""SELECT t, killer, victim, weapon, kx, ky, vx, vy FROM kills
                       WHERE game_id = ? AND round = ? ORDER BY t""", [game, round])
    plant = store.q("SELECT t, x, y, player FROM plants WHERE game_id = ? AND round = ?", [game, round])
    return {"game": g[0], "round": round, "teams": teams, "players": players, "tracks": track,
            "casts": casts, "kills": kills, "plant": plant[0] if plant else None}
