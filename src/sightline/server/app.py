"""Local web server: JSON API over the index plus the static board."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..analysis import abilities
from ..analysis.findings import _sites, findings
from ..analysis.operator import operator, spawns
from ..analysis.setups import WINDOWS, setups
from ..analysis.store import ROUND_TYPES, Store

STATIC = Path(__file__).parent / "static"


def create_app(index: Path) -> FastAPI:
    store = Store(index)
    app = FastAPI(title="Sightline", docs_url="/api/docs")
    cache: dict = {}

    def version():
        """Changes whenever the index does (a series added, or the merged tables rewritten)."""
        merged = Path(index) / "all"
        if merged.exists():
            return ("all", merged.stat().st_mtime_ns)
        pos = Path(index) / "positions"
        return ("parts", sum(1 for _ in pos.glob("*.parquet")) if pos.exists() else 0)

    def cached(fn, *args):
        key = (fn.__name__, args, version())
        if key not in cache:
            if len(cache) > 512:
                cache.clear()
            cache[key] = fn(store, *args)
        return cache[key]

    def team_name(team_id: str) -> str:
        r = store.q("""SELECT name FROM (
                         SELECT team1 AS name, started_at FROM games WHERE team1_id = ?
                         UNION ALL SELECT team2, started_at FROM games WHERE team2_id = ?)
                       ORDER BY started_at DESC LIMIT 1""", [team_id, team_id])
        if not r:
            raise HTTPException(404, "unknown team")
        return r[0]["name"]

    @app.get("/api/teams")
    def teams():
        return store.q("""
            WITH t AS (SELECT team1_id AS id, team1 AS name, started_at, event, game_id FROM games
                       UNION ALL SELECT team2_id, team2, started_at, event, game_id FROM games),
                 built AS (SELECT DISTINCT game_id FROM rounds)
            SELECT id, arg_max(name, started_at) AS name, count(*) AS maps, max(started_at) AS last,
                   arg_max(event, started_at) AS event
            FROM t JOIN built USING (game_id) GROUP BY id HAVING count(*) >= 3 ORDER BY name""")

    @app.get("/api/pool")
    def pool(team: str):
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
        return {"team_id": team, "team": team_name(team), "maps": rows}

    @app.get("/api/filters")
    def filters(team: str, map: str):
        players = store.q("""
            SELECT p.player_id AS id, arg_max(p.name, g.started_at) AS name, list(DISTINCT p.agent) AS agents,
                   count(DISTINCT p.game_id) AS maps
            FROM players p JOIN games g USING (game_id)
            WHERE p.team_id = ? AND g.map = ? GROUP BY p.player_id ORDER BY maps DESC""", [team, map])
        patches = [r["patch"] for r in store.q(
            "SELECT DISTINCT patch FROM games WHERE map = ? AND (team1_id = ? OR team2_id = ?) ORDER BY patch DESC",
            [map, team, team])]
        return {"players": players, "patches": patches, "round_types": list(ROUND_TYPES),
                "windows": list(WINDOWS), "categories": abilities.CATEGORY_ORDER}

    @app.get("/api/outline/{map_name}")
    def outline(map_name: str):
        o = store.outline(map_name)
        if not o:
            raise HTTPException(404, "no outline for this map yet: run `sightline build`")
        o = dict(o)
        o["sites"] = cached(_sites, map_name)
        if not o.get("spawns"):
            o["spawns"] = {k: list(v) for k, v in cached(spawns, map_name).items()}
        return o

    @app.get("/api/setups")
    def api_setups(team: str, map: str, side: str = "defender", window: str = "setup",
                   cats: str = "placeable", round_type: str | None = None, patch: str | None = None,
                   agent: str | None = None, player: str | None = None, baseline: bool = True,
                   last: int | None = None):
        res = dict(cached(setups, team, map, side, window, tuple(c for c in cats.split(",") if c),
                          round_type or None, patch or None, agent or None, player or None, None, 12, baseline,
                          last or None))
        res["team"] = team_name(team)
        return res

    @app.get("/api/operator")
    def api_operator(team: str, map: str, side: str = "defender", weapon: str = "operator",
                     round_type: str | None = None, patch: str | None = None, last: int | None = None):
        res = dict(cached(operator, team, map, side, weapon, round_type or None, patch or None, None, last or None))
        res["team"] = team_name(team)
        return res

    @app.get("/api/findings")
    def api_findings(team: str, map: str):
        res = dict(cached(findings, team, map))
        res["team"] = team_name(team)
        return res

    @app.get("/api/round")
    def api_round(game: str, round: int):
        """Everything needed to replay one round on the map."""
        g = store.q("SELECT game_id, map, team1, team2, started_at, series_id, game_number FROM games WHERE game_id = ?", [game])
        if not g:
            raise HTTPException(404, "unknown game")
        teams = store.q("SELECT team_id, team, side, won, loadout, op_holders FROM rounds WHERE game_id = ? AND round = ?",
                        [game, round])
        if not teams:
            raise HTTPException(404, "unknown round")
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

    @app.get("/")
    def index_page():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
