# Sightline: start here

A local scouting board for VALORANT coaches, built for the Cloud9 x JetBrains "Sky's The Limit"
hackathon, Category 1 (submissions close 12-01-2027 22:00 Istanbul time). What it does:
[README.md](README.md). How the numbers are made: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## State (25-12-2026)

- Working: ingest, the five screens, the round viewer, the static demo export.
- The demo for 18 teams is exported to `../sightline-demo` but not online yet.
- Next: put the demo online, parser test, keyboard control in the round viewer, CSV export,
  `doctor` command, accessibility pass, `AI_SHOWCASE.md`, demo video.

## Rules

- The GRID match data and anything that would let someone rebuild it never enters this repository.
  The data, the index and the exported demo live in sibling folders. Check staged files before every commit.
- Riot names, art and assets are not used in the product's name or look. Map outlines come from player positions.
- Every number on screen shows its sample. No finding is stated from fewer than 12 rounds.
- The same question must always give the same answer: queries that feed clustering have an explicit order.
- No AI credits in commits, pull requests or docs, except in `AI_SHOWCASE.md`, which the hackathon asks for.

## Where things are

| Path | What |
|---|---|
| `src/sightline/ingest/` | GRID feed and ability supplements to Parquet |
| `src/sightline/analysis/` | setups, Operator, findings, map outlines, DuckDB store |
| `src/sightline/server/` | JSON API (`app.py`), shared look-ups (`queries.py`), the board (`static/`) |
| `src/sightline/export.py` | the static demo |
| `tests/synthetic.py` | a small made-up index with known answers |

## Run, check, finish

```
uv sync
uv run sightline serve --index ../sightline-index
uv run pytest -q
```

A change is finished when the tests pass, the screens it touches were looked at in a browser, this
file and the README are still true, and it is committed and pushed to `main`.
