#!/usr/bin/env python3
"""
Backfill a season: injury Outs × schedule × as-of DARKO → data/{season}.json

Usage:
  python scripts/backfill_season.py 2024-25
  python scripts/backfill_season.py 2024-25 --demo          # synthetic absences (UI smoke test)
  python scripts/backfill_season.py 2024-25 --max-reports 40
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aggregate import build_season_payload, wrap_dual_modes, write_season_json
from constants import INJURY_DIR, SEASONS
from darko import DarkoStore
from gp_mode import build_gp_payload
from injuries import absences_from_reports, fetch_reports_range, save_absences
from roster import reconcile_absences
from schedule import fetch_season_games, filter_absences_to_played_games


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill NBA injury impact season")
    parser.add_argument("season", choices=sorted(SEASONS.keys()))
    parser.add_argument("--demo", action="store_true", help="Build from demo fixtures")
    parser.add_argument("--max-reports", type=int, default=None)
    parser.add_argument("--skip-fetch", action="store_true", help="Use cached injury files only")
    args = parser.parse_args()

    meta = SEASONS[args.season]
    start = date.fromisoformat(meta["start"])
    end = date.fromisoformat(meta["end"])
    # Don't fetch future reports for in-progress seasons
    today = date.today()
    if end > today:
        end = today

    darko = DarkoStore()
    n_snap = darko.load()
    print(f"DARKO snapshots loaded: {n_snap}")
    if n_snap == 0 and not args.demo:
        print(
            "No CSVs in raw/darko/. Drop leaderboard exports named YYYY-MM-DD.csv "
            "or run: python scripts/fetch_darko_snapshot.py"
        )
        print("Falling through — absences without DPM will be skipped.")

    if args.demo:
        absences = _demo_absences(args.season, start, end)
        print(f"Demo absences: {len(absences)}")
    else:
        cache = INJURY_DIR / f"reports_{args.season}.parquet"
        reports = fetch_reports_range(
            start,
            end,
            cache_path=cache,
            max_reports=args.max_reports,
            prefer_cache=True if args.skip_fetch else False,
        )
        if args.skip_fetch and reports.empty:
            # try csv sibling
            csv = cache.with_suffix(".csv")
            if csv.exists():
                import pandas as pd

                reports = pd.read_csv(csv)
        absences = absences_from_reports(reports)
        print(f"Out+Injury rows (pre-schedule filter): {len(absences)}")
        try:
            games = fetch_season_games(args.season)
            absences = filter_absences_to_played_games(absences, games)
            print(f"After schedule filter: {len(absences)}")
        except Exception as e:
            print(f"Schedule fetch failed ({e}); keeping unfiltered absences")
        absences = reconcile_absences(absences, args.season)

    save_absences(absences, INJURY_DIR / f"absences_{args.season}.csv")

    # Demo (and fresh CSV drops) may write snapshots after the initial load.
    n_snap = darko.load()
    if n_snap == 0 and args.demo:
        from demo_data import ensure_demo_darko

        ensure_demo_darko(start)
        darko.load()

    injury = build_season_payload(args.season, absences, darko)
    gp = None
    if not args.demo:
        try:
            gp = build_gp_payload(args.season, darko)
            print(
                f"GP mode: {gp['meta']['players_with_gap']} players with team_games−GP gap"
            )
        except Exception as e:
            print(f"GP mode skipped ({e})")
    payload = wrap_dual_modes(args.season, injury, gp)
    path = write_season_json(payload, args.season)
    inj_meta = payload["modes"]["injury"]["meta"]
    print(
        f"Wrote {path} — injury rated {inj_meta['absence_rows_rated']} absences, "
        f"missing DPM {inj_meta['absence_rows_missing_dpm']}"
    )


def _demo_absences(season: str, start: date, end: date):
    from demo_data import build_demo_absences

    return build_demo_absences(season, start, end)


if __name__ == "__main__":
    main()
