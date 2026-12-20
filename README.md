# Blanket Run

**Blanket Run** is a winter-drive volunteer coordination platform for tracking donation bundles from pickup to shelter delivery.

Built for **WeMakeDevs Winter Hacks – Bharat Builds Tour**, the project gives volunteers Asha and Ravi a shared dashboard for available, reserved, and delivered bundles. Its primary demonstration is a simultaneous claim of the final available bundle, with the backend protecting inventory correctness.

> Blanket Run currently runs locally with AWS Chalice and SQLite. It is not deployed to AWS Lambda or API Gateway.

## Problem Statement

Community winter drives need to coordinate limited bundles across volunteers and shelters. Informal calls or shared messages can allow two people to reserve the same bundle, and an out-of-date dashboard can show incorrect stock.

Blanket Run provides a single operational view and makes claim, cancellation, and delivery actions explicit. Most importantly, it handles simultaneous claims so that only one active reservation can exist for a bundle.

## Proposed Solution

Blanket Run combines a browser dashboard with a Chalice HTTP API and an SQLite claims database.

- Available, reserved, and delivered quantities are returned by `GET /board`.
- Asha and Ravi have separate volunteer panels.
- Claims are recorded in the database rather than represented by frontend stock counters.
- A partial unique index prevents two live claims for the same bundle.
- Write transactions keep claim transitions consistent.
- The dashboard refreshes the board after every write, including conflicts.

## Key Features

- Responsive winter-themed operations dashboard
- Board-derived Available, Reserved, Delivered, and Total Bundles statistics
- Volunteer panels for Asha and Ravi using IDs returned by `/board`
- Bundle claiming, reservation cancellation, and delivery confirmation
- Bundle inventory showing label, ID, shelter, state, and current volunteer
- Manual refresh and last-bundle demo reset
- API activity log limited to the latest 30 calls
- Count consistency warning if the board values do not add up
- In-memory frontend mock mode for offline UI testing
- Same-origin real API integration with optional `api` URL override
- HTTP 503 busy handling with retries using the original request ID

## Last-Bundle Race

The primary demo is the race for `b_006`, the final available seed bundle.

1. The user selects **Race for Last Bundle**.
2. The frontend reads the latest board and finds the first available bundle.
3. It creates one unique request ID for Asha and one for Ravi.
4. It sends both `POST /claims` requests concurrently using `Promise.allSettled()`.
5. The backend processes the requests independently.
6. One claim receives `201` with **You got it**.
7. The competing claim receives `409` with **Already claimed**.
8. The frontend shows both actual outcomes and refreshes `GET /board`.

The frontend does not choose a winner and does not simulate race results in real API mode.

## Technical Architecture

```text
Browser
  HTML, CSS, and vanilla JavaScript
  Fetch API
        |
        | JSON HTTP requests
        v
AWS Chalice local API
  app.py: route parsing and StoreError mapping
        |
        v
Claim service
  store.py: business rules and transactions
        |
        v
SQLite database
  blanketrun.db
  partial unique index on live claims
```

### Frontend

The complete application is contained in `chalicelib/index.html`. It uses HTML5, CSS3, vanilla JavaScript, and the Fetch API. It has no framework, build step, external CDN, font, or image dependency.

Counts and bundle states are displayed from `GET /board` responses. The frontend also checks that:

```text
available + reserved + delivered == total
```

and shows a warning if that condition is not met.

### Backend

The production/demo API is intended to run through AWS Chalice locally. The backend store layer uses short SQLite write transactions and a partial unique index:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS one_live_claim_per_bundle
  ON claims(bundle_id) WHERE status IN ('reserved', 'delivered');
```

SQLite therefore provides the real concurrency guarantee. The frontend does not maintain a stock counter.

### Board and State Derivation

- `available`: no live claim with `reserved` or `delivered` status
- `reserved`: a current claim has `reserved` status
- `delivered`: a current claim has `delivered` status
- Cancellation changes a reserved claim to `cancelled`, making the bundle available again
- Delivery changes a reserved claim to `delivered`
- Cancel and deliver operations target the claim ID, preventing stale cancellations from affecting later reservations

## Project Directory Structure

The current repository branch contains the following relevant files:

```text
.
|-- CONTRACT.md
|-- README.md
|-- WRITEUP.md
|-- chalicelib/
|   `-- index.html
`-- .gitignore
```

The frozen contract defines additional backend files in the project architecture:

```text
app.py
requirements.txt
requirements-dev.txt
.chalice/config.json
chalicelib/
|-- __init__.py
|-- db.py
|-- schema.sql
|-- seed.py
`-- store.py
tests/
scripts/race_http.py
```

Those backend files are maintained separately and are not part of this frontend documentation task.

## API Endpoints

All data responses are JSON. Error responses use:

```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Already claimed"}}
```

| Method | Endpoint | Purpose | Important responses |
|---|---|---|---|
| `GET` | `/` | Serves `chalicelib/index.html` through Chalice | `200` HTML |
| `GET` | `/board` | Returns pickup point, counts, volunteers, bundles, claims, and as-of timestamp | `200` |
| `POST` | `/claims` | Attempts a bundle claim | `201` new claim, `200` replay, `409` already claimed, `422` bad request, `503` busy |
| `POST` | `/claims/{claim_id}/cancel` | Cancels a reserved claim | `200`, `403`, `404`, `409`, `422`, `503` |
| `POST` | `/claims/{claim_id}/deliver` | Marks a reserved claim delivered | `200`, `403`, `404`, `409`, `422`, `503` |
| `POST` | `/demo/reset?scenario=last_bundle` | Resets the demo to five delivered and one available bundle | `200`, `422` |

### Claim Request

```json
{
  "bundle_id": "b_006",
  "volunteer_id": "v_asha",
  "request_id": "req-7d1"
}
```

New reservation:

```json
{
  "claim": {
    "claim_id": "c_a41",
    "bundle_id": "b_006",
    "volunteer_id": "v_asha",
    "request_id": "req-7d1",
    "status": "reserved",
    "created_at": "2026-12-20T19:05:09Z",
    "updated_at": "2026-12-20T19:05:09Z"
  }
}
```

An exact replay with the same bundle and volunteer returns `200` and includes `"replay": true`. Reusing a request ID with a different bundle or volunteer returns `422`.

### Cancel and Deliver Request

```json
{"volunteer_id": "v_asha"}
```

## Prerequisites

For mock frontend mode, no backend dependency is required.

For real local API integration:

- Python available in the environment
- AWS Chalice installed with the backend requirements
- SQLite, provided by the Python standard library
- The backend files and seed data from the project contract
- Modern browser support for Fetch, `Promise.allSettled()`, and `crypto.randomUUID()` when available

Mock mode has no framework or package installation requirement.

## Run Locally

### 1. Open the frontend mock

From the project root, start a local static server:

```powershell
python -m http.server 8000
```

Then open:

```text
http://localhost:8000/chalicelib/index.html?mock=1
```

Mock mode can also be used by opening the HTML directly through `file://`:

```text
chalicelib/index.html
```

The frontend selects mock mode automatically when a `file://` URL has no `api` parameter.

Mock mode is an in-browser testing implementation. It does not replace the SQLite/Chalice production-demo backend.

### 2. Run the real local backend

From the project root, where the Chalice backend files are available:

```powershell
chalice local
```

The contract's default local access is the Chalice origin:

```text
http://localhost:8000/
```

This serves `chalicelib/index.html` from `GET /` and uses the same-origin `/board` and claim routes.

To keep the HTML served separately, use the frontend's `api` query parameter:

```text
http://localhost:8000/chalicelib/index.html?api=http://localhost:8001
```

Replace the API origin with the address that serves `/board`.

## Testing Instructions

### Frontend Mock Tests

1. Open `?mock=1`.
2. Confirm the seed board shows 1 available, 0 reserved, 5 delivered, and 6 total.
3. Select **Reset demo** and confirm the last-bundle scenario.
4. Claim `b_006` as Asha or Ravi.
5. Confirm the bundle changes to reserved and the reserved volunteer can cancel or deliver it.
6. Cancel a reserved claim and confirm it becomes available.
7. Reclaim the bundle and deliver it.
8. Confirm delivered bundles can no longer be claimed or cancelled.
9. Run **Race for Last Bundle**.
10. Verify one actual outcome is `201` and the competing outcome is `409`.
11. Confirm the board is refreshed after each write.

### Backend and HTTP Tests

When the backend is available, verify:

- Two independent claims for `b_006` produce exactly one `201` and one `409`.
- Reusing the same request ID returns `200` replay without creating another row.
- A stale cancel returns `409 INVALID_STATE` after another volunteer reclaims.
- Wrong-volunteer cancel or deliver returns `403 WRONG_VOLUNTEER`.
- Cancel makes a bundle available.
- Delivery changes a reservation to delivered.
- A lock timeout returns `503 BUSY`, never `409`.
- Counts add up to the total in every board response.
- `scripts/race_http.py` or equivalent HTTP tests reproduce the real race.

## Seed Data

The initial and last-bundle demo scenario uses:

- Pickup point: `Central Community Hall`
- Volunteers: `v_asha` / Asha and `v_ravi` / Ravi
- Shelters: `s_north` / Northside Shelter and `s_harbor` / Harbor Night Shelter
- Bundles: `b_001` through `b_006`
- Last-bundle result: `b_001` through `b_005` delivered, `b_006` available

## Team

**GoodFellas**

Blanket Run is organized as a frontend and backend split. The frontend owns the dashboard in `chalicelib/index.html`; the backend owns the Chalice routes, store logic, SQLite schema, and seed data.

## Limitations

- The demo uses seeded identities and has no authentication or account system.
- The mock API is a frontend testing feature, not the concurrency authority.
- AWS Chalice is used locally; no cloud deployment is included.
- The project does not include maps, routing, live feeds, or external integrations.
- The board supports manual refresh and does not automatically poll.

## Future Improvements

- Optional authentication for real volunteer accounts
- Shelter-side confirmation and recipient tracking
- Expanded operational reports and historical analytics
- Better filtering and search for bundle inventory
- Automated local and HTTP integration test scripts
- Containerized or managed deployment if the project is intentionally extended beyond its local hackathon scope
