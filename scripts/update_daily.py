#!/usr/bin/env python3
"""
Incremental daily updater for the current season.

- Fetches today's (and yesterday's) injury report cycles
- Merges into cached reports / absences
- Refreshes DARKO snapshot if present
- Rewrites data/{season}.json

Usage:
  python scripts/update_daily.py
  python scripts/update_daily.py --season 2025-26
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aggregate import build_season_payload, wrap_dual_modes, write_season_json
from constants import DATA_DIR, INJURY_DIR, SEASONS
from darko import DarkoStore
from fetch_darko_snapshot import fetch_darko_web_rows, write_darko_csv
from fetch_standings import write_standings
from gp_mode import build_gp_payload
from injuries import absences_from_reports, fetch_reports_range, save_absences
from roster import reconcile_absences
from schedule import fetch_season_games, filter_absences_to_played_games


def current_season_key(today: date | None = None) -> str:
    today = today or date.today()
    # NBA season label flips ~July; prefer a configured SEASONS entry.
    if today.month >= 10:
        key = f"{today.year}-{str(today.year + 1)[2:]}"
    elif today.month >= 7:
        key = f"{today.year}-{str(today.year + 1)[2:]}"
    else:
        key = f"{today.year - 1}-{str(today.year)[2:]}"
    if key in SEASONS:
        return key
    # Fall back to latest configured season that has started
    started = [
        k
        for k, meta in SEASONS.items()
        if date.fromisoformat(meta["start"]) <= today
    ]
    return max(started) if started else key


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", default=None)
    parser.add_argument("--lookback-days", type=int, default=2)
    args = parser.parse_args()

    season = args.season or current_season_key()
    if season not in SEASONS:
        raise SystemExit(f"Unknown season {season}; known: {list(SEASONS)}")

    meta = SEASONS[season]
    season_start = date.fromisoformat(meta["start"])
    today = date.today()
    window_start = max(season_start, today - timedelta(days=args.lookback_days))
    window_end = min(date.fromisoformat(meta["end"]), today)

    print(f"Updating {season} reports {window_start} → {window_end}")

    # Merge new reports into season cache
    season_cache = INJURY_DIR / f"reports_{season}.parquet"
    existing = pd.DataFrame()
    if season_cache.exists():
        try:
            existing = pd.read_parquet(season_cache)
        except Exception:
            existing = pd.DataFrame()
    if existing.empty:
        csv = season_cache.with_suffix(".csv")
        if csv.exists():
            existing = pd.read_csv(csv)

    with tempfile.TemporaryDirectory(prefix="nba-injuries-") as tmp:
        fresh = fetch_reports_range(
            window_start,
            window_end,
            cache_path=Path(tmp) / f"reports_daily_{today.isoformat()}.parquet",
            prefer_cache=False,
        )
    if not fresh.empty:
        if existing.empty:
            merged = fresh
        else:
            merged = pd.concat([existing, fresh], ignore_index=True)
            if "ReportTime" in merged.columns:
                merged = merged.drop_duplicates(
                    subset=[
                        c
                        for c in [
                            "Game Date",
                            "Team",
                            "Player Name",
                            "Current Status",
                            "Reason",
                            "ReportTime",
                        ]
                        if c in merged.columns
                    ],
                    keep="last",
                )
        season_cache.parent.mkdir(parents=True, exist_ok=True)
        merged.to_csv(season_cache.with_suffix(".csv"), index=False)
        try:
            merged.to_parquet(season_cache, index=False)
        except Exception:
            pass
        reports = merged
    else:
        reports = existing
        print("No fresh reports; using existing cache")

    absences = absences_from_reports(reports)
    try:
        games = fetch_season_games(season)
        absences = filter_absences_to_played_games(absences, games)
    except Exception as e:
        print(f"Schedule filter skipped: {e}")
    absences = reconcile_absences(absences, season)

    save_absences(absences, INJURY_DIR / f"absences_{season}.csv")

    today_csv = Path(__file__).resolve().parents[1] / "raw" / "darko" / f"{today.isoformat()}.csv"
    try:
        rows = fetch_darko_web_rows(today)
        write_darko_csv(rows, today_csv)
        print(f"Wrote DARKO snapshot {today_csv.name} ({len(rows)} players)")
    except Exception as e:
        print(f"DARKO snapshot skipped ({e})")

    darko = DarkoStore()
    darko.load()

    injury = build_season_payload(season, absences, darko)
    gp = None
    try:
        gp = build_gp_payload(season, darko)
    except Exception as e:
        print(f"GP mode skipped ({e})")
        existing_path = DATA_DIR / f"{season}.json"
        if existing_path.exists():
            try:
                prev = json.loads(existing_path.read_text(encoding="utf-8"))
                gp = (prev.get("modes") or {}).get("gp")
                if gp:
                    print("Keeping previous GP mode payload")
            except Exception:
                gp = None
    payload = wrap_dual_modes(season, injury, gp)
    path = write_season_json(payload, season)
    try:
        write_standings(season)
    except Exception as e:
        print(f"Standings refresh skipped ({e})")
    print(f"Updated {path}")


if __name__ == "__main__":
    main()
