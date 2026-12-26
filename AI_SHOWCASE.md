# How AI helped build Sightline

Sightline is a scouting board for VALORANT coaches. It was built with PyCharm, JetBrains Air and Junie. This page says
what each tool did, what went wrong, and what had to be changed before the work went in.

![The board Junie helped to build: the Utility screen](docs/media/sightline-utility.jpg)

The finished board in two minutes: [demo video](https://youtu.be/DunuW9xAaxU).

## The short version

- **Seven building tasks went to Junie.** All seven are in the product. Junie wrote each one, then its diff was reviewed,
  tested against real matches and corrected before it was committed.
- **Two went in unchanged, five needed changes in review.** One of the five was sent back for a second round.
- **Once, the roles were swapped:** in task 7 Junie reviewed the analysis code it had not written. It needed about
  four minutes, made 16 points, and 11 of them led to a change.
- **The first five building tasks run from the command line took Junie about 31 minutes in total**, and the test suite grew
  from 18 to 53 tests in that time.
- **The most useful habit:** a different agent reviewed the work than the one that wrote it, and a person decided what
  was built and what was published.

The first version of the board (reading the match data, the setup and Operator analysis, the screens) was written with
another coding agent before Junie joined. Junie's part starts with task 1 below.

## What each JetBrains tool did

| Tool | What it did here |
|---|---|
| **PyCharm 2026.3** | The project's home: its run configurations build the index, start the board and run the tests ([.idea/runConfigurations](.idea/runConfigurations)) |
| **JetBrains Air** (Agent Sessions in PyCharm) | Where task 1 ran, with Junie reading the project, editing it and running the tests |
| **Junie** (in Air, then its command line) | Wrote seven of the pieces of work below, and reviewed the analysis code |
| **Guidelines** ([.junie/guidelines.md](.junie/guidelines.md)) | The rules every task started from: what the data licence forbids, the clock and units in the code, the look of the screens |

## The eight tasks

| # | What Junie did | What review changed |
|---|---|---|
| 1 | Sorted every ability in the data into a category, and found a newer agent's kit that our list had missed | Unknown abilities now count as "other" instead of stopping the app |
| 2 | Tests for the match file reader, on a small made-up series | Nothing |
| 3 | Arrow keys in the round viewer, with a browser test it added on its own | Nothing |
| 4 | CSV export of the setups list | Accents now open correctly in Excel, numbers are rounded, two copies of a test runner became one |
| 5 | `sightline doctor`, which checks the data and says how to fix it | Sent back with six points, then one sentence reworded |
| 6 | Keyboard and screen reader support on every screen | Map letters toned down, the loading effect put back, table rows kept as table rows |
| 7 | [Reviewed the analysis code](docs/JUNIE_REVIEW.md) for anything that would show a coach a wrong number | Every point checked against the real data: 11 led to a change, 5 cannot happen in it |
| 8 | The filters by agent, player, composition, patch and single ability, in the analysis and the API, while the screens for them were built in parallel | An agent and a player chosen together now mean "this player on this agent"; before, a teammate on that agent was enough for a map to count. Junie's own full test run found a bug in the export code written alongside |

## Four things worth telling

### 1. One unclear sentence nearly broke the app

Task 1 asked for "a test that fails" when an ability has no category. Junie made the *app* fail instead: the first new
ability in a patch would have stopped the Utility screen, the Findings and the round viewer. The sorting itself was right, so it stayed, and only the
behaviour changed.

**Lesson:** say what must fail (the test) and what must never fail (the app).

### 2. A green test run was not enough

The first `sightline doctor` passed all its tests. On the real data it warned about 40 series that have no valid game,
and it repeated one problem 17 times. A coach would have learned to ignore it.

It went back to the same Junie session with six numbered points, among them the exact result to expect on the real data:
817 of 817 series. The second version gave exactly that.

**Lesson:** try the work on real data, and send back a result to reach, not only a complaint.

### 3. Tests that were tested

Junie's tests for the match file reader passed the first time, which proves little. So the reader was broken on purpose
in five different ways. The tests caught all five.

**Lesson:** when an agent writes the tests, break the code and see whether they notice.

### 4. The best finding was next to the one that was reported

For task 7 Junie got a copy of the project without the match data, so it could only reason from the code. It asked: what
if the Operator changes hands during a round? The data cannot answer that. But checking it showed something worse: the
match feed keeps reporting dead players at the spot where they fell, so our Operator maps partly showed where the holder
had *died*. In a sample of 22 team and map sides, the main hold for 20 to 40 seconds was in the wrong place in 7.

It also warned that a round without a winner would count as a loss for both teams. That was a real case: 27 of the
1,983 maps had one. A check of the data on the same evening had found it from the other side, along with rounds that the
officials had restarted and that were counted twice. Now every map's rounds follow the game's own scoring rules, and
`sightline doctor` checks it.

**Lesson:** let the agent that did not write the code read it, then follow each point into the data, also the wrong ones.

## How a task ran

1. **A short brief** that names the files, the limits and how to finish: run the whole test suite, do not commit.
2. **Junie works** in the project, under the same guidelines every time.
3. **Review of the full diff**, then the tests, then the screen itself in a browser on a real match.
4. **Fix or send back.** Small things are corrected on the spot, larger ones go back to the same session.
5. **Commit**, only after all of that.

The match data is licensed, so every brief that needed test data said to use made-up data only, and tests never read the
licensed files, apart from one check that skips itself when they are not there.

<details>
<summary>The brief for task 2, as it was sent</summary>

> Write tests/test_grid.py for the GRID feed parser in src/sightline/ingest/grid.py. In a pytest tmp_path, build a tiny
> synthetic series: a zstd-compressed JSON-lines feed with one game of two rounds (a freeze-time end with a full state, a
> spike plant, a kill, a round win), plus one rolled-back game, and a matching ability supplement file; follow the exact
> formats the parser reads. Run parse_series on it and assert the rounds, sides, Operator holders, plants, kills and
> casts, and that the rolled-back game is dropped. The test must not read the licensed data in
> ../stl-hackathon-2026-grid-starter or ../sightline-index. Do not change grid.py; if you find a real parser bug,
> describe it in your summary instead of fixing it. Run the whole test suite at the end with:
> uv run python -m pytest -q. Do not commit.

</details>

<details>
<summary>The six review points that went back to Junie in task 5 (shortened)</summary>

1. No false warnings on a healthy setup: compare only with series that have a valid game. On the real data everything
   must then be OK, 817 of 817.
2. `sightline build` resumes on its own, so suggest that, not new folders.
3. Say each problem once.
4. For missing data, suggest the download command from the README.
5. End with one plain line: the board can run, or it cannot.
6. Do not write the expected columns a second time.

</details>

## Where to see it in the code

| Task | Commit | Main files |
|---|---|---|
| 1 | `e5b9732` | [abilities.py](src/sightline/analysis/abilities.py) |
| 2 | `6c802c9` | [test_grid.py](tests/test_grid.py) |
| 3 | `bd8461c` | [round_viewer.html](tests/round_viewer.html) |
| 4 | `4a1a396` | [app.py](src/sightline/server/app.py), [utility_export.html](tests/utility_export.html) |
| 5 | `660e909` | [doctor.py](src/sightline/doctor.py), [test_doctor.py](tests/test_doctor.py) |
| 6 | `8d98818` | [app.js](src/sightline/server/static/app.js) |
| 7 | `443f1a6` and the commit after it | [grid.py](src/sightline/ingest/grid.py), [operator.py](src/sightline/analysis/operator.py), [findings.py](src/sightline/analysis/findings.py) |
| 8 | `f9fb9e3` | [store.py](src/sightline/analysis/store.py), [setups.py](src/sightline/analysis/setups.py), [queries.py](src/sightline/server/queries.py) |
