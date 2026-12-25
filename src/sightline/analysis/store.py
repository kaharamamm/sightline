"""Read-only access to the local index through DuckDB views."""
from __future__ import annotations

import json
import threading
from functools import lru_cache
from pathlib import Path

import duckdb

ROUND_TYPES = {
    # team loadout value at the end of the buy phase (credits of everything carried)
    "pistol": "r.round IN (1, 13)",
    "eco": "r.round NOT IN (1, 13) AND r.loadout < 9000",
    "half": "r.round NOT IN (1, 13) AND r.loadout >= 9000 AND r.loadout < 18000",
    "full": "r.round NOT IN (1, 13) AND r.loadout >= 18000",
}

COMPOSITIONS_SQL = """SELECT game_id, team_id,
                        coalesce(string_agg(DISTINCT agent, ',' ORDER BY agent)
                                 FILTER (WHERE agent IS NOT NULL AND trim(agent) <> ''), '') AS comp
                      FROM players GROUP BY game_id, team_id"""


class Store:
    def __init__(self, index: Path):
        self.index = Path(index)
        self._local = threading.local()
        self.memo: dict | None = None       # answers worth keeping, once focus() has frozen the data

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        c = getattr(self._local, "con", None)
        if c is None:
            c = duckdb.connect()
            c.execute("PRAGMA threads=4")
            i = self.index.as_posix()
            c.execute(f"CREATE VIEW games AS SELECT * FROM read_parquet('{i}/games.parquet')")
            for t in ("rounds", "players", "positions", "casts", "kills", "items", "plants"):
                if (self.index / "all" / f"{t}.parquet").exists():
                    c.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{i}/all/{t}.parquet')")
                else:
                    c.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{i}/{t}/*.parquet', union_by_name=true)")
            self._local.con = c
        return c

    def q(self, sql: str, params=None):
        cur = self.con.execute(sql, params or [])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def focus(self, map_name: str) -> None:
        """Keep one map's rows in memory: many questions about the same map stop re-reading the files.

        Applies to this thread's connection. Questions about other maps come back empty afterwards."""
        maps = "SELECT game_id FROM games WHERE map = ?"
        for t in ("rounds", "players", "casts", "kills", "plants"):
            self.con.execute(f"CREATE TABLE map_{t} AS SELECT * FROM {t} WHERE game_id IN ({maps})", [map_name])
            self.con.execute(f"CREATE OR REPLACE VIEW {t} AS SELECT * FROM map_{t}")
        self.memo = {}

    def outline(self, map_name: str) -> dict | None:
        p = self.index / "outlines" / f"{map_name}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    # ---- shared filters -------------------------------------------------------------
    @staticmethod
    def round_filter(alias="r", round_type=None, patch=None, since=None, until=None, opponent=None,
                     last=None, team_id=None, map_name=None, agent=None, player=None, comp=None):
        """SQL conditions on a rounds row (alias r) joined to games (alias g).

        ``last`` keeps only the team's ``last`` most recent games on ``map_name``."""
        cond, params = [], []
        if last and team_id and map_name:
            cond.append(f"""{alias}.game_id IN (
                SELECT game_id FROM games WHERE map = ? AND (team1_id = ? OR team2_id = ?)
                  AND game_id IN (SELECT DISTINCT game_id FROM rounds)
                ORDER BY started_at DESC, game_id LIMIT ?)""")
            params += [map_name, team_id, team_id, int(last)]
        if round_type in ROUND_TYPES:
            cond.append(ROUND_TYPES[round_type].replace("r.", f"{alias}."))
        if patch:
            cond.append("g.patch = ?"); params.append(patch)
        if since:
            cond.append("g.started_at >= ?"); params.append(since)
        if until:
            cond.append("g.started_at < ?"); params.append(until)
        if opponent:
            cond.append(f"(CASE WHEN g.team1_id = {alias}.team_id THEN g.team2_id ELSE g.team1_id END) = ?")
            params.append(opponent)
        # together they mean "this player on this agent", so both must hold for the same row
        who = [(c, v) for c, v in (("agent", agent), ("player_id", player)) if v]
        if who:
            cond.append(f"({alias}.game_id, {alias}.team_id) IN (SELECT game_id, team_id FROM players WHERE "
                        + " AND ".join(f"{c} = ?" for c, _ in who) + ")")
            params += [v for _, v in who]
        if comp:
            cond.append(f"({alias}.game_id, {alias}.team_id) IN (SELECT game_id, team_id FROM ({COMPOSITIONS_SQL}) WHERE comp = ?)")
            params.append(comp)
        return cond, params


@lru_cache(maxsize=4)
def get_store(index: str) -> Store:
    return Store(Path(index))
