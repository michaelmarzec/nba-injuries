"""Fetch and cache official NBA injury reports → Out + Injury/Illness absences."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from constants import INJURY_DIR, TEAM_NAME_TO_ABBR
from model import is_injury_illness_reason, is_out_status
from names import injury_report_to_display, injury_to_key


def _game_date_parse(val) -> date | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def season_report_timestamps(start: date, end: date) -> list[datetime]:
    """
    Candidate report times: 11:00, 15:00, 17:00, 17:30 ET-style naive datetimes
    on each day in range (NBA publishes several cycles).
    """
    times = [(11, 0), (15, 0), (17, 0), (17, 30)]
    out: list[datetime] = []
    d = start
    while d <= end:
        for h, m in times:
            out.append(datetime(d.year, d.month, d.day, h, m))
        d += timedelta(days=1)
    return out


def fetch_reports_range(
    start: date,
    end: date,
    *,
    cache_path: Path | None = None,
    max_reports: int | None = None,
    prefer_cache: bool = True,
    hours: list[tuple[int, int]] | None = None,
) -> pd.DataFrame:
    """
    Pull injury reports for [start, end]. Caches consolidated parquet/csv.

    Primary path: official NBA PDFs via pdfplumber (`injury_pdf`).
    Optional fallback: `nbainjuries` (requires Java runtime).
    """
    cache_path = cache_path or (INJURY_DIR / f"reports_{start}_{end}.parquet")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if prefer_cache and (cache_path.exists() or cache_path.with_suffix(".csv").exists()):
        return _read_cache(cache_path)

    frames: list[pd.DataFrame] = []
    # Default: one strong pre-tip cycle per day (faster backfills). Pass hours= for denser.
    hours = hours or [(17, 30)]
    stamps = []
    d = start
    from datetime import timedelta

    while d <= end:
        for h, m in hours:
            stamps.append(datetime(d.year, d.month, d.day, h, m))
        d += timedelta(days=1)
    if max_reports:
        stamps = stamps[:max_reports]

    valid = 0
    use_nbainjuries = False
    injury_mod = None
    try:
        from injury_pdf import fetch_report as pdf_fetch
    except Exception:
        pdf_fetch = None

    try:
        from nbainjuries import injury as injury_mod  # optional

        use_nbainjuries = True
    except Exception:
        use_nbainjuries = False

    for i, ts in enumerate(stamps):
        df = None
        if pdf_fetch is not None:
            try:
                df = pdf_fetch(ts)
            except Exception as e:
                if i < 3:
                    print(f"  pdf fetch error {ts}: {e}")
                df = None
        if (df is None or df.empty) and use_nbainjuries and injury_mod is not None:
            try:
                if injury_mod.check_reportvalid(ts):
                    df = injury_mod.get_reportdata(ts, return_df=True)
                    if df is not None and len(df):
                        df = df.copy()
                        df["ReportTime"] = ts.isoformat()
            except Exception:
                df = None
        if df is None or len(df) == 0:
            continue
        frames.append(df)
        valid += 1
        if (i + 1) % 25 == 0:
            print(f"  scanned {i+1}/{len(stamps)} stamps, {valid} reports…")

    if not frames:
        print("WARNING: no injury reports fetched; returning empty frame")
        return pd.DataFrame()

    out = pd.concat(frames, ignore_index=True)
    _write_cache(out, cache_path)
    print(f"Cached {len(out)} rows from {valid} reports → {cache_path}")
    return out


def _read_cache(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        try:
            return pd.read_parquet(path)
        except Exception:
            pass
    csv = path.with_suffix(".csv")
    if csv.exists():
        return pd.read_csv(csv)
    if path.exists():
        return pd.read_csv(path)
    return pd.DataFrame()


def _write_cache(df: pd.DataFrame, path: Path) -> None:
    csv = path.with_suffix(".csv")
    df.to_csv(csv, index=False)
    try:
        df.to_parquet(path, index=False)
    except Exception:
        pass


def absences_from_reports(reports: pd.DataFrame) -> pd.DataFrame:
    """
    Collapse many report cycles into unique (game_date, team, player) Out+Injury rows.
    Keeps the latest report row per key (highest ReportTime).
    """
    if reports is None or len(reports) == 0:
        return pd.DataFrame(
            columns=[
                "game_date",
                "team",
                "team_abbr",
                "player",
                "player_key",
                "status",
                "reason",
                "report_time",
            ]
        )

    df = reports.copy()
    # Normalize column names from nbainjuries
    colmap = {}
    for c in df.columns:
        cl = c.lower().strip()
        if cl in ("game date", "gamedate"):
            colmap[c] = "Game Date"
        elif cl in ("team",):
            colmap[c] = "Team"
        elif cl in ("player name", "player"):
            colmap[c] = "Player Name"
        elif cl in ("current status", "status"):
            colmap[c] = "Current Status"
        elif cl in ("reason",):
            colmap[c] = "Reason"
        elif cl in ("reporttime", "report time"):
            colmap[c] = "ReportTime"
    df = df.rename(columns=colmap)

    rows = []
    for _, r in df.iterrows():
        status = r.get("Current Status")
        reason = r.get("Reason")
        if not is_out_status(str(status) if status is not None else None):
            continue
        if not is_injury_illness_reason(str(reason) if reason is not None else None):
            continue
        gd = _game_date_parse(r.get("Game Date"))
        if gd is None:
            continue
        team = str(r.get("Team") or "").strip()
        abbr = TEAM_NAME_TO_ABBR.get(team)
        if not abbr and team:
            team_l = team.lower()
            for full, ab in TEAM_NAME_TO_ABBR.items():
                full_l = full.lower()
                if team_l == full_l or team_l in full_l or full_l in team_l:
                    abbr = ab
                    break
            if not abbr:
                compact = re.sub(r"\s+", "", team)
                for full, ab in TEAM_NAME_TO_ABBR.items():
                    if re.sub(r"\s+", "", full).lower() == compact.lower():
                        abbr = ab
                        break
        player_raw = str(r.get("Player Name") or "").strip()
        if not player_raw or player_raw.lower() == "nan":
            continue
        rows.append(
            {
                "game_date": gd.isoformat(),
                "team": team,
                "team_abbr": abbr or "UNK",
                "player": injury_report_to_display(player_raw),
                "player_key": injury_to_key(player_raw),
                "status": str(status).strip(),
                "reason": str(reason).strip(),
                "report_time": str(r.get("ReportTime") or ""),
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=[
                "game_date",
                "team",
                "team_abbr",
                "player",
                "player_key",
                "status",
                "reason",
                "report_time",
            ]
        )

    out = pd.DataFrame(rows)
    out = out.sort_values("report_time")
    out = out.drop_duplicates(
        subset=["game_date", "team_abbr", "player_key"], keep="last"
    )
    return out.reset_index(drop=True)


def save_absences(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    path.with_suffix(".json").write_text(
        df.to_json(orient="records", indent=2), encoding="utf-8"
    )
