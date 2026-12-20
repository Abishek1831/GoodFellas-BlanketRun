"""Claim service backed by SQLite for Blanket Run."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from uuid import uuid4

from chalicelib.db import StoreError, connect, get_db_path, read_txn, write_txn
from chalicelib.seed import PICKUP_POINT, VALID_SCENARIOS, apply_scenario

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
MAX_ID_LENGTH = 64


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_id(value, field_name):
    if not isinstance(value, str) or value.strip() == "" or len(value) > MAX_ID_LENGTH:
        raise StoreError(
            "BAD_REQUEST",
            f"{field_name} must be a non-empty string of at most {MAX_ID_LENGTH} characters",
            422,
        )


def _row_to_claim(row):
    return {
        "claim_id": row["claim_id"],
        "bundle_id": row["bundle_id"],
        "volunteer_id": row["volunteer_id"],
        "request_id": row["request_id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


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


def claim_bundle(bundle_id, volunteer_id, request_id, db_path=None):
    """Reserve a bundle atomically. Returns (claim_dict, created_bool)."""
    _validate_id(bundle_id, "bundle_id")
    _validate_id(volunteer_id, "volunteer_id")
    _validate_id(request_id, "request_id")

    with write_txn(db_path) as conn:
        existing = conn.execute(
            "SELECT claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at "
            "FROM claims WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if existing is not None:
            if existing["bundle_id"] == bundle_id and existing["volunteer_id"] == volunteer_id:
                return (_row_to_claim(existing), False)
            raise StoreError("BAD_REQUEST", "request_id reused with a different request", 422)

        bundle = conn.execute(
            "SELECT 1 FROM bundles WHERE bundle_id = ?",
            (bundle_id,),
        ).fetchone()
        if bundle is None:
            raise StoreError("NOT_FOUND", f"Bundle '{bundle_id}' not found", 404)

        volunteer = conn.execute(
            "SELECT 1 FROM volunteers WHERE volunteer_id = ?",
            (volunteer_id,),
        ).fetchone()
        if volunteer is None:
            raise StoreError("NOT_FOUND", f"Volunteer '{volunteer_id}' not found", 404)

        claim_id = "c_" + uuid4().hex[:10]
        now = _utc_now()
        try:
            conn.execute(
                "INSERT INTO claims "
                "(claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'reserved', ?, ?)",
                (claim_id, bundle_id, volunteer_id, request_id, now, now),
            )
        except sqlite3.IntegrityError as exc:
            if "claims.request_id" in str(exc):
                existing = conn.execute(
                    "SELECT claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at "
                    "FROM claims WHERE request_id = ?",
                    (request_id,),
                ).fetchone()
                if existing is not None:
                    if existing["bundle_id"] == bundle_id and existing["volunteer_id"] == volunteer_id:
                        return (_row_to_claim(existing), False)
                    raise StoreError(
                        "BAD_REQUEST",
                        "request_id reused with a different request",
                        422,
                    ) from exc

            live = conn.execute(
                "SELECT status FROM claims "
                "WHERE bundle_id = ? AND status IN ('reserved', 'delivered')",
                (bundle_id,),
            ).fetchone()
            if live is not None:
                message = "Already delivered" if live["status"] == "delivered" else "Already claimed"
                raise StoreError("ALREADY_CLAIMED", message, 409) from exc
            raise

        claim = {
            "claim_id": claim_id,
            "bundle_id": bundle_id,
            "volunteer_id": volunteer_id,
            "request_id": request_id,
            "status": "reserved",
            "created_at": now,
            "updated_at": now,
        }
        return (claim, True)


def _transition_claim(claim_id, volunteer_id, target_status, db_path=None):
    _validate_id(claim_id, "claim_id")
    _validate_id(volunteer_id, "volunteer_id")

    with write_txn(db_path) as conn:
        row = conn.execute(
            "SELECT claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at "
            "FROM claims WHERE claim_id = ?",
            (claim_id,),
        ).fetchone()
        if row is None:
            raise StoreError("NOT_FOUND", f"Claim '{claim_id}' not found", 404)

        if row["volunteer_id"] != volunteer_id:
            raise StoreError(
                "WRONG_VOLUNTEER",
                "Only the volunteer who holds this claim can modify it",
                403,
            )

        if row["status"] != "reserved":
            raise StoreError(
                "INVALID_STATE",
                f"Claim is already {row['status']}",
                409,
            )

        now = _utc_now()
        cursor = conn.execute(
            "UPDATE claims SET status = ?, updated_at = ? "
            "WHERE claim_id = ? AND status = 'reserved'",
            (target_status, now, claim_id),
        )
        assert cursor.rowcount == 1, f"Expected 1 row updated for {claim_id}, got {cursor.rowcount}"

        claim = _row_to_claim(row)
        claim["status"] = target_status
        claim["updated_at"] = now
        return claim


def cancel_claim(claim_id, volunteer_id, db_path=None):
    """Cancel a reserved claim so the bundle returns to available."""
    return _transition_claim(claim_id, volunteer_id, "cancelled", db_path=db_path)


def deliver_claim(claim_id, volunteer_id, db_path=None):
    """Mark a reserved claim as delivered."""
    return _transition_claim(claim_id, volunteer_id, "delivered", db_path=db_path)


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


__all__ = [
    "StoreError",
    "init_db",
    "get_board",
    "claim_bundle",
    "cancel_claim",
    "deliver_claim",
    "reset_demo",
]
