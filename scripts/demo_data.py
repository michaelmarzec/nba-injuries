"""Deterministic demo fixtures so the UI works without live NBA/DARKO pulls."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

import pandas as pd

from constants import DARKO_DIR, TEAM_ORDER
from darko import write_snapshot_stub_example


# Approximate star / rotation DPM + MPG for demo (not live DARKO)
DEMO_ROSTER: list[tuple[str, str, float, float]] = [
    ("Nikola Jokic", "DEN", 7.1, 34.0),
    ("Joel Embiid", "PHI", 4.0, 32.0),
    ("Kawhi Leonard", "LAC", 5.5, 28.0),
    ("Jayson Tatum", "BOS", 4.5, 36.0),
    ("Anthony Davis", "LAL", 3.8, 35.0),
    ("Ja Morant", "MEM", 2.1, 30.0),
    ("Zion Williamson", "NOP", 1.8, 29.0),
    ("Kristaps Porzingis", "BOS", 2.0, 28.0),
    ("Domantas Sabonis", "SAC", 1.5, 35.0),
    ("Deandre Ayton", "POR", 0.4, 30.0),
    ("Jalen Green", "HOU", 0.2, 32.0),
    ("Scoot Henderson", "POR", -0.8, 26.0),
    ("Ausar Thompson", "DET", 0.5, 24.0),
    ("Brandon Miller", "CHA", 0.3, 28.0),
    ("Chet Holmgren", "OKC", 3.9, 29.0),
    ("Tyrese Haliburton", "IND", 2.7, 32.0),
    ("Paolo Banchero", "ORL", 1.2, 34.0),
    ("Franz Wagner", "ORL", 1.0, 33.0),
    ("Bam Adebayo", "MIA", 3.0, 32.0),
    ("Jimmy Butler", "MIA", 1.9, 32.0),
    ("Donovan Mitchell", "CLE", 4.3, 34.0),
    ("Evan Mobley", "CLE", 2.4, 32.0),
    ("Shai Gilgeous-Alexander", "OKC", 6.2, 34.0),
    ("Luka Doncic", "DAL", 5.3, 36.0),
    ("Kyrie Irving", "DAL", 2.1, 35.0),
    ("De'Aaron Fox", "SAC", 2.3, 36.0),
    ("LaMelo Ball", "CHA", 2.9, 32.0),
    ("Victor Wembanyama", "SAS", 6.2, 32.0),
    ("Kevin Durant", "PHX", 3.6, 36.0),
    ("Bradley Beal", "PHX", 0.8, 32.0),
]


def ensure_demo_darko(as_of: date) -> None:
    DARKO_DIR.mkdir(parents=True, exist_ok=True)
    path = DARKO_DIR / f"{as_of.isoformat()}.csv"
    # Also write mid-season + late snapshots with tiny drift
    lines = ["Player,Team,DPM,Off,Def,MPG"]
    for name, team, dpm, mpg in DEMO_ROSTER:
        odpm = round(dpm * 0.65, 2)
        ddpm = round(dpm - odpm, 2)
        sign = "+" if dpm >= 0 else ""
        lines.append(f"{name},{team},{sign}{dpm},{sign}{odpm},{sign}{ddpm},{mpg}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    mid = as_of + timedelta(days=90)
    (DARKO_DIR / f"{mid.isoformat()}.csv").write_text(
        path.read_text(encoding="utf-8"), encoding="utf-8"
    )


def build_demo_absences(season: str, start: date, end: date) -> pd.DataFrame:
    """Scatter injury absences across the season in a reproducible way."""
    ensure_demo_darko(start)
    rows = []
    # ~25 game-days with clusters of absences
    span = (end - start).days
    for i, (name, team, dpm, mpg) in enumerate(DEMO_ROSTER):
        # hash → start offset and length of IL stint
        h = int(hashlib.md5(f"{season}:{name}".encode()).hexdigest()[:8], 16)
        offset = 10 + (h % max(span - 40, 1))
        length = 3 + (h % 18)  # 3–20 games missed (calendar days with games every other)
        for d in range(0, length * 2, 2):
            gd = start + timedelta(days=offset + d)
            if gd > end:
                break
            rows.append(
                {
                    "game_date": gd.isoformat(),
                    "team": team,
                    "team_abbr": team,
                    "player": name,
                    "player_key": name.lower(),
                    "status": "Out",
                    "reason": "Injury/Illness - Demo; Strain",
                    "report_time": f"{gd.isoformat()}T17:30:00",
                }
            )
    # Fix player_key via names module
    from names import display_to_key

    for r in rows:
        r["player_key"] = display_to_key(r["player"])
    return pd.DataFrame(rows)
