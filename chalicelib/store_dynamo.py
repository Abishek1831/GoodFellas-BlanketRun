"""DynamoDB-backed claim service for Blanket Run (single-table design).

API surface, error types, JSON shapes, and seed IDs match chalicelib.store and
CONTRACT.md. SQLite (chalicelib.store) remains untouched as the default backend.
"""

from datetime import datetime, timezone
import os
import random
import time
from uuid import uuid4

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from chalicelib.db import StoreError
from chalicelib.seed import (
    BUNDLES,
    LAST_BUNDLE_CLAIMS,
    PICKUP_POINT,
    SHELTERS,
    VALID_SCENARIOS,
    VOLUNTEERS,
)

DEFAULT_TABLE_NAME = "blanket-run"
DEFAULT_REGION = "ap-south-1"
MAX_ID_LENGTH = 64
MAX_RETRIES = 3
RETRY_MIN_S = 0.05
RETRY_MAX_S = 0.15
RETRY_AFTER_MS = 250

RETRYABLE_REASONS = frozenset(
    {
        "TransactionConflict",
        "ThrottlingError",
        "ProvisionedThroughputExceeded",
        "TransactionInProgress",
    }
)

RETRYABLE_CLIENT_ERRORS = frozenset(
    {
        "TransactionConflictException",
        "TransactionInProgressException",
        "ProvisionedThroughputExceededException",
        "ThrottlingException",
        "RequestLimitExceeded",
    }
)

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_table_name():
    return os.environ.get("BLANKETRUN_TABLE") or DEFAULT_TABLE_NAME


def _get_region():
    return (
        os.environ.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or DEFAULT_REGION
    )


def _get_client():
    return boto3.client("dynamodb", region_name=_get_region())


def _serialize(item):
    return {k: _serializer.serialize(v) for k, v in item.items()}


def _deserialize(raw_item):
    return {k: _deserializer.deserialize(v) for k, v in raw_item.items()}


def _validate_id(value, field_name):
    if not isinstance(value, str) or value.strip() == "" or len(value) > MAX_ID_LENGTH:
        raise StoreError(
            "BAD_REQUEST",
            f"{field_name} must be a non-empty string of at most {MAX_ID_LENGTH} characters",
            422,
        )


def _busy_error():
    return StoreError(
        "BUSY",
        "Server busy, please retry",
        503,
        retry_after_ms=RETRY_AFTER_MS,
    )


def _backoff_sleep():
    time.sleep(random.uniform(RETRY_MIN_S, RETRY_MAX_S))


def _cancellation_codes(exc):
    reasons = exc.response.get("CancellationReasons") or []
    return [
        r.get("Code")
        for r in reasons
        if isinstance(r, dict) and r.get("Code") and r.get("Code") != "None"
    ]


def _client_error_code(exc):
    return (exc.response.get("Error") or {}).get("Code", "")


def _item_to_claim(item):
    return {
        "claim_id": item["claim_id"],
        "bundle_id": item["bundle_id"],
        "volunteer_id": item["volunteer_id"],
        "request_id": item["request_id"],
        "status": item["status"],
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
    }


def _get_item(client, table_name, pk):
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = client.get_item(
                TableName=table_name,
                Key=_serialize({"pk": pk}),
                ConsistentRead=True,
            )
            raw = resp.get("Item")
            return _deserialize(raw) if raw is not None else None
        except ClientError as exc:
            if _client_error_code(exc) in RETRYABLE_CLIENT_ERRORS:
                if attempt < MAX_RETRIES:
                    _backoff_sleep()
                    continue
                raise _busy_error() from exc
            raise


def _scan_all(client, table_name):
    items = []
    scan_kwargs = {"TableName": table_name, "ConsistentRead": True}
    while True:
        resp = client.scan(**scan_kwargs)
        items.extend(_deserialize(raw) for raw in resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return items


def _put_static_items(client, table_name):
    client.put_item(
        TableName=table_name,
        Item=_serialize(
            {
                "pk": "PICKUP#main",
                "entity_type": "pickup",
                "pickup_point": PICKUP_POINT,
            }
        ),
    )
    for shelter_id, name in SHELTERS:
        client.put_item(
            TableName=table_name,
            Item=_serialize(
                {
                    "pk": f"SHELTER#{shelter_id}",
                    "entity_type": "shelter",
                    "shelter_id": shelter_id,
                    "name": name,
                }
            ),
        )
    for volunteer_id, name in VOLUNTEERS:
        client.put_item(
            TableName=table_name,
            Item=_serialize(
                {
                    "pk": f"VOLUNTEER#{volunteer_id}",
                    "entity_type": "volunteer",
                    "volunteer_id": volunteer_id,
                    "name": name,
                }
            ),
        )
    for bundle_id, label, shelter_id, pickup_point in BUNDLES:
        client.put_item(
            TableName=table_name,
            Item=_serialize(
                {
                    "pk": f"BUNDLE#{bundle_id}",
                    "entity_type": "bundle",
                    "bundle_id": bundle_id,
                    "label": label,
                    "shelter_id": shelter_id,
                    "pickup_point": pickup_point,
                }
            ),
        )


def _seed_scenario(client, table_name, scenario):
    """Clear claim/request items and seed static data plus the requested scenario."""
    if not isinstance(scenario, str) or scenario not in VALID_SCENARIOS:
        raise StoreError(
            "BAD_REQUEST",
            f"Unknown scenario '{scenario}'. Expected one of: {', '.join(VALID_SCENARIOS)}",
            422,
        )

    for item in _scan_all(client, table_name):
        pk = item.get("pk", "")
        if pk.startswith("CLAIM#") or pk.startswith("REQ#"):
            client.delete_item(TableName=table_name, Key=_serialize({"pk": pk}))

    _put_static_items(client, table_name)

    if scenario == "last_bundle":
        for claim_id, bundle_id, volunteer_id, request_id, status, created_at, updated_at in LAST_BUNDLE_CLAIMS:
            client.put_item(
                TableName=table_name,
                Item=_serialize(
                    {
                        "pk": f"CLAIM#{claim_id}",
                        "entity_type": "claim",
                        "claim_id": claim_id,
                        "bundle_id": bundle_id,
                        "volunteer_id": volunteer_id,
                        "request_id": request_id,
                        "status": status,
                        "created_at": created_at,
                        "updated_at": updated_at,
                    }
                ),
            )
            client.put_item(
                TableName=table_name,
                Item=_serialize(
                    {
                        "pk": f"REQ#{request_id}",
                        "entity_type": "req",
                        "request_id": request_id,
                        "claim_id": claim_id,
                        "bundle_id": bundle_id,
                        "volunteer_id": volunteer_id,
                    }
                ),
            )
            client.update_item(
                TableName=table_name,
                Key=_serialize({"pk": f"BUNDLE#{bundle_id}"}),
                UpdateExpression="SET live_claim_id = :c",
                ExpressionAttributeValues=_serialize({":c": claim_id}),
            )


def init_db(db_path=None):
    """Create the DynamoDB table if missing and seed last_bundle only when uninitialized."""
    del db_path  # Table name comes from BLANKETRUN_TABLE.
    client = _get_client()
    table_name = _get_table_name()

    try:
        client.describe_table(TableName=table_name)
    except ClientError as exc:
        if _client_error_code(exc) != "ResourceNotFoundException":
            raise
        client.create_table(
            TableName=table_name,
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        _seed_scenario(client, table_name, "last_bundle")
        return

    if _get_item(client, table_name, "BUNDLE#b_001") is None:
        _seed_scenario(client, table_name, "last_bundle")


def get_board(db_path=None):
    """Read the board via one paginated strongly-consistent Scan.

    Because DynamoDB Scan is not a transactional point-in-time snapshot, counts,
    bundles, and activity are all derived from the same scanned item list so
    counts always sum to total.
    """
    del db_path
    client = _get_client()
    table_name = _get_table_name()
    as_of = _utc_now()

    try:
        items = _scan_all(client, table_name)
    except ClientError as exc:
        if _client_error_code(exc) in RETRYABLE_CLIENT_ERRORS:
            raise _busy_error() from exc
        raise

    pickup_point = PICKUP_POINT
    shelters_by_id = {}
    volunteers = []
    bundle_items = []
    claims_by_id = {}

    for item in items:
        pk = item.get("pk", "")
        if pk.startswith("PICKUP#"):
            pickup_point = item.get("pickup_point", PICKUP_POINT)
        elif pk.startswith("SHELTER#"):
            shelters_by_id[item["shelter_id"]] = {
                "shelter_id": item["shelter_id"],
                "name": item["name"],
            }
        elif pk.startswith("VOLUNTEER#"):
            volunteers.append(
                {"volunteer_id": item["volunteer_id"], "name": item["name"]}
            )
        elif pk.startswith("BUNDLE#"):
            bundle_items.append(item)
        elif pk.startswith("CLAIM#"):
            claims_by_id[item["claim_id"]] = _item_to_claim(item)

    volunteers.sort(key=lambda v: v["volunteer_id"])
    bundle_items.sort(key=lambda b: b["bundle_id"])

    counts = {"available": 0, "reserved": 0, "delivered": 0, "total": len(bundle_items)}
    bundles = []
    for b in bundle_items:
        live_claim_id = b.get("live_claim_id")
        live_claim = claims_by_id.get(live_claim_id) if live_claim_id else None
        if live_claim is not None and live_claim["status"] in ("reserved", "delivered"):
            state = live_claim["status"]
            claim_summary = {
                "claim_id": live_claim["claim_id"],
                "volunteer_id": live_claim["volunteer_id"],
                "status": live_claim["status"],
                "updated_at": live_claim["updated_at"],
            }
        else:
            state = "available"
            claim_summary = None

        counts[state] += 1
        shelter_id = b["shelter_id"]
        bundles.append(
            {
                "bundle_id": b["bundle_id"],
                "label": b["label"],
                "shelter": shelters_by_id.get(
                    shelter_id,
                    {"shelter_id": shelter_id, "name": shelter_id},
                ),
                "state": state,
                "claim": claim_summary,
            }
        )

    sorted_claims = sorted(
        claims_by_id.values(),
        key=lambda c: (c["updated_at"], c["claim_id"]),
        reverse=True,
    )
    activity = [
        {
            "claim_id": c["claim_id"],
            "bundle_id": c["bundle_id"],
            "volunteer_id": c["volunteer_id"],
            "status": c["status"],
            "updated_at": c["updated_at"],
        }
        for c in sorted_claims[:20]
    ]

    return {
        "as_of": as_of,
        "pickup_point": pickup_point,
        "counts": counts,
        "volunteers": volunteers,
        "bundles": bundles,
        "activity": activity,
    }


def _resolve_existing_req(client, table_name, req_item, bundle_id, volunteer_id):
    if req_item["bundle_id"] != bundle_id or req_item["volunteer_id"] != volunteer_id:
        raise StoreError("BAD_REQUEST", "request_id reused with a different request", 422)
    claim_item = _get_item(client, table_name, f"CLAIM#{req_item['claim_id']}")
    if claim_item is None:
        raise _busy_error()
    return (_item_to_claim(claim_item), False)


def _classify_claim_state(client, table_name, request_id, bundle_id, volunteer_id, own_claim_id):
    """Consistent-read REQ and BUNDLE to classify replay, 422, 404, or 409.

    Returns (claim_dict, False) if request_id is a replay. Raises StoreError
    for payload mismatch (422), missing bundle (404), or a different live claim
    actually holding the bundle (409 ALREADY_CLAIMED). Returns None when no
    request item exists and no different live claim holds the bundle.
    """
    req_item = _get_item(client, table_name, f"REQ#{request_id}")
    if req_item is not None:
        return _resolve_existing_req(client, table_name, req_item, bundle_id, volunteer_id)

    bundle_item = _get_item(client, table_name, f"BUNDLE#{bundle_id}")
    if bundle_item is None:
        raise StoreError("NOT_FOUND", f"Bundle '{bundle_id}' not found", 404)

    live_claim_id = bundle_item.get("live_claim_id")
    if live_claim_id and live_claim_id != own_claim_id:
        live_claim = _get_item(client, table_name, f"CLAIM#{live_claim_id}")
        if live_claim is not None and live_claim.get("status") == "delivered":
            raise StoreError("ALREADY_CLAIMED", "Already delivered", 409)
        raise StoreError("ALREADY_CLAIMED", "Already claimed", 409)

    return None


def claim_bundle(bundle_id, volunteer_id, request_id, db_path=None):
    """Reserve a bundle atomically with TransactWriteItems. Returns (claim_dict, created_bool)."""
    del db_path
    _validate_id(bundle_id, "bundle_id")
    _validate_id(volunteer_id, "volunteer_id")
    _validate_id(request_id, "request_id")

    client = _get_client()
    table_name = _get_table_name()

    req_item = _get_item(client, table_name, f"REQ#{request_id}")
    if req_item is not None:
        return _resolve_existing_req(client, table_name, req_item, bundle_id, volunteer_id)

    if _get_item(client, table_name, f"BUNDLE#{bundle_id}") is None:
        raise StoreError("NOT_FOUND", f"Bundle '{bundle_id}' not found", 404)

    if _get_item(client, table_name, f"VOLUNTEER#{volunteer_id}") is None:
        raise StoreError("NOT_FOUND", f"Volunteer '{volunteer_id}' not found", 404)

    claim_id = "c_" + uuid4().hex[:10]
    now = _utc_now()
    claim = {
        "claim_id": claim_id,
        "bundle_id": bundle_id,
        "volunteer_id": volunteer_id,
        "request_id": request_id,
        "status": "reserved",
        "created_at": now,
        "updated_at": now,
    }
    transact_items = [
        {
            "Put": {
                "TableName": table_name,
                "Item": _serialize(
                    {
                        "pk": f"REQ#{request_id}",
                        "entity_type": "req",
                        "request_id": request_id,
                        "claim_id": claim_id,
                        "bundle_id": bundle_id,
                        "volunteer_id": volunteer_id,
                    }
                ),
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        },
        {
            "Put": {
                "TableName": table_name,
                "Item": _serialize(
                    {
                        "pk": f"CLAIM#{claim_id}",
                        "entity_type": "claim",
                        **claim,
                    }
                ),
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        },
        {
            "Update": {
                "TableName": table_name,
                "Key": _serialize({"pk": f"BUNDLE#{bundle_id}"}),
                "UpdateExpression": "SET live_claim_id = :c",
                "ConditionExpression": "attribute_exists(pk) AND attribute_not_exists(live_claim_id)",
                "ExpressionAttributeValues": _serialize({":c": claim_id}),
            }
        },
    ]

    for attempt in range(MAX_RETRIES + 1):
        try:
            client.transact_write_items(TransactItems=transact_items)
            return (claim, True)
        except ClientError as exc:
            code = _client_error_code(exc)
            if code == "TransactionCanceledException":
                reasons = _cancellation_codes(exc)
                if any(r in RETRYABLE_REASONS for r in reasons):
                    if attempt < MAX_RETRIES:
                        _backoff_sleep()
                        replay = _classify_claim_state(
                            client, table_name, request_id, bundle_id, volunteer_id, claim_id
                        )
                        if replay is not None:
                            return replay
                        continue
                    raise _busy_error() from exc

                if "ConditionalCheckFailed" in reasons:
                    replay = _classify_claim_state(
                        client, table_name, request_id, bundle_id, volunteer_id, claim_id
                    )
                    if replay is not None:
                        return replay
                    if attempt < MAX_RETRIES:
                        _backoff_sleep()
                        continue
                    raise _busy_error() from exc

                raise

            if code in RETRYABLE_CLIENT_ERRORS:
                if attempt < MAX_RETRIES:
                    _backoff_sleep()
                    replay = _classify_claim_state(
                        client, table_name, request_id, bundle_id, volunteer_id, claim_id
                    )
                    if replay is not None:
                        return replay
                    continue
                raise _busy_error() from exc

            raise

    raise _busy_error()


def _load_and_check_claim(client, table_name, claim_id, volunteer_id):
    item = _get_item(client, table_name, f"CLAIM#{claim_id}")
    if item is None:
        raise StoreError("NOT_FOUND", f"Claim '{claim_id}' not found", 404)
    if item["volunteer_id"] != volunteer_id:
        raise StoreError(
            "WRONG_VOLUNTEER",
            "Only the volunteer who holds this claim can modify it",
            403,
        )
    if item["status"] != "reserved":
        raise StoreError(
            "INVALID_STATE",
            f"Claim is already {item['status']}",
            409,
        )
    return _item_to_claim(item)


def cancel_claim(claim_id, volunteer_id, db_path=None):
    """Atomically cancel a reserved claim and release live_claim_id on its bundle."""
    del db_path
    _validate_id(claim_id, "claim_id")
    _validate_id(volunteer_id, "volunteer_id")

    client = _get_client()
    table_name = _get_table_name()
    claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)

    for attempt in range(MAX_RETRIES + 1):
        now = _utc_now()
        transact_items = [
            {
                "Update": {
                    "TableName": table_name,
                    "Key": _serialize({"pk": f"CLAIM#{claim_id}"}),
                    "UpdateExpression": "SET #status = :cancelled, updated_at = :now",
                    "ConditionExpression": "#status = :reserved AND volunteer_id = :vol",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": _serialize(
                        {
                            ":cancelled": "cancelled",
                            ":reserved": "reserved",
                            ":vol": volunteer_id,
                            ":now": now,
                        }
                    ),
                }
            },
            {
                "Update": {
                    "TableName": table_name,
                    "Key": _serialize({"pk": f"BUNDLE#{claim['bundle_id']}"}),
                    "UpdateExpression": "REMOVE live_claim_id",
                    "ConditionExpression": "live_claim_id = :claim_id",
                    "ExpressionAttributeValues": _serialize({":claim_id": claim_id}),
                }
            },
        ]
        try:
            client.transact_write_items(TransactItems=transact_items)
            claim["status"] = "cancelled"
            claim["updated_at"] = now
            return claim
        except ClientError as exc:
            code = _client_error_code(exc)
            if code == "TransactionCanceledException":
                reasons = _cancellation_codes(exc)
                if any(r in RETRYABLE_REASONS for r in reasons):
                    if attempt < MAX_RETRIES:
                        _backoff_sleep()
                        claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)
                        continue
                    raise _busy_error() from exc

                if "ConditionalCheckFailed" in reasons:
                    claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)
                    if attempt < MAX_RETRIES:
                        _backoff_sleep()
                        continue
                    raise _busy_error() from exc

                raise

            if code in RETRYABLE_CLIENT_ERRORS:
                if attempt < MAX_RETRIES:
                    _backoff_sleep()
                    claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)
                    continue
                raise _busy_error() from exc

            raise

    raise _busy_error()


def deliver_claim(claim_id, volunteer_id, db_path=None):
    """Conditionally transition a reserved claim to delivered while keeping live_claim_id."""
    del db_path
    _validate_id(claim_id, "claim_id")
    _validate_id(volunteer_id, "volunteer_id")

    client = _get_client()
    table_name = _get_table_name()
    claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)

    for attempt in range(MAX_RETRIES + 1):
        now = _utc_now()
        try:
            client.update_item(
                TableName=table_name,
                Key=_serialize({"pk": f"CLAIM#{claim_id}"}),
                UpdateExpression="SET #status = :delivered, updated_at = :now",
                ConditionExpression="#status = :reserved AND volunteer_id = :vol",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues=_serialize(
                    {
                        ":delivered": "delivered",
                        ":reserved": "reserved",
                        ":vol": volunteer_id,
                        ":now": now,
                    }
                ),
            )
            claim["status"] = "delivered"
            claim["updated_at"] = now
            return claim
        except ClientError as exc:
            code = _client_error_code(exc)
            if code == "ConditionalCheckFailedException":
                claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)
                if attempt < MAX_RETRIES:
                    _backoff_sleep()
                    continue
                raise _busy_error() from exc

            if code in RETRYABLE_CLIENT_ERRORS:
                if attempt < MAX_RETRIES:
                    _backoff_sleep()
                    claim = _load_and_check_claim(client, table_name, claim_id, volunteer_id)
                    continue
                raise _busy_error() from exc

            raise

    raise _busy_error()


def reset_demo(scenario, db_path=None):
    """Delete claim and request items and reseed scenario when BLANKETRUN_DEMO=1."""
    del db_path
    if os.environ.get("BLANKETRUN_DEMO") != "1":
        raise StoreError(
            "BAD_REQUEST",
            "Demo reset is disabled unless BLANKETRUN_DEMO=1",
            422,
        )
    if not isinstance(scenario, str) or scenario not in VALID_SCENARIOS:
        raise StoreError(
            "BAD_REQUEST",
            f"Unknown scenario '{scenario}'. Expected one of: {', '.join(VALID_SCENARIOS)}",
            422,
        )
    client = _get_client()
    table_name = _get_table_name()
    _seed_scenario(client, table_name, scenario)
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
