# Scientific data providers

This document distinguishes live adapters from planned integrations. A provider being listed in the registry does not mean that it has data for every place or date.

## Currently wired

| Provider | Coverage and purpose | Credentials |
|---|---|---|
| NASA POWER | Global gridded climate reference series; used for the current historical temperature profiles | None |
| Open-Meteo | Forecast and archived weather for supported coordinates; used by Legnica weather and indicative mushroom-condition modules | None |
| NOAA NCEI Climate Data Online (CDO) | Station-based historical observations, queried for an explicitly selected station and date range | `NOAA_CDO_TOKEN` |

### NOAA CDO setup

1. Request a free CDO API token from the official [NOAA NCEI token page](https://www.ncei.noaa.gov/cdo-web/token).
2. Store it as the `NOAA_CDO_TOKEN` environment secret in the hosting platform. Never commit it to Git.
3. Create a separate random caller-access token of at least 32 characters and store it as `NOAA_CDO_ACCESS_TOKEN`. This protects the application endpoint; it is not the NOAA provider token.
4. Check `GET /sources` for `noaa-cdo.status = configured`.
5. Query `GET /sources/noaa/station-data?station_id=...&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` using a station identifier that exists in the selected NOAA dataset, and send the caller-access token in the `X-API-Key` header.

The adapter uses the NOAA CDO v2 `/data` endpoint and sends the token in an HTTP header. It returns station observations, provider, dataset, requested period, pagination metadata, retrieval time, and source URL. The API response is not converted into a Polish regional climate average. NOAA CDO's station and dataset coverage must be checked before interpreting results.

## Planned / not yet wired

| Provider | Intended role | Important limitation |
|---|---|---|
| Copernicus Climate Data Store (CDS) | Climate reanalysis and gridded products | Requires a separately configured CDS account/API credential and a selected dataset; not active in this release |
| USGS Water Data | Hydrology and water observations | USGS monitoring coverage is primarily within the United States; it is not a substitute for Polish hydrological monitoring |

## API

- `GET /sources` — provider registry and safe configuration status; never returns secret values.
- `GET /sources/noaa/station-data` — NOAA station observations. Requires `station_id`, `start_date`, and `end_date`; `dataset_id` defaults to `GHCND`, `limit` is capped at 1000, and callers must authenticate with `NOAA_CDO_ACCESS_TOKEN` via `X-API-Key`.

## Scientific interpretation and data quality

- Keep source observations separate; do not silently blend different spatial grids, stations, units, or temporal resolutions.
- Preserve station identifiers, dataset identifiers, source URLs, retrieval timestamps, requested periods, and pagination.
- A missing token, empty result, HTTP error, or unsupported station must be reported as unavailable; never fill missing observations with zero.
- NOAA CDO returns observations for the selected station. It does not by itself establish a representative value for Legnica or Poland.
- Existing NASA POWER regional values use representative points, not area-weighted polygon averages.
- The Legnica mushroom score remains an indicative weather-derived signal, not evidence that mushrooms are present.
- Before a scientific comparison, normalize units and time windows, inspect missingness, and document spatial representativeness.

## Official documentation

- [NOAA CDO API v2](https://www.ncei.noaa.gov/cdo-web/webservices/v2)
- [NOAA CDO token request](https://www.ncei.noaa.gov/cdo-web/token)
- [Copernicus Climate Data Store](https://cds.climate.copernicus.eu/)
- [USGS Water Data APIs](https://api.water.usgs.gov/docs/)
