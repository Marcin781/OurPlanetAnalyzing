import pytest

from data_sources import assess_monthly_completeness


def test_monthly_completeness_marks_full_series_complete():
    data = {f"2025{month:02d}": 10.0 for month in range(1, 13)}
    result = assess_monthly_completeness(data, 2025, 2025)

    assert result["expected_months"] == 12
    assert result["valid_months"] == 12
    assert result["missing_months"] == 0
    assert result["completeness_ratio"] == 1.0
    assert result["quality"] == "complete"


def test_monthly_completeness_excludes_nasa_missing_sentinel():
    data = {"202501": 1.0, "202502": -999.0, "202503": 3.0}
    result = assess_monthly_completeness(data, 2025, 2025)

    assert result["valid_months"] == 2
    assert result["missing_months"] == 10
    assert result["completeness_ratio"] == round(2 / 12, 3)
    assert result["quality"] == "partial"


def test_monthly_completeness_handles_empty_data():
    result = assess_monthly_completeness({}, 2025, 2025)

    assert result["valid_months"] == 0
    assert result["missing_months"] == 12
    assert result["completeness_ratio"] == 0.0
    assert result["quality"] == "no_valid_data"


def test_mushroom_history_produces_daily_scores():
    from data_sources import calculate_mushroom_history

    result = calculate_mushroom_history({
        "daily": {
            "time": ["2026-09-20", "2026-09-21"],
            "temperature_2m_max": [18.0, 25.0],
            "precipitation_sum": [8.0, 0.0],
            "relative_humidity_2m_mean": [80.0, 50.0],
        }
    })
    assert len(result) == 2
    assert result[0]["score"] > result[1]["score"]
    assert 0 <= result[0]["score"] <= 100


def test_mushroom_conditions_explain_inputs():
    from data_sources import calculate_mushroom_conditions

    result = calculate_mushroom_conditions(
        {
            "current": {"relative_humidity_2m": 80},
            "daily": {"precipitation_sum": [2, 2, 2], "temperature_2m_max": [18, 19, 20]},
        },
        {"daily": {"precipitation_sum": [5, 5, 5]}},
    )
    assert 0 <= result["score"] <= 100
    assert result["level"] in {"słabe", "umiarkowane", "sprzyjające"}
    assert len(result["reasons"]) >= 3
    assert "orientacyjny" in result["warning"]

def test_nasa_power_rejects_invalid_coordinates_before_network_call():
    import pytest
    from data_sources import fetch_nasa_power_temperature
    import asyncio
    with pytest.raises(ValueError, match="latitude must be between"):
        asyncio.run(fetch_nasa_power_temperature(91, 15, 2019, 2025))


def test_nasa_power_rejects_future_or_reversed_years():
    import pytest
    from datetime import datetime, timezone
    from data_sources import fetch_nasa_power_temperature
    import asyncio
    with pytest.raises(ValueError, match="on or before"):
        asyncio.run(fetch_nasa_power_temperature(50, 15, 2025, 2019))
    with pytest.raises(ValueError, match="years must be between"):
        asyncio.run(fetch_nasa_power_temperature(50, 15, 1980, datetime.now(timezone.utc).year))


def test_open_meteo_forecast_validates_coordinates_and_days():
    import pytest
    from data_sources import fetch_open_meteo_forecast
    import asyncio
    with pytest.raises(ValueError, match="forecast_days"):
        asyncio.run(fetch_open_meteo_forecast(50, 15, 0))
    with pytest.raises(ValueError, match="longitude"):
        asyncio.run(fetch_open_meteo_forecast(50, 181, 7))


def test_open_meteo_archive_limits_requested_history():
    import pytest
    from data_sources import fetch_open_meteo_recent_weather
    import asyncio
    with pytest.raises(ValueError, match="days"):
        asyncio.run(fetch_open_meteo_recent_weather(50, 15, 365))

def test_noaa_cdo_rejects_date_ranges_over_one_year_before_network_call():
    import asyncio
    import pytest
    from data_sources import fetch_noaa_cdo_station_data
    with pytest.raises(ValueError, match="must not exceed"):
        asyncio.run(fetch_noaa_cdo_station_data("GHCND:TEST", "2024-01-01", "2025-01-03", token="x"))


def test_noaa_cdo_rejects_invalid_limits_before_network_call():
    import asyncio
    import pytest
    from data_sources import fetch_noaa_cdo_station_data
    with pytest.raises(ValueError, match="limit must be an integer"):
        asyncio.run(fetch_noaa_cdo_station_data("GHCND:TEST", "2024-01-01", "2024-01-02", limit="not-a-number", token="x"))


@pytest.mark.parametrize("token", ["bad\\nheader", "bad\\rheader", "bad\nheader", "bad\rheader"])
def test_noaa_cdo_rejects_header_injection_in_token(token):
    import asyncio
    import pytest
    from data_sources import fetch_noaa_cdo_station_data
    with pytest.raises(ValueError, match="invalid format"):
        asyncio.run(fetch_noaa_cdo_station_data("GHCND:TEST", "2024-01-01", "2024-01-02", token=token))
