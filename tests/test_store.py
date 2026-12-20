"""Contract-level tests (SQLite + DynamoDB via moto) and SQLite concurrency tests."""

import sqlite3
import threading

from moto import mock_aws
import pytest

from chalicelib import store as sqlite_store
from chalicelib import store_dynamo as dynamo_store
from chalicelib.db import StoreError, connect


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "blanketrun_test.db"
    monkeypatch.setenv("BLANKETRUN_DB", str(path))
    monkeypatch.delenv("BLANKETRUN_BUSY_TIMEOUT_MS", raising=False)
    sqlite_store.init_db()
    sqlite_store.reset_demo("last_bundle")
    return path


@pytest.fixture(params=["sqlite", "dynamodb"])
def backend(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        path = tmp_path / "blanketrun_test.db"
        monkeypatch.setenv("BLANKETRUN_DB", str(path))
        monkeypatch.delenv("BLANKETRUN_BUSY_TIMEOUT_MS", raising=False)
        sqlite_store.init_db()
        sqlite_store.reset_demo("last_bundle")
        yield ("sqlite", sqlite_store, path)
    else:
        # Moto dummy values prevent botocore from reading host credentials or hitting AWS.
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
        monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
        monkeypatch.setenv("AWS_REGION", "ap-south-1")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        monkeypatch.setenv("BLANKETRUN_TABLE", "blanket-run-test")
        monkeypatch.setenv("BLANKETRUN_DEMO", "1")
        with mock_aws():
            dynamo_store.init_db()
            dynamo_store.reset_demo("last_bundle")
            yield ("dynamodb", dynamo_store, None)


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
            claim, created = sqlite_store.claim_bundle(bundle_id, volunteer_id, request_id)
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


# --- SQLite-only concurrency, constraint, and lock-timeout tests ---


def test_race_two_threads_one_winner(db_path):
    for iteration in range(25):
        sqlite_store.reset_demo("last_bundle")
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

        board = sqlite_store.get_board()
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
            sqlite_store.claim_bundle("b_006", "v_asha", "busy-req-1")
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

    claim, created = sqlite_store.claim_bundle("b_006", "v_asha", "busy-req-1")
    assert created is True
    assert claim["status"] == "reserved"


# --- Contract-level behavior tests (both SQLite and DynamoDB via moto) ---


def test_duplicate_request_id_replays(backend):
    kind, svc, path = backend
    first, created_first = svc.claim_bundle("b_006", "v_asha", "dup-req-1")
    second, created_second = svc.claim_bundle("b_006", "v_asha", "dup-req-1")

    assert created_first is True
    assert created_second is False
    assert second == first

    if kind == "sqlite":
        conn = connect(path)
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM claims WHERE request_id = ?",
                ("dup-req-1",),
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 1
    else:
        items = dynamo_store._scan_all(
            dynamo_store._get_client(), dynamo_store._get_table_name()
        )
        matching = [
            i for i in items
            if i.get("pk", "").startswith("CLAIM#") and i.get("request_id") == "dup-req-1"
        ]
        assert len(matching) == 1

    # Replay must still return the same claim after cancel.
    cancelled = svc.cancel_claim(first["claim_id"], "v_asha")
    replay_after_cancel, created_after_cancel = svc.claim_bundle("b_006", "v_asha", "dup-req-1")
    assert created_after_cancel is False
    assert replay_after_cancel["claim_id"] == first["claim_id"]
    assert replay_after_cancel["status"] == "cancelled"
    assert replay_after_cancel == cancelled

    # Replay must also return the same claim after deliver.
    reclaimed, _ = svc.claim_bundle("b_006", "v_ravi", "dup-req-2")
    delivered = svc.deliver_claim(reclaimed["claim_id"], "v_ravi")
    replay_after_deliver, created_after_deliver = svc.claim_bundle("b_006", "v_ravi", "dup-req-2")
    assert created_after_deliver is False
    assert replay_after_deliver["claim_id"] == reclaimed["claim_id"]
    assert replay_after_deliver["status"] == "delivered"
    assert replay_after_deliver == delivered


def test_request_id_reuse_with_different_payload_is_422(backend):
    _, svc, _ = backend
    svc.claim_bundle("b_006", "v_asha", "reuse-req-1")

    with pytest.raises(StoreError) as exc_vol:
        svc.claim_bundle("b_006", "v_ravi", "reuse-req-1")
    assert exc_vol.value.status == 422
    assert exc_vol.value.code == "BAD_REQUEST"

    with pytest.raises(StoreError) as exc_bundle:
        svc.claim_bundle("b_001", "v_asha", "reuse-req-1")
    assert exc_bundle.value.status == 422
    assert exc_bundle.value.code == "BAD_REQUEST"


def test_stale_cancel_cannot_release_new_reservation(backend):
    _, svc, _ = backend
    asha_claim, _ = svc.claim_bundle("b_006", "v_asha", "stale-1")
    svc.cancel_claim(asha_claim["claim_id"], "v_asha")
    ravi_claim, _ = svc.claim_bundle("b_006", "v_ravi", "stale-2")

    with pytest.raises(StoreError) as exc:
        svc.cancel_claim(asha_claim["claim_id"], "v_asha")
    assert exc.value.status == 409
    assert exc.value.code == "INVALID_STATE"
    assert exc.value.message == "Claim is already cancelled"

    board = svc.get_board()
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "reserved"
    assert b6["claim"]["claim_id"] == ravi_claim["claim_id"]
    assert b6["claim"]["volunteer_id"] == "v_ravi"


def test_wrong_volunteer_cancel_and_deliver_403(backend):
    _, svc, _ = backend
    claim, _ = svc.claim_bundle("b_006", "v_asha", "wrong-vol-1")

    with pytest.raises(StoreError) as cancel_exc:
        svc.cancel_claim(claim["claim_id"], "v_ravi")
    assert cancel_exc.value.status == 403
    assert cancel_exc.value.code == "WRONG_VOLUNTEER"

    with pytest.raises(StoreError) as deliver_exc:
        svc.deliver_claim(claim["claim_id"], "v_ravi")
    assert deliver_exc.value.status == 403
    assert deliver_exc.value.code == "WRONG_VOLUNTEER"

    board = svc.get_board()
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "reserved"
    assert b6["claim"]["claim_id"] == claim["claim_id"]


def test_delivered_bundle_cannot_be_claimed_or_cancelled(backend):
    _, svc, _ = backend
    # Pre-seeded delivered bundle b_001
    with pytest.raises(StoreError) as claim_seed_exc:
        svc.claim_bundle("b_001", "v_ravi", "deliv-seed-claim")
    assert claim_seed_exc.value.status == 409
    assert claim_seed_exc.value.code == "ALREADY_CLAIMED"
    assert claim_seed_exc.value.message == "Already delivered"

    with pytest.raises(StoreError) as cancel_seed_exc:
        svc.cancel_claim("c_seed_001", "v_asha")
    assert cancel_seed_exc.value.status == 409
    assert cancel_seed_exc.value.code == "INVALID_STATE"
    assert cancel_seed_exc.value.message == "Claim is already delivered"

    # Freshly delivered bundle b_006
    claim, _ = svc.claim_bundle("b_006", "v_asha", "deliv-b6")
    delivered = svc.deliver_claim(claim["claim_id"], "v_asha")
    assert delivered["status"] == "delivered"

    with pytest.raises(StoreError) as claim_exc:
        svc.claim_bundle("b_006", "v_ravi", "deliv-b6-again")
    assert claim_exc.value.status == 409
    assert claim_exc.value.code == "ALREADY_CLAIMED"
    assert claim_exc.value.message == "Already delivered"

    with pytest.raises(StoreError) as cancel_exc:
        svc.cancel_claim(claim["claim_id"], "v_asha")
    assert cancel_exc.value.status == 409
    assert cancel_exc.value.code == "INVALID_STATE"


def test_cancel_returns_bundle_to_available(backend):
    _, svc, _ = backend
    claim, _ = svc.claim_bundle("b_006", "v_asha", "cancel-avail-1")
    _assert_counts(svc.get_board(), 0, 1, 5)

    cancelled = svc.cancel_claim(claim["claim_id"], "v_asha")
    assert cancelled["status"] == "cancelled"

    board = svc.get_board()
    _assert_counts(board, 1, 0, 5)
    b6 = next(b for b in board["bundles"] if b["bundle_id"] == "b_006")
    assert b6["state"] == "available"
    assert b6["claim"] is None


def test_cancelled_claims_kept_as_history(backend):
    kind, svc, path = backend
    claim, _ = svc.claim_bundle("b_006", "v_asha", "history-1")
    svc.cancel_claim(claim["claim_id"], "v_asha")

    if kind == "sqlite":
        conn = connect(path)
        try:
            row = conn.execute(
                "SELECT status FROM claims WHERE claim_id = ?",
                (claim["claim_id"],),
            ).fetchone()
        finally:
            conn.close()
        assert row is not None
        assert row["status"] == "cancelled"
    else:
        item = dynamo_store._get_item(
            dynamo_store._get_client(),
            dynamo_store._get_table_name(),
            f"CLAIM#{claim['claim_id']}",
        )
        assert item is not None
        assert item["status"] == "cancelled"

    board = svc.get_board()
    assert any(
        entry["claim_id"] == claim["claim_id"] and entry["status"] == "cancelled"
        for entry in board["activity"]
    )
    # New live claim sorts ahead of seeded deliveries in activity.
    assert board["activity"][0]["claim_id"] == claim["claim_id"]


def test_counts_always_sum_to_total(backend):
    _, svc, _ = backend
    _assert_counts(svc.get_board(), 1, 0, 5)

    c1, _ = svc.claim_bundle("b_006", "v_asha", "sum-1")
    _assert_counts(svc.get_board(), 0, 1, 5)

    svc.cancel_claim(c1["claim_id"], "v_asha")
    _assert_counts(svc.get_board(), 1, 0, 5)

    c2, _ = svc.claim_bundle("b_006", "v_ravi", "sum-2")
    _assert_counts(svc.get_board(), 0, 1, 5)

    svc.deliver_claim(c2["claim_id"], "v_ravi")
    _assert_counts(svc.get_board(), 0, 0, 6)


def test_unknown_bundle_or_volunteer_404(backend):
    _, svc, _ = backend
    with pytest.raises(StoreError) as exc_bundle:
        svc.claim_bundle("b_999", "v_asha", "unk-bundle")
    assert exc_bundle.value.status == 404
    assert exc_bundle.value.code == "NOT_FOUND"

    with pytest.raises(StoreError) as exc_vol:
        svc.claim_bundle("b_006", "v_ghost", "unk-vol")
    assert exc_vol.value.status == 404
    assert exc_vol.value.code == "NOT_FOUND"

    with pytest.raises(StoreError) as exc_claim:
        svc.cancel_claim("c_missing", "v_asha")
    assert exc_claim.value.status == 404
    assert exc_claim.value.code == "NOT_FOUND"


def test_missing_fields_422(backend):
    _, svc, _ = backend
    for bad in (None, "", "   ", 123, "x" * 65):
        with pytest.raises(StoreError) as exc1:
            svc.claim_bundle(bad, "v_asha", "mf-1")
        assert exc1.value.status == 422 and exc1.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc2:
            svc.claim_bundle("b_006", bad, "mf-2")
        assert exc2.value.status == 422 and exc2.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc3:
            svc.claim_bundle("b_006", "v_asha", bad)
        assert exc3.value.status == 422 and exc3.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc4:
            svc.cancel_claim(bad, "v_asha")
        assert exc4.value.status == 422 and exc4.value.code == "BAD_REQUEST"

        with pytest.raises(StoreError) as exc5:
            svc.deliver_claim("c_seed_001", bad)
        assert exc5.value.status == 422 and exc5.value.code == "BAD_REQUEST"

    with pytest.raises(StoreError) as exc_scenario:
        svc.reset_demo("not_a_scenario")
    assert exc_scenario.value.status == 422 and exc_scenario.value.code == "BAD_REQUEST"
