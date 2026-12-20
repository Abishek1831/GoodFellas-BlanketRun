"""Thin AWS Chalice HTTP layer for Blanket Run (local via `chalice local`)."""

import json
import os
from pathlib import Path

from chalice import Chalice, Response

from chalicelib.db import StoreError

BACKEND = os.environ.get("BLANKETRUN_BACKEND", "sqlite").strip().lower()
if BACKEND == "dynamodb":
    from chalicelib import store_dynamo as store
elif BACKEND == "sqlite":
    from chalicelib import store
else:
    raise ValueError(
        f"Unsupported BLANKETRUN_BACKEND {BACKEND!r}. Expected 'sqlite' or 'dynamodb'."
    )

app = Chalice(app_name="blanket-run")

INDEX_PATH = Path(__file__).resolve().parent / "chalicelib" / "index.html"
JSON_HEADERS = {"Content-Type": "application/json"}

PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>Blanket Run</title>
  </head>
  <body>
    <h1>Blanket Run</h1>
    <p>This API is served by AWS Chalice. The UI file <code>chalicelib/index.html</code> has not been added yet.</p>
    <p>Inspect the live board state at <a href="/board">/board</a>.</p>
  </body>
</html>
"""

if BACKEND == "sqlite":
    store.init_db()


def _json_response(payload, status_code=200):
    return Response(
        body=json.dumps(payload),
        status_code=status_code,
        headers=JSON_HEADERS,
    )


def _error_response(exc):
    if isinstance(exc, StoreError):
        return _json_response(exc.to_payload(), status_code=exc.status)
    return _json_response(
        {"error": {"code": "INTERNAL", "message": str(exc) or "Internal server error"}},
        status_code=500,
    )


@app.route("/", methods=["GET"], cors=True)
def index():
    if INDEX_PATH.exists():
        html = INDEX_PATH.read_text(encoding="utf-8")
    else:
        html = PLACEHOLDER_HTML
    return Response(
        body=html,
        status_code=200,
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


@app.route("/board", methods=["GET"], cors=True)
def board():
    try:
        return _json_response(store.get_board(), status_code=200)
    except Exception as exc:
        return _error_response(exc)


def _require_json_object():
    try:
        body = app.current_request.json_body
    except Exception as exc:
        raise StoreError("BAD_REQUEST", "Request body must be valid JSON", 422) from exc
    if not isinstance(body, dict):
        raise StoreError("BAD_REQUEST", "Request body must be a JSON object", 422)
    return body


@app.route("/claims", methods=["POST"], cors=True)
def create_claim():
    try:
        body = _require_json_object()
        claim, created = store.claim_bundle(
            body.get("bundle_id"),
            body.get("volunteer_id"),
            body.get("request_id"),
        )
        if created:
            return _json_response({"claim": claim}, status_code=201)
        return _json_response({"claim": claim, "replay": True}, status_code=200)
    except Exception as exc:
        return _error_response(exc)


@app.route("/claims/{claim_id}/cancel", methods=["POST"], cors=True)
def cancel_claim(claim_id):
    try:
        body = _require_json_object()
        claim = store.cancel_claim(claim_id, body.get("volunteer_id"))
        return _json_response({"claim": claim}, status_code=200)
    except Exception as exc:
        return _error_response(exc)


@app.route("/claims/{claim_id}/deliver", methods=["POST"], cors=True)
def deliver_claim(claim_id):
    try:
        body = _require_json_object()
        claim = store.deliver_claim(claim_id, body.get("volunteer_id"))
        return _json_response({"claim": claim}, status_code=200)
    except Exception as exc:
        return _error_response(exc)


@app.route("/demo/reset", methods=["POST"], cors=True)
def demo_reset():
    try:
        params = app.current_request.query_params or {}
        scenario = params.get("scenario", "last_bundle")
        return _json_response(store.reset_demo(scenario), status_code=200)
    except Exception as exc:
        return _error_response(exc)
