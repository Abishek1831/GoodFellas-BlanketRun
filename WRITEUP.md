# Blanket Run

## Executive Summary

Blanket Run is a winter-drive coordination platform developed for WeMakeDevs Winter Hacks – Bharat Builds Tour. It provides community volunteers with a shared dashboard for claiming donation bundles, tracking reservations, confirming shelter deliveries, and viewing live bundle status.

The project's defining demonstration is a race for the final available bundle. Two volunteers attempt to claim the same bundle concurrently. The backend's database transaction and uniqueness constraint allow one request to return HTTP `201 Created`, while the competing request receives HTTP `409 Conflict`.

Blanket Run uses HTML, CSS, and vanilla JavaScript in the browser, AWS Chalice as a local HTTP API, and SQLite for inventory state. It does not rely on a frontend stock counter and is not deployed to AWS or another cloud platform in the current implementation.

## Problem Identified

Winter drives often coordinate volunteers through calls, spreadsheets, or messaging threads. These methods can leave ambiguity about whether a bundle is available or whether someone else has already collected it.

The especially difficult case is simultaneous demand: two volunteers can both see the final bundle and submit a claim at the same time. A server that only checks availability in application code can accept both operations in a race. The coordination view can then disagree with the real claim state.

## Proposed Solution

Blanket Run separates presentation from inventory correctness. The browser displays the latest board and sends explicit claim, cancel, and deliver operations. The backend owns the claims and writes them to SQLite inside short transactions.

The key database rule is that only one `reserved` or `delivered` claim may exist per bundle. A delivered bundle is no longer claimable, and a cancellation changes the reservation to `cancelled`, making the bundle available again. Every write is followed by a fresh `GET /board`, so the dashboard receives updated counts and bundle states from the backend.

## How Blanket Run Works

The dashboard shows the Central Community Hall pickup point, a timestamp from the board response, and four stock totals: Available, Reserved, Delivered, and Total Bundles. It also lists all bundles, their shelters, their current state, and the current volunteer for live claims.

Asha and Ravi have separate panels. Each volunteer can claim the first available bundle, cancel a reservation they hold, or confirm delivery. A cancel targets the claim ID rather than the bundle ID, and an old cancel cannot affect a newer reservation.

The project includes a manual refresh and a reset control for the `last_bundle` scenario. The reset restores five delivered bundles and one available bundle. The frontend also includes an in-memory mock API for UI testing; it is separate from the real SQLite-backed backend.

## Innovation and Uniqueness

The main innovation is demonstrating database-enforced claim correctness at the exact moment of competition. The race is visible in the interface rather than hidden inside a success message.

When Asha and Ravi race for the last bundle:

1. The frontend reads the latest `/board`.
2. It finds the first available bundle.
3. It creates a distinct request ID for each volunteer.
4. It submits both claims in parallel with `Promise.allSettled()`.
5. The backend accepts one claim with `201` and rejects the other with `409`.

The dashboard displays both actual outcomes and the resulting board state. It does not decide a winner in JavaScript or manufacture a conflict in real API mode.

## Technical Implementation

The frontend is a single self-contained `chalicelib/index.html` using HTML, CSS, JavaScript, and the Fetch API. It has no framework or external CDN dependency.

The local backend architecture is:

- AWS Chalice routes HTTP requests.
- A store layer applies claim and transition rules.
- SQLite stores shelters, volunteers, bundles, and claims.
- A partial unique index prevents duplicate live claims.
- Board counts are derived from claims during a read transaction.

The claim request uses:

```json
{"bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1"}
```

A new reservation returns `201`:

```json
{"claim": {"claim_id": "c_a41", "bundle_id": "b_006", "volunteer_id": "v_asha", "request_id": "req-7d1", "status": "reserved", "created_at": "2026-12-20T19:05:09Z", "updated_at": "2026-12-20T19:05:09Z"}}
```

A competing claim returns:

```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Already claimed"}}
```

Other relevant operations include cancel and deliver routes, both using `{"volunteer_id": "..."}`, and a local reset route for the last-bundle scenario.

## Concurrency and Race-Condition Handling

The database guarantee is implemented by a partial unique index:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS one_live_claim_per_bundle
  ON claims(bundle_id) WHERE status IN ('reserved', 'delivered');
```

Every claim write runs inside a short `BEGIN IMMEDIATE` transaction. Independent requests therefore compete inside SQLite rather than relying only on a JavaScript or Python availability check.

The sequence for a simultaneous race is:

1. Both requests reach the claim service.
2. The first transaction inserts a live reservation.
3. The second transaction reaches the same bundle.
4. SQLite's live-claim uniqueness rule prevents a second active claim.
5. The second request is mapped to `409 ALREADY_CLAIMED`.

Request IDs provide idempotency. Repeating the same request with the same bundle and volunteer returns the existing claim with `200` and `"replay": true`. Reusing the request ID for different claim inputs returns `422`. Database lock errors are handled as `503 BUSY` with a retry delay rather than misreported as stock conflicts.

## Impact and Benefits

Blanket Run makes winter-drive coordination easier to understand and more dependable by combining a clear operational dashboard with enforceable claim rules. It helps volunteers know whether a bundle is available, reserved, or delivered and prevents duplicate active reservations.

For the hackathon demonstration, it provides a visible, reproducible race rather than a silent database test. The cancel-and-reclaim flow also shows that stock can return to available when a reservation is cancelled and remain consistent through delivery.

These benefits are demonstrated locally. The project has not measured real-world adoption, delivery outcomes, or operational savings, and no such claims are made.

## Current Implementation and Limitations

The implementation currently provides the dashboard, claim/cancel/deliver interactions, board refresh, API activity log, mock mode, last-bundle reset, and parallel race interface. AWS Chalice is used for local HTTP execution and SQLite stores the live state.

The project does not include user authentication. Asha and Ravi are seeded demo identities. It is not deployed to AWS, AWS Lambda, or API Gateway. It does not contain maps, routing, live external feeds, or a production account system.

Mock mode is implemented entirely in the frontend for testing. It is not used as the authority for real backend claims and stock correctness.

## Future Scope

Possible future improvements include:

- Authenticated volunteer and shelter accounts
- Real-time notifications if a bundle is claimed or released
- Shelter-side delivery and recipient confirmation
- Historical reporting and audit views
- Expanded automation for backend and HTTP race tests
- Configurable shelters, routes, and bundle categories
- A deliberate cloud deployment only after the local SQLite architecture is replaced or extended

## Conclusion

Blanket Run demonstrates a practical winter-drive coordination problem and resolves it with a simple but strong concurrency design. The frontend provides clear volunteer workflows, while SQLite transactions and a partial unique index enforce one live claim per bundle.

The final-bundle race makes the guarantee visible: one volunteer receives `201 Created`, and the other receives `409 Conflict`. The board then reflects the winning claim rather than a frontend-calculated stock value.

## Team

**GoodFellas** — Blanket Run for WeMakeDevs Winter Hacks – Bharat Builds Tour.
