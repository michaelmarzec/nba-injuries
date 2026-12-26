"""
GP / availability-gap mode.

games_missed_i = max(0, team_games - player_GP)
minutes / wins use DARKO (or stats MPG) × that gap.

Cumulative series spreads each player's season gap evenly across that team's
game dates (totals are exact; timing is approximate).
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime
from typing import Any

import pandas as pd

from constants import ABBR_TO_NAME, RAW_DIR, SEASONS, TEAM_COLORS, TEAM_ORDER
from darko import DarkoStore
from espn import fetch_player_gp_espn
from model import REPLACEMENT_MODE, estimate_absence
from names import normalize_name
from nba_stats import NBA_TIMEOUT, nba_call
from schedule import fetch_season_games, season_in_progress, team_game_dates

# nba_api sometimes uses legacy abbreviations
ABBR_NORMALIZE = {
    "BRK": "BKN",
    "PHO": "PHX",
    "CHO": "CHA",
    "NOP": "NOP",
    "UTAH": "UTA",
    "SAN": "SAS",
    "GS": "GSW",
    "NY": "NYK",
    "SA": "SAS",
}


def _norm_abbr(a: str) -> str:
    a = (a or "").strip().upper()
    return ABBR_NORMALIZE.get(a, a)


def fetch_player_gp(season_key: str, *, cache: bool = True) -> pd.DataFrame:
    """Player regular-season GP / MIN by team."""
    meta = SEASONS[season_key]
    cache_path = RAW_DIR / "schedule" / f"{season_key}_player_gp.csv"
    if cache and cache_path.exists() and not season_in_progress(season_key):
        return pd.read_csv(cache_path)

    from nba_api.stats.endpoints import leaguedashplayerstats

    def _fetch():
        time.sleep(0.6)
        return leaguedashplayerstats.LeagueDashPlayerStats(
            season=meta["nba_api_season"],
            season_type_all_star="Regular Season",
            per_mode_detailed="PerGame",
            timeout=NBA_TIMEOUT,
        ).get_data_frames()[0]

    try:
        stats = nba_call(_fetch)
        out = stats[["PLAYER_NAME", "TEAM_ABBREVIATION", "GP", "MIN"]].copy()
        out.columns = ["player", "team_abbr", "gp", "mpg"]
    except Exception as e:
        print(f"NBA player GP fetch failed ({e}); trying ESPN")
        try:
            out = pd.DataFrame(fetch_player_gp_espn(season_key))
        except Exception as espn_err:
            print(f"ESPN player GP fetch failed ({espn_err})")
            if cache_path.exists():
                print(f"Using cached player GP {cache_path.name}")
                return pd.read_csv(cache_path)
            raise

    out["team_abbr"] = out["team_abbr"].map(_norm_abbr)
    out = out[out["team_abbr"].isin(TEAM_ORDER)].copy()
    out["gp"] = pd.to_numeric(out["gp"], errors="coerce").fillna(0).astype(int)
    out["mpg"] = pd.to_numeric(out["mpg"], errors="coerce").fillna(0.0)
    # Drop "TOT" / empty if any slipped through
    out = out[out["team_abbr"].str.len() == 3]
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(cache_path, index=False)
    return out


def build_gp_payload(
    season_key: str,
    darko: DarkoStore,
    *,
    updated_at: str | None = None,
) -> dict[str, Any]:
    games = fetch_season_games(season_key)
    by_team_dates = team_game_dates(games)
    team_n = {abbr: len(dates) for abbr, dates in by_team_dates.items()}
    # League-wide date axis = all game dates
    date_series = sorted({d for dates in by_team_dates.values() for d in dates})

    players_df = fetch_player_gp(season_key)
    daily: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(
            lambda: {"wins": 0.0, "minutes": 0.0, "games": 0.0, "dollars": 0.0}
        )
    )
    contribs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    missing_dpm = 0
    rated = 0

    # as-of: use season midpoint or last available darko for the season window
    meta = SEASONS[season_key]
    asof = date_series[-1] if date_series else meta["end"]
    from datetime import date as date_cls

    asof_d = date_cls.fromisoformat(asof) if isinstance(asof, str) else asof

    for row in players_df.itertuples(index=False):
        abbr = row.team_abbr
        if abbr not in team_n or team_n[abbr] <= 0:
            continue
        gp = int(row.gp)
        team_games = team_n[abbr]
        missed = max(0, team_games - gp)
        if missed <= 0:
            continue

        darko_p, _ = darko.lookup(row.player, asof_d)
        salary = None
        if darko_p is None:
            missing_dpm += 1
            dpm_val = 0.0
            mpg_val = float(row.mpg) if row.mpg and row.mpg > 0 else 0.0
        else:
            dpm_val = darko_p.dpm
            mpg_val = darko_p.mpg if darko_p.mpg > 0 else float(row.mpg or 0.0)
            salary = darko_p.salary

        # Skip deep bench / two-ways so GP gaps aren't dominated by 2-GP guys.
        if mpg_val < 10:
            continue

        impact = estimate_absence(
            dpm_val,
            mpg_val,
            salary=salary,
            games=missed,
            replacement_mode=REPLACEMENT_MODE,
        )
        total_wins = impact.wins_lost
        total_min = impact.minutes_lost
        total_dollars = impact.dollars_lost
        rated += 1

        contribs[abbr].append(
            {
                "player": row.player,
                "games_out": missed,
                "gp": gp,
                "team_games": team_games,
                "minutes": round(total_min, 1),
                "wins_lost": round(total_wins, 3),
                "dollars_lost": round(total_dollars, 0),
                "dpm_avg": round(dpm_val, 3),
            }
        )

        # Spread evenly across this team's game dates
        dates = by_team_dates[abbr]
        n = len(dates) or 1
        dw, dm, dg, dd = total_wins / n, total_min / n, missed / n, total_dollars / n
        for d in dates:
            daily[abbr][d]["wins"] += dw
            daily[abbr][d]["minutes"] += dm
            daily[abbr][d]["games"] += dg
            daily[abbr][d]["dollars"] += dd

    teams_out: list[dict[str, Any]] = []
    for abbr in TEAM_ORDER:
        series_w: list[float] = []
        series_m: list[float] = []
        series_g: list[float] = []
        series_d: list[float] = []
        cum_w = cum_m = cum_g = cum_d = 0.0
        for d in date_series:
            if d in daily.get(abbr, {}):
                cum_w += daily[abbr][d]["wins"]
                cum_m += daily[abbr][d]["minutes"]
                cum_g += daily[abbr][d]["games"]
                cum_d += daily[abbr][d]["dollars"]
            series_w.append(round(cum_w, 4))
            series_m.append(round(cum_m, 2))
            series_g.append(round(cum_g, 2))
            series_d.append(round(cum_d, 0))

        c_list = sorted(contribs.get(abbr, []), key=lambda x: -x["wins_lost"])
        top = c_list[0]["player"] if c_list else None
        # Synthetic "biggest gaps" = top contributors by games missed
        biggest = [
            {
                "date": "season",
                "player": c["player"],
                "dpm": c["dpm_avg"],
                "minutes": c["minutes"],
                "wins_lost": c["wins_lost"],
                "dollars_lost": c["dollars_lost"],
            }
            for c in sorted(c_list, key=lambda x: -x["games_out"])[:10]
        ]
        teams_out.append(
            {
                "abbr": abbr,
                "name": ABBR_TO_NAME.get(abbr, abbr),
                "color": TEAM_COLORS.get(abbr, "#888888"),
                "wins_lost": round(cum_w, 3),
                "minutes_lost": round(cum_m, 1),
                "games_lost": int(round(cum_g)),
                "dollars_lost": round(cum_d, 0),
                "top_contributor": top,
                "series": {
                    "wins": series_w,
                    "minutes": series_m,
                    "games": series_g,
                    "dollars": series_d,
                },
                "contributors": c_list[:40],
                "biggest_absences": biggest,
                "absences": [
                    {
                        "date": "season",
                        "player": c["player"],
                        "dpm": c["dpm_avg"],
                        "minutes": c["minutes"],
                        "wins_lost": c["wins_lost"],
                        "dollars_lost": c["dollars_lost"],
                        "reason": f"GP gap ({c['gp']}/{c['team_games']} played)",
                    }
                    for c in sorted(c_list, key=lambda x: -x["games_out"])
                ],
            }
        )

    teams_out.sort(key=lambda t: -t["wins_lost"])
    most_wins = teams_out[0] if teams_out else None
    by_min = sorted(teams_out, key=lambda t: -t["minutes_lost"])
    most_min = by_min[0] if by_min else None
    by_dollars = sorted(teams_out, key=lambda t: -t["dollars_lost"])
    most_dollars = by_dollars[0] if by_dollars else None
    helped = [t for t in teams_out if t["wins_lost"] < 0]

    def ticker_team(t):
        if not t:
            return None
        return {
            "abbr": t["abbr"],
            "name": t["name"],
            "wins_lost": t["wins_lost"],
            "minutes_lost": t["minutes_lost"],
            "games_lost": t["games_lost"],
            "dollars_lost": t.get("dollars_lost", 0),
        }

    return {
        "methodology": {
            "replacement": "average",
            "mode": "gp",
            "absence_rule": "team_games - player_GP (all reasons); players with MPG ≥ 10 only",
            "formula": "wins = DPM * (MPG/48) * (2.7/82) * games_missed; dollars = (salary/82) * games_missed",
            "chart_note": "Cumulative chart spreads each player's season gap evenly across team game dates; season totals are exact. Rotation filter: MPG ≥ 10.",
            "wins_per_team_rating": 2.7,
            "games_per_season": 82,
        },
        "meta": {
            "players_with_gap": rated,
            "absence_rows_missing_dpm": missing_dpm,
            "replacement_mode": REPLACEMENT_MODE,
            "team_games": team_n,
        },
        "dates": date_series,
        "ticker": {
            "most_wins_lost": ticker_team(most_wins),
            "most_minutes_lost": ticker_team(most_min),
            "most_dollars_lost": ticker_team(most_dollars),
            "costliest_absence_week": None,
            "helped_by_neg_dpm": [
                {"abbr": t["abbr"], "wins_lost": t["wins_lost"]} for t in helped[:5]
            ],
        },
        "teams": teams_out,
    }
