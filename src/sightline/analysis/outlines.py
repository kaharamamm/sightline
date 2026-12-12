"""Map outlines drawn from where players actually stood.

No map art is shipped or needed: every position in the index is binned on a
40 cm grid, cells that players visited become floor, and the floor's contour is
the outline. Thinly visited open areas are filled by a light blur; walls stay
empty because nobody stands inside them.

Output per map: ``<index>/outlines/<map>.json`` with SVG path data in a frame
where svg_x = (x - x0) * s and svg_y = (y1 - y) * s  (s = 0.1, i.e. decimetres).
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
from contourpy import contour_generator
from scipy import ndimage

CELL = 40.0       # cm
SCALE = 0.1       # svg units per cm


def _grid(con, index: Path, map_name: str):
    merged = index / "all" / "positions.parquet"
    pos = (merged if merged.exists() else index / "positions" / "*.parquet").as_posix()
    games = (index / "games.parquet").as_posix()
    q = f"""
        WITH p AS (
            SELECT x, y FROM read_parquet('{pos}') JOIN read_parquet('{games}') USING (game_id)
            WHERE map = ? AND phase > 0)
        SELECT quantile_cont(x, 0.0005), quantile_cont(x, 0.9995),
               quantile_cont(y, 0.0005), quantile_cont(y, 0.9995), count(*) FROM p"""
    x0, x1, y0, y1, n = con.execute(q, [map_name]).fetchone()
    if not n:
        return None
    x0, y0, x1, y1 = x0 - 400, y0 - 400, x1 + 400, y1 + 400
    q = f"""
        SELECT CAST(floor((x - {x0}) / {CELL}) AS INT) ix, CAST(floor((y - {y0}) / {CELL}) AS INT) iy, count(*) c
        FROM read_parquet('{pos}') JOIN read_parquet('{games}') USING (game_id)
        WHERE map = ? AND x BETWEEN {x0} AND {x1} AND y BETWEEN {y0} AND {y1}
        GROUP BY ALL"""
    cells = con.execute(q, [map_name]).fetchnumpy()
    nx, ny = int((x1 - x0) / CELL) + 1, int((y1 - y0) / CELL) + 1
    H = np.zeros((ny, nx), np.float32)
    H[cells["iy"].clip(0, ny - 1), cells["ix"].clip(0, nx - 1)] = cells["c"]
    return H, (x0, y0, x1, y1), int(n)


def floor_mask(H: np.ndarray) -> np.ndarray:
    # A cell is floor when it was visited often enough for the sample size: with millions of
    # positions a few stray (interpolated) samples land inside walls, so one visit is not enough.
    need = max(1, round(float(H.sum()) / 500_000))
    soft = ndimage.gaussian_filter((H >= need).astype(np.float32), 1.2)
    mask = soft > 0.35
    lab, n = ndimage.label(mask)
    if n:
        sizes = ndimage.sum(mask, lab, range(1, n + 1))
        mask = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s >= 60])
    holes, nh = ndimage.label(~mask)
    if nh:
        hs = ndimage.sum(~mask, holes, range(1, nh + 1))
        mask |= np.isin(holes, [i + 1 for i, s in enumerate(hs) if s < 12])
    return mask


def outline(H: np.ndarray, box) -> dict:
    x0, y0, x1, y1 = box
    z = np.pad(ndimage.gaussian_filter(floor_mask(H).astype(np.float32), 1.0), 2)
    paths = []
    for ln in contour_generator(z=z).lines(0.5):
        if len(ln) < 8:
            continue
        pts = [((x0 + (c - 1.5) * CELL - x0) * SCALE, (y1 - (y0 + (r - 1.5) * CELL)) * SCALE) for c, r in ln]
        paths.append("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z")
    return {"frame": {"x0": x0, "y1": y1, "s": SCALE}, "size": [(x1 - x0) * SCALE, (y1 - y0) * SCALE], "paths": paths}


def build_outlines(index: Path, maps=None, log=print) -> None:
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    if maps is None:
        maps = [r[0] for r in con.execute(
            f"SELECT DISTINCT map FROM read_parquet('{(index / 'games.parquet').as_posix()}')").fetchall()]
    (index / "outlines").mkdir(exist_ok=True)
    for m in maps:
        g = _grid(con, index, m)
        if g is None:
            continue
        H, box, n = g
        o = outline(H, box)
        o.update({"map": m, "samples": n})
        (index / "outlines" / f"{m}.json").write_text(json.dumps(o), encoding="utf-8")
        log(f"outline {m}: {len(o['paths'])} paths from {n:,} positions")
