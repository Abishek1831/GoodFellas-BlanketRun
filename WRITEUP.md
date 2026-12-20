# Blanket Run

Blanket Run prevents two winter-drive volunteers from claiming the last blanket bundle. Informal chats or spreadsheets let both assume a bundle is theirs. Our dashboard gives Asha and Ravi one shared board where the database—not the browser—decides who gets the bundle, and stock counts are derived from `claims` on every `GET /board`.

## Where AWS fits

The API is served by [AWS Chalice](https://github.com/aws/chalice), AWS's open-source Python framework, run locally via `chalice local --stage dev --port 8001 --no-autoreload` (open `http://127.0.0.1:8001/`; use `127.0.0.1` on Windows to avoid IPv6 delay). It runs on a laptop with no AWS account. SQLite stores reservations locally with a partial unique index (`one_live_claim_per_bundle`) and `BEGIN IMMEDIATE` write transactions. This project is not deployed to AWS.

## Demo steps

1. Two volunteers (Asha, Ravi) see the same single available bundle (`1` available, `5` delivered).
2. Both claim it at the same time via **Race for Last Bundle** (randomized firing order, distinct `request_id`s, same tick).
3. One gets `201` ("You got it"), the other gets `409` ("Already claimed"), and counts update to `0 / 1 / 5 / 6`.
4. The winner cancels, returning the bundle to Available (`1 / 0 / 5 / 6`).
5. The other volunteer claims and delivers it (`0 / 0 / 6 / 6`). Stock is correct at every step.

Verify with `pytest -q` (includes 25 two-thread races, a ten-thread race, raw SQL uniqueness, and `503 BUSY` lock timeout) and `python scripts/race_http.py http://127.0.0.1:8001`.

## Limitations & AI tools used

Limitations: seeded identities, no real auth, local SQLite, single node. A `?mock=1` mode exists only for UI development.

AI tools used: **Claude** for planning and review; **Antigravity** for backend and integration; teammate's frontend AI tool and model pending confirmation; **OpenAI Codex (GPT-6)** for final local verification and documentation fixes. Exact Claude and Antigravity models are pending team confirmation.
