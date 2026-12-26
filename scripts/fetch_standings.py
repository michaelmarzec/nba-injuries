#!/usr/bin/env python3
"""Write data/{season}_standings.json from NBA.com standings."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from constants import DATA_DIR, SEASONS, TEAM_NAME_TO_ABBR, TEAM_ORDER
from espn import fetch_standings_espn
from nba_stats import NBA_TIMEOUT, nba_call

ABBR_NORMALIZE = {
    "BRK": "BKN",
    "PHO": "PHX",
    "CHO": "CHA",
}


def fetch_standings(season_key: str) -> dict:
    from nba_api.stats.endpoints import leaguestandingsv3

    meta = SEASONS[season_key]
    def _fetch():
        time.sleep(0.6)
        return leaguestandingsv3.LeagueStandingsV3(
            season=meta["nba_api_season"],
            season_type="Regular Season",
            timeout=NBA_TIMEOUT,
        ).get_data_frames()[0]

    try:
        df = nba_call(_fetch)
    except Exception as e:
        print(f"NBA standings fetch failed ({e}); trying ESPN")
        teams = fetch_standings_espn(season_key)
        teams.sort(key=lambda t: (-t["wins"], t["losses"], t["abbr"]))
        today = date.today().isoformat()
        season_end = meta["end"]
        full_season = today > season_end and all(t["gp"] >= 82 for t in teams)
        as_of = season_end if full_season else today
        return {
            "season": season_key,
            "as_of": as_of,
            "full_season": full_season,
            "teams": teams,
        }

    teams = []
    for row in df.itertuples(index=False):
        name = f"{row.TeamCity} {row.TeamName}".strip()
        abbr = TEAM_NAME_TO_ABBR.get(name)
        if not abbr:
            slug = str(getattr(row, "TeamSlug", "") or "")
            abbr = {
                "hawks": "ATL",
                "celtics": "BOS",
                "nets": "BKN",
                "hornets": "CHA",
                "bulls": "CHI",
                "cavaliers": "CLE",
                "mavericks": "DAL",
                "nuggets": "DEN",
                "pistons": "DET",
                "warriors": "GSW",
                "rockets": "HOU",
                "pacers": "IND",
                "clippers": "LAC",
                "lakers": "LAL",
                "grizzlies": "MEM",
                "heat": "MIA",
                "bucks": "MIL",
                "timberwolves": "MIN",
                "pelicans": "NOP",
                "knicks": "NYK",
                "thunder": "OKC",
                "magic": "ORL",
                "sixers": "PHI",
                "76ers": "PHI",
                "suns": "PHX",
                "blazers": "POR",
                "kings": "SAC",
                "spurs": "SAS",
                "raptors": "TOR",
                "jazz": "UTA",
                "wizards": "WAS",
            }.get(slug)
        if abbr:
            abbr = ABBR_NORMALIZE.get(abbr, abbr)
        if abbr not in TEAM_ORDER:
            print(f"Skipping unrecognized team {name}")
            continue
        wins = int(row.WINS)
        losses = int(row.LOSSES)
        teams.append({"abbr": abbr, "wins": wins, "losses": losses, "gp": wins + losses})

    teams.sort(key=lambda t: (-t["wins"], t["losses"], t["abbr"]))
    today = date.today().isoformat()
    season_end = meta["end"]
    full_season = today > season_end and all(t["gp"] >= 82 for t in teams)
    as_of = season_end if full_season else today
    return {
        "season": season_key,
        "as_of": as_of,
        "full_season": full_season,
        "teams": teams,
    }


def write_standings(season_key: str) -> Path:
    payload = fetch_standings(season_key)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"{season_key}_standings.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {path} ({len(payload['teams'])} teams, as of {payload['as_of']})")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("season", choices=sorted(SEASONS.keys()))
    args = parser.parse_args()
    write_standings(args.season)


if __name__ == "__main__":
    main()
