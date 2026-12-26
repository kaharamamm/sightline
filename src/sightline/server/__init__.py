from importlib.metadata import version
from pathlib import Path

STATIC = Path(__file__).parent / "static"


def front_page() -> str:
    """The board's HTML with the installed version filled in."""
    return (STATIC / "index.html").read_text(encoding="utf-8").replace("__VERSION__", version("sightline"))
