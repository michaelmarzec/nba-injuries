"""
Core injury-impact model (POC v1).

Replacement: average player (DPM = 0).
v2 hook: set REPLACEMENT_MODE = "roster" and implement roster_delta() — not used in POC.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# --- v2 hook (do not implement roster mode in POC) ---
ReplacementMode = Literal["average", "roster"]
REPLACEMENT_MODE: ReplacementMode = "average"

WINS_PER_TEAM_RATING = 2.7
GAMES_PER_SEASON = 82
MINUTES_PER_GAME = 48.0

# Injury reason include / exclude (substring, case-insensitive)
INJURY_INCLUDE = ("injury/illness", "injury", "illness")
# PDF extraction often drops the "Injury/Illness -" prefix and leaves the
# procedure or body part, e.g. "Arthroscopy" or "Sprain".
INJURY_HINTS = (
    "surgery", "arthroscopy", "sprain", "strain", "fracture", "tear",
    "soreness", "contusion", "bruise", "concussion", "inflammation",
    "tendin", "rupture", "herniation", "edema", "swelling", "tightness",
    "hyperextension", "recovery", "recondition", "reaction", "impingement",
    "subluxation", "capsulitis", "extraction", "hamstring",
    "pain", "symptom", "mcl", "acl", "repair", "procedure",
)
INJURY_EXCLUDE = (
    "rest",
    "personal",
    "g league",
    "g-league",
    "gleague",
    "two-way",
    "two way",
    "twoway",
    "assignment",
    "suspension",
    "not with team",
    "notwithteam",
    "coach's decision",
    "coaches decision",
    "coachdecision",
    "healthy",
    "trade pending",
    "tradepending",
)


@dataclass(frozen=True)
class AbsenceImpact:
    minutes_lost: float
    dpm: float
    rating_lost: float
    wins_lost: float
    dollars_lost: float
    replacement_mode: ReplacementMode


def dollars_lost_for_games(salary: float | None, games_missed: float = 1.0) -> float:
    """Prorated salary cost: (salary / 82) × games_missed."""
    if salary is None or salary <= 0 or games_missed <= 0:
        return 0.0
    return (float(salary) / GAMES_PER_SEASON) * float(games_missed)


def is_injury_illness_reason(reason: str | None) -> bool:
    if not reason:
        return False
    r = reason.strip().lower()
    compact = re.sub(r"[^a-z0-9]+", "", r)
    if not compact:
        return False
    # Rest / G League / personal / suspension stay excluded even if a body part
    # is mentioned, matching the injury-report default.
    if r.startswith("rest") or compact.startswith("rest") or " - rest" in r:
        return False
    if r.startswith("personal") or compact.startswith("personal"):
        return False
    if any(
        tag in compact
        for tag in (
            "gleague",
            "twoway",
            "onassignment",
            "notwithteam",
            "leaguesuspension",
            "coachdecision",
            "tradepending",
        )
    ):
        return False
    if compact.startswith("management") and "injury" not in compact and "illness" not in compact:
        return False
    if any(x in r for x in INJURY_INCLUDE):
        return True
    return any(hint in compact or hint in r for hint in INJURY_HINTS)


def is_out_status(status: str | None) -> bool:
    if not status:
        return False
    return status.strip().lower() == "out"


def estimate_absence(
    dpm: float,
    projected_mpg: float,
    *,
    salary: float | None = None,
    games: float = 1.0,
    replacement_mode: ReplacementMode = REPLACEMENT_MODE,
    replacement_dpm: float = 0.0,
) -> AbsenceImpact:
    """
    Estimate impact of one (or more) missed player-game(s).

    v1: delta_dpm = dpm - 0 (average).
    v2: delta_dpm = dpm - replacement_dpm (next-man-up), when replacement_mode == "roster".
    Dollars: (salary / 82) × games.
    """
    mpg = max(0.0, float(projected_mpg))
    g = max(0.0, float(games))
    if replacement_mode == "roster":
        # v2: pass the minutes-weighted DPM of players who absorbed the minutes.
        delta = float(dpm) - float(replacement_dpm)
    else:
        delta = float(dpm) - 0.0

    rating = delta * (mpg / MINUTES_PER_GAME) * g
    wins = (delta * (mpg / MINUTES_PER_GAME)) * (WINS_PER_TEAM_RATING / GAMES_PER_SEASON) * g
    return AbsenceImpact(
        minutes_lost=mpg * g,
        dpm=float(dpm),
        rating_lost=rating,
        wins_lost=wins,
        dollars_lost=dollars_lost_for_games(salary, g),
        replacement_mode=replacement_mode,
    )


def roster_delta(*_args, **_kwargs) -> float:
    """v2 placeholder: minutes-redistributed replacement DPM. Not used in POC."""
    raise NotImplementedError("Roster replacement is v2 — use REPLACEMENT_MODE='average'.")
