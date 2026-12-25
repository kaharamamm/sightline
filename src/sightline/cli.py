"""Command line for building, serving, checking and exporting the board."""
from __future__ import annotations

import argparse
import os
from pathlib import Path

DEFAULT_DATA = os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")
DEFAULT_INDEX = os.environ.get("SIGHTLINE_INDEX", "../sightline-index")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sightline")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="read the GRID data and build the local index")
    b.add_argument("--data", default=DEFAULT_DATA, help="clone of stl-hackathon-2026-grid-starter (env STL_DATA_DIR)")
    b.add_argument("--index", default=DEFAULT_INDEX, help="where the index goes (env SIGHTLINE_INDEX); never inside a repo")
    b.add_argument("--map", action="append", default=[], help="only these maps (repeatable)")
    b.add_argument("--team", action="append", default=[], help="only series of these teams (repeatable)")
    b.add_argument("--limit", type=int, default=0)
    b.add_argument("--workers", type=int, default=4, help="parallel workers, at most 4")
    b.add_argument("--no-outlines", action="store_true", help="skip drawing map outlines")
    b.add_argument("--pause-while", metavar="REGEX", help="start no new series while a process whose command line matches runs")

    s = sub.add_parser("serve", help="start the board on localhost")
    s.add_argument("--index", default=DEFAULT_INDEX)
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")

    e = sub.add_parser("export", help="write the board for a few teams as a static site (results only, no event data)")
    e.add_argument("--index", default=DEFAULT_INDEX)
    e.add_argument("--out", default="../sightline-demo", help="where the site goes; never inside a repo")
    e.add_argument("--team", action="append", required=True, help="team name or id (repeatable)")
    e.add_argument("--rounds", type=int, default=6, help="how many rounds the round viewer can replay")
    e.add_argument("--workers", type=int, default=4, help="parallel workers, at most 4")

    d = sub.add_parser("doctor", help="check the data and index without changing them")
    d.add_argument("--data", default=DEFAULT_DATA)
    d.add_argument("--index", default=DEFAULT_INDEX)

    a = ap.parse_args(argv)
    if a.cmd == "build":
        from .ingest.build import build_index
        from .analysis.outlines import build_outlines
        build_index(Path(a.data), Path(a.index), a.map, a.team, a.limit, a.workers, pause_while=a.pause_while)
        if not a.no_outlines:
            build_outlines(Path(a.index), maps=a.map or None)
    elif a.cmd == "serve":
        import uvicorn
        from .server.app import create_app
        app = create_app(Path(a.index))
        if not a.no_browser:
            import threading
            import webbrowser
            threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{a.port}/")).start()
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
    elif a.cmd == "export":
        from .export import export_demo
        info = export_demo(Path(a.index), Path(a.out), a.team, a.rounds, a.workers)
        print(f"{info['teams']} teams, {info['maps']} team maps, {info['rounds']} replay rounds: "
              f"{info['files']} files, {info['mb']} MB in {a.out}")
    elif a.cmd == "doctor":
        from .doctor import _quote, inspect
        report = inspect(Path(a.data), Path(a.index))
        for check in report.checks:
            print(f"{check.status} {check.message}" + (f" Fix: {check.fix}" if check.fix else ""))
        if report.board_ready:
            print(f"The board can run: uv run sightline serve --index {_quote(a.index)}")
        else:
            print("The board cannot run yet: fix the MISSING lines first (data before index).")
            raise SystemExit(1)


if __name__ == "__main__":
    main()
