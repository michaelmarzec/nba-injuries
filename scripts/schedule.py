"""NBA schedule helpers via nba_api (with offline CSV fallback)."""

from __future__ import annotations

import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from constants import RAW_DIR, SEASONS, TEAM_NAME_TO_ABBR
from espn import fetch_games_espn
from nba_stats import NBA_TIMEOUT, nba_call


def season_in_progress(season_key: str) -> bool:
    end = date.fromisoformat(SEASONS[season_key]["end"])
    return date.today() <= end


def fetch_season_games(season_key: str, *, cache: bool = True) -> pd.DataFrame:
    """
    Return unique regular-season games: game_date, game_id, home_abbr, away_abbr.
    """
    meta = SEASONS[season_key]
    cache_path = RAW_DIR / "schedule" / f"{season_key}_games.csv"
    if cache and cache_path.exists() and not season_in_progress(season_key):
        df = pd.read_csv(cache_path)
        return df

    try:
        from nba_api.stats.endpoints import leaguegamefinder
    except ImportError as e:
        raise SystemExit("nba_api required. pip install -r requirements.txt") from e

    def _fetch():
        time.sleep(0.6)
        finder = leaguegamefinder.LeagueGameFinder(
            season_nullable=meta["nba_api_season"],
            season_type_nullable="Regular Season",
            league_id_nullable="00",
            timeout=NBA_TIMEOUT,
        )
        return finder.get_data_frames()[0]

    try:
        games = nba_call(_fetch)
    except Exception as e:
        print(f"NBA schedule fetch failed ({e}); trying ESPN")
        try:
            rows = fetch_games_espn(season_key)
            df = pd.DataFrame(rows)
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(cache_path, index=False)
            print(f"Wrote {cache_path.name} from ESPN ({len(df)} games)")
            return df
        except Exception as espn_err:
            print(f"ESPN schedule fetch failed ({espn_err})")
        if cache_path.exists():
            print(f"Using cached schedule {cache_path.name}")
            return pd.read_csv(cache_path)
        raise
    # Each game appears twice (once per team). Collapse by GAME_ID.
    rows = []
    for gid, grp in games.groupby("GAME_ID"):
        gdate = pd.to_datetime(grp["GAME_DATE"].iloc[0]).date()
        matchup = str(grp["MATCHUP"].iloc[0])
        # e.g. "BOS @ MIA" or "BOS vs. MIA"
        teams = list(grp["TEAM_ABBREVIATION"].unique())
        if " @ " in matchup:
            away, home = matchup.split(" @ ")
            away, home = away.strip()[:3], home.strip()[:3]
        elif " vs." in matchup or " vs " in matchup:
            parts = matchup.replace(" vs.", " vs ").split(" vs ")
            home, away = parts[0].strip()[:3], parts[1].strip()[:3]
        else:
            home = teams[0]
            away = teams[1] if len(teams) > 1 else teams[0]
        rows.append(
            {
                "game_id": str(gid),
                "game_date": gdate.isoformat(),
                "home_abbr": home,
                "away_abbr": away,
            }
        )

    df = pd.DataFrame(rows).sort_values("game_date").reset_index(drop=True)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(cache_path, index=False)
    return df


def team_game_dates(games: pd.DataFrame) -> dict[str, list[str]]:
    """abbr → sorted list of ISO dates the team played."""
    out: dict[str, set[str]] = {}
    for _, r in games.iterrows():
        for abbr in (r["home_abbr"], r["away_abbr"]):
            out.setdefault(abbr, set()).add(r["game_date"])
    return {k: sorted(v) for k, v in out.items()}


def filter_absences_to_played_games(
    absences: pd.DataFrame, games: pd.DataFrame
) -> pd.DataFrame:
    """Keep absences only when that team actually had a game that date."""
    if absences.empty:
        return absences
    played = set()
    for _, r in games.iterrows():
        played.add((r["game_date"], r["home_abbr"]))
        played.add((r["game_date"], r["away_abbr"]))
    mask = [
        (row.game_date, row.team_abbr) in played
        for row in absences.itertuples()
    ]
    return absences.loc[mask].reset_index(drop=True)
