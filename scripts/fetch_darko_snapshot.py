#!/usr/bin/env python3
"""
Save a DARKO leaderboard CSV into raw/darko/YYYY-MM-DD.csv.

DARKO's Time Machine leaderboard is public HTML. This helper can:

1. Download a dated board from darko.app (`--from-web --date YYYY-MM-DD`)
2. Copy a manual CSV export (`--from-file`)
3. Otherwise print download instructions

Usage:
  python scripts/fetch_darko_snapshot.py --from-web --date 2026-04-12
  python scripts/fetch_darko_snapshot.py --from-file ~/Downloads/darko.csv
  python scripts/fetch_darko_snapshot.py --from-file ~/Downloads/darko.csv --date 2025-01-15
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from constants import DARKO_DIR
from darko import parse_darko_csv


def _extract_js_array(src: str, start: int) -> str:
    depth = 0
    in_str = False
    esc = False
    for i, ch in enumerate(src[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return src[start : i + 1]
    raise ValueError("Unclosed array in DARKO page payload")


def _js_array_to_json(txt: str):
    # Svelte payloads emit JS numbers like .019, which are not valid JSON.
    txt = re.sub(r"(?<![0-9])(-?)\.(\d)", r"\g<1>0.\2", txt)
    return json.loads(txt)


def fetch_darko_web_rows(asof: date) -> list[dict]:
    url = f"https://www.darko.app/?asof={asof.isoformat()}"
    req = urllib.request.Request(url, headers={"User-Agent": "nba-injuries/1.0"})
    with urllib.request.urlopen(req, timeout=60) as res:
        html = res.read().decode("utf-8", "replace")
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S)
    if not scripts:
        raise SystemExit(f"No script payload found at {url}")
    payload = max(scripts, key=len)
    marker = payload.find("players:{keys:")
    if marker < 0:
        raise SystemExit(f"Could not find DARKO player table at {url}")
    keys = json.loads(_extract_js_array(payload, payload.find("[", marker)))
    values_at = payload.find("values:", marker)
    values = _js_array_to_json(_extract_js_array(payload, payload.find("[", values_at)))
    if len(values) != len(keys):
        raise SystemExit("Unexpected DARKO payload shape")
    rows = [dict(zip(keys, col)) for col in zip(*values)]
    if len(rows) < 200:
        raise SystemExit(
            f"DARKO {asof} returned only {len(rows)} players; "
            "opening-night boards can be incomplete, try the next day"
        )
    nonzero = sum(1 for r in rows if r.get("dpm"))
    if nonzero < len(rows) * 0.5:
        raise SystemExit(f"DARKO {asof} DPM column looks empty ({nonzero}/{len(rows)})")
    return rows


def write_darko_csv(rows: list[dict], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Player", "Team", "DPM", "ODPM", "DDPM", "MPG", "Salary"])
        for row in rows:
            writer.writerow(
                [
                    row.get("player_name") or "",
                    row.get("team_name") or "",
                    row.get("dpm") if row.get("dpm") is not None else "",
                    row.get("o_dpm") if row.get("o_dpm") is not None else "",
                    row.get("d_dpm") if row.get("d_dpm") is not None else "",
                    row.get("x_minutes") if row.get("x_minutes") is not None else "",
                    row.get("actual_salary") if row.get("actual_salary") is not None else "",
                ]
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-file", type=Path, default=None)
    parser.add_argument("--from-web", action="store_true")
    parser.add_argument("--date", type=str, default=None, help="YYYY-MM-DD snapshot label")
    args = parser.parse_args()

    snap_date = date.fromisoformat(args.date) if args.date else date.today()
    DARKO_DIR.mkdir(parents=True, exist_ok=True)
    dest = DARKO_DIR / f"{snap_date.isoformat()}.csv"

    if args.from_web:
        rows = fetch_darko_web_rows(snap_date)
        write_darko_csv(rows, dest)
        players = parse_darko_csv(dest)
        print(f"Wrote {dest} ({len(players)} players) from darko.app as of {snap_date}")
        return

    if args.from_file:
        src = args.from_file.expanduser()
        if not src.exists():
            raise SystemExit(f"File not found: {src}")
        players = parse_darko_csv(src)
        print(f"Parsed {len(players)} players from {src}")
        shutil.copy(src, dest)
        print(f"Wrote {dest}")
        return

    print(
        "Download a dated DARKO board with:\n"
        f"   python scripts/fetch_darko_snapshot.py --from-web --date {snap_date.isoformat()}\n"
        "Or copy a manual CSV export:\n"
        "1. Open https://www.darko.app/ (Time Machine → pick date)\n"
        "2. Download the leaderboard CSV\n"
        "3. Re-run:\n"
        f"   python scripts/fetch_darko_snapshot.py --from-file <path.csv> --date {snap_date.isoformat()}\n"
    )


if __name__ == "__main__":
    main()
