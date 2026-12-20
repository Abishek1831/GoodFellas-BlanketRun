"""Real HTTP two-volunteer race check against `chalice local`."""

import sys
import threading
import time
import uuid

import requests

DEFAULT_BASE_URL = "http://localhost:8000"


def main():
    base_url = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE_URL).rstrip("/")
    run_id = uuid.uuid4().hex[:8]

    reset_resp = requests.post(
        f"{base_url}/demo/reset",
        params={"scenario": "last_bundle"},
        timeout=5,
    )
    if reset_resp.status_code != 200:
        print(f"Reset failed: {reset_resp.status_code} {reset_resp.text}")
        return 1

    contestants = [
        ("v_asha", f"http-race-asha-{run_id}"),
        ("v_ravi", f"http-race-ravi-{run_id}"),
    ]
    barrier = threading.Barrier(len(contestants))
    results = [None] * len(contestants)
    t0 = time.perf_counter()

    def worker(idx, volunteer_id, request_id):
        payload = {
            "bundle_id": "b_006",
            "volunteer_id": volunteer_id,
            "request_id": request_id,
        }
        barrier.wait(timeout=5)
        start = time.perf_counter()
        try:
            resp = requests.post(f"{base_url}/claims", json=payload, timeout=10)
            end = time.perf_counter()
            results[idx] = {
                "volunteer_id": volunteer_id,
                "status": resp.status_code,
                "body": resp.text,
                "start_ms": (start - t0) * 1000.0,
                "end_ms": (end - t0) * 1000.0,
                "rtt_ms": (end - start) * 1000.0,
            }
        except Exception as exc:
            end = time.perf_counter()
            results[idx] = {
                "volunteer_id": volunteer_id,
                "status": None,
                "body": repr(exc),
                "start_ms": (start - t0) * 1000.0,
                "end_ms": (end - t0) * 1000.0,
                "rtt_ms": (end - start) * 1000.0,
            }

    threads = [
        threading.Thread(target=worker, args=(idx, vol, req_id))
        for idx, (vol, req_id) in enumerate(contestants)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    for res in results:
        print(
            f"{res['volunteer_id']}: status={res['status']} "
            f"start={res['start_ms']:.2f}ms end={res['end_ms']:.2f}ms "
            f"rtt={res['rtt_ms']:.2f}ms body={res['body']}"
        )

    overlap = (
        results[0]["start_ms"] < results[1]["end_ms"]
        and results[1]["start_ms"] < results[0]["end_ms"]
    )
    print(f"client_intervals_overlap={overlap}")

    board_resp = requests.get(f"{base_url}/board", timeout=5)
    if board_resp.status_code != 200:
        print(f"GET /board failed: {board_resp.status_code} {board_resp.text}")
        return 1

    counts = board_resp.json()["counts"]
    print(f"counts={counts}")

    statuses = sorted(res["status"] for res in results if res["status"] is not None)
    expected_counts = {"available": 0, "reserved": 1, "delivered": 5, "total": 6}
    if statuses != [201, 409]:
        print(f"FAIL: expected statuses [201, 409], got {statuses}")
        return 1
    if counts != expected_counts:
        print(f"FAIL: expected counts {expected_counts}, got {counts}")
        return 1

    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
