"""Claim service backed by SQLite for Blanket Run."""

from datetime import datetime, timezone
from pathlib import Path

from chalicelib.db import StoreError, connect, get_db_path, read_txn, write_txn
from chalicelib.seed import PICKUP_POINT, VALID_SCENARIOS, apply_scenario

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def init_db(db_path=None):
    """Create the database file and schema, seeding last_bundle only if the DB is new."""
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = (not path.exists()) or (path.stat().st_size == 0)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    conn = connect(path)
    try:
        conn.executescript(schema_sql)
    finally:
        conn.close()

    if is_new:
        with write_txn(path) as conn:
            existing = conn.execute("SELECT COUNT(*) FROM bundles").fetchone()[0]
            if existing == 0:
                apply_scenario(conn, "last_bundle")


def get_board(db_path=None):
    """Return the full coordinator board snapshot from one read transaction."""
    with read_txn(db_path) as conn:
        as_of = _utc_now()

        pickup_row = conn.execute(
            "SELECT pickup_point FROM bundles ORDER BY bundle_id LIMIT 1"
        ).fetchone()
        pickup_point = pickup_row["pickup_point"] if pickup_row else PICKUP_POINT

        volunteer_rows = conn.execute(
            "SELECT volunteer_id, name FROM volunteers ORDER BY volunteer_id"
        ).fetchall()
        volunteers = [
            {"volunteer_id": row["volunteer_id"], "name": row["name"]}
            for row in volunteer_rows
        ]

        counts_row = conn.execute(
            """
            SELECT
              COALESCE(SUM(CASE WHEN c.status IS NULL THEN 1 ELSE 0 END), 0) AS available,
              COALESCE(SUM(CASE WHEN c.status = 'reserved' THEN 1 ELSE 0 END), 0) AS reserved,
              COALESCE(SUM(CASE WHEN c.status = 'delivered' THEN 1 ELSE 0 END), 0) AS delivered,
              COUNT(b.bundle_id) AS total
            FROM bundles b
            LEFT JOIN claims c
              ON c.bundle_id = b.bundle_id AND c.status IN ('reserved', 'delivered')
            """
        ).fetchone()
        counts = {
            "available": counts_row["available"],
            "reserved": counts_row["reserved"],
            "delivered": counts_row["delivered"],
            "total": counts_row["total"],
        }

        bundle_rows = conn.execute(
            """
            SELECT
              b.bundle_id,
              b.label,
              s.shelter_id,
              s.name AS shelter_name,
              c.claim_id,
              c.volunteer_id,
              c.status AS claim_status,
              c.updated_at AS claim_updated_at
            FROM bundles b
            JOIN shelters s ON s.shelter_id = b.shelter_id
            LEFT JOIN claims c
              ON c.bundle_id = b.bundle_id AND c.status IN ('reserved', 'delivered')
            ORDER BY b.bundle_id
            """
        ).fetchall()

        bundles = []
        for row in bundle_rows:
            if row["claim_id"] is None:
                state = "available"
                claim = None
            else:
                state = row["claim_status"]
                claim = {
                    "claim_id": row["claim_id"],
                    "volunteer_id": row["volunteer_id"],
                    "status": row["claim_status"],
                    "updated_at": row["claim_updated_at"],
                }
            bundles.append(
                {
                    "bundle_id": row["bundle_id"],
                    "label": row["label"],
                    "shelter": {
                        "shelter_id": row["shelter_id"],
                        "name": row["shelter_name"],
                    },
                    "state": state,
                    "claim": claim,
                }
            )

        activity_rows = conn.execute(
            """
            SELECT claim_id, bundle_id, volunteer_id, status, updated_at
            FROM claims
            ORDER BY updated_at DESC, rowid DESC
            LIMIT 20
            """
        ).fetchall()
        activity = [
            {
                "claim_id": row["claim_id"],
                "bundle_id": row["bundle_id"],
                "volunteer_id": row["volunteer_id"],
                "status": row["status"],
                "updated_at": row["updated_at"],
            }
            for row in activity_rows
        ]

        return {
            "as_of": as_of,
            "pickup_point": pickup_point,
            "counts": counts,
            "volunteers": volunteers,
            "bundles": bundles,
            "activity": activity,
        }


def reset_demo(scenario, db_path=None):
    """Delete all claims and reseed the requested demo scenario."""
    if not isinstance(scenario, str) or scenario not in VALID_SCENARIOS:
        raise StoreError(
            "BAD_REQUEST",
            f"Unknown scenario '{scenario}'. Expected one of: {', '.join(VALID_SCENARIOS)}",
            422,
        )
    with write_txn(db_path) as conn:
        apply_scenario(conn, scenario)
    return {"ok": True, "scenario": scenario}


__all__ = ["StoreError", "init_db", "get_board", "reset_demo"]
