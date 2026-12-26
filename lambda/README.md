# Daily updater (AWS Lambda)

## What runs

`handler.lambda_handler` → `scripts/update_daily.py` for the current (or configured) season.

## Schedule

EventBridge example (12:00 UTC daily during the season):

```
cron(0 12 * * ? *)
```

## Env

| Variable | Required | Description |
|----------|----------|-------------|
| `DATA_BUCKET` | for S3 mode | Bucket holding `raw/` + `data/` |
| `DATA_PREFIX` | no | Key prefix, default `nba-injuries/` |
| `SEASON` | no | Force season id, e.g. `2025-26` |

Without `DATA_BUCKET`, the handler runs against the local checkout (useful for smoke tests).

## DARKO snapshots

The update job fetches today's DARKO Time Machine board from darko.app and writes `raw/darko/YYYY-MM-DD.csv`. You can still drop a manual CSV if that fetch fails.

## Zappa sketch

```bash
pip install zappa boto3 -r requirements.txt
# zappa_settings.json → lambda_handler, keep_warm false, events cron above
zappa deploy prod
```

Or package a container image with `scripts/` + `lambda/handler.py` as `CMD`.
