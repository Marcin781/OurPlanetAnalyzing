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
