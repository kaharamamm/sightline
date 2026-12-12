# Sightline: guidelines for Junie

Sightline is a local scouting board for VALORANT coaches built on the GRID data of the
Cloud9 x JetBrains hackathon. Python 3.12 (uv), DuckDB over Parquet, FastAPI, and one plain
ES module front end with no build step.

## Data rules (licence; never break these)
- Never commit match data or anything extracted from it: no `.zst`, `.jsonl`, `.parquet`,
  `.duckdb`, `.sqlite`, pickles or caches. The index lives outside the repo
  (default `../sightline-index`); the data clone lives outside the repo too.
- Aggregates, charts and screenshots may be committed.
- Check `git status` before every commit; never `git add -A` blindly.

## Layout
- `src/sightline/ingest/`: `grid.py` parses one series (feed + ability supplement);
  `build.py` writes per-series Parquet tables and compacts them into `all/<table>.parquet`.
- `src/sightline/analysis/`: `store.py` (DuckDB views), `setups.py` (repeated utility
  spots + league baseline), `operator.py`, `findings.py`, `outlines.py` (map outlines
  from player positions, no game art).
- `src/sightline/server/`: `app.py` (JSON API) and `static/` (board UI).

## Conventions
- Round time `t` is seconds from the end of the buy phase (negative = buy phase);
  `phase` is 0 buy, 1 live, 2 after the plant. Positions are game units (cm).
- Every number shown to a coach carries its sample: "n of N rounds". Do not state a
  pattern from fewer than 12 rounds.
- No Riot names, logos or art beyond factual agent/ability/map names in the data.
- UI follows the approved design tokens in `static/styles.css`: dark slate, amber for
  the opponent, blue for self-scout, IBM Plex, flat (no glow, no gradients).
- Run `uv run pytest` before finishing; tests must not need the match data.
- The machine is shared: keep builds at 4 workers or fewer at low priority.
