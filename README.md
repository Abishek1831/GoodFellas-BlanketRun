# Blanket Run

Blanket Run is a local winter-drive volunteer coordination dashboard for tracking bundles from a pickup point to community shelters.

## Problem being solved

Community volunteers need a clear, accurate view of available, reserved, and delivered winter bundles. During a cold-weather drive, two volunteers may see the same bundle and attempt to claim it simultaneously. Blanket Run demonstrates that only one claim is accepted while keeping the board consistent at every step.

## Main features

- Board-derived statistics for available, reserved, delivered, and total bundles
- Separate Asha and Ravi volunteer panels
- Claim, cancel, and deliver operations
- Bundle inventory with shelter and current volunteer details
- Manual refresh and last-bundle demo reset
- Latest 30 API calls with success and error status
- Mock API mode and same-origin real API mode
- Parallel race demonstration for the last available bundle
- 503 retry handling with the same request ID

## Technology stack

- HTML5
- CSS3
- Vanilla JavaScript
- Browser Fetch API
- No frameworks, build tools, external fonts, CDNs, or internet-required assets

The backend is AWS Chalice locally and uses SQLite. This implementation does **not** claim a deployed AWS Lambda or API Gateway environment.

## Architecture

The browser loads [chalicelib/index.html](chalicelib/index.html) and calls the frozen contract over HTTP or through an in-memory mock implementation. In real mode, Chalice routes requests to backend store and database code. SQLite owns stock correctness through a partial unique index on live claims. The browser never calculates or adjusts stock counts.

```text
Browser dashboard
  -> GET /board and claim/cancel/deliver routes
  -> AWS Chalice local server
  -> Python store layer
  -> SQLite database
```

## Setup and execution

### Mock mode

Open:

```text
chalicelib/index.html?mock=1
```

The file can be opened directly from the filesystem. Mock mode is also selected automatically when the HTML is opened through `file://` without an API URL.

For an HTTP development server:

```powershell
python -m http.server 8000
```

Then open `http://localhost:8000/chalicelib/index.html?mock=1`.

### Real backend

Run the separately developed Chalice backend from the project root:

```powershell
chalice local
```

Open the dashboard through the local Chalice origin, for example:

```text
http://localhost:8000/
```

The same-origin API can also be selected directly when serving the HTML separately:

```text
http://localhost:8000/chalicelib/index.html?api=http://localhost:8001
```

Use the exact API origin that serves `/board`.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/board` | Read counts, volunteers, bundles, shelter, and claim state |
| POST | `/claims` | Claim a bundle |
| POST | `/claims/{claim_id}/cancel` | Cancel a reservation |
| POST | `/claims/{claim_id}/deliver` | Mark a reservation delivered |
| POST | `/demo/reset?scenario=last_bundle` | Reset the demonstration to one available bundle |

Claim requests contain `bundle_id`, `volunteer_id`, and `request_id`. Cancel and deliver requests contain `volunteer_id`.

## Race-condition demonstration

Select **Race for Last Bundle** to read the latest board, find the first available bundle, generate two distinct request IDs, and send both claims concurrently with `Promise.allSettled()`.

The backend or mock API determines the winner. The UI displays the actual 201 or 409 outcome for each volunteer, then refreshes `GET /board`. If no bundle is available, the UI reports that condition honestly.

## Database-enforced correctness

The contract uses a partial unique index on live claims for each bundle. A SQLite transaction protects each claim write, so concurrent claim attempts cannot both create reservations. Available, reserved, and delivered counts are derived from claims and returned by `GET /board`; the frontend does not maintain or alter stock counters.

After every write, including unsuccessful writes, the dashboard re-fetches `/board`.

## Testing instructions

1. Open mock mode.
2. Confirm reset produces five delivered bundles and one available bundle.
3. Claim the available bundle as Asha or Ravi.
4. Cancel the reserved claim and confirm it becomes available.
5. Reclaim and deliver it, then confirm it becomes delivered.
6. Run the race after resetting the demo.
7. Confirm one volunteer receives 201 and the other receives 409.
8. Reload or refresh and verify the board state.
9. Test real mode with Chalice local when the backend is available.

For real HTTP race testing, use the project backend test or race script if supplied.

## Limitations

- The demo identities are seeded; no authentication or account system is included.
- It is designed for local Chalice and SQLite use.
- It does not provide cloud deployment, routing maps, live feeds, or external integrations.
- Automatic polling is intentionally not used.
- Offline operation is supported only through mock mode or a locally running API.

## AI tools disclosure

The frontend structure and documentation were developed with AI-assisted coding in a VS Code Copilot SDK environment. Contract-defined API behavior and the final implementation were reviewed against `CONTRACT.md`.
