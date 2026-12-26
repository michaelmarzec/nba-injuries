"""Reconcile injury absences to known player–team membership (fixes PDF team leaks)."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from constants import ABBR_TO_NAME, TEAM_ORDER
from names import normalize_name
from schedule import fetch_season_games, filter_absences_to_played_games


def player_teams_from_gp(season_key: str) -> dict[str, set[str]]:
    """player_key → set of team abbrs from season GP stats."""
    from gp_mode import fetch_player_gp

    df = fetch_player_gp(season_key)
    out: dict[str, set[str]] = defaultdict(set)
    for row in df.itertuples(index=False):
        key = normalize_name(row.player)
        abbr = row.team_abbr
        if abbr in TEAM_ORDER:
            out[key].add(abbr)
    return dict(out)


def reconcile_absences(
    absences: pd.DataFrame,
    season_key: str,
    *,
    player_teams: dict[str, set[str]] | None = None,
) -> pd.DataFrame:
    """
    If an absence is tagged to a team the player never played for that season,
    reassign to their sole team, or drop when multi-team / unknown.
    """
    if absences is None or absences.empty:
        return absences

    if player_teams is None:
        try:
            player_teams = player_teams_from_gp(season_key)
        except Exception as e:
            print(f"  roster reconcile skipped (no GP map): {e}")
            return absences

    rows = []
    fixed = 0
    dropped = 0
    for row in absences.to_dict("records"):
        key = row.get("player_key") or normalize_name(row.get("player") or "")
        abbr = row.get("team_abbr")
        known = player_teams.get(key) or set()
        if not known or abbr in known:
            rows.append(row)
            continue
        if len(known) == 1:
            true_abbr = next(iter(known))
            row = dict(row)
            row["team_abbr"] = true_abbr
            row["team"] = ABBR_TO_NAME.get(true_abbr, true_abbr)
            rows.append(row)
            fixed += 1
        else:
            # Traded player tagged to a third team — drop rather than guess
            dropped += 1

    out = pd.DataFrame(rows)
    games = None
    try:
        games = fetch_season_games(season_key)
    except Exception:
        games = None

    # Season-long injuries can be missing from the GP map. PDF rows still leak
    # onto opponent teams; keep the player's majority club.
    if not out.empty:
        counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for row in out.to_dict("records"):
            key = row.get("player_key") or normalize_name(row.get("player") or "")
            counts[key][row.get("team_abbr")] += 1
        played = None
        if games is not None:
            played = set()
            for g in games.itertuples(index=False):
                day = str(g.game_date)[:10]
                played.add((day, str(g.home_abbr)))
                played.add((day, str(g.away_abbr)))
        leaked_fixed = 0
        leaked_dropped = 0
        existing = {
            (
                row.get("player_key") or normalize_name(row.get("player") or ""),
                str(row.get("game_date") or "")[:10],
                row.get("team_abbr"),
            )
            for row in out.to_dict("records")
        }
        repaired = []
        for row in out.to_dict("records"):
            key = row.get("player_key") or normalize_name(row.get("player") or "")
            team_counts = counts.get(key) or {}
            if not team_counts:
                repaired.append(row)
                continue
            majority, n_maj = max(team_counts.items(), key=lambda kv: kv[1])
            abbr = row.get("team_abbr")
            day = str(row.get("game_date") or "")[:10]
            if abbr != majority and n_maj >= 5 and team_counts.get(abbr, 0) <= 2:
                already = (key, day, majority) in existing
                majority_played = played is None or (day, majority) in played
                if already or not majority_played:
                    leaked_dropped += 1
                    continue
                row = dict(row)
                row["team_abbr"] = majority
                row["team"] = ABBR_TO_NAME.get(majority, majority)
                leaked_fixed += 1
            repaired.append(row)
        dropped += leaked_dropped
        out = pd.DataFrame(repaired)
        fixed += leaked_fixed

    if not out.empty and games is not None:
        try:
            out = filter_absences_to_played_games(out, games)
        except Exception:
            pass
    print(f"  roster reconcile: fixed={fixed} dropped={dropped} kept={len(out)}")
    return out.reset_index(drop=True)
