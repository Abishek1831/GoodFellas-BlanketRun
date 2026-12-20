# Blanket Run demo narration (about 80 seconds)

Record the local `main` build at 1280×720 and 100% browser zoom. The video must show the actual Chalice process, the real API dashboard, and the outcomes produced by the requests. Do not describe the separate DynamoDB branch as deployed.

| Time | On screen | Narration |
|---|---|---|
| 0–9 s | `chalice local --stage dev --port 8001 --no-autoreload` and its listening address | “This is Blanket Run, a winter drive board powered by AWS Chalice. This demo runs Chalice locally with SQLite.” |
| 9–19 s | Dashboard with one available, five delivered; shelter strip | “Five bundles have reached shelters. One remains at the collection point, and Asha and Ravi can both see it.” |
| 19–33 s | Click Reset demo, then Race for Last Bundle; hold the result cards | “The race sends two parallel claim requests for the same last bundle. The database gives one volunteer 201, ‘You got it,’ and the other 409, ‘Already claimed.’” |
| 33–43 s | Counts: 0 available, 1 reserved, 5 delivered | “Every stock count is read again from the database. There is no separate stock counter to go stale.” |
| 43–55 s | Winner clicks Cancel; counts return to 1 available | “The winner cancels, returning the bundle to available.” |
| 55–66 s | Loser clicks Claim bundle, then Deliver | “The other volunteer claims that same bundle and delivers it.” |
| 66–80 s | Counts: 0 available, 0 reserved, 6 delivered; Harbor Night Shelter 3/3; repo link | “All six bundles are delivered, including all three for Harbor Night Shelter. The public repo includes the Chalice API, concurrency tests, and local run steps.” |

Submission: upload the final video to YouTube as public or unlisted; verify it opens signed out. Submit the video, public repository, and `WRITEUP.md` before the deadline. Confirm both teammates are checked in.
