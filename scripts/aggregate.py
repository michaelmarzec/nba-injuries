"""Join absences × DARKO → season JSON for the frontend."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from constants import ABBR_TO_NAME, DATA_DIR, TEAM_COLORS, TEAM_ORDER
from darko import DarkoStore
from model import REPLACEMENT_MODE, estimate_absence
from names import injury_report_to_display
from standings import attach_schedule_nets


def build_season_payload(
    season_key: str,
    absences: pd.DataFrame,
    darko: DarkoStore,
    *,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """
    Compute per-absence impacts and aggregate team cumulative series + contributors.

    v2: when REPLACEMENT_MODE == 'roster', call roster_delta per absence (not implemented).
    """
    dates: set[str] = set()
    # team -> date -> daily deltas
    daily: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(
            lambda: {"wins": 0.0, "minutes": 0.0, "games": 0.0, "dollars": 0.0}
        )
    )
    # team -> player_key -> contrib
    players: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    absence_events: list[dict[str, Any]] = []
    missing_dpm = 0
    snap_dates_used: set[str] = set()

    for row in absences.itertuples(index=False):
        gd = date.fromisoformat(row.game_date)
        player_name = row.player
        player_key = row.player_key
        team = row.team_abbr
        if team == "UNK":
            continue

        darko_player, snap = darko.lookup(player_name, gd)
        salary = None
        if darko_player is None:
            missing_dpm += 1
            # Unrated players: count minutes/games at a rotation default, 0 DPM
            # (no win impact). Stars missing from snapshots understate wins lost —
            # add dated CSVs under raw/darko/ to fix.
            dpm_val, mpg_val = 0.0, 22.0
        else:
            if snap:
                snap_dates_used.add(snap.isoformat())
            dpm_val, mpg_val = darko_player.dpm, darko_player.mpg
            salary = darko_player.salary

        impact = estimate_absence(
            dpm_val,
            mpg_val,
            salary=salary,
            replacement_mode=REPLACEMENT_MODE,
        )

        dates.add(row.game_date)
        d = daily[team][row.game_date]
        d["wins"] += impact.wins_lost
        d["minutes"] += impact.minutes_lost
        d["games"] += 1.0
        d["dollars"] += impact.dollars_lost

        pc = players[team].setdefault(
            player_key,
            {
                "player": player_name,
                "player_key": player_key,
                "games_out": 0,
                "minutes": 0.0,
                "wins_lost": 0.0,
                "dollars_lost": 0.0,
                "dpm_sum": 0.0,
            },
        )
        pc["games_out"] += 1
        pc["minutes"] += impact.minutes_lost
        pc["wins_lost"] += impact.wins_lost
        pc["dollars_lost"] += impact.dollars_lost
        pc["dpm_sum"] += impact.dpm

        absence_events.append(
            {
                "date": row.game_date,
                "team": team,
                "player": player_name,
                "dpm": round(impact.dpm, 3),
                "minutes": round(impact.minutes_lost, 2),
                "wins_lost": round(impact.wins_lost, 4),
                "dollars_lost": round(impact.dollars_lost, 0),
                "reason": getattr(row, "reason", ""),
                "darko_asof": snap.isoformat() if snap else None,
            }
        )

    date_series = sorted(dates)
    # Ensure we still have a continuous axis from first to last absence date
    # (frontend can plot; missing days keep prior cumulative via carry-forward below)

    teams_out: list[dict[str, Any]] = []
    for abbr in TEAM_ORDER:
        series_wins: list[float | None] = []
        series_minutes: list[float | None] = []
        series_games: list[float | None] = []
        series_dollars: list[float | None] = []
        cum_w = cum_m = cum_g = cum_d = 0.0
        team_dates = daily.get(abbr, {})
        for d in date_series:
            if d in team_dates:
                cum_w += team_dates[d]["wins"]
                cum_m += team_dates[d]["minutes"]
                cum_g += team_dates[d]["games"]
                cum_d += team_dates[d]["dollars"]
            series_wins.append(round(cum_w, 4))
            series_minutes.append(round(cum_m, 2))
            series_games.append(round(cum_g, 2))
            series_dollars.append(round(cum_d, 0))

        contribs = []
        for pc in players.get(abbr, {}).values():
            g = pc["games_out"] or 1
            contribs.append(
                {
                    "player": pc["player"],
                    "games_out": pc["games_out"],
                    "minutes": round(pc["minutes"], 1),
                    "wins_lost": round(pc["wins_lost"], 3),
                    "dollars_lost": round(pc["dollars_lost"], 0),
                    "dpm_avg": round(pc["dpm_sum"] / g, 3),
                }
            )
        contribs.sort(key=lambda x: -x["wins_lost"])
        top = contribs[0]["player"] if contribs else None

        team_absences = [
            e for e in absence_events if e["team"] == abbr
        ]
        team_absences.sort(key=lambda e: (e["date"], -e["wins_lost"]))

        teams_out.append(
            {
                "abbr": abbr,
                "name": ABBR_TO_NAME.get(abbr, abbr),
                "color": TEAM_COLORS.get(abbr, "#888888"),
                "wins_lost": round(cum_w, 3),
                "minutes_lost": round(cum_m, 1),
                "games_lost": int(cum_g),
                "dollars_lost": round(cum_d, 0),
                "top_contributor": top,
                "series": {
                    "wins": series_wins,
                    "minutes": series_minutes,
                    "games": series_games,
                    "dollars": series_dollars,
                },
                "contributors": contribs[:40],
                "biggest_absences": _biggest_for_team(absence_events, abbr, 15),
                "absences": team_absences[:300],
            }
        )

    teams_out.sort(key=lambda t: -t["wins_lost"])

    # League ticker
    most_wins = teams_out[0] if teams_out else None
    by_minutes = sorted(teams_out, key=lambda t: -t["minutes_lost"])
    most_minutes = by_minutes[0] if by_minutes else None
    by_dollars = sorted(teams_out, key=lambda t: -t["dollars_lost"])
    most_dollars = by_dollars[0] if by_dollars else None
    costliest = max(absence_events, key=lambda e: e["wins_lost"], default=None)
    # "this week" ≈ last 7 days of data
    week_cut = None
    if date_series:
        last = date.fromisoformat(date_series[-1])
        from datetime import timedelta

        week_cut = (last - timedelta(days=7)).isoformat()
    week_events = [e for e in absence_events if week_cut and e["date"] >= week_cut]
    costliest_week = max(week_events, key=lambda e: e["wins_lost"], default=costliest)

    helped = [t for t in teams_out if t["wins_lost"] < 0]

    return {
        "season": season_key,
        "updated_at": updated_at
        or datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "methodology": {
            "replacement": "average",
            "wins_per_team_rating": 2.7,
            "games_per_season": 82,
            "absence_rule": "Out + Injury/Illness only",
            "formula": "wins = DPM * (MPG/48) * (2.7/82); dollars = (salary/82) * games",
            # v2: "replacement": "roster" when toggle ships
        },
        "meta": {
            "absence_rows_rated": len(absence_events),
            "absence_rows_missing_dpm": missing_dpm,
            "darko_snapshots_used": sorted(snap_dates_used),
            "darko_snapshots_available": [d.isoformat() for d in darko.dates],
            "replacement_mode": REPLACEMENT_MODE,
        },
        "dates": date_series,
        "ticker": {
            "most_wins_lost": _ticker_team(most_wins),
            "most_minutes_lost": _ticker_team(most_minutes),
            "most_dollars_lost": _ticker_team(most_dollars),
            "costliest_absence_week": costliest_week,
            "helped_by_neg_dpm": [
                {"abbr": t["abbr"], "wins_lost": t["wins_lost"]} for t in helped[:5]
            ],
        },
        "teams": teams_out,
    }


def _ticker_team(t: dict | None) -> dict | None:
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


def _biggest_for_team(events: list[dict], abbr: str, n: int) -> list[dict]:
    subset = [e for e in events if e["team"] == abbr]
    subset.sort(key=lambda e: -e["wins_lost"])
    return [
        {
            "date": e["date"],
            "player": e["player"],
            "dpm": e["dpm"],
            "minutes": e["minutes"],
            "wins_lost": e["wins_lost"],
            "dollars_lost": e.get("dollars_lost", 0),
        }
        for e in subset[:n]
    ]


def wrap_dual_modes(
    season_key: str,
    injury: dict[str, Any],
    gp: dict[str, Any] | None,
    *,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """
    Season file with Injury-report and GP toggles.

    UI reads modes.injury / modes.gp. Top-level dates/teams mirror injury for
    older clients.
    """
    ts = (
        updated_at
        or injury.get("updated_at")
        or datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    # Tag injury methodology
    inj_meth = dict(injury.get("methodology") or {})
    inj_meth["mode"] = "injury"
    inj_meth.setdefault(
        "absence_rule",
        "Out + Injury/Illness on nights the team played",
    )
    injury = {**injury, "methodology": inj_meth}

    modes: dict[str, Any] = {"injury": injury}
    if gp is not None:
        modes["gp"] = gp

    payload = {
        "season": season_key,
        "updated_at": ts,
        "mode_default": "injury",
        "modes": modes,
        # Mirror injury at top level (backward compatible)
        "methodology": injury.get("methodology"),
        "meta": injury.get("meta"),
        "dates": injury.get("dates"),
        "ticker": injury.get("ticker"),
        "teams": injury.get("teams"),
    }
    return attach_schedule_nets(payload, season_key)


def write_season_json(payload: dict[str, Any], season_key: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"{season_key}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    # small index for the UI
    index_path = DATA_DIR / "seasons.json"
    seasons = []
    if index_path.exists():
        try:
            seasons = json.loads(index_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            seasons = []
    entry = {
        "id": season_key,
        "label": season_key,
        "updated_at": payload.get("updated_at"),
        "file": f"{season_key}.json",
    }
    seasons = [s for s in seasons if s.get("id") != season_key]
    seasons.append(entry)
    seasons.sort(key=lambda s: s["id"])
    index_path.write_text(json.dumps(seasons, indent=2), encoding="utf-8")
    return path
