from security_controls import RateLimiter
from security_guard import inspect_request


def test_nested_url_encoding_is_detected():
    findings = inspect_request("/lookup", "q=%25252e%25252e%25252fsecret", "GET")
    assert findings
    assert findings[0].category == "path_traversal"
    assert findings[0].action == "block"


def test_rate_limiter_enforces_route_specific_limit():
    limiter = RateLimiter()
    for _ in range(8):
        allowed, retry = limiter.check("client-a", "/agent/analyze", now=100.0)
        assert allowed is True
        assert retry == 0
    allowed, retry = limiter.check("client-a", "/agent/analyze", now=100.0)
    assert allowed is False
    assert retry == 60


def test_rate_limiter_resets_after_window():
    limiter = RateLimiter()
    for _ in range(8):
        limiter.check("client-a", "/agent/analyze", now=100.0)
    allowed, retry = limiter.check("client-a", "/agent/analyze", now=160.1)
    assert allowed is True
    assert retry == 0


def test_rate_limits_are_isolated_by_client_and_route():
    limiter = RateLimiter()
    for _ in range(8):
        limiter.check("client-a", "/agent/analyze", now=100.0)
    assert limiter.check("client-b", "/agent/analyze", now=100.0)[0] is True
    assert limiter.check("client-a", "/status", now=100.0)[0] is True


def test_analyze_rejects_oversized_question():
    from fastapi.testclient import TestClient
    from app import app

    response = TestClient(app).post(
        "/analyze",
        json={"question": "x" * 4001, "output_format": "json"},
    )
    assert response.status_code == 422


def test_middleware_rejects_oversized_request_body():
    from fastapi.testclient import TestClient
    from app import app

    response = TestClient(app).post(
        "/analyze",
        content=b"x" * 262145,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413

def test_planet_agent_rejects_missing_api_key(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app

    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", "test-token-0123456789-abcdef-0123456789")
    response = TestClient(app).post(
        "/agent/analyze",
        json={"question": "Summarize climate trends"},
    )
    assert response.status_code == 401


def test_planet_agent_fails_closed_when_token_is_not_configured(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app

    monkeypatch.delenv("PLANET_AGENT_API_TOKEN", raising=False)
    response = TestClient(app).post(
        "/agent/analyze",
        json={"question": "Summarize climate trends"},
    )
    assert response.status_code == 503


def test_planet_agent_accepts_valid_api_key(monkeypatch):
    import planet_agent
    from fastapi.testclient import TestClient
    from app import app

    async def fake_run_planet_agent(question: str) -> str:
        return "Test answer"

    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", "test-token-0123456789-abcdef-0123456789")
    monkeypatch.setattr(planet_agent, "run_planet_agent", fake_run_planet_agent)
    response = TestClient(app).post(
        "/agent/analyze",
        json={"question": "Summarize climate trends"},
        headers={"X-API-Key": "test-token-0123456789-abcdef-0123456789"},
    )
    assert response.status_code == 200
    assert response.json() == {"answer": "Test answer"}

def test_planet_agent_rejects_weak_configured_token(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app

    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", "too-short")
    response = TestClient(app).post(
        "/agent/analyze",
        json={"question": "Summarize climate trends"},
    )
    assert response.status_code == 503


def test_security_audit_redacts_client_and_bounds_event_history():
    from security_audit import recent_security_events, record_security_event, security_audit_summary

    for _ in range(510):
        record_security_event("test_event", "medium", "denied", "POST", "/test", 401, "192.0.2.10")
    events = recent_security_events(500)
    assert len(events) == 100
    assert security_audit_summary()["capacity"] == 500
    assert "192.0.2.10" not in str(events)
    assert all("body" not in event and "api_key" not in event for event in events)
    assert all(event["client_fingerprint"] for event in events)


def test_security_events_endpoint_requires_operator_token(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app

    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", "test-token-0123456789-abcdef-0123456789")
    response = TestClient(app).get("/security/events")
    assert response.status_code == 401


def test_security_events_endpoint_returns_redacted_events(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app
    from security_audit import record_security_event

    token = "test-token-0123456789-abcdef-0123456789"
    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", token)
    record_security_event("test_event", "medium", "denied", "POST", "/test", 401, "192.0.2.10")
    response = TestClient(app).get("/security/events?limit=1", headers={"X-API-Key": token})
    assert response.status_code == 200
    assert len(response.json()["events"]) == 1
    assert "192.0.2.10" not in response.text
    assert "client_fingerprint" in response.json()["events"][0]


def test_rate_limiter_bounds_tracked_client_keys_with_lru_eviction():
    limiter = RateLimiter(max_keys=2)

    assert limiter.check("client-a", "/agent/analyze", now=100.0)[0] is True
    assert limiter.check("client-b", "/agent/analyze", now=100.0)[0] is True
    # Touch client-a so client-b becomes the least-recently-used entry.
    assert limiter.check("client-a", "/agent/analyze", now=101.0)[0] is True
    assert limiter.check("client-c", "/agent/analyze", now=101.0)[0] is True

    assert len(limiter._events) == 2
    assert ("client-a", "/agent/analyze") in limiter._events
    assert ("client-b", "/agent/analyze") not in limiter._events
    assert ("client-c", "/agent/analyze") in limiter._events


def test_rate_limiter_rejects_non_positive_key_capacity():
    import pytest

    with pytest.raises(ValueError, match="max_keys must be at least 1"):
        RateLimiter(max_keys=0)


def test_security_response_headers_are_set():
    from fastapi.testclient import TestClient
    from app import app

    response = TestClient(app).get("/status")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"


def test_planet_agent_returns_service_unavailable_without_openai_key(monkeypatch):
    from fastapi.testclient import TestClient
    from app import app

    token = "test-token-0123456789-abcdef-0123456789"
    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", token)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = TestClient(app).post(
        "/agent/analyze",
        json={"question": "Summarize climate trends"},
        headers={"X-API-Key": token},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "OPENAI_API_KEY is not configured"
