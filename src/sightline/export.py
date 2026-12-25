"""``sightline export``: the board as a static site for a few teams, safe to put online.

The event data may not be redistributed, so the site carries results only:

* setups and Operator holds are cluster centres with counts, never the casts or positions behind them;
* Operator kills are grouped into spots with a round count;
* the only event-level data is a handful of named rounds for the round viewer, thinned to one
  position per second: the small excerpt needed to show that part of the product.

Everything a page needs for one team and map is computed here, so the host only serves files.
"""
from __future__ import annotations

import json
import re
import shutil
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from .analysis.findings import _sites, findings
from .analysis.operator import HOLD_RADIUS, operator, spawns
from .analysis.setups import WINDOWS, cluster, setups
from .analysis.store import ROUND_TYPES, Store
from .server import queries

STATIC = Path(__file__).parent / "server" / "static"
MARKER = "sightline-demo.json"          # says "this folder is ours to overwrite"
SIDES = ("defender", "attacker")
BOARD_CATS = ("placeable", "recon", "smoke", "stall", "flash")
CARD_CATS = "placeable,recon,smoke"     # what the print card asks for
LAST = (3, 5, 10)                       # "last n maps", as offered on the board
MAX_REFS = 8


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")


def slim_setups(res: dict) -> dict:
    """Drop the raw cast points and keep a few round references as evidence."""
    out = dict(res)
    out["setups"] = []
    for s in res["setups"]:
        s = {k: v for k, v in s.items() if k != "points"}
        for k, digits in (("x", 0), ("y", 0), ("aim", 0), ("median_t", 1), ("share", 4), ("league_share", 4),
                          ("round_win_rate", 3)):
            if s.get(k) is not None:
                s[k] = round(s[k], digits)
        s["refs"] = [{k: r[k] for k in ("game_id", "game", "round", "date", "opponent", "t", "won")}
                     for r in s["refs"][:MAX_REFS]]
        out["setups"].append(s)
    return out


def slim_operator(res: dict) -> dict:
    """Replace single kills with spots (centre and number of rounds)."""
    out = dict(res)
    kills = out.pop("kills")
    spots = []
    if kills:
        xy = np.array([[k["x"], k["y"]] for k in kills], float)
        lab = cluster(xy, HOLD_RADIUS)
        for l in sorted(set(lab)):
            idx = np.flatnonzero(lab == l)
            cx, cy = xy[idx].mean(axis=0)
            spots.append({"x": round(float(cx)), "y": round(float(cy)), "kills": len(idx),
                          "rounds": len({(kills[i]["game_id"], kills[i]["round"]) for i in idx})})
        spots.sort(key=lambda s: -s["rounds"])
    out["kill_count"], out["kill_spots"] = len(kills), spots
    return out


def thin_round(rep: dict, step: float = 1.0) -> dict:
    """One position per player and second; the first and last of each track are kept."""
    out = dict(rep)
    out["tracks"] = {}
    for pid, tr in rep["tracks"].items():
        keep = [tr[0]]
        for p in tr[1:-1]:
            if p[0] - keep[-1][0] >= step:
                keep.append(p)
        if len(tr) > 1:
            keep.append(tr[-1])
        out["tracks"][pid] = keep
    return out


def filter_choices(flt: dict, maps: int) -> dict[str, list]:
    """The values the board offers per filter. The demo has the answer for each one alone, not for combinations."""
    return {**{key: [x["id"] for x in flt[plural]] for key, plural in
               (("agent", "agents"), ("player", "players"), ("comp", "comps"), ("patch", "patches"))},
            "last": [n for n in LAST if n < maps]}


def export_filters(store: Store, base: Path, team: str, map_name: str, flt: dict) -> None:
    """One extra filter at a time: the opening window on the Utility board, everything on the Operator board."""
    choices = filter_choices(flt, sum(p["maps"] for p in flt["patches"]))
    by_ability = [(a["category"], a["id"]) for a in flt["abilities"]]
    ops = {}
    for side in SIDES:
        _write(base / f"{side}-by-ability.json", {
            f"{cat}|{a}": slim_setups(setups(store, team, map_name, side, "setup", (cat,), ability=a))
            for cat, a in by_ability})
        for key, values in choices.items():
            _write(base / f"{side}-by-{key}.json", {
                f"{cat}|{v}": slim_setups(setups(store, team, map_name, side, "setup", (cat,), **{key: v}))
                for cat in BOARD_CATS for v in values})
            for v in values:
                ops[f"{side}|{key}|{v}"] = slim_operator(operator(store, team, map_name, side, **{key: v}))
        ops[f"{side}|weapon|odin"] = slim_operator(operator(store, team, map_name, side, weapon="odin"))
    _write(base / "operator-by.json", ops)


def export_map(index: str, team: str, map_name: str, out: str) -> str:
    """Everything the board shows for one team on one map."""
    store = Store(Path(index))
    store.con.execute("PRAGMA threads=1")           # the pool is the parallelism
    store.focus(map_name)
    base = Path(out) / "data" / team / map_name
    name = queries.team_name(store, team)
    for side in SIDES:
        for window in (w for w in WINDOWS if w != "all"):
            res = {}
            # round types only for the opening window: that is where buys change the setup
            for rt in ("", *ROUND_TYPES) if window == "setup" else ("",):
                for cats in BOARD_CATS:
                    res[f"{cats}|{rt}"] = slim_setups(setups(store, team, map_name, side, window, (cats,), rt or None))
            if window == "setup":
                res[f"{CARD_CATS}|"] = slim_setups(
                    setups(store, team, map_name, side, window, tuple(CARD_CATS.split(",")), baseline=False))
            _write(base / f"{side}-{window}.json", res)
    ops = {f"{side}|{rt}": slim_operator(operator(store, team, map_name, side, round_type=rt or None))
           for side in SIDES for rt in ("", *ROUND_TYPES)}
    flt = queries.filters(store, team, map_name)
    export_filters(store, base, team, map_name, flt)
    _write(base / "board.json", {"filters": flt, "operator": ops,
                                 "findings": {**findings(store, team, map_name), "team": name}})
    return f"{name} · {map_name}"


def _pick_teams(all_teams: list[dict], wanted: list[str]) -> list[dict]:
    res = []
    for w in wanted:
        hit = [t for t in all_teams if w in (t["id"], t["name"])]
        if not hit:
            raise SystemExit(f"team not in the index: {w}")
        if hit[0] not in res:
            res.append(hit[0])
    return res


def _feature_rounds(out: Path, teams: list[dict], pools: dict, n: int) -> list[tuple[str, int]]:
    """The latest round behind the top defence setup on each team's most played map, one per team."""
    picked = []
    for t in teams:
        if len(picked) >= n:
            break
        if not pools[t["id"]]["maps"]:
            continue
        f = out / "data" / t["id"] / pools[t["id"]]["maps"][0]["map"] / "defender-setup.json"
        top = json.loads(f.read_text(encoding="utf-8"))["placeable|"]["setups"]
        if top and (key := (top[0]["refs"][0]["game_id"], top[0]["refs"][0]["round"])) not in picked:
            picked.append(key)
    return picked


def _mark_watchable(out: Path, rounds: set) -> None:
    for f in [f for side in SIDES for f in (out / "data").glob(f"*/*/{side}-*.json")]:
        data = json.loads(f.read_text(encoding="utf-8"))
        hit = False
        for res in data.values():
            for s in res["setups"]:
                for r in s["refs"]:
                    if (r["game_id"], r["round"]) in rounds:
                        r["watch"] = hit = True
        if hit:
            _write(f, data)


def _prepare(out: Path) -> None:
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).exists():
            raise SystemExit(f"{out} is not empty and is not an earlier demo export; choose another folder")
        for name in ("data", "static"):
            shutil.rmtree(out / name, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("{}", encoding="utf-8")


def _page(teams: int) -> str:
    html = (STATIC / "index.html").read_text(encoding="utf-8").replace('"/static/', '"static/')
    head = '<meta name="robots" content="noindex">\n<meta name="sightline-data" content="data">\n</head>'
    note = (f'<div class="credit">Demo with {teams} teams. Event data © GRID eSports GmbH and Riot Games, Inc.; '
            'ability data © Cloud9 Esports, Inc. Not endorsed by Riot Games.</div>\n  </nav>')
    html = html.replace("</head>", head, 1)
    return re.sub(r"</nav>", lambda _: note, html, count=1)


def export_demo(index: Path, out: Path, wanted: list[str], rounds: int = 6, workers: int = 4) -> dict:
    index, out = Path(index), Path(out)
    store = Store(index)
    teams = _pick_teams(queries.teams(store), wanted)
    _prepare(out)
    shutil.copytree(STATIC, out / "static", ignore=shutil.ignore_patterns("index.html"))
    (out / "index.html").write_text(_page(len(teams)), encoding="utf-8", newline="\n")
    # read by static hosts such as Cloudflare Pages; a missing file must be a 404, not the front page
    (out / "404.html").write_text("<!DOCTYPE html><title>Not found</title><p>Not found.</p>\n", encoding="utf-8", newline="\n")
    (out / "_headers").write_text("/*\n  X-Robots-Tag: noindex\n  X-Content-Type-Options: nosniff\n"
                                  "  Referrer-Policy: no-referrer\n", encoding="utf-8", newline="\n")
    _write(out / "data" / "teams.json", sorted(teams, key=lambda t: t["name"]))

    pools = {t["id"]: queries.pool(store, t["id"]) for t in teams}
    maps = sorted({m["map"] for p in pools.values() for m in p["maps"]})
    for m in maps:
        o = dict(store.outline(m) or {})
        if not o:
            raise SystemExit(f"no outline for {m}: run `sightline build`")
        o["sites"] = _sites(store, m)
        o["spawns"] = o.get("spawns") or {k: list(v) for k, v in spawns(store, m).items()}
        _write(out / "data" / "maps" / f"{m}.json", o)
    for tid, p in pools.items():
        _write(out / "data" / tid / "pool.json", p)

    jobs = [(str(index), tid, m["map"], str(out)) for tid, p in pools.items() for m in p["maps"]]
    with ProcessPoolExecutor(max_workers=max(1, min(4, workers))) as ex:
        futures = [ex.submit(export_map, *j) for j in jobs]
        for i, f in enumerate(as_completed(futures), 1):
            print(f"[{i}/{len(jobs)}] {f.result()}", flush=True)

    picked = _feature_rounds(out, teams, pools, rounds)
    for game, rnd in picked:
        _write(out / "data" / "rounds" / f"{game}-{rnd}.json", thin_round(queries.round_replay(store, game, rnd)))
    _mark_watchable(out, set(picked))
    files = [f for f in out.rglob("*") if f.is_file()]
    info = {"teams": len(teams), "maps": len(jobs), "rounds": len(picked), "files": len(files),
            "mb": round(sum(f.stat().st_size for f in files) / 1e6, 1)}
    _write(out / MARKER, info)
    return info
