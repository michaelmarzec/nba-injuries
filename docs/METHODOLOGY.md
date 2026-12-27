# Methodology (POC v1)

## What we estimate

For each NBA team, over a regular season:

| Metric | Definition |
|--------|------------|
| **Minutes lost** | Sum of projected minutes the injured player would have played in each missed game |
| **Games lost** | Count of *player-games* missed to injury (not unique team-games) |
| **Wins lost** | Expected wins forfeited vs an average replacement, from DARKO DPM |
| **$ lost** | Prorated salary cost: `(DARKO Salary / 82) × games_missed` |

## Two definitions (UI toggle)

### Injury reports (default)

A row counts as an absence when **all** of the following hold:

1. Official NBA injury report status is **Out** for that game
2. Reason is **Injury/Illness** (case-insensitive substring match)
3. Excluded reason prefixes / tags: Rest, Personal, G League / Two-Way / Assignment, Suspension, Not With Team, Coach's Decision (when not injury)
4. That player’s **team actually had a regular-season game that date** (schedule filter)

### Games missed (GP)

For each player with projected/season **MPG ≥ 10** on a team:

```
games_missed = max(0, team_games - player_GP)
```

Includes injury, rest, personal, coach’s decision, etc.  
Cumulative chart **spreads** each player’s season gap evenly across that team’s game dates (totals exact; timing approximate).

## Replacement (v1)

**Average player (DPM = 0).**  
Roster next-man-up redistribution is **v2** (UI toggle planned; not computed here). See `scripts/model.py` hook `REPLACEMENT_MODE`.

## Per-absence formulas

```
minutes_lost_i = projected_MPG_asof(game_date)   # DARKO MPG when healthy
dpm_i          = DPM_asof(game_date)             # nearest ≤ game_date snapshot
rating_lost_i  = dpm_i * (minutes_lost_i / 48)
wins_lost_i    = rating_lost_i * (2.7 / 82)
dollars_lost_i = (salary_asof / 82)              # DARKO Salary column ($59.0M → dollars)
```

- **2.7 wins per team-rating point** over 82 games is DARKO’s published conversion ([darko.app/about](https://www.darko.app/about)).
- Team rating share for one game ≈ `DPM × (minutes / 48)`.
- **$ lost** is accounting only (salary still owed while injured) — not a cap-hit or insurance estimate.
- Negative DPM absences can produce **negative wins lost** (team “helped” by sitting a below-average player). Signs are kept. Dollars are always ≥ 0.

## As-of DPM / minutes

DARKO snapshots live in `raw/darko/YYYY-MM-DD.csv` (Time Machine boards from [darko.app](https://www.darko.app/), via `scripts/fetch_darko_snapshot.py --from-web`).  
Lookup uses the **latest complete snapshot on or before** the game date. Incomplete boards (top-30 stubs, or scrapes whose DPM column is almost all zeros) are ignored so they cannot hide a full leaderboard. If a player is missing from the as-of board, the nearest complete snapshot that includes that player is used.

Players not found in any snapshot still count toward **minutes** and **games** at a 22 MPG default with **DPM = 0** (no win impact). Drop additional dated CSVs to improve star coverage mid-season.

## Revised standings

The team table’s **Wins lost** is the raw estimate versus an average replacement. Adding those numbers independently would inflate league wins, because one game cannot create two wins. Revised standings therefore use a schedule-aware net:

- For each game, `net = team wins lost − opponent wins lost`
- If-healthy wins = actual wins + net
- Whole-win rounding uses largest remainders so league if-healthy wins equal the actual season win total
- Losses = games played − those wins, so every team still plays the same number of games

A depleted team still gets wins back when it faced healthier opponents. A healthy team that piled up wins against depleted opponents gives some of those wins back. The nets sum to about 0 across the league. This is a first-order what-if, not a schedule replay.

## Aggregation

- Team day totals sum absences for games on that date.
- Cumulative series is a running sum of daily wins / minutes / games / dollars lost.
- Player contributions roll up by (team, player) for the season; team attribution follows the **team on the injury report for that game** (handles trades).

## Data sources

- Injury status: official NBA injury reports (via `nbainjuries`)
- Schedule / DNP check: NBA Stats API (`nba_api`)
- Impact & healthy minutes: DARKO DPM leaderboard CSVs ([darko.app](https://www.darko.app/))

## Attribution

DPM and projected minutes © DARKO. Injury designations © NBA. This project stores only fields needed for absence estimates — not full republished leaderboards beyond cached raw inputs.
