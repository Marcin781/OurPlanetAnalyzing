import pytest
from fastapi.testclient import TestClient

from app import app
from data_sources import fetch_noaa_cdo_station_data


client = TestClient(app)


def test_source_registry_describes_providers_without_secrets(monkeypatch):
    monkeypatch.delenv("NOAA_CDO_TOKEN", raising=False)
    response = client.get("/sources")

    assert response.status_code == 200
    payload = response.json()
    sources = {item["id"]: item for item in payload["sources"]}
    assert sources["nasa-power"]["status"] == "available"
    assert sources["open-meteo"]["status"] == "available"
    assert sources["noaa-cdo"]["status"] == "needs_token"
    assert sources["copernicus-cds"]["status"] == "planned"
    assert "NOAA_CDO_TOKEN" not in str(payload)


def test_noaa_endpoint_requires_token(monkeypatch):
    monkeypatch.delenv("NOAA_CDO_TOKEN", raising=False)
    monkeypatch.setenv("NOAA_CDO_ACCESS_TOKEN", "a" * 40)
    response = client.get(
        "/sources/noaa/station-data",
        params={
            "station_id": "GHCND:TEST",
            "start_date": "2025-01-01",
            "end_date": "2025-01-31",
        },
        headers={"X-API-Key": "a" * 40},
    )

    assert response.status_code == 503
    assert "NOAA_CDO_TOKEN" in response.json()["detail"]


def test_noaa_endpoint_rejects_reversed_date_range(monkeypatch):
    monkeypatch.setenv("NOAA_CDO_ACCESS_TOKEN", "a" * 40)
    response = client.get(
        "/sources/noaa/station-data",
        params={
            "station_id": "GHCND:TEST",
            "start_date": "2025-02-01",
            "end_date": "2025-01-01",
        },
        headers={"X-API-Key": "a" * 40},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_noaa_adapter_returns_provenance_and_never_exposes_token(monkeypatch):
    monkeypatch.setenv("NOAA_CDO_TOKEN", "test-secret-token")

    class FakeResponse:
        url = "https://www.ncei.noaa.gov/cdo-web/api/v2/data?datasetid=GHCND"

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [{"date": "2025-01-01", "datatype": "TMAX", "value": 12}],
                "metadata": {"resultset": {"count": 1}},
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.headers = None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, params, headers):
            self.headers = headers
            assert headers["token"] == "test-secret-token"
            assert params["limit"] <= 1000
            return FakeResponse()

    monkeypatch.setattr("data_sources.httpx.AsyncClient", FakeClient)
    result = await fetch_noaa_cdo_station_data(
        station_id="GHCND:TEST",
        start_date="2025-01-01",
        end_date="2025-01-31",
        limit=5000,
    )

    assert result["provider"] == "NOAA NCEI Climate Data Online"
    assert result["result_count"] == 1
    assert result["pagination"]["limit"] == 1000
    assert result["period"] == {"start": "2025-01-01", "end": "2025-01-31"}
    assert "test-secret-token" not in str(result)


def test_noaa_endpoint_requires_separate_access_token(monkeypatch):
    monkeypatch.setenv("NOAA_CDO_TOKEN", "provider-token")
    monkeypatch.delenv("NOAA_CDO_ACCESS_TOKEN", raising=False)
    response = client.get(
        "/sources/noaa/station-data",
        params={"station_id": "GHCND:TEST", "start_date": "2025-01-01", "end_date": "2025-01-02"},
    )
    assert response.status_code == 503
    assert "NOAA station API access" in response.json()["detail"]


def test_noaa_endpoint_rejects_missing_or_invalid_caller_token(monkeypatch):
    monkeypatch.setenv("NOAA_CDO_TOKEN", "provider-token")
    monkeypatch.setenv("NOAA_CDO_ACCESS_TOKEN", "a" * 40)
    response = client.get(
        "/sources/noaa/station-data",
        params={"station_id": "GHCND:TEST", "start_date": "2025-01-01", "end_date": "2025-01-02"},
    )
    assert response.status_code == 401
