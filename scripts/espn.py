"""ESPN fallbacks for schedule, standings, and player GP when stats.nba.com is blocked."""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import date, timedelta

from constants import SEASONS, TEAM_ORDER

ESPN_ABBR = {
    "GS": "GSW",
    "NO": "NOP",
    "NY": "NYK",
    "SA": "SAS",
    "UTAH": "UTA",
    "WSH": "WAS",
    "PHO": "PHX",
    "BRK": "BKN",
}

HEADERS = {"User-Agent": "nba-injuries/1.0"}


def espn_abbr(abbr: str) -> str:
    abbr = (abbr or "").strip().upper()
    return ESPN_ABBR.get(abbr, abbr)


def espn_season_year(season_key: str) -> int:
    return int(season_key[:4]) + 1


def _get(url: str) -> dict:
    last: Exception | None = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.loads(res.read().decode("utf-8"))
        except Exception as e:
            last = e
            if i < 2:
                time.sleep(1.5 * (i + 1))
    assert last is not None
    raise last


def fetch_standings_espn(season_key: str) -> list[dict]:
    year = espn_season_year(season_key)
    payload = _get(
        f"https://site.api.espn.com/apis/v2/sports/basketball/nba/standings?season={year}"
    )
    teams = []
    for conf in payload.get("children") or []:
        for entry in (conf.get("standings") or {}).get("entries") or []:
            team = entry.get("team") or {}
            abbr = espn_abbr(team.get("abbreviation") or "")
            if abbr not in TEAM_ORDER:
                continue
            stats = {s.get("name"): s.get("displayValue") for s in entry.get("stats") or []}
            wins = int(float(stats.get("wins") or 0))
            losses = int(float(stats.get("losses") or 0))
            teams.append({"abbr": abbr, "wins": wins, "losses": losses, "gp": wins + losses})
    if len(teams) != 30:
        raise RuntimeError(f"ESPN standings returned {len(teams)} teams")
    return teams


def fetch_games_espn(season_key: str) -> list[dict]:
    meta = SEASONS[season_key]
    start = date.fromisoformat(meta["start"]) - timedelta(days=2)
    end = min(date.fromisoformat(meta["end"]), date.today())
    rows = []
    seen = set()
    d = start
    while d <= end:
        stamp = d.strftime("%Y%m%d")
        payload = _get(
            f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={stamp}"
        )
        for event in payload.get("events") or []:
            status = ((event.get("status") or {}).get("type") or {})
            if not status.get("completed"):
                continue
            comps = (event.get("competitions") or [{}])[0].get("competitors") or []
            home = away = None
            for c in comps:
                abbr = espn_abbr((c.get("team") or {}).get("abbreviation") or "")
                if c.get("homeAway") == "home":
                    home = abbr
                elif c.get("homeAway") == "away":
                    away = abbr
            gid = str(event.get("id") or "")
            if not gid or gid in seen or home not in TEAM_ORDER or away not in TEAM_ORDER:
                continue
            seen.add(gid)
            rows.append(
                {
                    "game_id": gid,
                    "game_date": d.isoformat(),
                    "home_abbr": home,
                    "away_abbr": away,
                }
            )
        d += timedelta(days=1)
    if not rows:
        raise RuntimeError("ESPN schedule returned no completed games")
    rows.sort(key=lambda r: (r["game_date"], r["game_id"]))
    return rows


def _espn_team_ids() -> dict[str, str]:
    payload = _get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams")
    out: dict[str, str] = {}
    for sport in payload.get("sports") or []:
        for league in sport.get("leagues") or []:
            for item in league.get("teams") or []:
                team = item.get("team") or {}
                abbr = espn_abbr(team.get("abbreviation") or "")
                tid = str(team.get("id") or "")
                if abbr in TEAM_ORDER and tid:
                    out[abbr] = tid
    if len(out) != 30:
        raise RuntimeError(f"ESPN team list returned {len(out)} teams")
    return out


def _overview_gp_mpg(athlete_id: str) -> tuple[int, float]:
    payload = _get(
        "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/"
        f"{athlete_id}/overview"
    )
    splits = ((payload.get("statistics") or {}).get("splits") or [])
    for split in splits:
        name = str(split.get("displayName") or "").lower()
        if "regular" not in name:
            continue
        stats = split.get("stats") or []
        gp = int(float(stats[0])) if stats else 0
        mpg = float(stats[1]) if len(stats) > 1 else 0.0
        return gp, mpg
    return 0, 0.0


def fetch_player_gp_espn(season_key: str) -> list[dict]:
    year = espn_season_year(season_key)
    page = 1
    rows = []
    seen: set[tuple[str, str]] = set()
    while True:
        payload = _get(
            "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete"
            f"?region=us&lang=en&contentorigin=espn&limit=100&page={page}"
            f"&season={year}&seasontype=2"
        )
        for item in payload.get("athletes") or []:
            athlete = item.get("athlete") or {}
            abbr = espn_abbr(athlete.get("teamShortName") or "")
            name = athlete.get("displayName") or ""
            if abbr not in TEAM_ORDER or not name:
                continue
            general = next(
                (c for c in item.get("categories") or [] if c.get("name") == "general"),
                {},
            )
            values = general.get("values") or []
            gp = int(values[0]) if values else 0
            mpg = float(values[1]) if len(values) > 1 else 0.0
            rows.append(
                {
                    "player": name,
                    "team_abbr": abbr,
                    "gp": gp,
                    "mpg": mpg,
                }
            )
            seen.add((name.lower(), abbr))
        pages = int((payload.get("pagination") or {}).get("pages") or page)
        if page >= pages:
            break
        page += 1

    # byathlete is a qualified leaderboard and drops low-GP stars such as
    # injured players. Fill those from team rosters + player overviews.
    for abbr, team_id in _espn_team_ids().items():
        roster = _get(
            f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team_id}/roster"
        )
        for athlete in roster.get("athletes") or []:
            name = athlete.get("displayName") or ""
            athlete_id = str(athlete.get("id") or "")
            if not name or not athlete_id or (name.lower(), abbr) in seen:
                continue
            try:
                gp, mpg = _overview_gp_mpg(athlete_id)
            except Exception:
                gp, mpg = 0, 0.0
            rows.append(
                {
                    "player": name,
                    "team_abbr": abbr,
                    "gp": gp,
                    "mpg": mpg,
                }
            )
            seen.add((name.lower(), abbr))

    if len(rows) < 200:
        raise RuntimeError(f"ESPN player GP returned only {len(rows)} players")
    return rows
