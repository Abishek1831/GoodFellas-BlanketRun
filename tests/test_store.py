"""Unit and concurrency tests for chalicelib.store."""

import sqlite3
import threading

import pytest

from chalicelib import store
from chalicelib.db import StoreError, connect


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "blanketrun_test.db"
    monkeypatch.setenv("BLANKETRUN_DB", str(path))
    monkeypatch.delenv("BLANKETRUN_BUSY_TIMEOUT_MS", raising=False)
    store.init_db()
    store.reset_demo("last_bundle")
    return path


def _count_live_claims(db_path, bundle_id):
    conn = connect(db_path)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM claims "
            "WHERE bundle_id = ? AND status IN ('reserved', 'delivered')",
            (bundle_id,),
        ).fetchone()[0]
    finally:
        conn.close()


def _assert_counts(board, expected_available, expected_reserved, expected_delivered):
    counts = board["counts"]
    assert counts["available"] + counts["reserved"] + counts["delivered"] == counts["total"]
    assert counts == {
        "available": expected_available,
        "reserved": expected_reserved,
        "delivered": expected_delivered,
        "total": 6,
    }


def _run_claim_race(contestants):
    barrier = threading.Barrier(len(contestants))
    outcomes = [None] * len(contestants)

    def worker(idx, bundle_id, volunteer_id, request_id):
        barrier.wait(timeout=5)
        try:
            claim, created = store.claim_bundle(bundle_id, volunteer_id, request_id)
            outcomes[idx] = ("ok", claim, created)
        except Exception as exc:
            outcomes[idx] = ("err", exc)

    threads = [
        threading.Thread(target=worker, args=(idx, b, v, r))
        for idx, (b, v, r) in enumerate(contestants)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
        assert not t.is_alive(), "Worker thread hung"

    return outcomes


def test_race_two_threads_one_winner(db_path):
    for iteration in range(25):
        store.reset_demo("last_bundle")
        outcomes = _run_claim_race(
            [
                ("b_006", "v_asha", f"race2-asha-{iteration}"),
                ("b_006", "v_ravi", f"race2-ravi-{iteration}"),
            ]
        )

        winners = [o for o in outcomes if o[0] == "ok" and o[2] is True]
        conflicts = [
            o for o in outcomes
            if o[0] == "err" and isinstance(o[1], StoreError) and o[1].status == 409
        ]
        assert len(winners) == 1, f"Iteration {iteration}: unexpected outcomes {outcomes}"
        assert len(conflicts) == 1, f"Iteration {iteration}: unexpected outcomes {outcomes}"
        assert conflicts[0][1].code == "ALREADY_CLAIMED"
        assert conflicts[0][1].message == "Already claimed"
        assert _count_live_claims(db_path, "b_006") == 1

        board = store.get_board()
        _assert_counts(board, 0, 1, 5)


def test_race_ten_threads_one_winner(db_path):
    contestants = [
        ("b_006", "v_asha" if i % 2 == 0 else "v_ravi", f"race10-{i}")
        for i in range(10)
    ]
    outcomes = _run_claim_race(contestants)

    winners = [o for o in outcomes if o[0] == "ok" and o[2] is True]
    conflicts = [
        o for o in outcomes
        if o[0] == "err" and isinstance(o[1], StoreError) and o[1].status == 409
    ]
    assert len(winners) == 1, f"Unexpected outcomes: {outcomes}"
    assert len(conflicts) == 9, f"Unexpected outcomes: {outcomes}"
    assert all(c[1].code == "ALREADY_CLAIMED" for c in conflicts)
    assert _count_live_claims(db_path, "b_006") == 1


def test_duplicate_request_id_replays(db_path):
    first, created_first = store.claim_bundle("b_006", "v_asha", "dup-req-1")
    second, created_second = store.claim_bundle("b_006", "v_asha", "dup-req-1")

    assert created_first is True
    assert created_second is False
    assert second == first

    conn = connect(db_path)
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE request_id = ?",
            ("dup-req-1",),
        ).fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_request_id_reuse_with_different_payload_is_422(db_path):
    store.claim_bundle("b_006", "v_asha", "reuse-req-1")

    with pytest.raises(StoreError) as exc_vol:
        store.claim_bundle("b_006", "v_ravi", "reuse-req-1")
    assert exc_vol.value.status == 422
    assert exc_vol.value.code == "BAD_REQUEST"

    with pytest.raises(StoreError) as exc_bundle:
        store.claim_bundle("b_001", "v_asha", "reuse-req-1")
    assert exc_bundle.value.status == 422
    assert exc_bundle.value.code == "BAD_REQUEST"


def test_stale_cancel_cannot_release_new_reservation(db_path):
    asha_claim, _ = store.claim_bundle("b_006", "v_asha", "stale-1")
    store.cancel_claim(asha_claim["claim_id"], "v_asha")
    ravi_claim, _ = store.claim_bundle("b_006", "v_ravi", "stale-2")

    with pytest.raises(StoreError) as exc:
        store.cancel_claim(asha_claim["claim_id"], "v_asha")
    assert exc.value.status == 409
    assert exc.value.code == "INVALID_STATE"
    assert exc.value.message == "Claim is already cancelled"

    board = store.get_board()
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "reserved"
    assert b6["claim"]["claim_id"] == ravi_claim["claim_id"]
    assert b6["claim"]["volunteer_id"] == "v_ravi"


def test_wrong_volunteer_cancel_and_deliver_403(db_path):
    claim, _ = store.claim_bundle("b_006", "v_asha", "wrong-vol-1")

    with pytest.raises(StoreError) as cancel_exc:
        store.cancel_claim(claim["claim_id"], "v_ravi")
    assert cancel_exc.value.status == 403
    assert cancel_exc.value.code == "WRONG_VOLUNTEER"

    with pytest.raises(StoreError) as deliver_exc:
        store.deliver_claim(claim["claim_id"], "v_ravi")
    assert deliver_exc.value.status == 403
    assert deliver_exc.value.code == "WRONG_VOLUNTEER"

    board = store.get_board()
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "reserved"
    assert b6["claim"]["claim_id"] == claim["claim_id"]


def test_delivered_bundle_cannot_be_claimed_or_cancelled(db_path):
    # Pre-seeded delivered bundle b_001
    with pytest.raises(StoreError) as claim_seed_exc:
        store.claim_bundle("b_001", "v_ravi", "deliv-seed-claim")
    assert claim_seed_exc.value.status == 409
    assert claim_seed_exc.value.code == "ALREADY_CLAIMED"
    assert claim_seed_exc.value.message == "Already delivered"

    with pytest.raises(StoreError) as cancel_seed_exc:
        store.cancel_claim("c_seed_001", "v_asha")
    assert cancel_seed_exc.value.status == 409
    assert cancel_seed_exc.value.code == "INVALID_STATE"
    assert cancel_seed_exc.value.message == "Claim is already delivered"

    # Freshly delivered bundle b_006
    claim, _ = store.claim_bundle("b_006", "v_asha", "deliv-b6")
    delivered = store.deliver_claim(claim["claim_id"], "v_asha")
    assert delivered["status"] == "delivered"

    with pytest.raises(StoreError) as claim_exc:
        store.claim_bundle("b_006", "v_ravi", "deliv-b6-again")
    assert claim_exc.value.status == 409
    assert claim_exc.value.code == "ALREADY_CLAIMED"
    assert claim_exc.value.message == "Already delivered"

    with pytest.raises(StoreError) as cancel_exc:
        store.cancel_claim(claim["claim_id"], "v_asha")
    assert cancel_exc.value.status == 409
    assert cancel_exc.value.code == "INVALID_STATE"


def test_cancel_returns_bundle_to_available(db_path):
    claim, _ = store.claim_bundle("b_006", "v_asha", "cancel-avail-1")
    _assert_counts(store.get_board(), 0, 1, 5)

    cancelled = store.cancel_claim(claim["claim_id"], "v_asha")
    assert cancelled["status"] == "cancelled"

    board = store.get_board()
    _assert_counts(board, 1, 0, 5)
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "available"
    assert b6["claim"] is None


def test_cancelled_claims_kept_as_history(db_path):
    claim, _ = store.claim_bundle("b_006", "v_asha", "history-1")
    store.cancel_claim(claim["claim_id"], "v_asha")

    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT status FROM claims WHERE claim_id = ?",
            (claim["claim_id"],),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["status"] == "cancelled"

    board = store.get_board()
    assert any(
        entry["claim_id"] == claim["claim_id"] and entry["status"] == "cancelled"
        for entry in board["activity"]
    )
    # New live claim sorts ahead of seeded deliveries in activity.
    assert board["activity"][0]["claim_id"] == claim["claim_id"]


def test_counts_always_sum_to_total(db_path):
    _assert_counts(store.get_board(), 1, 0, 5)

    c1, _ = store.claim_bundle("b_006", "v_asha", "sum-1")
    _assert_counts(store.get_board(), 0, 1, 5)

    store.cancel_claim(c1["claim_id"], "v_asha")
    _assert_counts(store.get_board(), 1, 0, 5)

    c2, _ = store.claim_bundle("b_006", "v_ravi", "sum-2")
    _assert_counts(store.get_board(), 0, 1, 5)

    store.deliver_claim(c2["claim_id"], "v_ravi")
    _assert_counts(store.get_board(), 0, 0, 6)


def test_db_rejects_two_live_claims_with_raw_sql(db_path):
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO claims "
            "(claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at) "
            "VALUES ('c_raw_1', 'b_006', 'v_asha', 'raw-1', 'reserved', "
            "'2026-12-20T12:30:00Z', '2026-12-20T12:30:00Z')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO claims "
                "(claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at) "
                "VALUES ('c_raw_2', 'b_006', 'v_ravi', 'raw-2', 'reserved', "
                "'2026-12-20T12:30:01Z', '2026-12-20T12:30:01Z')"
            )
    finally:
        conn.close()


def test_lock_timeout_maps_to_busy(db_path, monkeypatch):
    monkeypatch.setenv("BLANKETRUN_BUSY_TIMEOUT_MS", "200")
    locker = connect(db_path)
    try:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(StoreError) as exc:
            store.claim_bundle("b_006", "v_asha", "busy-req-1")
        assert exc.value.code == "BUSY"
        assert exc.value.status == 503
        assert exc.value.retry_after_ms == 250
        assert exc.value.to_payload() == {
            "error": {
                "code": "BUSY",
                "message": "Server busy, please retry",
                "retry_after_ms": 250,
            }
        }
    finally:
        locker.execute("ROLLBACK")
        locker.close()

    claim, created = store.claim_bundle("b_006", "v_asha", "busy-req-1")
    assert created is True
    assert claim["status"] == "reserved"


def test_unknown_bundle_or_volunteer_404(db_path):
    with pytest.raises(StoreError) as exc_bundle:
        store.claim_bundle("b_999", "v_asha", "unk-bundle")
    assert exc_bundle.value.status == 404
    assert exc_bundle.value.code == "NOT_FOUND"

    with pytest.raises(StoreError) as exc_vol:
        store.claim_bundle("b_006", "v_ghost", "unk-vol")
    assert exc_vol.value.status == 404
    assert exc_vol.value.code == "NOT_FOUND"

    with pytest.raises(StoreError) as exc_claim:
        store.cancel_claim("c_missing", "v_asha")
    assert exc_claim.value.status == 404
    assert exc_claim.value.code == "NOT_FOUND"


def test_missing_fields_422(db_path):
    for bad in (None, "", "   ", 123, "x" * 65):
        with pytest.raises(StoreError) as exc1:
            store.claim_bundle(bad, "v_asha", "mf-1")
        assert exc1.value.status == 422 and exc1.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc2:
            store.claim_bundle("b_006", bad, "mf-2")
        assert exc2.value.status == 422 and exc2.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc3:
            store.claim_bundle("b_006", "v_asha", bad)
        assert exc3.value.status == 422 and exc3.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc4:
            store.cancel_claim(bad, "v_asha")
        assert exc4.value.status == 422 and exc4.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc5:
            store.deliver_claim("c_seed_001", bad)
        assert exc5.value.status == 422 and exc5.value.code == "BAD_REQUEST"

    with pytest.raises(StoreError) as exc_scenario:
        store.reset_demo("not_a_scenario")
    assert exc_scenario.value.status == 422 and exc_scenario.value.code == "BAD_REQUEST"
