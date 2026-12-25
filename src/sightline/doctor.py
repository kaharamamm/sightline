"""Read-only checks for the local data and board index."""
from __future__ import annotations

import json
import os
import shlex
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq

from .ingest.build import TABLES, read_meta

DATA_REPO = "https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git"


@dataclass(frozen=True)
class Check:
    key: str
    status: str
    message: str
    fix: str | None = None
    blocking: bool = False


@dataclass(frozen=True)
class Report:
    checks: list[Check]

    @property
    def board_ready(self) -> bool:
        return not any(check.blocking for check in self.checks)


def _quote(value: object) -> str:
    text = str(value)
    return "'" + text.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(text)


def _readable(path: Path) -> bool:
    try:
        pq.read_schema(path)
        return True
    except (OSError, ValueError):
        return False


def _bad_rounds(index: Path) -> set[str]:
    """Games with a round that is not stored exactly once per team with one winner."""
    merged = index / "all" / "rounds.parquet"
    seen: dict = {}
    for p in [merged] if merged.exists() else sorted((index / "rounds").glob("*.parquet")):
        t = pq.read_table(p, columns=["game_id", "round", "won"]).to_pydict()
        for gid, rnd, won in zip(t["game_id"], t["round"], t["won"]):
            n = seen.setdefault((gid, rnd), [0, 0])
            n[0] += 1
            n[1] += bool(won)
    return {gid for (gid, _), n in seen.items() if n != [2, 1]}


def inspect(data: Path, index: Path) -> Report:
    """Inspect names, Parquet footers and small metadata without changing either path."""
    data, index = Path(data), Path(index)
    checks: list[Check] = []

    def add(key, status, message, fix=None, blocking=False):
        checks.append(Check(key, status, message, fix, blocking))

    build = f"uv run sightline build --data {_quote(data)} --index {_quote(index)}"
    clone = f"git clone {DATA_REPO}" + ("" if data.is_dir() else f" {_quote(data)}")
    clone_hint = " Run the clone command in an empty directory and use the clone as --data." if data.is_dir() else ""
    indexed = set()
    games = []
    if not index.is_dir():
        detail = " Move the file out of the way first." if index.exists() else ""
        add("index", "MISSING", f"Index folder is missing: {index}.{detail}", build, True)
    else:
        add("index", "OK", f"Index folder: {index}.")
        try:
            games = pq.read_table(index / "games.parquet", columns=["game_id", "series_id", "map"]).to_pylist()
            if not games:
                add("games", "MISSING", "Games metadata is empty.", build, True)
        except (OSError, ValueError):
            add("games", "MISSING", "Games metadata is missing or unreadable.", build, True)
        parts = {t: sorted((index / t).glob("*.parquet")) for t in TABLES}
        indexed = {p.stem for p in parts["positions"]}
        if not indexed and games:
            try:
                merged = index / "all" / "rounds.parquet"
                sources = [merged] if merged.exists() else parts["rounds"]
                ids = {gid for p in sources for gid in pq.read_table(p, columns=["game_id"])["game_id"].to_pylist()}
                indexed = {g["series_id"] for g in games if g["game_id"] in ids}
            except (OSError, ValueError):
                pass
        problems = False
        for table in TABLES:
            merged = index / "all" / f"{table}.parquet"
            has_merged = merged.is_file()
            merged_ok = has_merged and _readable(merged)
            merged_time = merged.stat().st_mtime_ns if merged_ok else 0
            changed = [p for p in parts[table] if not merged_ok or p.stat().st_mtime_ns > merged_time]
            bad = [p for p in changed if not _readable(p)]
            missing = sorted(indexed - {p.stem for p in parts[table]})
            if bad or missing:
                paths = bad + [index / table / f"{sid}.parquet" for sid in missing]
                markers = [index / "positions" / p.name for p in paths]
                remove = "Remove-Item -LiteralPath" if os.name == "nt" else "rm --"
                existing = list(dict.fromkeys(p for p in paths + markers if p.exists()))
                separator = ", " if os.name == "nt" else " "
                fix = f"{remove} {separator.join(_quote(p) for p in existing)}; {build}" if existing else build
                blocking = not merged_ok
                names = ", ".join(str(p) for p in paths)
                add(f"table:{table}", "MISSING" if blocking else "WARN", f"{names}: missing or unreadable.", fix, blocking)
                problems = True
            elif has_merged and not merged_ok:
                add(f"table:{table}", "MISSING", f"{merged} is unreadable.", build, True)
                problems = True
            elif not has_merged and not parts[table]:
                add(f"table:{table}", "MISSING", f"{table} table is missing.", build, True)
                problems = True
            elif not has_merged or changed:
                add(f"table:{table}", "WARN", f"{table} merged file is {'missing' if not has_merged else 'older than its parts'}.", build)
                problems = True
        if not problems:
            add("tables", "OK", f"{len(TABLES)} tables, {len(indexed)} series, merged.")
        if games and indexed:
            try:
                bad_games = _bad_rounds(index)
                sids = sorted({g["series_id"] for g in games if g["game_id"] in bad_games})
                if sids:
                    add("rounds", "WARN", f"{len(bad_games)} map(s) have a round stored twice or without one winner "
                        f"(series {', '.join(sids[:5])}{', ...' if len(sids) > 5 else ''}). "
                        "Delete these series from the positions folder, then build again.", build)
                else:
                    add("rounds", "OK", "Every round is stored once, with one winner.")
            except (OSError, ValueError):
                pass        # an unreadable table is already reported above
        if games and not indexed and not any(c.blocking for c in checks):
            add("indexed", "MISSING", "No indexed series found.", build, True)
        if games and indexed:
            maps = sorted({g["map"] for g in games if g["series_id"] in indexed and g["map"]})
            bad_maps = []
            for name in maps:
                try:
                    outline = json.loads((index / "outlines" / f"{name}.json").read_text(encoding="utf-8"))
                    if not isinstance(outline.get("frame"), dict) or not isinstance(outline.get("paths"), list):
                        bad_maps.append(name)
                except (OSError, ValueError, AttributeError):
                    bad_maps.append(name)
            for name in bad_maps:
                add(f"outline:{name}", "MISSING", f"{name} map outline is missing or invalid.", build, True)
            if not bad_maps:
                add("outlines", "OK", f"{len(maps)} map outline{'s' if len(maps) != 1 else ''}.")
    board_ready = not any(c.blocking for c in checks)
    if not data.is_dir():
        detail = " Move the file out of the way first." if data.exists() else ""
        add("data", "WARN" if board_ready else "MISSING", f"Data folder is missing: {data}.{detail}", clone)
        return Report(checks)
    add("data", "OK", f"Data folder: {data}.")
    missing = [p for p in ("meta/games.csv", "val/series.csv") if not (data / p).is_file()]
    if not (data / "val-ability-supplements").is_dir():
        missing.append("val-ability-supplements")
    if missing:
        add("data_files", "WARN", f"Data is missing: {', '.join(missing)}.{clone_hint}", clone)
        return Report(checks)
    try:
        valid = {g["series_id"] for g in read_meta(data)}
    except (OSError, ValueError, KeyError):
        add("metadata", "WARN", f"Data metadata is unreadable.{clone_hint}", clone)
        return Report(checks)
    feeds = {p.name[len("events_"):-len("_grid.jsonl.zst")] for p in (data / "val").glob("events_*_grid.jsonl.zst") if p.is_file()} & valid
    supplements = {p.name[:-len(".jsonl.zst")] for p in (data / "val-ability-supplements").glob("*.jsonl.zst") if p.is_file()} & feeds
    add("feeds", "OK" if feeds == valid and valid else "WARN", f"{len(feeds)} of {len(valid)} valid series have a feed." + ("" if feeds == valid and valid else clone_hint), None if feeds == valid and valid else clone)
    if feeds:
        add("supplements", "OK" if supplements == feeds else "WARN", f"{len(supplements)} of {len(feeds)} feed series have an ability supplement." + ("" if supplements == feeds else clone_hint), None if supplements == feeds else clone)
    if index.is_dir() and games and feeds:
        matched = len(indexed & feeds)
        add("series", "OK" if matched == len(feeds) else "WARN", f"{matched} of {len(feeds)} valid feed series indexed.", None if matched == len(feeds) else build)
    return Report(checks)