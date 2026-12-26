# Sightline: start here

A local scouting board for VALORANT coaches, built for the Cloud9 x JetBrains "Sky's The Limit"
hackathon, Category 1 (submissions close 12-01-2027 22:00 Istanbul time). What it does:
[README.md](README.md). How the numbers are made: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## State (26-12-2026)

- Working: ingest, the five screens, the round viewer with keyboard control, local Utility setup CSV export,
  the static demo export, `sightline doctor` (read-only checks of the data and index), tests for all of these
  on made-up data. The CSV is aggregate-only and unavailable in the demo.
- Online demo: https://sightline-scout.pages.dev/ (Cloudflare Pages, 18 teams, no round replays because it is
  not settled that the data licence allows them on a public page). It must stay online until judging ends, 04-02-2027.
- The board works with the keyboard, names its maps and controls for screen readers, and works in small windows (map and
  list side by side down to 861 px, one scrolling column below that, phones included). The online demo has the screens
  and numbers of commit a51fa1f, shown as version 1.0.0 (published 26-12-2026).
- The numbers were corrected on 25-12-2026: restarted, void and replayed rounds are left out when the index is built, and
  Operator holds stop at the holder's death. An index built before commit 443f1a6 must be rebuilt (`sightline doctor` says
  so).
- Utility and Operator have filters by buy type, agent, player, composition, patch and recent maps, plus single ability
  (Utility) and Odin (Operator). The demo has an answer for each filter alone (opening window only on Utility); a full
  export takes about half an hour.
- `AI_SHOWCASE.md` (the bonus prize entry) is finished: only things that really happened go in it. The rules ask for the
  JetBrains tools only, so it does not name the other coding agent (owner, 26-12-2026).
- About (button under the team selector): version, maker, licence, data owners and the notice Riot's policy asks for. The README
  pictures in `docs/media/` come from the running board; take them again when a screen changes.
- The demo video (2:11, English narration) is made outside this repository; the owner approved its voice and pictures on
  25-12-2026. On YouTube since 26-12-2026: https://youtu.be/DunuW9xAaxU
- The repository is public since 26-12-2026.
- Submitted on Devpost on 26-12-2026: https://devpost.com/software/sightline-hpze85 (editable until 12-01-2027 22:00 Istanbul time).
- Version 1.0.0 released on GitHub on 26-12-2026. A new version: raise it in `pyproject.toml`, `uv lock`, `uv sync`, write the demo's
  `index.html` again, publish the demo, then the GitHub release.
- Next: keep the demo online until judging ends (04-02-2027); then take the match data offline, as the data licence allows no use after the hackathon.

## Rules

- The GRID match data and anything that would let someone rebuild it never enters this repository.
  The data, the index and the exported demo live in sibling folders. Check staged files before every commit.
- Riot names, art and assets are not used in the product's name or look. Map outlines come from player positions.
- Every number on screen shows its sample. No finding is stated from fewer than 12 rounds.
- The same question must always give the same answer: queries that feed clustering have an explicit order.
- No AI credits in commits, pull requests or docs, except in `AI_SHOWCASE.md`, which the hackathon asks for.

- Read [.junie/guidelines.md](.junie/guidelines.md) too, whatever tool you are: the data licence rules, the clock and
  units used in the code, and the look of the screens. (Junie skips that file on its own when this one exists.)
- Tests never read the licensed data, except the ability check, which skips itself when the index is absent.

## Where things are

| Path | What |
|---|---|
| `src/sightline/ingest/` | GRID feed and ability supplements to Parquet |
| `src/sightline/analysis/` | setups, Operator, findings, map outlines, DuckDB store |
| `src/sightline/server/` | JSON API (`app.py`), shared look-ups (`queries.py`), the board (`static/`) |
| `src/sightline/export.py` | the static demo |
| `docs/JUNIE_REVIEW.md` | Junie's review of the analysis code; what came of it is in `AI_SHOWCASE.md` |
| `tests/synthetic.py` | a small made-up index with known answers |

## Run, check, finish

```
uv sync
uv run sightline serve --index ../sightline-index
uv run pytest -q
```

Browser tests (keyboard navigation, round viewer, CSV export; made-up data): `node tests/run_browser_tests.cjs` with Chrome
installed, or serve the repository root and open the `tests/*.html` pages.

Update the demo: `sightline export --rounds 0 --out ../sightline-demo-online --team ...`, look at it locally, then
`npx wrangler@4.60.0 pages deploy ../sightline-demo-online --project-name sightline-scout --branch main`
(newer Wrangler versions no longer create Pages projects; publishing needs the owner's yes).

A change is finished when the tests pass, the screens it touches were looked at in a browser, this
file and the README are still true, and it is committed and pushed to `main`.
