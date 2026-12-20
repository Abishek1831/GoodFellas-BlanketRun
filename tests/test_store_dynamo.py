"""Stubber-based error classification, retry, pagination, and reset-guard tests for DynamoDB."""

import boto3
from botocore.stub import ANY, Stubber
import pytest

from chalicelib import store_dynamo
from chalicelib.db import StoreError

TABLE = "blanket-run-stub"


def _raw_item(data):
    return store_dynamo._serialize(data)


def _bundle_item(bundle_id="b_006", live_claim_id=None):
    data = {
        "pk": f"BUNDLE#{bundle_id}",
        "entity_type": "bundle",
        "bundle_id": bundle_id,
        "label": f"Winter bundle {bundle_id[-1]}",
        "shelter_id": "s_harbor",
        "pickup_point": "Central Community Hall",
    }
    if live_claim_id is not None:
        data["live_claim_id"] = live_claim_id
    return _raw_item(data)


def _volunteer_item(volunteer_id="v_asha", name="Asha"):
    return _raw_item(
        {
            "pk": f"VOLUNTEER#{volunteer_id}",
            "entity_type": "volunteer",
            "volunteer_id": volunteer_id,
            "name": name,
        }
    )


def _claim_item(claim_id, bundle_id="b_006", volunteer_id="v_asha", request_id="req-1", status="reserved"):
    return _raw_item(
        {
            "pk": f"CLAIM#{claim_id}",
            "entity_type": "claim",
            "claim_id": claim_id,
            "bundle_id": bundle_id,
            "volunteer_id": volunteer_id,
            "request_id": request_id,
            "status": status,
            "created_at": "2026-12-20T12:30:00Z",
            "updated_at": "2026-12-20T12:30:00Z",
        }
    )


def _req_item(request_id, claim_id, bundle_id="b_006", volunteer_id="v_asha"):
    return _raw_item(
        {
            "pk": f"REQ#{request_id}",
            "entity_type": "req",
            "request_id": request_id,
            "claim_id": claim_id,
            "bundle_id": bundle_id,
            "volunteer_id": volunteer_id,
        }
    )


def _add_get_item(stubber, pk, item=None):
    resp = {"Item": item} if item is not None else {}
    stubber.add_response(
        "get_item",
        resp,
        {
            "TableName": TABLE,
            "Key": _raw_item({"pk": pk}),
            "ConsistentRead": True,
        },
    )


def _add_initial_claim_reads(stubber, request_id="req-stub-1", bundle_id="b_006", volunteer_id="v_asha"):
    _add_get_item(stubber, f"REQ#{request_id}", None)
    _add_get_item(stubber, f"BUNDLE#{bundle_id}", _bundle_item(bundle_id))
    _add_get_item(stubber, f"VOLUNTEER#{volunteer_id}", _volunteer_item(volunteer_id))


def _add_txn_canceled(stubber, reason_codes):
    stubber.add_client_error(
        "transact_write_items",
        service_error_code="TransactionCanceledException",
        service_message="Transaction cancelled",
        response_meta={"HTTPStatusCode": 400},
        expected_params={"TransactItems": ANY},
        modeled_fields={
            "CancellationReasons": [{"Code": code} for code in reason_codes],
        },
    )


@pytest.fixture()
def stubbed_dynamo(monkeypatch):
    monkeypatch.setenv("BLANKETRUN_TABLE", TABLE)
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    client = boto3.client(
        "dynamodb",
        region_name="ap-south-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    stubber = Stubber(client)
    monkeypatch.setattr(store_dynamo, "_get_client", lambda: client)
    sleep_calls = []
    monkeypatch.setattr(store_dynamo.time, "sleep", lambda seconds: sleep_calls.append(seconds))
    with stubber:
        yield stubber, sleep_calls
    stubber.assert_no_pending_responses()


@pytest.mark.parametrize(
    "reason",
    [
        "TransactionConflict",
        "ThrottlingError",
        "ProvisionedThroughputExceeded",
        "TransactionInProgress",
    ],
)
def test_retryable_reason_exhausted_returns_503_busy_never_409(stubbed_dynamo, reason):
    stubber, sleep_calls = stubbed_dynamo
    _add_initial_claim_reads(stubber)

    for attempt in range(store_dynamo.MAX_RETRIES + 1):
        _add_txn_canceled(stubber, ["None", "None", reason])
        if attempt < store_dynamo.MAX_RETRIES:
            _add_get_item(stubber, "REQ#req-stub-1", None)
            _add_get_item(stubber, "BUNDLE#b_006", _bundle_item("b_006"))

    with pytest.raises(StoreError) as exc:
        store_dynamo.claim_bundle("b_006", "v_asha", "req-stub-1")

    assert exc.value.status == 503
    assert exc.value.code == "BUSY"
    assert exc.value.retry_after_ms == 250
    assert len(sleep_calls) == store_dynamo.MAX_RETRIES
    assert all(0.05 <= s <= 0.15 for s in sleep_calls)


def test_transaction_conflict_succeeds_when_conflict_clears(stubbed_dynamo):
    stubber, sleep_calls = stubbed_dynamo
    _add_initial_claim_reads(stubber)

    _add_txn_canceled(stubber, ["None", "None", "TransactionConflict"])
    _add_get_item(stubber, "REQ#req-stub-1", None)
    _add_get_item(stubber, "BUNDLE#b_006", _bundle_item("b_006"))
    stubber.add_response("transact_write_items", {}, {"TransactItems": ANY})

    claim, created = store_dynamo.claim_bundle("b_006", "v_asha", "req-stub-1")
    assert created is True
    assert claim["status"] == "reserved"
    assert claim["bundle_id"] == "b_006"
    assert len(sleep_calls) == 1
    assert 0.05 <= sleep_calls[0] <= 0.15


def test_conditional_check_failed_resolves_to_replay(stubbed_dynamo):
    stubber, sleep_calls = stubbed_dynamo
    _add_initial_claim_reads(stubber)

    _add_txn_canceled(stubber, ["ConditionalCheckFailed", "None", "None"])
    _add_get_item(stubber, "REQ#req-stub-1", _req_item("req-stub-1", "c_existing01"))
    _add_get_item(
        stubber,
        "CLAIM#c_existing01",
        _claim_item("c_existing01", request_id="req-stub-1", status="reserved"),
    )

    claim, created = store_dynamo.claim_bundle("b_006", "v_asha", "req-stub-1")
    assert created is False
    assert claim["claim_id"] == "c_existing01"
    assert sleep_calls == []


@pytest.mark.parametrize(
    "live_status,expected_msg",
    [
        ("reserved", "Already claimed"),
        ("delivered", "Already delivered"),
    ],
)
def test_conditional_check_failed_resolves_to_409(stubbed_dynamo, live_status, expected_msg):
    stubber, sleep_calls = stubbed_dynamo
    _add_initial_claim_reads(stubber)

    _add_txn_canceled(stubber, ["None", "None", "ConditionalCheckFailed"])
    _add_get_item(stubber, "REQ#req-stub-1", None)
    _add_get_item(stubber, "BUNDLE#b_006", _bundle_item("b_006", live_claim_id="c_other01"))
    _add_get_item(
        stubber,
        "CLAIM#c_other01",
        _claim_item("c_other01", volunteer_id="v_ravi", request_id="other-req", status=live_status),
    )

    with pytest.raises(StoreError) as exc:
        store_dynamo.claim_bundle("b_006", "v_asha", "req-stub-1")

    assert exc.value.status == 409
    assert exc.value.code == "ALREADY_CLAIMED"
    assert exc.value.message == expected_msg
    assert sleep_calls == []


def test_conditional_check_failed_with_unheld_bundle_retries_not_409(stubbed_dynamo):
    stubber, sleep_calls = stubbed_dynamo
    _add_initial_claim_reads(stubber)

    _add_txn_canceled(stubber, ["None", "None", "ConditionalCheckFailed"])
    _add_get_item(stubber, "REQ#req-stub-1", None)
    _add_get_item(stubber, "BUNDLE#b_006", _bundle_item("b_006", live_claim_id=None))
    stubber.add_response("transact_write_items", {}, {"TransactItems": ANY})

    claim, created = store_dynamo.claim_bundle("b_006", "v_asha", "req-stub-1")
    assert created is True
    assert claim["status"] == "reserved"
    assert len(sleep_calls) == 1


def test_cancel_transaction_conflict_exhausted_returns_503_busy(stubbed_dynamo):
    stubber, sleep_calls = stubbed_dynamo
    _add_get_item(stubber, "CLAIM#c_hold01", _claim_item("c_hold01"))

    for attempt in range(store_dynamo.MAX_RETRIES + 1):
        _add_txn_canceled(stubber, ["TransactionConflict", "None"])
        if attempt < store_dynamo.MAX_RETRIES:
            _add_get_item(stubber, "CLAIM#c_hold01", _claim_item("c_hold01"))

    with pytest.raises(StoreError) as exc:
        store_dynamo.cancel_claim("c_hold01", "v_asha")

    assert exc.value.status == 503
    assert exc.value.code == "BUSY"
    assert exc.value.retry_after_ms == 250
    assert len(sleep_calls) == store_dynamo.MAX_RETRIES


def test_get_board_follows_last_evaluated_key(stubbed_dynamo):
    stubber, _ = stubbed_dynamo
    stubber.add_response(
        "scan",
        {
            "Items": [
                _raw_item({"pk": "PICKUP#main", "pickup_point": "Central Community Hall"}),
                _raw_item({"pk": "SHELTER#s_harbor", "shelter_id": "s_harbor", "name": "Harbor Night Shelter"}),
                _volunteer_item("v_asha", "Asha"),
                _bundle_item("b_005", live_claim_id="c_seed_005"),
            ],
            "LastEvaluatedKey": _raw_item({"pk": "BUNDLE#b_005"}),
        },
        {"TableName": TABLE, "ConsistentRead": True},
    )
    stubber.add_response(
        "scan",
        {
            "Items": [
                _volunteer_item("v_ravi", "Ravi"),
                _bundle_item("b_006", live_claim_id=None),
                _claim_item("c_seed_005", bundle_id="b_005", volunteer_id="v_asha", request_id="seed-005", status="delivered"),
            ],
        },
        {
            "TableName": TABLE,
            "ConsistentRead": True,
            "ExclusiveStartKey": _raw_item({"pk": "BUNDLE#b_005"}),
        },
    )

    board = store_dynamo.get_board()
    assert board["pickup_point"] == "Central Community Hall"
    assert board["counts"] == {"available": 1, "reserved": 0, "delivered": 1, "total": 2}
    assert [b["bundle_id"] for b in board["bundles"]] == ["b_005", "b_006"]
    assert board["bundles"][0]["state"] == "delivered"
    assert board["bundles"][1]["state"] == "available"
    assert board["bundles"][1]["claim"] is None
    assert "as_of" in board


def test_reset_demo_disabled_without_env_flag(monkeypatch):
    monkeypatch.delenv("BLANKETRUN_DEMO", raising=False)
    with pytest.raises(StoreError) as exc_unset:
        store_dynamo.reset_demo("last_bundle")
    assert exc_unset.value.status == 422
    assert exc_unset.value.code == "BAD_REQUEST"

    monkeypatch.setenv("BLANKETRUN_DEMO", "0")
    with pytest.raises(StoreError) as exc_zero:
        store_dynamo.reset_demo("last_bundle")
    assert exc_zero.value.status == 422
    assert exc_zero.value.code == "BAD_REQUEST"
