"""Local web server: JSON API over the index plus the static board."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ..analysis.findings import _sites, findings
from ..analysis.operator import operator, spawns
from ..analysis.setups import setups
from ..analysis.store import Store
from . import queries

STATIC = Path(__file__).parent / "static"


def setups_csv(result: dict) -> str:
    """Serialize only setup aggregates; shares are fractions and times are seconds."""
    def safe_text(text: str) -> str:
        if text.lstrip().startswith(("=", "+", "-", "@")) or re.match(r"^\s*[\t\r\n]", text):
            return "'" + text
        return text

    def names(items):
        return "; ".join(f"{safe_text(item['name'])} ({item['rounds']})" for item in items)

    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["spot", "abilities", "players", "rounds", "total_rounds", "share", "league_share",
                     "median_time_seconds"])
    for i, spot in enumerate(result["setups"], 1):
        writer.writerow([i, names(spot["abilities"]), names(spot["players"]), spot["rounds"], result["rounds"],
                         *(None if v is None else round(v, 4)
                           for v in (spot["share"], spot.get("league_share"), spot.get("median_t")))])
    return out.getvalue()


def _filename_part(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-_")[:60] or "unknown"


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
                   last: int | None = None, comp: str | None = None, ability: str | None = None):
        res = dict(cached(setups, team, map, side, window, tuple(c for c in cats.split(",") if c),
                          round_type or None, patch or None, agent or None, player or None, None, 12, baseline,
                          last or None, comp or None, ability or None))
        res["team"] = team_name(team)
        return res

    @app.get("/api/setups.csv")
    def api_setups_csv(team: str, map: str, side: str = "defender", window: str = "setup",
                       cats: str = "placeable", round_type: str | None = None, patch: str | None = None,
                       agent: str | None = None, player: str | None = None, baseline: bool = True,
                       last: int | None = None, comp: str | None = None, ability: str | None = None):
        res = api_setups(team, map, side, window, cats, round_type, patch, agent, player, baseline, last, comp, ability)
        filename = "sightline-" + "-".join(_filename_part(x) for x in (res["team"], map, side)) + ".csv"
        # the byte order mark tells Excel the file is UTF-8 (player and team names have accents)
        return Response("\ufeff" + setups_csv(res), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.get("/api/operator")
    def api_operator(team: str, map: str, side: str = "defender", weapon: str = "operator",
                     round_type: str | None = None, patch: str | None = None, last: int | None = None,
                     agent: str | None = None, player: str | None = None, comp: str | None = None):
        weapon = weapon or "operator"
        if weapon not in ("operator", "odin"):
            raise HTTPException(422, "weapon must be operator or odin")
        res = dict(cached(operator, team, map, side, weapon, round_type or None, patch or None, None, last or None,
                          agent or None, player or None, comp or None))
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
