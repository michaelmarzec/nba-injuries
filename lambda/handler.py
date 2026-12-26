"""
AWS Lambda entrypoint for daily injury-impact refresh.

Suggested EventBridge schedule: cron(0 12 * * ? *)  # ~07:00 America/Denver / 12:00 UTC

Environment:
  SEASON          optional, e.g. 2025-26 (default: inferred)
  DATA_BUCKET     S3 bucket for data/*.json and raw caches
  DATA_PREFIX     key prefix (default: nba-injuries/)

Deployment sketch (Zappa or container):
  - Package scripts/ + lambda/ with requirements
  - Role: s3:GetObject/PutObject on DATA_BUCKET
  - Optionally pull latest DARKO CSV from s3://…/raw/darko/ before update

This module intentionally keeps the handler thin: sync from S3 → run update_daily
logic → upload JSON artifacts.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

# Allow importing sibling scripts when packaged as a flat Lambda zip
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def handler(event, context):
    season = (event or {}).get("season") or os.environ.get("SEASON")
    bucket = os.environ.get("DATA_BUCKET")
    prefix = os.environ.get("DATA_PREFIX", "nba-injuries/").rstrip("/") + "/"

    # Local / offline path: just run update_daily against the repo checkout
    if not bucket:
        from update_daily import current_season_key, main as update_main

        if season:
            sys.argv = ["update_daily.py", "--season", season]
        else:
            sys.argv = ["update_daily.py"]
        update_main()
        return {
            "ok": True,
            "mode": "local",
            "season": season or current_season_key(),
        }

    import boto3

    from update_daily import current_season_key

    season = season or current_season_key()
    s3 = boto3.client("s3")
    work = Path(tempfile.mkdtemp(prefix="nba-injuries-"))

    # Point project paths at the temp workspace by chdir + env
    # Expecting packaged layout with scripts/constants.py ROOT = parents[1]
    # For S3 mode we download raw/ + run, then upload data/
    _sync_prefix_down(s3, bucket, prefix, work)

    # Monkeypatch roots: run from work as if it were the repo
    os.chdir(work)
    sys.path.insert(0, str(work / "scripts"))

    # Re-import constants bound to workdir — simplest: invoke CLI
    import subprocess

    cmd = [sys.executable, str(work / "scripts" / "update_daily.py"), "--season", season]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return {
            "ok": False,
            "stderr": proc.stderr[-4000:],
            "stdout": proc.stdout[-4000:],
        }

    _sync_data_up(s3, bucket, prefix, work)
    return {"ok": True, "mode": "s3", "season": season, "stdout": proc.stdout[-2000:]}


def _sync_prefix_down(s3, bucket: str, prefix: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents") or []:
            key = obj["Key"]
            rel = key[len(prefix) :]
            if not rel or rel.endswith("/"):
                continue
            local = dest / rel
            local.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, key, str(local))


def _sync_data_up(s3, bucket: str, prefix: str, work: Path) -> None:
    data = work / "data"
    if not data.exists():
        return
    for path in data.rglob("*"):
        if path.is_file():
            key = prefix + "data/" + str(path.relative_to(data))
            s3.upload_file(str(path), bucket, key)


# Zappa-style alias
def lambda_handler(event, context):
    return handler(event, context)


if __name__ == "__main__":
    print(json.dumps(handler({}, None), indent=2))
