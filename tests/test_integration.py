"""Integration tests: the app against a real Postgres, not SQLite.

Skipped when DATABASE_URL is not set, so a local run without a database stays quiet rather than
red, and CI runs them against the Postgres service container on every push.
"""
import os

import pytest

pytestmark = pytest.mark.integration

needs_pg = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="no DATABASE_URL: not an integration run")

@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)



@needs_pg
def test_health_reports_the_real_engine(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok", body
    assert body.get("database_engine") == "postgres", body
    assert body.get("database_host"), body


@needs_pg
def test_a_data_endpoint_answers_from_postgres(client):
    r = client.get("/status")
    assert r.status_code == 200, r.status_code
    assert len(r.content) > 100, len(r.content)


@needs_pg
def test_the_audit_log_refuses_without_the_token(client):
    r = client.get("/api/audit")
    assert r.status_code in (401, 403), r.status_code


@needs_pg
def test_the_boundary_cases_still_answer(client):
    r = client.get("/api/demo/limits")
    assert r.status_code == 200, r.status_code
    assert len(r.json()["cases"]) >= 5
