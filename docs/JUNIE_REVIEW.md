<!-- Junie's report as it was written on 25-12-2026, about commit 772c0ed. What came of each point: AI_SHOWCASE.md, task 7. -->

# Analysis review

Reviewed `AGENTS.md`, `docs/METHODOLOGY.md`, the six requested analysis/query/export files, and the relevant ingestion, UI and synthetic-test code. The examples below are hypothetical and derived from the code; no licensed data was accessed. Findings are ordered by potential impact, not by estimated frequency in the dataset.

## Findings

### 1. Missing ability coverage is counted as a round without utility

**Location:** `src/sightline/analysis/setups.py:89-105,150-162`; coverage is lost in `src/sightline/ingest/grid.py:48-52,161-164`.

The denominator includes every selected round, but a missing supplement produces no recorded casts, even for GRID ability events. For example, six spot casts in 12 covered rounds plus 12 rounds with a missing supplement are reported as 6/24, although the second 12 are unknown. The same issue can bias the league baseline differently and create or hide a habit. **Confidence:** high in the code path; impact depends on actual coverage, which was not inspected. **Smallest fix:** retain per-series/round ability-coverage information, exclude unknown rounds from both numerator and denominator or mark the rate unavailable, and show coverage.

### 2. Missing inventories become negative Operator observations

**Location:** `src/sightline/analysis/operator.py:67-73,157-160`; ingestion converts absent inventories to empty lists at `src/sightline/ingest/grid.py:120-129`.

If six rounds have a known Operator holder and six have incomplete inventories, the profile can report 6/12 instead of 6/6 known rounds; a rare-Operator finding can also be false. **Confidence:** high, conditional on incomplete inventory data. **Smallest fix:** preserve inventory completeness during ingestion and exclude or separately report unknown rounds in the profile and findings.

### 3. Missing round winners are silently counted as losses

**Location:** `src/sightline/server/queries.py:33-43`, `src/sightline/analysis/findings.py:89-109`, `src/sightline/analysis/setups.py:126-142`; the missing winner is collapsed to `False` in `src/sightline/ingest/build.py:79-85`.

If a round has no `team-won-round` event, both teams' rows are written as losses. For example, six wins and six unknown results become 6/12 (50%), not 6/6 known results, affecting map prep, side findings and setup win rates. **Confidence:** high for this missing-event case; its frequency is unknown. **Smallest fix:** preserve an unknown winner as null, then count wins and denominators only over known outcomes and display the missing-outcome count. Existing affected indexes must be rebuilt or corrected.

### 4. Some findings are issued from fewer than 12 rounds

**Location:** `src/sightline/analysis/findings.py:188,207-221`.

The plant and tempo paths accept eight plants, and the low-buy path accepts eight rounds. For example, 3 wins in 8 low-buy rounds can produce a finding, despite the 12-round minimum in both the methodology and project rules. **Confidence:** high. **Smallest fix:** require `MIN_ROUNDS` in the actual evidence population for each finding, including the timed-plant population for tempo.

### 5. Plant results mix unmatched, unlocated and untimed populations

**Location:** `src/sightline/analysis/findings.py:184-213`; plants without a position are omitted at `src/sightline/ingest/grid.py:131-136`.

The plant query joins the player and game, but not the team's recorded attacker round. A plant event whose round lacks a buy-end round row can yield, for example, “13 of 12 attack rounds.” Conversely, a plant without a position is omitted but the card calls the remaining events all plants. Also, 5 fast plants plus 10 with unknown times are reported as 5/15 fast, treating unknowns as slow. **Confidence:** high for these conditional missing-data cases. **Smallest fix:** join and deduplicate plant events to the same recorded attacker rounds used for `att`; distinguish located plants from all known plants, and use only timed plants as the tempo denominator, exposing missing coverage.

### 6. Setup findings attribute combined counts to one player and abilities

**Location:** `src/sightline/analysis/findings.py:126-131`; independent per-player and per-ability counts are formed in `src/sightline/analysis/setups.py:115-122`.

If Alice and Bob each use a spot in three different rounds, the six-round cluster may be described as “Alice uses … in 6 of 12 rounds.” Likewise, named abilities need not have been used together or by Alice. **Confidence:** high. **Smallest fix:** describe the six rounds as team-level use of the spot, with separate player and ability counts; alternatively calculate the actual named player/ability intersection.

### 7. A missing league baseline is treated as zero

**Location:** `src/sightline/analysis/setups.py:150-163`, `src/sightline/analysis/findings.py:119-125,137-140`.

When there are other-team rounds but no matching-class casts anywhere, the setup has no baseline field; it is also absent when there are no other-team rounds. Findings treat either absence as a zero baseline: a 6/12 (50%) spot qualifies as 50 points above league even when no comparison is available and the independent 60% criterion is not met. A genuinely observed zero is also not displayed on the Utility screen. **Confidence:** high. **Smallest fix:** distinguish unknown from observed zero; when coverage is known and other-team rounds exist, emit 0/N, and require a present baseline for the lift criterion and score.

### 8. Operator hold maps omit all post-plant positions

**Location:** `src/sightline/analysis/operator.py:119-129`.

The documented windows are 0–20, 20–40 and 40 seconds onward, but the query only includes phase 1. After a plant at 25 seconds, a buy-end holder at 35 seconds is excluded from 20–40, and post-plant positions are also absent from 40+. **Confidence:** high. **Smallest fix:** include post-plant positions as well as live positions in the time windows.

### 9. Hold maps track buy-end players even after possession changes

**Location:** `src/sightline/analysis/operator.py:119-127,138-146`.

If A starts with the Operator, drops it at 5 seconds and B picks it up, A's later positions still count as Operator holds and B's do not. This can put the hold and its round count at the wrong location. **Confidence:** high, conditional on a transfer. **Smallest fix:** use possession intervals from available item events, with unknown intervals marked; if possession cannot be established reliably, label these as buy-end holders' positions rather than Operator holds.

### 10. Hand-over and pick-up counts are not event counts

**Location:** `src/sightline/analysis/operator.py:85-114`.

The hand-over loop skips rounds without holders and compares the next nonempty holder set even across filtered-out rounds: A in round 2, nobody in round 3 and B in round 4 produces one “hand-over.” Even an adjacent change of holders does not prove a weapon transfer. Pick-ups are distinct newly observed players per round, not pick-up events: a player who picks up and drops without a kill is missed, and two pick-ups by one player in a round count once. The latter is the proxy described in the methodology, but the displayed count is labelled as pick-ups. **Confidence:** high. **Smallest fix:** compare only consecutive observed rounds and call the result holder changes unless transfer is established; label pick-ups as inferred newly observed holders, or count covered pickup events and disclose coverage.

### 11. The Operator kill total excludes kills without a position

**Location:** `src/sightline/analysis/operator.py:148-155`, `src/sightline/export.py:57-71`.

The kill query requires `kx IS NOT NULL`, and both the local board and export use the resulting list length as the total number of Operator kills. If there are 10 known Operator kills but two have no killer position, the board says 8 kills rather than 10, not “8 located kills.” **Confidence:** high, conditional on missing coordinates. **Smallest fix:** count all qualifying kills separately and use only located kills for the map; show both counts or label the existing count as located kills.

### 12. Opponent filtering is not applied to the setup baseline

**Location:** `src/sightline/analysis/setups.py:86-101,150-155`.

The `opponent` argument narrows team rounds and casts but is omitted from the other-team baseline. For example, team setups against B are compared with other teams against everyone, not other teams against B. This is separate from the documented intentional exception for recent maps. **Confidence:** high for calls using `opponent`; the current HTTP endpoint does not expose that argument. **Smallest fix:** apply the same opponent filter to both baseline numerator and denominator, or explicitly label/document the unrestricted comparison if that is the intended metric.

### 13. Last-N maps can change when timestamps tie

**Location:** `src/sightline/analysis/store.py:67-72`.

Only `started_at` orders the last-N subquery. If two eligible maps have the same timestamp and `last=1`, either can be selected as row order changes, changing both setup and Operator counts. **Confidence:** high for tied timestamps. **Smallest fix:** add chronology such as game number where applicable, followed by a unique `game_id` tie-breaker.

### 14. Tied site leaders depend on row order

**Location:** `src/sightline/analysis/findings.py:184-197`.

The plant query has no ordering, and `max(cnt, key=cnt.get)` takes the first tied site. On three sites with 6, 6 and 1 plants, the lean condition passes but either of the tied sites may be named as the single preferred site. **Confidence:** high for this tie. **Smallest fix:** detect ties and report the joint leaders or no single-site lean; use a stable tie-break wherever order still matters.

### 15. A missing loadout can prevent the Operator result

**Location:** `src/sightline/analysis/operator.py:74-83`; loadout can be absent at `src/sightline/ingest/grid.py:120-122`.

A non-pistol round with `loadout=None` raises a `TypeError` during the type breakdown, so even the otherwise known overall Operator counts are not returned. **Confidence:** high, conditional on a missing loadout. **Smallest fix:** put unknown loadouts in an unknown bucket or omit them from the buy-type breakdown while retaining them in the overall sample.

### 16. Reported evidence and methodology do not always match the display

**Location:** `src/sightline/analysis/setups.py:127-145`, `src/sightline/export.py:41-52`, `src/sightline/analysis/findings.py:102-109,132-134,194-203`, `src/sightline/analysis/operator.py:21-33`.

The methodology promises links to every setup round, but a 61-round setup has only 60 local references, and the demo retains at most eight. Comparison percentages in findings omit their own sample sizes: for example, 50% from 1/2 is indistinguishable from 500/1,000. Finally, spawn averages use positions before 1.5 seconds, not the documented first second; a position at 1.4 seconds can change a forward/mid/back classification. **Confidence:** high. **Smallest fix:** provide or paginate all local references and label the demo limit, include each comparison's numerator and denominator, and use the documented first-second window (or explicitly revise the methodology if 1.5 seconds is intended).

## Checks that were right

- Setup evidence deduplicates casts by game and round; the team denominator is the selected team's recorded rounds on the selected side.
- The setup league baseline excludes the selected team and uses the same map, side, window, utility classes, buy type and patch; deliberately leaving recent-map selection out agrees with the methodology.
- The player filter narrows casts while the denominator remains all selected team-side rounds, consistent with the methodology's team-round definition.
- Side-dependent setup, Operator and side-strength calculations use the recorded side, rather than assuming a regulation half, so recorded overtime side switches are respected.
- Last-N is selected before the other round filters, consistent with choosing the team's most recent map games first; regulation pistol rounds 1 and 13 are consistently separated from loadout buckets.
- Inputs to the setup, Operator-hold and plant-site clustering have explicit ordering before the order-sensitive clustering step.
- Pool map wins are counted per distinct game, not once per round; export reuses the same pool results.

## Verification and limits

This is a source review, not a measurement of the licensed dataset. No synthetic tests were run: the project virtual environment is absent and the available Python lacks DuckDB. Existing `tests/test_analysis.py` covers ordinary synthetic setup counts, recent form, Operator counts and findings, but not the missing-data and boundary examples above. No source files were changed.
