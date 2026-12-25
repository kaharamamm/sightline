# Methodology

## Data
- **Feed:** one zstd JSON-lines file per series (GRID events). Every event carries a partial
  series state with all ten players' positions; full states at the end of the buy phase, at the
  plant and at round end carry side, agent, loadout value and each player's inventory.
- **Ability supplement:** one record per ability cast with the caster's interpolated 3D position
  and aim vector. Casts in the buy phase are often missing from the feed itself; they are placed
  into rounds by time.
- Officials sometimes restart a round. The feed takes the old attempt back and plays the round again; only the
  attempt that counted is kept. Rounds that ended without a winner are void (the final score does not count them),
  so they are left out and later rounds keep the number they had in the match.
- Games rolled back in the feed are dropped. Only games marked valid and finished in the data's
  `meta/games.csv` are kept.

## Round clock
The state clock is often stale, so time comes from event timestamps: `t` is seconds since the
buy phase ended (negative during the buy phase). `phase` is buy (0), live (1) or after the plant (2).

## Repeated setups
1. Take one team's casts on one map and side, in a time window (default: buy phase to 15 s),
   for the chosen utility classes.
2. Cluster cast positions greedily, densest first, with a 6.5 m radius.
3. A setup's evidence is the number of the team's rounds on that side in which it appears
   (`n of N rounds`), with the abilities, the players, the median time, the share cast in the buy
   phase, the mean aim direction and links to every round.
4. **League baseline:** the share of all other teams' rounds (same map and side, same window and
   classes) with a cast within the same radius. A setup well above the baseline is this team's
   habit; one near it is simply how the spot is played.

Positions are where the caster stood, not where the utility landed: the data has no landing
spots. The aim tick shows the direction.

The local Utility CSV follows the current filters and spot order. It contains aggregate ability and
player names with their round counts, spot and total round counts, shares as fractions (0–1), and
median time in seconds on the round clock. Missing league shares or times are blank. It excludes
positions and round references; the static demo has no CSV endpoint.

## Operator
- Holders: players with an Operator in their inventory when the buy phase ends.
- Mid-round pick-ups: players holding one at round end (or killing with one) without having
  bought it.
- Changes of holder: rounds in which the Operator is with someone else than in the last round that had one.
- Holds: the positions of the players who left the buy phase with it, while alive and before a plant, in
  0–20 s, 20–40 s and 40 s+. The feed does not report a dropped Operator, so a hand-over during the round is
  not seen here. Positions are clustered with a 4.5 m radius;
  "forward / mid / back" is the hold's projection on the line from own spawn (0) to enemy spawn (1).
  Spawns are the mean player position in the first 1.5 seconds of the live phase.

## Filters
- Every filter except the single ability narrows the rounds a share is counted over. A team that played Cypher on 3 of
  its 8 maps has its Cypher setups counted over the rounds of those 3 maps; the same goes for a player who joined
  mid-season. The board always shows how many maps and rounds are left, and marks fewer than 12 rounds as a small sample.
- Agent and player also narrow whose casts, holds and kills are counted. A composition is the exact set of agents a team
  played in a game.
- The league baseline follows the agent (other teams' rounds with that agent, casts by that agent), ability, patch and
  buy type. It ignores player, composition and recent form, which belong to the chosen team.

## Recent form and comparison
- "Last N maps" keeps only the team's N most recent games on the map; the league baseline always
  uses every other team's rounds.
- Match prep compares the opponent with Cloud9 (Cloud9 GC for Game Changers opponents): the edge is
  our share of rounds won on the map minus theirs, in points, grey when either side has under 3 maps.

## Round viewer
Every setup lists the rounds behind it; clicking one replays the round on the map from the index
(positions interpolated between samples, casts shown for 4 s with their aim, kills, plant), so a
coach can check a number against the rounds it came from. The online demo lists only the latest eight and has no replays.

## Findings
Generated per team and map from the analyses above, each with its sample and a plain counter idea:
side strength (gap of 8+ points, with the map's average), repeated setups (at least 6 rounds and
either 10+ points above the league or 60%+ of rounds; at most two per side; the count is the whole
team's at that spot, the most frequent player gets their own count), Operator habits
(35%+ of rounds, or under 10% on defence), plant site lean (sites estimated by clustering every
plant on the map, lettered left to right on the board) and tempo (30%+ of plants in the first 30 s), and low-buy rounds won. Nothing is
stated from fewer than 12 rounds.

## Map outlines
Every map is turned so the attackers' spawn is at the bottom and the defenders' at the top.
Every live-phase position on a map is binned on a 40 cm grid. A cell is floor when it was visited
at least once per 500,000 samples; the mask is smoothed, small islands are removed, small holes
filled, and the contour at 0.5 becomes the outline.

## Limits
- The data covers 2025–2026 professional play in the hackathon dataset; thin samples are flagged.
- Landing spots are not in the data; setups are placed at the caster.
- Bomb sites are estimated from plant positions and lettered A/B/C from left to right as the board
  draws the map (attackers at the bottom), not by the game's own labels.
