<div align="center">

# Blanket Run

**A winter-drive coordinator board where the database—not the browser—decides who claims the last bundle.**

Built for **AWS Winter Hacks 2026** (WeMakeDevs × AWS Builder Center · Bharat Builds Tour, 17–20 Dec 2026) · Team **GoodFellas**

![Python 3.11](https://img.shields.io/badge/Python-3.11%20tested-3776AB?style=flat-square&logo=python&logoColor=white)
![AWS Chalice](https://img.shields.io/badge/API-AWS%20Chalice%20(local)-FF9900?style=flat-square&logo=amazonaws&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/Storage-SQLite%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Dependencies](https://img.shields.io/badge/Runtime%20Deps-chalice%20only-1f7a5a?style=flat-square)
![Tests](https://img.shields.io/badge/pytest-14%20passed-1f7a5a?style=flat-square)
![HTTP Race](https://img.shields.io/badge/HTTP%20race-5%2F5%20passed-1f7a5a?style=flat-square)

[**Quick Start**](#-quick-start) · [**The Guarantee**](#-the-guarantee) · [**Demo Script**](DEMO_SCRIPT.md) · [**API Reference**](#-api-reference) · [**Tests**](#-verification--tests) · [**Writeup**](WRITEUP.md)

<br>

<img src="docs/demo-race.png" alt="Blanket Run live dashboard at 1280x720 showing a real concurrent race: Ravi wins 201 You got it, Asha receives 409 Already claimed, counts update to 0/1/5/6, and all 6 bundle rows are visible with no scrolling" width="100%">

<sub>Live capture at 1280×720 against <code>chalice local --stage dev --port 8001 --no-autoreload</code> (real API, not mock mode).</sub>

</div>

---

## Why Blanket Run?

During a winter donation drive, shelters depend on volunteers to collect and deliver supplies. Coordinating from spreadsheets or chat threads breaks down the moment only **one bundle** remains:

- Multiple volunteers can think they claimed the same bundle.
- Stock counts drift from reality.
- Cancelled reservations stay ambiguous, or a late cancel wipes a newer volunteer's claim.

Blanket Run solves this with a single shared dashboard where **the database enforces one live claim per bundle** and every count is derived straight from the `claims` table:

- **Live inventory & shelter rollup:** Displays `Available`, `Reserved`, `Delivered`, `Total Bundles`, and per-shelter delivered/total progress from `GET /board`.
- **Two-volunteer race:** Separate panels for **Asha** and **Ravi** plus a **Race for Last Bundle** button that fires both `POST /claims` requests in the same tick with randomized firing order and distinct `request_id`s.
- **One winner, one conflict:** One request receives **`201` (`You got it!`)**, the other receives **`409` (`Already claimed`)**.
- **Safe cancellation & history:** Cancels target `claim_id` (not `bundle_id`), so a stale cancel returns `409 INVALID_STATE` without touching a newer reservation. Cancelled claims remain in the database and `activity` feed.
- **Live API activity log:** Shows the latest 30 real HTTP calls with color-coded `GET` / `POST` badges and statuses.
- **One-click demo reset:** Restores the `last_bundle` scenario (5 delivered, 1 available) cleanly.

---

## Where AWS Fits

- The HTTP API is served by **[AWS Chalice](https://github.com/aws/chalice)** (AWS's open-source Python framework) running locally via `chalice local --stage dev`.
- Everything runs **completely on a laptop** with **no AWS account** and **no credentials**.
- **SQLite** (`blanketrun.db`) stores reservations and claim history locally and enforces the uniqueness invariant.
- **This `main` branch is not deployed to AWS** — it does not run AWS Lambda, Amazon API Gateway, or Amazon DynamoDB as deployed services.

---

## Architecture

```mermaid
flowchart LR
    UI["Browser UI<br/>(chalicelib/index.html)"] -- "fetch JSON (same origin)" --> API["AWS Chalice Local API<br/>(app.py)"]
    API -- "thin validation & error mapping" --> SVC["Claim Service<br/>(chalicelib/store.py)"]
    SVC -- "BEGIN IMMEDIATE txn" --> DB[("SQLite WAL<br/>blanketrun.db<br/>one_live_claim_per_bundle")]
```

| Design choice | Why it matters |
|---|---|
| **No stock counter** | `available`, `reserved`, `delivered`, and `total` are computed in SQL from `claims` on every `GET /board`. |
| **Partial unique index** | SQLite enforces at most one live (`reserved` or `delivered`) claim per bundle—even under raw SQL. |
| **No pre-check on claim** | `claim_bundle` inserts directly inside `BEGIN IMMEDIATE` and lets the unique index decide. |
| **Idempotent `request_id`** | Retrying the same request returns `200` with `"replay": true` instead of creating a duplicate claim. |
| **Honest lock errors** | SQLite lock timeouts map to **`503 BUSY`** (`retry_after_ms: 250`), never misreported as `409 ALREADY_CLAIMED`. |
| **Zero-build UI** | Single self-contained `chalicelib/index.html` using `textContent` (no `innerHTML`, no CDN, no build step). |
| **Subpath-safe API base** | `API_BASE` is derived from `location.pathname` (empty at `/`, works under a `/api` stage prefix). |

---

## The Guarantee

Enforced directly in [chalicelib/schema.sql](chalicelib/schema.sql):

```sql
CREATE UNIQUE INDEX IF NOT EXISTS one_live_claim_per_bundle
  ON claims(bundle_id) WHERE status IN ('reserved','delivered');
```

- Cancelled claims stay in `claims` as history without blocking a new reservation.
- Every write runs inside a short `BEGIN IMMEDIATE ... COMMIT` transaction with `WAL` journaling, `foreign_keys=ON`, and `busy_timeout` (env `BLANKETRUN_BUSY_TIMEOUT_MS`, default `3000`).
- Every write in the UI—including `409 Conflict`—is followed by a fresh `GET /board`.
- `503 BUSY` responses are displayed as **`Busy, retrying`** (and retried automatically), never as `Already claimed`.

---

## Quick Start

**Prerequisites:** Python **3.11** (tested), Git, and Windows PowerShell or a POSIX shell.

### Windows (PowerShell)

```powershell
git clone https://github.com/Abishek1831/GoodFellas-BlanketRun.git
cd GoodFellas-BlanketRun
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
chalice local --stage dev --port 8001 --no-autoreload
```

### macOS / Linux

```bash
git clone https://github.com/Abishek1831/GoodFellas-BlanketRun.git
cd GoodFellas-BlanketRun
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
chalice local --stage dev --port 8001 --no-autoreload
```

Then open:

```text
http://127.0.0.1:8001/
```

> **Practical tips**
> - **Use `127.0.0.1`, not `localhost`** — avoids a ~2-second Windows IPv6 fallback delay per request.
> - **Always pass `--no-autoreload`** — prevents SQLite writes to `blanketrun.db` in the repo root from triggering Chalice's file watcher to restart mid-request.
> - If port `8001` is busy, swap it in the run command, browser URL, and race script command.

On first start, the server creates `blanketrun.db` and seeds the **`last_bundle`** scenario: `b_001`–`b_005` delivered (Northside Shelter `3/3`, Harbor Night Shelter `2/3`), `b_006` available (`1 / 0 / 5 / 6`).

<details>
<summary><b>Development-only mock mode</b></summary>

Open `chalicelib/index.html?mock=1` to preview the UI with an in-memory mock without starting Python. Always use the real `chalice local` server above for testing and demos.

</details>

---

## 80-Second Demo Flow

Full shot list and narration are in **[DEMO_SCRIPT.md](DEMO_SCRIPT.md)**. The core sequence from [CONTRACT.md](CONTRACT.md):

1. Two volunteers (**Asha**, **Ravi**) see the same single available bundle (**Reset demo** → `1 / 0 / 5 / 6`).
2. Both claim it simultaneously (click **Race for Last Bundle** — randomized firing order in the same tick, distinct `request_id`s; result cards remain Asha left, Ravi right).
3. One gets **`201` (`You got it!`)**, the other gets **`409` (`Already claimed`)**, and counts update to **`0 / 1 / 5 / 6`**.
4. The winner clicks **Cancel**, returning the bundle to Available (**`1 / 0 / 5 / 6`**).
5. The other volunteer clicks **Claim bundle**, then **Deliver** → **`0 / 0 / 6 / 6`**, Harbor Night Shelter updates from **`2/3`** to **`3/3`**.

The entire dashboard fits at **1280×720** with zero page scrolling, all six bundle rows (`b_001`–`b_006`) visible with no internal scrollbar, and the `API connected` indicator visible in the sidebar.

---

## API Reference

Frozen in [CONTRACT.md](CONTRACT.md). All routes use `cors=True`. Every error uses `{"error": {"code": "...", "message": "..."}}` (`503 BUSY` adds `"retry_after_ms": 250`).

| Method | Endpoint | Success | Errors |
|---|---|---|---|
| `GET` | `/` | `200` HTML (`chalicelib/index.html`) | — |
| `GET` | `/board` | `200` full derived board + `activity` | — |
| `POST` | `/claims` | `201` created · `200` idempotent replay | `404` `NOT_FOUND` · `409` `ALREADY_CLAIMED` · `422` `BAD_REQUEST` · `503` `BUSY` |
| `POST` | `/claims/{claim_id}/cancel` | `200` cancelled claim | `403` `WRONG_VOLUNTEER` · `404` `NOT_FOUND` · `409` `INVALID_STATE` · `422` `BAD_REQUEST` · `503` `BUSY` |
| `POST` | `/claims/{claim_id}/deliver` | `200` delivered claim | `403` `WRONG_VOLUNTEER` · `404` `NOT_FOUND` · `409` `INVALID_STATE` · `422` `BAD_REQUEST` · `503` `BUSY` |
| `POST` | `/demo/reset?scenario=last_bundle` | `200` `{"ok": true, "scenario": "..."}` | `422` `BAD_REQUEST` (unknown scenario) |

<details>
<summary><b>Example request &amp; response payloads</b></summary>

`POST /claims`
```json
{"bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1"}
```

`201 Created`
```json
{"claim": {"claim_id": "c_a41b2c3d4e", "bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1", "status": "reserved", "created_at": "2026-12-20T13:20:46Z", "updated_at": "2026-12-20T13:20:46Z"}}
```

`409 Conflict`
```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Already claimed"}}
```

`503 Service Unavailable` (lock timeout — retryable)
```json
{"error": {"code": "BUSY", "message": "Server busy, please retry", "retry_after_ms": 250}}
```

</details>

---

## Verification & Tests

Run the full store test suite (no HTTP required):

```powershell
pytest -q
```

Run the real concurrent HTTP race script against a running `chalice local` server:

```powershell
python scripts/race_http.py http://127.0.0.1:8001
```

| Check | What it proves |
|---|---|
| `test_race_two_threads_one_winner` (×25) | 2 threads released via `Barrier(2)` → strictly one `201` creator, one `409`, one live row |
| `test_race_ten_threads_one_winner` | 10 threads competing for `b_006` → 1 winner, 9 conflicts, 1 live row |
| `test_duplicate_request_id_replays` | Same `request_id` returns the same claim (`created=False`), no second row |
| `test_request_id_reuse_with_different_payload_is_422` | Prevents silent `request_id` hijacking across bundles or volunteers |
| `test_stale_cancel_cannot_release_new_reservation` | Cancels target `claim_id`; replaying an old cancel returns `409 INVALID_STATE` |
| `test_wrong_volunteer_cancel_and_deliver_403` | Only the claim owner can cancel or deliver |
| `test_delivered_bundle_cannot_be_claimed_or_cancelled` | Terminal `delivered` state cannot be claimed (`"Already delivered"`) or cancelled |
| `test_db_rejects_two_live_claims_with_raw_sql` | Raw SQL `INSERT` of a second live claim triggers `sqlite3.IntegrityError` |
| `test_lock_timeout_maps_to_busy` | `BLANKETRUN_BUSY_TIMEOUT_MS=200` under a held write lock returns `503 BUSY`, not `409` |
| `scripts/race_http.py` | End-to-end concurrent HTTP race over `chalice local`'s `ThreadedHTTPServer` (last verified run: 5/5 passed, 5/5 overlapping intervals) |

---

## Repository Structure

```text
GoodFellas-BlanketRun/
├── app.py                  # Thin AWS Chalice HTTP layer (no business logic)
├── .chalice/config.json    # Chalice app config (dev stage, api_gateway_stage: api)
├── chalicelib/
│   ├── db.py               # SQLite connections, WAL PRAGMAs, BEGIN IMMEDIATE helpers
│   ├── schema.sql          # Tables + one_live_claim_per_bundle partial unique index
│   ├── seed.py             # Fictional pickup point, shelters, volunteers, scenarios
│   ├── store.py            # All claim/cancel/deliver/board/reset business rules
│   └── index.html          # Self-contained coordinator UI (zero build step)
├── scripts/race_http.py    # Concurrent two-volunteer HTTP race verifier
├── tests/test_store.py     # 14 unit, concurrency, constraint, and lock-timeout tests
├── docs/demo-race.png      # Live 1280×720 capture used in this README
├── CONTRACT.md             # Frozen API, schema, and seed contract
├── DEMO_SCRIPT.md          # 80-second video narration and shot list
├── WRITEUP.md              # Concise hackathon submission writeup
├── requirements.txt        # Runtime dependency: chalice
└── requirements-dev.txt    # Test/script dependencies: pytest, requests
```

---

## Limitations

- **Seeded identities only** (`v_asha`, `v_ravi`); no accounts or sign-up.
- **No real authentication** beyond checking the submitted `volunteer_id` against the claim owner.
- **Local SQLite database** (`blanketrun.db`); no managed cloud database, backups, or multi-node replication.
- **Single node**, run locally with `chalice local` (not deployed to AWS).
- No maps/routing, live external inventory feeds, or automatic polling.

## Future Scope *(not in this build)*

- Cloud deployment using AWS Lambda and Amazon API Gateway.
- Managed cloud database with atomic conditional transactions (e.g., Amazon DynamoDB).
- Volunteer authentication, role management, and shelter-side delivery confirmation.
- Real-time notifications and richer coordinator reporting.

---

## AI Tools Used

- **Planning, architecture, contract, and review:** Claude.
- **Backend and integration:** Antigravity.
- **Frontend and initial docs:** The teammate used AI coding assistance; its product name was not recorded.
- **Final local verification and documentation fixes:** OpenAI Codex (GPT-6).

All code and API behavior were checked against the frozen `CONTRACT.md`, `pytest -q`, `scripts/race_http.py`, and live browser testing.

---

<div align="center">

**Team GoodFellas** · Built for **WeMakeDevs Winter Hacks – Bharat Builds Tour** (AWS Winter Hacks 2026)

</div>
