"""The status payload must carry response times the app measured itself, not only a CI load test.

A p95 that exists only inside a CI run is a number a visitor cannot fetch. /api/status publishes the
p50 and p95 over the last requests this instance answered, with the count they are based on.
"""
from __future__ import annotations

from fastapi.testclient import TestClient


def _client():
    from app.main import app

    return TestClient(app)


def test_the_status_payload_carries_a_server_measured_p50_and_p95():
    from app import perf

    perf.reset()
    client = _client()
    for _ in range(6):
        client.get("/api/health")

    body = client.get("/api/status").json()
    server = body["perf"]["server"]
    assert server["requests"] >= 6, server
    assert server["p50Ms"] is not None and server["p95Ms"] is not None, server
    assert server["measuredBy"], "the page has to say who measured it"
