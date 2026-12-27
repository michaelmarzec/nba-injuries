# NBA Injuries (POC)

Estimate how many **minutes**, **player-games**, **wins**, and **salary dollars** each NBA team loses to injury — rated with **DARKO DPM** (and Salary) versus an average replacement player.

Infra shape matches [ATP-WTA-Points](../ATP-WTA-Points): static frontend + Python pipeline + scheduled refresh (Lambda sketch in `lambda/`).

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# data/ includes completed seasons plus the current season build
python3 -m http.server 8765
# open http://localhost:8765
```

## Host on nbainjury.app

This is a static site on GitHub Pages.

1. The `CNAME` file is set to `nbainjury.app`.
2. In Cloudflare DNS, point the apex at GitHub Pages:
   - `A` `@` → `185.199.108.153`
   - `A` `@` → `185.199.109.153`
   - `A` `@` → `185.199.110.153`
   - `A` `@` → `185.199.111.153`
   - `CNAME` `www` → `michaelmarzec.github.io`
3. Leave those records DNS-only until GitHub finishes issuing the certificate, then HTTPS can be enforced.
4. In Google Search Console, add `nbainjury.app` and submit `https://nbainjury.app/sitemap.xml`.

Daily refresh runs from `.github/workflows/daily-update.yml`.


Demo fixtures (no network):

```bash
python scripts/backfill_season.py 2024-25 --demo
```

## Refresh / backfill

1. **DARKO** — download the leaderboard CSV from [darko.app](https://www.darko.app/) (Time Machine for historical dates):

   ```bash
   python scripts/fetch_darko_snapshot.py --from-web --date 2025-04-13
   python scripts/fetch_darko_snapshot.py --from-file ~/Downloads/darko-dpm-leaderboard.csv --date 2025-04-13
   ```

2. **Injuries + season JSON** (official NBA PDFs via `pdfplumber`, no Java):

   ```bash
   python scripts/backfill_season.py 2026-27
   python scripts/fetch_standings.py 2026-27
   python scripts/update_daily.py --season 2026-27
   ```


## Model (v1)

```
wins_lost    = DPM × (projected_MPG / 48) × (2.7 / 82)   # per missed game
dollars_lost = (DARKO_salary / 82) × games_missed
```

UI toggles:

- **Injury reports** — Out + Injury/Illness on nights the team played  
- **Games missed (GP)** — `team_games − GP` for players with MPG ≥ 10 (all reasons; chart spreads gaps evenly)
- **Metric** — Wins / Minutes / Games / $

Replacement: **average (DPM = 0)** — roster next-man-up is **v2** (hook in `scripts/model.py`).  
Revised standings use schedule-aware nets so league wins stay conserved.  
Details: [docs/METHODOLOGY.md](docs/METHODOLOGY.md)

## Layout

```
index.html / app.js / styles.css   UI (Chart.js cumulative lines + table)
data/*.json                        Season payloads for the frontend
raw/darko/                         Dated DARKO CSV snapshots
raw/injuries/                      Cached reports / absences
scripts/                           Pipeline
lambda/                            AWS Lambda daily updater sketch
```

## Daily updates

GitHub Actions runs `.github/workflows/daily-update.yml` every morning during the season. Locally:

```bash
python scripts/update_daily.py
```

That refreshes injury reports, today's DARKO snapshot, the schedule/GP caches, standings, and `data/{season}.json`. The older Lambda sketch is still in [lambda/README.md](lambda/README.md).
