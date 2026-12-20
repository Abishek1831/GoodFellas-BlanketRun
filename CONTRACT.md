# Blanket Run: Shared Contract (FROZEN at 6:15 PM IST)

This file is the single source of truth for both teammates and both Antigravity agents.
Do not rename routes, fields, status codes, error codes or seed IDs without telling the other person.

## 1. What we are building

A winter-drive coordinator board that shows what is still available, who is collecting it, and what reached the shelter.

The one moment the demo must make unmistakable:

1. Two volunteers (Asha, Ravi) see the same single available bundle.
2. Both claim it at the same time.
3. One gets `201` ("You got it"), the other gets `409` ("Already claimed").
4. The winner cancels, so the bundle is Available again.
5. The other volunteer claims it and delivers it. Stock is correct at every step.

Stock correctness is proven by the database, not by the UI.

## 2. Architecture

```
Browser (chalicelib/index.html: board + two volunteer panels)
    | fetch JSON (same origin)
    v
AWS Chalice local HTTP API (app.py)     thin: parse, validate shape, map StoreError to HTTP
    v
chalicelib/store.py (claim service)     all business rules, one short write transaction per request
    v
SQLite file (blanketrun.db)             owns the guarantee via a partial unique index
```

Design rules:

- There is NO stock counter. Available / Reserved / Delivered are computed from the `claims` table on every `GET /board`.
- The database enforces correctness. Python checks only produce friendly errors; the unique index is the real lock.
- `app.py` contains no business logic, so `store.py` can be tested without HTTP.
- The UI never computes counts locally. After EVERY write (including a 409) it re-reads `GET /board`.
- No cloud deployment. Everything runs locally with `chalice local`.

### Repo layout and ownership

```
blanket-run/
  app.py                      Jai
  requirements.txt            Jai   (chalice)
  requirements-dev.txt        Jai   (pytest, requests)
  .chalice/config.json        Jai
  CONTRACT.md                 shared, frozen
  chalicelib/
    __init__.py               Jai
    db.py                     Jai   (connection + transactions)
    schema.sql                Jai
    seed.py                   Jai
    store.py                  Jai
    index.html                Teammate
  tests/                      Jai
  scripts/race_http.py        Jai
  README.md                   Teammate
  WRITEUP.md                  Teammate
```

Branches: `backend` (Jai), `frontend` (Teammate). The file sets do not overlap, so merges are clean. Jai owns the final integration merge.

## 3. Domain rules

A bundle is the unit you claim. A bundle's state is derived from its claims:

| Derived state | Meaning |
|---|---|
| available | no claim with status `reserved` or `delivered` |
| reserved | has a claim with status `reserved` |
| delivered | has a claim with status `delivered` |

Transitions:

- `claim`: available -> reserved
- `cancel`: reserved -> available (claim becomes `cancelled`, kept as history)
- `deliver`: reserved -> delivered
- A delivered bundle cannot be claimed or cancelled.
- Only the volunteer who holds the claim can cancel or deliver it.
- Cancels and delivers target the CLAIM ID, so a stale cancel can never release a newer volunteer's reservation.

## 4. Data model (schema.sql)

```sql
CREATE TABLE IF NOT EXISTS shelters (
  shelter_id TEXT PRIMARY KEY,
  name       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS volunteers (
  volunteer_id TEXT PRIMARY KEY,
  name         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bundles (
  bundle_id    TEXT PRIMARY KEY,
  label        TEXT NOT NULL,
  shelter_id   TEXT NOT NULL REFERENCES shelters(shelter_id),
  pickup_point TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claims (
  claim_id     TEXT PRIMARY KEY,                 -- "c_" + 10 hex chars
  bundle_id    TEXT NOT NULL REFERENCES bundles(bundle_id),
  volunteer_id TEXT NOT NULL REFERENCES volunteers(volunteer_id),
  request_id   TEXT NOT NULL UNIQUE,             -- idempotency key
  status       TEXT NOT NULL CHECK (status IN ('reserved','cancelled','delivered')),
  created_at   TEXT NOT NULL,                    -- ISO 8601 UTC, e.g. 2026-12-20T19:05:11Z
  updated_at   TEXT NOT NULL
);

-- THE guarantee: at most one live claim per bundle
CREATE UNIQUE INDEX IF NOT EXISTS one_live_claim_per_bundle
  ON claims(bundle_id) WHERE status IN ('reserved','delivered');
```

## 5. Connection and transaction rules

- One new SQLite connection per request/call. Never share a connection across threads.
- `sqlite3.connect(path, timeout=3.0, isolation_level=None)`; env `BLANKETRUN_BUSY_TIMEOUT_MS` (default 3000) overrides the timeout.
- PRAGMAs on every connection: `journal_mode=WAL`, `busy_timeout=<ms>`, `foreign_keys=ON`.
- Every write runs inside `BEGIN IMMEDIATE ... COMMIT` (short, no network or sleeps inside).
- `GET /board` runs its queries inside one read transaction so counts and bundles come from the same snapshot.
- "database is locked" / "busy" after the timeout maps to `503 BUSY` (retryable). It is NEVER reported as a stock conflict.
- DB path: env `BLANKETRUN_DB`, default `blanketrun.db` in the project root. The file is created and seeded on first start if missing.

## 6. API (frozen)

All responses are JSON except `GET /`. Every error uses this shape:

```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Already claimed"}}
```

`503 BUSY` additionally includes `"retry_after_ms": 250` inside `error`.

| Call | Success | Errors |
|---|---|---|
| `GET /` | 200 HTML (serves `chalicelib/index.html`) | none |
| `GET /board` | 200 | none |
| `POST /claims` body `{bundle_id, volunteer_id, request_id}` | 201 new claim, 200 replay | 404 `NOT_FOUND`, 409 `ALREADY_CLAIMED`, 422 `BAD_REQUEST`, 503 `BUSY` |
| `POST /claims/{claim_id}/cancel` body `{volunteer_id}` | 200 | 403 `WRONG_VOLUNTEER`, 404 `NOT_FOUND`, 409 `INVALID_STATE`, 422 `BAD_REQUEST`, 503 `BUSY` |
| `POST /claims/{claim_id}/deliver` body `{volunteer_id}` | 200 | 403 `WRONG_VOLUNTEER`, 404 `NOT_FOUND`, 409 `INVALID_STATE`, 422 `BAD_REQUEST`, 503 `BUSY` |
| `POST /demo/reset?scenario=last_bundle` (dev only) | 200 | 422 `BAD_REQUEST` for unknown scenario |

All routes use `cors=True` so the HTML file can also be opened separately during development.

### GET /board (200)

```json
{
  "as_of": "2026-12-20T19:05:11Z",
  "pickup_point": "Central Community Hall",
  "counts": {"available": 1, "reserved": 0, "delivered": 5, "total": 6},
  "volunteers": [
    {"volunteer_id": "v_asha", "name": "Asha"},
    {"volunteer_id": "v_ravi", "name": "Ravi"}
  ],
  "bundles": [
    {
      "bundle_id": "b_001",
      "label": "Winter bundle 1",
      "shelter": {"shelter_id": "s_north", "name": "Northside Shelter"},
      "state": "delivered",
      "claim": {
        "claim_id": "c_seed_001",
        "volunteer_id": "v_asha",
        "status": "delivered",
        "updated_at": "2026-12-20T18:00:00Z"
      }
    },
    {
      "bundle_id": "b_006",
      "label": "Winter bundle 6",
      "shelter": {"shelter_id": "s_harbor", "name": "Harbor Night Shelter"},
      "state": "available",
      "claim": null
    }
  ],
  "activity": [
    {"claim_id": "c_a41", "bundle_id": "b_006", "volunteer_id": "v_asha", "status": "cancelled", "updated_at": "2026-12-20T19:05:09Z"}
  ]
}
```

Notes:

- `bundles` are sorted by `bundle_id`.
- `bundle.claim` is the CURRENT live claim (status `reserved` or `delivered`) or `null`. Cancelled claims never appear there.
- `state` is one of `available | reserved | delivered`.
- `counts.available + reserved + delivered == total` always.
- `activity` is the 20 most recently updated claims of any status (newest first), so cancelled history is visible. It is additive; the frontend may ignore it.

### POST /claims

Request:

```json
{"bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1"}
```

201 (new reservation):

```json
{"claim": {"claim_id": "c_a41", "bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1", "status": "reserved", "created_at": "2026-12-20T19:05:09Z", "updated_at": "2026-12-20T19:05:09Z"}}
```

200 (same `request_id` retried with same bundle and volunteer; existing claim returned, no second row):

```json
{"claim": {"...same claim object..."}, "replay": true}
```

409 (someone else already holds it):

```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Already claimed"}}
```

The message is `"Already claimed"` when the live claim is reserved and `"Already delivered"` when it is delivered. The code is `ALREADY_CLAIMED` in both cases.

422 is returned for missing or empty fields, non-JSON bodies, or a `request_id` reused with a different bundle or volunteer.

### POST /claims/{claim_id}/cancel and /deliver

Request: `{"volunteer_id": "v_asha"}`

200: `{"claim": {... "status": "cancelled" | "delivered" ...}}`

Check order: body valid (422) -> claim exists (404) -> volunteer matches (403 `WRONG_VOLUNTEER`) -> claim status is `reserved` (409 `INVALID_STATE`, message like `"Claim is already cancelled"`).

### POST /demo/reset?scenario=last_bundle

Deletes all claims and reseeds in one transaction. Returns 200 `{"ok": true, "scenario": "last_bundle"}`.

## 7. Seed data (fictional)

- Pickup point: `Central Community Hall`
- Shelters: `s_north` "Northside Shelter", `s_harbor` "Harbor Night Shelter"
- Volunteers: `v_asha` "Asha", `v_ravi` "Ravi"
- Bundles: `b_001`..`b_006`, label `Winter bundle N`. `b_001`-`b_003` go to `s_north`, `b_004`-`b_006` go to `s_harbor`. `pickup_point` is the pickup point above.

Scenarios for `/demo/reset`:

| scenario | result |
|---|---|
| `last_bundle` | `b_001`..`b_005` delivered (alternating `v_asha`, `v_ravi`, `v_asha`, `v_ravi`, `v_asha`; claim ids `c_seed_001`..`c_seed_005`; request ids `seed-001`..`seed-005`), `b_006` available. Counts: available 1, reserved 0, delivered 5, total 6. |
| `fresh` | all six bundles available |

The first start of the server loads the `last_bundle` scenario.

## 8. Definition of done

Backend:

1. Two independent requests (separate connections or HTTP calls) for `b_006` produce exactly one 201, one 409 and one `reserved` row.
2. Duplicate `request_id` returns the same claim (200) and creates no second row.
3. Stale cancel: A cancels, B reclaims, A's old cancel replayed returns 409 `INVALID_STATE` and B's reservation survives.
4. Wrong volunteer gets 403.
5. A delivered bundle cannot be claimed or cancelled.
6. After cancel the bundle is `available` again.
7. Counts always sum to total.
8. The database rejects two live claims for one bundle even with raw SQL (the unique index works on its own).
9. A lock timeout returns 503 `BUSY`, not 409.
10. The same race also passes over real HTTP against `chalice local`.

Frontend:

1. Works against the mock (`?mock=1`) and the real API without code changes.
2. "Race for last bundle" sends two real parallel requests and shows both outcomes. Nothing is predetermined.
3. Counts always come from `GET /board`.
4. Cancel, reclaim and deliver work from the volunteer panels.
5. 503 shows "Busy, retrying", never "Already claimed".

## 9. Non-goals (cut from tonight)

Maps/routing, AI features, live stock feeds, accounts or real authentication (demo uses seeded identities), cloud deployment.

If time runs short: cut styling and extras, never the database guarantee, the race test, the 409 message, or the visible counts after every write.
