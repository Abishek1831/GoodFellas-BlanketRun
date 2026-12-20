# Blanket Run

Blanket Run is a local winter-drive volunteer coordination board that prevents two volunteers from claiming the last blanket bundle. The API is served by [AWS Chalice](https://github.com/aws/chalice) via `chalice local`, backed by SQLite.

## Problem being solved

During a cold-weather drive, two volunteers may see the same last bundle and try to claim it at the same time. Spreadsheets or chat threads let both assume they got it. Blanket Run enforces one live claim per bundle in the database and derives every stock count from the `claims` table on each `GET /board`.

## Run the app (real API)

From the project root (Python 3.11, tested):

```powershell
python -m venv .venv
.\.venv\Scripts\activate        # Windows PowerShell
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt -r requirements-dev.txt
chalice local --stage dev --port 8001 --no-autoreload
```

Then open:

```text
http://127.0.0.1:8001/
```

- If port `8001` is already in use, choose another free port number in both commands and the browser URL.
- Use `127.0.0.1`, not `localhost`, to avoid a ~2-second Windows IPv6 fallback delay per request.
- Always pass `--no-autoreload` so SQLite writes to `blanketrun.db` in the repo root do not trigger Chalice's file watcher to restart the server mid-request.

On first start, the server creates and seeds `blanketrun.db` with the `last_bundle` scenario (5 delivered, 1 available).

### Development-only mock mode

`chalicelib/index.html?mock=1` runs an in-memory mock for UI development without starting the Python server. Use the real `chalice local` server above for demos and testing.

## Where AWS fits

- The HTTP API is served by **AWS Chalice**, AWS's open-source Python framework (<https://github.com/aws/chalice>), run locally with `chalice local`.
- It runs completely on a laptop with **no AWS account** and **no credentials**.
- **SQLite** stores reservations locally (`blanketrun.db`) and owns the concurrency guarantee through a partial unique index (`one_live_claim_per_bundle ON claims(bundle_id) WHERE status IN ('reserved','delivered')`).
- This branch is **not deployed to AWS** (no AWS Lambda, API Gateway, or other cloud services are used here).

## Architecture

```text
Browser (chalicelib/index.html: board + Asha & Ravi panels)
  -> fetch JSON (same origin, API_BASE derived from location.pathname)
  -> AWS Chalice local HTTP API (app.py)
  -> Claim service (chalicelib/store.py, BEGIN IMMEDIATE write transactions)
  -> SQLite file (blanketrun.db, partial unique index on live claims)
```

There is no stored stock counter. Every write—including a `409 Conflict`—is followed by a fresh `GET /board`.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Serves `chalicelib/index.html` |
| `GET` | `/board` | Returns `counts`, `volunteers`, `bundles`, `pickup_point`, `as_of`, and `activity` |
| `POST` | `/claims` | Reserve a bundle (`201` new, `200` idempotent replay, `409` conflict, `422` bad request, `503` busy) |
| `POST` | `/claims/{claim_id}/cancel` | Cancel a reserved claim (owner only; `403` wrong volunteer, `409` invalid state) |
| `POST` | `/claims/{claim_id}/deliver` | Mark a reserved claim delivered (owner only) |
| `POST` | `/demo/reset?scenario=last_bundle` | Reset claims and reseed (`last_bundle` or `fresh`) |

## Demo steps

For an 80-second video narration and shot list, see [DEMO_SCRIPT.md](DEMO_SCRIPT.md). The recorded local demo shows the real Chalice API and is not a claim of cloud deployment.

1. Two volunteers (Asha, Ravi) see the same single available bundle (`Reset demo` gives Available `1`, Reserved `0`, Delivered `5`, Total `6`).
2. Both claim it at the same time (click **Race for Last Bundle**; both `POST /claims` requests fire in the same tick with randomized firing order and distinct `request_id`s).
3. One gets `201` (`You got it!`), the other gets `409` (`Already claimed`), and counts update to Available `0`, Reserved `1`, Delivered `5`, Total `6`.
4. The winner cancels, so the bundle is Available again (`1 / 0 / 5 / 6`).
5. The other volunteer claims the bundle and delivers it. Stock is correct at every step (`0 / 0 / 6 / 6`).

Result cards stay in fixed order (Asha left, Ravi right) regardless of firing order, and cancelled claims remain in the database and `activity` list as history.

## Tests

Run the unit, race, constraint, and lock-timeout test suite:

```powershell
pytest -q
```

Run the real concurrent HTTP race script against a running `chalice local` server (using the same port):

```powershell
python scripts/race_http.py http://127.0.0.1:8001
```

## Limitations

- **Seeded identities only** (`v_asha`, `v_ravi`); no accounts or sign-up.
- **No real authentication** or authorization beyond checking the submitted `volunteer_id` against the claim owner.
- **Local SQLite database** (`blanketrun.db`); no managed cloud database or backups.
- **Single node**, run locally with `chalice local` (not deployed to AWS).
- No maps/routing, live inventory feeds, or automatic polling.

## AI tools used

- **Planning, architecture, contract, and review:** Claude (reported in the project handoff; exact model to be confirmed by the team).
- **Backend and integration:** Antigravity (exact selected model to be confirmed by the team).
- **Frontend and initial docs:** AI assistance used by the teammate; tool and model to be confirmed by the teammate.
- **Final local verification and documentation fixes:** OpenAI Codex (GPT-6).

All code and API behavior were checked against the frozen `CONTRACT.md`, `pytest -q`, `scripts/race_http.py`, and live browser testing.
