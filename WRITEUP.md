# Blanket Run

Blanket Run addresses a practical winter-drive problem: community volunteers must know exactly which bundles are available, reserved, and delivered. A spreadsheet or informal message thread can leave two volunteers claiming the same bundle or an old message suggesting false availability. Our proposed solution is a clear coordination board with volunteer-specific claim controls and immediate inventory refreshes.

Volunteers Asha and Ravi work from a shared dashboard that shows the pickup point and the state of every bundle. Each volunteer can claim an available bundle, cancel only their own reservation, or confirm delivery. Cancelled claims remain in history but release the bundle for a later volunteer. The inventory table displays the bundle label, ID, shelter, state, and current volunteer, making coordination visible to everyone.

The central demo is a race for the final available bundle. Blanket Run reads the latest board, selects the first available bundle, creates two unique request IDs, and sends one claim for Asha and one for Ravi concurrently. `Promise.allSettled()` records both real outcomes, so one volunteer receives 201 while the other receives 409 because the bundle is already claimed. The UI does not choose or simulate the winner.

Stock correctness is not maintained by JavaScript counters. Every operation re-fetches `GET /board`, and the displayed counts come directly from that response. Backend SQLite claims determine state, while a partial unique index allows only one reserved or delivered claim per bundle. Short write transactions and database locking protect simultaneous actions. A successful or unsuccessful claim therefore cannot leave the dashboard with invented inventory totals.

The interface is built with self-contained HTML, CSS, and vanilla JavaScript. It supports an in-memory mock, direct `file://` development, and same-origin calls to AWS Chalice running locally. It does not claim cloud deployment to AWS Lambda or API Gateway.

Demo highlights include reset to the last-bundle scenario, live cancel and delivery transitions, replay-safe request IDs, visible 409 conflicts, and retryable 503 Busy responses. Future improvements could include authenticated volunteer accounts, shelter-side delivery confirmation, richer operational reporting, and a managed deployment. AI-assisted development was used for frontend and documentation work, with final behavior guided by `CONTRACT.md`.
