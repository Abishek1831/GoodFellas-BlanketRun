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
