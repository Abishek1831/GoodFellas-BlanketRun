# Blanket Run

Blanket Run is a winter-drive volunteer coordination platform that prevents multiple volunteers from claiming the same last available blanket bundle.

Instead of relying on informal chats or spreadsheets, Blanket Run provides Asha and Ravi with a shared dashboard where the database controls bundle reservations. Inventory counts are calculated directly from the `claims` table whenever `GET /board` is requested, ensuring that the displayed stock reflects the actual claim records.

## Where AWS Fits

We use AWS Chalice, AWS's open-source Python framework, to build and serve the backend API locally.

The application runs using:

`chalice local --stage dev --port 8001 --no-autoreload`

Open `http://127.0.0.1:8001/` to access the application.

SQLite stores reservations locally. A partial unique index named `one_live_claim_per_bundle` and `BEGIN IMMEDIATE` write transactions protect against duplicate active claims.

The current submission build runs locally and is not deployed to AWS cloud infrastructure. It does not require AWS credentials.

## Demo Steps

1. Asha and Ravi see the same final available bundle: 1 available, 0 reserved and 5 delivered.
2. Both volunteers attempt to claim it simultaneously using the Race for Last Bundle feature.
3. One receives HTTP 201 (claim successful), while the other receives HTTP 409 (already claimed).
4. The successful volunteer cancels the reservation, making the bundle available again.
5. The other volunteer claims and delivers the bundle.

The final inventory becomes 0 available, 0 reserved and 6 delivered.

## Testing

Run the automated test suite:

`pytest -q`

Run the HTTP race test against the local server:

`python scripts/race_http.py http://127.0.0.1:8001`

The test suite covers concurrent claims, database uniqueness constraints and SQLite lock-timeout handling.

## Limitations

- Uses predefined volunteer identities.
- No real user authentication.
- Local SQLite database.
- Single-node execution.
- Mock mode (`?mock=1`) is available only for frontend development.

## AI Tools Used

- Claude: Planning and review.
- Antigravity: Backend development and integration.
- AI coding assistant: Frontend development and initial documentation.
- OpenAI Codex (GPT-6): Final local verification and documentation fixes.
