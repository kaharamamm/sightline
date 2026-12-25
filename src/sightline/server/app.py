"""Local web server: JSON API over the index plus the static board."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..analysis.findings import _sites, findings
from ..analysis.operator import operator, spawns
from ..analysis.setups import setups
from ..analysis.store import Store
from . import queries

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
        return queries.team_name(store, team_id)

    @app.exception_handler(queries.NotFound)
    def not_found(_request: Request, exc: queries.NotFound):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.get("/api/teams")
    def teams():
        return queries.teams(store)

    @app.get("/api/pool")
    def pool(team: str):
        return queries.pool(store, team)

    @app.get("/api/filters")
    def filters(team: str, map: str):
        return queries.filters(store, team, map)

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
        return queries.round_replay(store, game, round)

    @app.get("/")
    def index_page():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
