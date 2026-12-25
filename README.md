# Sightline

A local scouting board for VALORANT coaches, built on the official GRID match data of the
Cloud9 x JetBrains "Sky's The Limit" hackathon. Pick an opponent and a map and Sightline shows,
with the sample behind every number:

- **Match prep:** map pool, record, round win rate per side, how much data each map has, and the
  same numbers for Cloud9 with our edge per map.
- **Utility:** repeated utility setups (placeables first, then recon, smokes, stall, flashes):
  where, by whom, aimed which way, in how many of the team's rounds, and how that compares with
  every other team at the same spot. Filter by side, time, buy type, single ability, agent,
  player, composition, patch and recent form; click any round behind a number to replay it on the
  map, with keyboard controls. Export the filtered setup aggregates as CSV on the local board.
- **Operator (or Odin):** how often the team has one, which player and agent carries it, by buy type, where it is held at
  0–20 s, 20–40 s and 40 s+, mid-round pick-ups and kill spots. The same filters apply.
- **Findings:** the strongest tendencies as plain sentences, each with its evidence and a counter.
- **Print card:** one page per map for the team room.
- **Self-scout:** pick Cloud9 or Cloud9 GC to see what an opponent can read about us (drawn in blue).

**Try it:** [sightline-scout.pages.dev](https://sightline-scout.pages.dev/) (18 teams, no round replays).

Map outlines are drawn from where players stood, so the tool ships no game art.
The local board supports keyboard navigation, labelled maps and a keyboard-controlled round viewer.

## Run it

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), and a clone of the hackathon data
repository (`stl-hackathon-2026-grid-starter`, with `meta/`, `val/` and `val-ability-supplements/`)
**outside** this repository.

```
git clone https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git ../stl-hackathon-2026-grid-starter
uv sync
uv run sightline build --data ../stl-hackathon-2026-grid-starter --index ../sightline-index
uv run sightline serve --index ../sightline-index
```

`build` reads every VALORANT series once (a few seconds per series, 4 workers at low priority,
resumable) and writes a local Parquet index; `serve` opens the board at http://127.0.0.1:8765.
`--map lotus --team Sentinels` builds a small subset first; `--pause-while REGEX` holds new work
while another timed job runs on a shared machine. Both paths can also come from `STL_DATA_DIR` and
`SIGHTLINE_INDEX`.

`uv run sightline doctor` checks the data and index without changing them; it also accepts `--data` and `--index`.

The match data is licensed for the hackathon only: the index stays on your machine and is never
committed (see `.gitignore`).

## Make a demo site

```
uv run sightline export --index ../sightline-index --out ../sightline-demo --team Cloud9 --team Sentinels
```

`export` writes the board for the teams you name as plain files that any static host can serve. It
carries results, not event data: setups, Operator holds and kill spots are centres with counts, and
only a few named rounds (`--rounds`, 6 by default, 0 for none) can be replayed, at one position per
second. Every answer in the demo is computed beforehand, so it takes one filter at a time
instead of any combination, and on the Utility board only for the opening window. CSV export needs the local server and is not available in the static demo.

## How it works

See [docs/METHODOLOGY.md](docs/METHODOLOGY.md). Stack: Python 3.12, zstandard + orjson for the
feed, NumPy/SciPy for clustering and outlines, DuckDB over Parquet for queries, FastAPI, and a
single ES module with SVG on the front end (no build step).

## Continue the project

Start with [AGENTS.md](AGENTS.md): current state, rules, where things are, and how to check a change.

## Licence

MIT, see [LICENSE](LICENSE). VALORANT is a trademark of Riot Games; this project is not endorsed
by Riot Games.
