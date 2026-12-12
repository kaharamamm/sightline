"""Command line: ``sightline build`` makes the local index, ``sightline serve`` opens the board."""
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


if __name__ == "__main__":
    main()
