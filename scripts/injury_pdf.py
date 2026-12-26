"""
Fetch + parse official NBA injury report PDFs (no Java / nbainjuries required).

URL pattern (common):
  https://ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HHAM|HHPM.pdf
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Iterable

import pandas as pd
import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; nba-injuries-poc/0.1)",
    "Accept": "application/pdf,*/*",
}

STATUS_WORDS = ("Out", "Doubtful", "Questionable", "Probable", "Available")


def report_url_candidates(ts: datetime) -> list[str]:
    """Filename variants seen on ak-static.cms.nba.com."""
    day = ts.strftime("%Y-%m-%d")
    hour12 = ts.hour % 12 or 12
    ampm = "AM" if ts.hour < 12 else "PM"
    stamps = [
        f"{hour12:02d}_{ts.minute:02d}{ampm}",  # 05_30PM — current CDN pattern
        f"{hour12:02d}_00{ampm}",
        f"{hour12:02d}{ampm}",  # 05PM — older files
        f"{hour12}{ampm}",
        f"{hour12:02d}{ts.minute:02d}{ampm}",
        f"{hour12:02d}30{ampm}" if ts.minute == 0 else None,
    ]
    urls = []
    for stamp in stamps:
        if not stamp:
            continue
        u = f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{day}_{stamp}.pdf"
        if u not in urls:
            urls.append(u)
    return urls


def fetch_pdf_bytes(ts: datetime, timeout: int = 30) -> bytes | None:
    for url in report_url_candidates(ts):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                return r.content
        except requests.RequestException:
            continue
    return None


def parse_pdf_bytes(data: bytes) -> pd.DataFrame:
    try:
        import pdfplumber
    except ImportError as e:
        raise SystemExit("pip install pdfplumber") from e

    settings = {"vertical_strategy": "text", "horizontal_strategy": "text"}
    merged_table: list = []
    with pdfplumber.open(BytesIO(data)) as pdf:
        for page in pdf.pages:
            # Keep one continuous stream so team/game context carries across pages.
            merged_table.extend(page.extract_table(settings) or [])
    rows = _coalesce_table(merged_table)

    cols = [
        "Game Date",
        "Game Time",
        "Matchup",
        "Team",
        "Player Name",
        "Current Status",
        "Reason",
    ]
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows)[cols]


def _clean(cell) -> str:
    if cell is None:
        return ""
    return re.sub(r"\s+", " ", str(cell).replace("\n", " ")).strip()


# PDF text often collapses spaces; map compacted forms → official names
_TEAM_COMPACT = {
    "AtlantaHawks": "Atlanta Hawks",
    "BostonCeltics": "Boston Celtics",
    "BrooklynNets": "Brooklyn Nets",
    "CharlotteHornets": "Charlotte Hornets",
    "ChicagoBulls": "Chicago Bulls",
    "ClevelandCavaliers": "Cleveland Cavaliers",
    "DallasMavericks": "Dallas Mavericks",
    "DenverNuggets": "Denver Nuggets",
    "DetroitPistons": "Detroit Pistons",
    "GoldenStateWarriors": "Golden State Warriors",
    "HoustonRockets": "Houston Rockets",
    "IndianaPacers": "Indiana Pacers",
    "LAClippers": "LA Clippers",
    "LosAngelesClippers": "LA Clippers",
    "LosAngelesLakers": "Los Angeles Lakers",
    "MemphisGrizzlies": "Memphis Grizzlies",
    "MiamiHeat": "Miami Heat",
    "MilwaukeeBucks": "Milwaukee Bucks",
    "MinnesotaTimberwolves": "Minnesota Timberwolves",
    "NewOrleansPelicans": "New Orleans Pelicans",
    "NewYorkKnicks": "New York Knicks",
    "OklahomaCityThunder": "Oklahoma City Thunder",
    "OrlandoMagic": "Orlando Magic",
    "Philadelphia76ers": "Philadelphia 76ers",
    "PhoenixSuns": "Phoenix Suns",
    "PortlandTrailBlazers": "Portland Trail Blazers",
    "SacramentoKings": "Sacramento Kings",
    "SanAntonioSpurs": "San Antonio Spurs",
    "TorontoRaptors": "Toronto Raptors",
    "UtahJazz": "Utah Jazz",
    "WashingtonWizards": "Washington Wizards",
}


def _space_team(name: str) -> str:
    """NewYorkKnicks / Philadelphia76ers → spaced official names."""
    if not name:
        return name
    compact = re.sub(r"\s+", "", name)
    if compact in _TEAM_COMPACT:
        return _TEAM_COMPACT[compact]
    if " " in name:
        return name
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z])(?=\d)", " ", name)


def _space_player(name: str) -> str:
    """Brunson,Jalen → Brunson, Jalen"""
    if "," in name and ", " not in name:
        last, first = name.split(",", 1)
        return f"{last.strip()}, {first.strip()}"
    return name


def _coalesce_table(table: list) -> list[dict]:
    """
    Merge wrapped reason lines into player rows.
    pdfplumber text strategy often emits reason fragments on their own rows.
    """
    out: list[dict] = []
    cur_date = cur_time = cur_matchup = cur_team = ""
    pending_reason_prefix = ""

    for raw in table:
        if not raw:
            continue
        cells = [_clean(c) for c in raw]
        # pad to 6+
        while len(cells) < 6:
            cells.append("")

        # Header / blank
        joined = " ".join(cells).lower()
        if "playername" in joined.replace(" ", "") or joined.startswith("gametime"):
            continue
        if not any(cells):
            continue

        # Column layouts vary: sometimes GameDate is omitted (carried).
        # Detect status column.
        status_idx = None
        for i, c in enumerate(cells):
            if c in STATUS_WORDS:
                status_idx = i
                break

        # Reason-only continuation row
        if status_idx is None:
            reason_bits = " ".join(c for c in cells if c).strip()
            if reason_bits and out:
                out[-1]["Reason"] = (out[-1]["Reason"] + " " + reason_bits).strip()
            elif reason_bits:
                pending_reason_prefix = (pending_reason_prefix + " " + reason_bits).strip()
            continue

        # Heuristic column assignment relative to status
        # Typical: [GameDate?, GameTime, Matchup, Team, Player, Status, Reason]
        before = cells[:status_idx]
        after = cells[status_idx + 1 :]
        status = cells[status_idx]
        reason = " ".join(after).strip()

        gdate = gtime = matchup = team = player = ""
        # Walk before-status fields from the right: player, team, matchup, time, date
        fields = [c for c in before if c]
        if fields:
            player = fields[-1]
            fields = fields[:-1]
        if fields:
            team = fields[-1]
            fields = fields[:-1]
        if fields:
            matchup = fields[-1]
            fields = fields[:-1]
        if fields:
            gtime = fields[-1]
            fields = fields[:-1]
        if fields:
            gdate = fields[-1]

        if gdate:
            cur_date = gdate
        if gtime:
            cur_time = gtime
        if matchup and matchup != cur_matchup:
            cur_matchup = matchup
            # New game block — don't leak the previous game's team onto the next.
            cur_team = team or ""
        if team:
            # Avoid treating MATCHUP tokens as team names
            if re.match(r"^[A-Z]{2,3}@[A-Z]{2,3}$", team.replace(" ", "")):
                cur_matchup = team
            else:
                cur_team = team

        if not player:
            continue
        # Player cell sometimes absorbs Jr. without comma spacing
        player = re.sub(r"Jr\.,?", "Jr.,", player)
        player = re.sub(r"([a-z])(Jr\.)", r"\1 \2", player)

        if pending_reason_prefix:
            reason = (pending_reason_prefix + " " + reason).strip()
            pending_reason_prefix = ""

        out.append(
            {
                "Game Date": cur_date,
                "Game Time": cur_time,
                "Matchup": cur_matchup,
                "Team": _space_team(cur_team),
                "Player Name": _space_player(player),
                "Current Status": status,
                "Reason": reason,
            }
        )
    return out


def fetch_report(ts: datetime) -> pd.DataFrame | None:
    data = fetch_pdf_bytes(ts)
    if not data:
        return None
    df = parse_pdf_bytes(data)
    if df.empty:
        return df
    df = df.copy()
    df["ReportTime"] = ts.isoformat()
    # PDF text extraction often drops GameDate; default to report calendar day.
    # Game Date on the report is the *game* night — for evening reports this matches.
    fallback = ts.strftime("%m/%d/%Y")
    empty_date = df["Game Date"].isna() | (df["Game Date"].astype(str).str.strip() == "")
    df.loc[empty_date, "Game Date"] = fallback
    return df


def iter_day_stamps(start: date, end: date, hours: Iterable[tuple[int, int]] | None = None):
    hours = list(hours or ((17, 0),))
    d = start
    while d <= end:
        for h, m in hours:
            yield datetime(d.year, d.month, d.day, h, m)
        d += timedelta(days=1)
