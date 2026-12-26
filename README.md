# Sightline

**VALORANT scouting board: the utility setups and Operator habits a team repeats, on the map, with the rounds behind every number.**

[![Tests](https://github.com/kaharamamm/sightline/actions/workflows/tests.yml/badge.svg)](https://github.com/kaharamamm/sightline/actions/workflows/tests.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-F0A04B)](LICENSE)
[![Demo online](https://img.shields.io/badge/demo-online-4DA8E8)](https://sightline-scout.pages.dev/)

![The Utility screen: where Evil Geniuses put their traps on Pearl defence, with the rounds behind each spot](docs/media/sightline-utility.jpg)

**Try it:** [sightline-scout.pages.dev](https://sightline-scout.pages.dev/). Nothing to install, 18 teams, no round replays.  
**Watch it:** [the demo video](https://youtu.be/DunuW9xAaxU) (2:11).  
**Everything, on your own computer:** [Run it](#run-it). Newest version: [1.0.0](https://github.com/kaharamamm/sightline/releases/latest).

Built for the Cloud9 x JetBrains "Sky's The Limit" hackathon (Category 1, VALORANT and Game Changers;
[submitted on 26-12-2026](https://devpost.com/software/sightline-hpze85)) on official GRID match
data: 1,983 maps, 40,578 rounds. How AI helped to build it: [AI_SHOWCASE.md](AI_SHOWCASE.md).

## One habit, in seven seconds

![Pointing at a spot on the map, then reading its evidence: 31 of 52 rounds, other teams 15%](docs/media/sightline-one-habit.gif)

On Pearl defence, Evil Geniuses' Vyse puts a Shear on the same spot in **31 of 52 rounds**. Other teams use that spot in 15%.
That is not how the map is played, it is how *they* play it, and a coach can plan for it.

## What it shows

**Utility.** The spots where a team places the same utility again and again: placeables first, then recon, smokes, stall and
flashes. Where, by whom, aimed which way, in how many rounds, and how that compares with every other team. On the local board
every spot opens the rounds behind it, and each of them can be replayed on the map; the setups export as CSV.

**Operator (or Odin).** How often they have one, who carries it on which agent, in which buy, and where it is held at 0–20 s,
20–40 s and later.

![The Operator screen: Cloud9 on Haven defence, three time windows and the player who carries it](docs/media/sightline-operator.jpg)

**Findings and self-scout.** The strongest tendencies as plain sentences, each with its sample and an answer to it. Pick
Cloud9 or Cloud9 GC to see, in blue, what an opponent can read about us.

![Self-scout findings for Cloud9 on Pearl](docs/media/sightline-findings.jpg)

**Match prep.** The opponent's maps, their round win rate on both sides, and Cloud9's edge on each. Maps with little data say so.

![Match prep: every map Evil Geniuses play, compared with Cloud9](docs/media/sightline-prep.jpg)

**Print card.** What to prepare for one map, on one page for the team room.

![The print card for Evil Geniuses on Pearl](docs/media/sightline-card.jpg)

**Filters:** side, time in the round, buy type, ability, player, agent, composition, patch, weapon and recent maps. The number
of maps and rounds left is always on screen, and nothing is called a finding from fewer than 12 rounds.

Map outlines are drawn from where players stood, so Sightline ships no game art. The board works with the keyboard, names its
maps for screen readers, and fits small windows.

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

The code is MIT, see [LICENSE](LICENSE). The Python packages it uses are installed from PyPI under their own open-source
licences; the typeface is IBM Plex (SIL Open Font License), loaded from Google Fonts. The match data is not part of this
repository and is licensed for the hackathon only: event data © GRID eSports GmbH and Riot Games, Inc.; ability data
© Cloud9 Esports, Inc.

Sightline isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in
producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks
of Riot Games, Inc.
