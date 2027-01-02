from fastapi.testclient import TestClient

from app import app
from security_guard import inspect_request


client = TestClient(app)


def test_path_traversal_is_blocked():
    response = client.get("/search?q=%2e%2e%2fsecret")
    assert response.status_code == 403
    payload = response.json()
    assert payload["category"] == "path_traversal"
    assert payload["severity"] == "critical"
    assert payload["event_id"].startswith("sec-")


def test_normal_request_is_not_blocked():
    findings = inspect_request("/status", "", "GET")
    assert findings == []


def test_security_status_is_non_sensitive():
    response = client.get("/security/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is True
    assert payload["mode"] == "deterministic_guard"


def test_sql_injection_in_json_body_is_blocked():
    response = client.post(
        "/analyze",
        json={"question": "show me union select secret data", "output_format": "json"},
    )
    assert response.status_code == 403
    assert response.json()["category"] == "sql_injection"


def test_oversized_api_body_is_rejected_before_validation():
    response = client.post(
        "/analyze",
        content='{"question":"' + ("x" * (17 * 1024)) + '"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
