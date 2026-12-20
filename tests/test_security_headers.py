

def test_every_response_carries_a_content_security_policy():
    from fastapi.testclient import TestClient
    from app.main import app

    r = TestClient(app).get("/api/health")
    policy = r.headers.get("content-security-policy", "")
    assert "default-src 'self'" in policy, policy
    assert "frame-ancestors 'none'" in policy, policy


def test_health_names_the_database_it_reads():
    from fastapi.testclient import TestClient
    from app.main import app

    body = TestClient(app).get("/api/health").json()
    assert body["database_engine"] in ("postgres", "sqlite")
    assert "database_host" in body, body
