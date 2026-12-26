"""Load and query DARKO leaderboard CSV snapshots."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from constants import DARKO_DIR
from names import display_to_key, normalize_name


def _parse_signed(val) -> float | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("nan", "none", "-"):
        return None
    s = s.replace("%", "").replace("$", "").replace("M", "")
    try:
        return float(s)
    except ValueError:
        m = re.match(r"^[+\-]?[0-9]*\.?[0-9]+", s)
        return float(m.group(0)) if m else None


def _parse_salary_dollars(val) -> float | None:
    """Parse DARKO Salary like '$59.0M', '$4.5M', or raw dollars."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip().replace(",", "").replace("$", "")
    if not s or s.lower() in ("nan", "none", "-", ""):
        return None
    mult = 1.0
    if s.upper().endswith("M"):
        mult = 1_000_000.0
        s = s[:-1]
    elif s.upper().endswith("K"):
        mult = 1_000.0
        s = s[:-1]
    try:
        amount = float(s) * mult
    except ValueError:
        return None
    # Plain numbers under 1000 are millions from some exports.
    if mult == 1.0 and 0 < amount < 1000:
        amount *= 1_000_000.0
    return amount


def _find_col(columns: list[str], *candidates: str) -> str | None:
    lower = {c.lower().strip(): c for c in columns}
    for cand in candidates:
        if cand.lower() in lower:
            return lower[cand.lower()]
    # fuzzy contains
    for cand in candidates:
        for col in columns:
            if cand.lower() in col.lower():
                return col
    return None


@dataclass
class DarkoPlayer:
    name: str
    key: str
    team: str | None
    dpm: float
    odpm: float | None
    ddpm: float | None
    mpg: float
    salary: float | None = None  # dollars, from DARKO Salary column


def snapshot_is_complete(players: list[DarkoPlayer]) -> bool:
    """Reject top-30 stubs and boards whose DPM column was scraped as zeros."""
    if len(players) < 200:
        return False
    nonzero = sum(1 for p in players if abs(p.dpm) > 1e-9)
    return nonzero >= len(players) * 0.5


class DarkoStore:
    """In-memory index of dated DARKO snapshots."""

    def __init__(self, directory: Path | None = None):
        self.directory = Path(directory or DARKO_DIR)
        self._by_date: dict[date, dict[str, DarkoPlayer]] = {}
        self._dates: list[date] = []

    def load(self) -> int:
        self.directory.mkdir(parents=True, exist_ok=True)
        self._by_date.clear()
        for path in sorted(self.directory.glob("*.csv")):
            d = _date_from_filename(path.name)
            if d is None:
                continue
            players = parse_darko_csv(path)
            if players and snapshot_is_complete(players):
                self._by_date[d] = {p.key: p for p in players}
        self._dates = sorted(self._by_date.keys())
        return len(self._dates)

    @property
    def dates(self) -> list[date]:
        return list(self._dates)

    def as_of(self, on: date) -> tuple[date | None, dict[str, DarkoPlayer]]:
        """Latest snapshot on or before `on`; else earliest available."""
        if not self._dates:
            return None, {}
        prior = [d for d in self._dates if d <= on]
        if prior:
            snap = prior[-1]
        else:
            snap = self._dates[0]
        return snap, self._by_date[snap]

    def lookup(
        self, player_name: str, on: date
    ) -> tuple[DarkoPlayer | None, date | None]:
        snap_date, index = self.as_of(on)
        if not index:
            return None, None
        key = display_to_key(player_name)
        player = self._match_in_index(key, index)
        if player is None:
            # Call-ups and missed names: nearest complete snapshot that has them.
            for d in sorted(self._dates, key=lambda snap: abs((snap - on).days)):
                player = self._match_in_index(key, self._by_date[d])
                if player is not None:
                    snap_date = d
                    break
        if player is None:
            return None, snap_date
        # Stub / no-Salary CSVs: fill salary from nearest snapshot that has it
        if player.salary is None:
            sal = self._salary_fallback(player.key, on)
            if sal is not None:
                player = DarkoPlayer(
                    name=player.name,
                    key=player.key,
                    team=player.team,
                    dpm=player.dpm,
                    odpm=player.odpm,
                    ddpm=player.ddpm,
                    mpg=player.mpg,
                    salary=sal,
                )
        return player, snap_date

    def _match_in_index(
        self, key: str, index: dict[str, DarkoPlayer]
    ) -> DarkoPlayer | None:
        if key in index:
            return index[key]
        parts = key.split()
        if len(parts) >= 2:
            last = parts[-1]
            first = parts[0]
            approx = [
                p
                for k, p in index.items()
                if k.split()
                and k.split()[-1] == last
                and k.split()[0].startswith(first[:3])
            ]
            if len(approx) == 1:
                return approx[0]
            by_last = [
                p for k, p in index.items() if k.split() and k.split()[-1] == last
            ]
            if len(by_last) == 1:
                return by_last[0]
        return None

    def _salary_fallback(self, key: str, on: date) -> float | None:
        """Prefer salary from latest snapshot ≤ on; else any later snapshot."""
        prior = [d for d in self._dates if d <= on]
        later = [d for d in self._dates if d > on]
        for d in list(reversed(prior)) + later:
            p = self._by_date[d].get(key)
            if p and p.salary is not None:
                return p.salary
        return None


def _date_from_filename(name: str) -> date | None:
    m = re.search(r"(20\d{2}-\d{2}-\d{2})", name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y-%m-%d").date()


def parse_darko_csv(path: Path) -> list[DarkoPlayer]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    cols = list(df.columns)
    name_col = _find_col(cols, "Player", "player_name", "Name", "player")
    team_col = _find_col(cols, "Team", "team", "Tm")
    dpm_col = _find_col(cols, "DPM", "dpm")
    mpg_col = _find_col(cols, "MPG", "mpg", "Minutes", "Proj Minutes", "projected minutes")
    odpm_col = _find_col(cols, "Off", "ODPM", "oDPM", "Offense")
    ddpm_col = _find_col(cols, "Def", "DDPM", "dDPM", "Defense")
    # Prefer exact "Salary" — avoid matching "$ Value"
    salary_col = None
    for c in cols:
        if c.strip().lower() == "salary":
            salary_col = c
            break
    if not name_col or not dpm_col:
        raise ValueError(f"Cannot find Player/DPM columns in {path}: {cols}")

    out: list[DarkoPlayer] = []
    for _, row in df.iterrows():
        raw_name = str(row[name_col]).strip()
        if not raw_name or raw_name.lower() == "nan":
            continue
        # Strip ranking noise / "Follow " prefixes from site exports
        raw_name = re.sub(r"^Follow\s+", "", raw_name)
        raw_name = re.split(r"\s+[A-Z]{2,3}\s*·", raw_name)[0].strip()
        dpm = _parse_signed(row[dpm_col])
        if dpm is None:
            continue
        mpg = _parse_signed(row[mpg_col]) if mpg_col else None
        if mpg is None or mpg <= 0:
            mpg = 20.0  # conservative fallback for unlisted minutes
        team = None
        if team_col:
            t = str(row[team_col]).strip()
            if t and t.lower() != "nan":
                team = t.upper()[:3] if len(t) <= 3 else t
        salary = _parse_salary_dollars(row[salary_col]) if salary_col else None
        out.append(
            DarkoPlayer(
                name=raw_name,
                key=normalize_name(raw_name),
                team=team,
                dpm=dpm,
                odpm=_parse_signed(row[odpm_col]) if odpm_col else None,
                ddpm=_parse_signed(row[ddpm_col]) if ddpm_col else None,
                mpg=float(mpg),
                salary=salary,
            )
        )
    return out


def write_snapshot_stub_example(path: Path) -> None:
    """Tiny example CSV schema for local testing without a live download."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "Player,Team,DPM,Off,Def,MPG\n"
        "Nikola Jokic,DEN,+7.1,+5.1,+2.0,34.1\n"
        "Victor Wembanyama,SAS,+6.2,+3.8,+2.4,33.6\n",
        encoding="utf-8",
    )
