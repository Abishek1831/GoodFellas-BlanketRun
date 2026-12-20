# Blanket Run — Local vs. AWS Deployment Notes

This API is served by AWS Chalice (with two storage backends sharing the exact same routes, JSON shapes, status codes, and error codes defined in `CONTRACT.md`).

## Modes

- **Local (SQLite, default):** `chalice local --stage dev --port 8001 --no-autoreload`
  - Uses stage `dev` from `.chalice/config.json` (no `BLANKETRUN_BACKEND` set, so `app.py` defaults to `sqlite` with `blanketrun.db`).
  - Pass `--no-autoreload` so SQLite writes to `blanketrun.db` do not trigger Chalice's file watcher to restart the server mid-request.
- **Cloud (DynamoDB):** `chalice deploy --stage aws`
  - Uses stage `aws` from `.chalice/config.json` (`autogen_policy: false`, `BLANKETRUN_BACKEND=dynamodb`, `BLANKETRUN_TABLE=blanket-run`, `BLANKETRUN_DEMO=1`).
  - Uses the least-privilege IAM policy in `.chalice/policy-aws.json`.

## Manual steps before deploying `--stage aws`

1. Replace `REPLACE_WITH_ACCOUNT_ID` in `.chalice/policy-aws.json` with your AWS account ID (and adjust the region or table name if you override `AWS_REGION` or `BLANKETRUN_TABLE`).
2. Provision and seed the DynamoDB table once:
   ```powershell
   $env:BLANKETRUN_TABLE = 'blanket-run'
   $env:AWS_REGION = 'ap-south-1'
   .\.venv\Scripts\python.exe scripts/create_table.py
   ```
3. Build locally without deploying (optional sanity check):
   ```powershell
   .\.venv\Scripts\chalice.exe package --stage aws ./out_pkg
   ```
4. Deploy when ready:
   ```powershell
   .\.venv\Scripts\chalice.exe deploy --stage aws
   ```

> **Note:** `BLANKETRUN_DEMO=1` is enabled on stage `aws` so `POST /demo/reset` works for the hackathon demo. Remove or set it to `0` if you want to disable resets.
