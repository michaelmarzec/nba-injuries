"""Schedule-aware injury nets for revised standings.

Raw wins_lost is each team's value versus an average replacement. Adding those
numbers independently inflates league wins, because one game cannot create two
wins. For each game, the opponent inherits the wins a depleted team lost, and
loses the wins it gained from facing that depleted opponent:

    net_home += lost_home - lost_away
    net_away += lost_away - lost_home

Those nets sum to ~0 across the league, so if-healthy records can stay on the
actual season win total after rounding.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import pandas as pd

from schedule import fetch_season_games


def _daily_wins(team: dict[str, Any], dates: list[str]) -> dict[str, float]:
    series = (team.get("series") or {}).get("wins") or []
    daily: dict[str, float] = {}
    prev = 0.0
    for i, day in enumerate(dates):
        cur = float(series[i]) if i < len(series) else prev
        daily[day] = cur - prev
        prev = cur
    return daily


def schedule_nets_for_mode(mode_payload: dict[str, Any], games: pd.DataFrame) -> dict[str, float]:
    dates = list(mode_payload.get("dates") or [])
    teams = mode_payload.get("teams") or []
    daily = {t["abbr"]: _daily_wins(t, dates) for t in teams}
    nets: dict[str, float] = defaultdict(float)
    for row in games.itertuples(index=False):
        home = str(row.home_abbr)
        away = str(row.away_abbr)
        day = str(row.game_date)[:10]
        lost_home = daily.get(home, {}).get(day, 0.0)
        lost_away = daily.get(away, {}).get(day, 0.0)
        nets[home] += lost_home - lost_away
        nets[away] += lost_away - lost_home
    return {abbr: round(val, 3) for abbr, val in nets.items()}


def attach_schedule_nets(payload: dict[str, Any], season_key: str) -> dict[str, Any]:
    games = fetch_season_games(season_key)
    modes = payload.get("modes") or {}
    for mode in modes.values():
        nets = schedule_nets_for_mode(mode, games)
        for team in mode.get("teams") or []:
            team["wins_lost_net"] = nets.get(team["abbr"], 0.0)
        mode.setdefault("methodology", {})["standings"] = (
            "if-healthy wins = actual wins + schedule-aware net wins lost; "
            "each game transfers wins between the two teams"
        )
    # Keep the backward-compatible top-level mirror in sync with injury mode.
    injury = modes.get("injury") or {}
    if injury.get("teams") and payload.get("teams"):
        by_abbr = {t["abbr"]: t for t in injury["teams"]}
        for team in payload["teams"]:
            src = by_abbr.get(team.get("abbr"))
            if src is not None:
                team["wins_lost_net"] = src.get("wins_lost_net", 0.0)
    return payload
