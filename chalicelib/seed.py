"""Seed data and demo scenarios matching CONTRACT.md section 7."""

from chalicelib.db import StoreError

PICKUP_POINT = "Central Community Hall"

SHELTERS = (
    ("s_north", "Northside Shelter"),
    ("s_harbor", "Harbor Night Shelter"),
)

VOLUNTEERS = (
    ("v_asha", "Asha"),
    ("v_ravi", "Ravi"),
)

BUNDLES = (
    ("b_001", "Winter bundle 1", "s_north", PICKUP_POINT),
    ("b_002", "Winter bundle 2", "s_north", PICKUP_POINT),
    ("b_003", "Winter bundle 3", "s_north", PICKUP_POINT),
    ("b_004", "Winter bundle 4", "s_harbor", PICKUP_POINT),
    ("b_005", "Winter bundle 5", "s_harbor", PICKUP_POINT),
    ("b_006", "Winter bundle 6", "s_harbor", PICKUP_POINT),
)

VALID_SCENARIOS = ("last_bundle", "fresh")

# Earlier than live demo UTC timestamps (18:00 IST = 12:30 UTC) so new claims sort first in activity.
SEED_TIMESTAMP = "2026-12-20T12:00:00Z"

LAST_BUNDLE_CLAIMS = (
    ("c_seed_001", "b_001", "v_asha", "seed-001", "delivered", SEED_TIMESTAMP, SEED_TIMESTAMP),
    ("c_seed_002", "b_002", "v_ravi", "seed-002", "delivered", SEED_TIMESTAMP, SEED_TIMESTAMP),
    ("c_seed_003", "b_003", "v_asha", "seed-003", "delivered", SEED_TIMESTAMP, SEED_TIMESTAMP),
    ("c_seed_004", "b_004", "v_ravi", "seed-004", "delivered", SEED_TIMESTAMP, SEED_TIMESTAMP),
    ("c_seed_005", "b_005", "v_asha", "seed-005", "delivered", SEED_TIMESTAMP, SEED_TIMESTAMP),
)


def seed_base(conn):
    """Insert static pickup point, shelters, volunteers, and bundles."""
    conn.executemany(
        "INSERT OR IGNORE INTO shelters (shelter_id, name) VALUES (?, ?)",
        SHELTERS,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO volunteers (volunteer_id, name) VALUES (?, ?)",
        VOLUNTEERS,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO bundles (bundle_id, label, shelter_id, pickup_point) "
        "VALUES (?, ?, ?, ?)",
        BUNDLES,
    )


def apply_scenario(conn, scenario):
    """Clear claims and reseed the requested demo scenario within the caller's transaction."""
    if not isinstance(scenario, str) or scenario not in VALID_SCENARIOS:
        raise StoreError(
            "BAD_REQUEST",
            f"Unknown scenario '{scenario}'. Expected one of: {', '.join(VALID_SCENARIOS)}",
            422,
        )

    seed_base(conn)
    conn.execute("DELETE FROM claims")

    if scenario == "last_bundle":
        conn.executemany(
            "INSERT INTO claims "
            "(claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            LAST_BUNDLE_CLAIMS,
        )
