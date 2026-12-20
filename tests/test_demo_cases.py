"""The demo has to prove the ugly cases, not describe them."""
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)



def test_the_boundary_cases_are_refused_by_the_app_s_own_rule(client):
    r = client.get("/api/demo/limits")
    assert r.status_code == 200, r.text
    cases = {c["case"]: c["status"] for c in r.json()["cases"]}
    assert cases["zero amount"] == 422
    assert cases["negative amount"] == 422
    assert cases["text where a number belongs"] == 422
    assert cases["an empty body"] == 422
    assert "a duplicate key" in cases


def test_the_empty_state_answers_with_no_rows(client):
    r = client.get("/api/demo/empty")
    assert r.status_code == 200
    assert r.json()["rows"] == 0


def test_a_failed_transaction_leaves_nothing_behind(client):
    r = client.get("/api/demo/rollback")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["error"], "the second insert has to fail for this to be a rollback"
    assert body.get("probe_created") is True, body
    assert body["rows_after"] == body["rows_before"], "the first insert survived the rollback"
    assert body["rolled_back"] is True


def test_the_recording_is_served_by_the_app(client):
    r = client.get("/demo/video")
    assert r.status_code == 200, r.status_code
    assert r.headers["content-type"] == "video/mp4"
    assert len(r.content) > 100_000, len(r.content)
