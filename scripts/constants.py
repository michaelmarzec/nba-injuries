"""Season calendars, team maps, paths."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "raw"
DARKO_DIR = RAW_DIR / "darko"
INJURY_DIR = RAW_DIR / "injuries"
DATA_DIR = ROOT / "data"

# Regular-season windows (ET-ish calendar bounds for reports / games)
SEASONS: dict[str, dict] = {
    "2024-25": {
        "nba_api_season": "2024-25",
        "start": "2024-10-22",
        "end": "2025-04-13",
        "label": "2024-25",
    },
    "2025-26": {
        "nba_api_season": "2025-26",
        "start": "2025-10-21",
        "end": "2026-04-12",
        "label": "2025-26",
    },
    "2026-27": {
        "nba_api_season": "2026-27",
        "start": "2026-10-21",
        "end": "2027-04-11",
        "label": "2026-27",
    },
}

# Injury report team name → abbr
TEAM_NAME_TO_ABBR: dict[str, str] = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "LA Clippers": "LAC",
    "Los Angeles Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
}

ABBR_TO_NAME = {v: k for k, v in TEAM_NAME_TO_ABBR.items() if k != "Los Angeles Clippers"}
ABBR_TO_NAME["LAC"] = "LA Clippers"

# Chart colors (nba-age–ish distinct palette)
TEAM_COLORS: dict[str, str] = {
    "ATL": "#E03A3E",
    "BOS": "#007A33",
    "BKN": "#000000",
    "CHA": "#1D1160",
    "CHI": "#CE1141",
    "CLE": "#860038",
    "DAL": "#00538C",
    "DEN": "#0E2240",
    "DET": "#C8102E",
    "GSW": "#1D428A",
    "HOU": "#CE1141",
    "IND": "#002D62",
    "LAC": "#C8102E",
    "LAL": "#552583",
    "MEM": "#5D76A9",
    "MIA": "#98002E",
    "MIL": "#00471B",
    "MIN": "#0C2340",
    "NOP": "#0C2340",
    "NYK": "#F58426",
    "OKC": "#007AC1",
    "ORL": "#0077C0",
    "PHI": "#006BB6",
    "PHX": "#1D1160",
    "POR": "#E03A3E",
    "SAC": "#5A2D81",
    "SAS": "#C4CED4",
    "TOR": "#CE1141",
    "UTA": "#002B5C",
    "WAS": "#002B5C",
}

TEAM_ORDER = sorted(TEAM_COLORS.keys())
