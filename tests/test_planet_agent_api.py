from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def test_planet_agent_endpoint_validates_question():
    response = client.post("/agent/analyze", json={})
    assert response.status_code == 422


def test_planet_agent_endpoint_requires_openai_key_after_authentication(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("PLANET_AGENT_API_TOKEN", "test-token-0123456789-abcdef-0123456789")

    response = client.post(
        "/agent/analyze",
        json={"question": "Jaka jest temperatura w Polsce?"},
        headers={"X-API-Key": "test-token-0123456789-abcdef-0123456789"},
    )

    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]
