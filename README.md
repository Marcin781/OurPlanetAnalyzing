# OurPlanetAnalyzing

> **Status:** deployed engineering prototype. `main` is the primary development and release branch. The Render service `ourplanet-analyzing` is live and follows `main`; this is not a claim of scientific validation or complete provider coverage. See [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) and [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md).

## Operational status (2027-01-02)

- Security hardening, PWA offline improvements, and container hardening are merged to `main`.
- GitHub CI, CodeQL, dependency audit, and the container vulnerability workflow passed for the deployed commit `7e9d34a160c546e7a44db832ff716f303f561867` (2027-01-02).
- Render deploy `dep-dcsck42fngtc73f61gh0` for that commit completed with status `live`; Render uses `/status` as its health-check path.
- Azure is a separate, optional deployment target and has not been verified. Its OIDC secrets/federated credential still need configuration.

## Azure OIDC setup

The Azure deployment workflow uses GitHub Actions OIDC (no client secret). Configure the following as **Environment secrets** in GitHub under **Settings → Environments → azure**:

- `AZURE_CLIENT_ID` — application (client) ID of the Microsoft Entra app/service principal.
- `AZURE_TENANT_ID` — Microsoft Entra tenant ID.
- `AZURE_SUBSCRIPTION_ID` — Azure subscription ID.
- `OPENAI_API_KEY` — optional OpenAI API key used by the Planet Agent; without it, the core application still deploys and the agent endpoint returns HTTP 503.
- `PLANET_AGENT_API_TOKEN` — optional; if set, use a random value of at least 32 characters.

In Microsoft Entra ID, add a **federated credential** to the app registration/service principal with:

- Issuer: `https://token.actions.githubusercontent.com`
- Subject: `repo:Marcin781/OurPlanetAnalyzing:environment:azure`
- Audience: `api://AzureADTokenExchange`

Assign the service principal an Azure role with the permissions required to create/update the resource group and Azure Container Apps resources (for a first deployment, an appropriately scoped Contributor assignment is commonly used). The subscription must have the required providers available. Do not put credential values in source control or paste them into chat.

If the preflight step reports missing secrets, add them to the `azure` environment, not only to repository-level secrets. If OIDC still fails after the values are present, verify the federated credential issuer, subject and audience exactly; also confirm that the service principal has an appropriate role assignment on the target subscription/resource group.

## Quick map

- `main` — primary development and release branch, deployed on Render.
- `planet-dashboard-mvp` — legacy Dziennik Planety/PostgreSQL branch, retained for history and database recovery.
- `codex/*`, `audit-*`, `refactor-*` — historical development branches; do not use for new features.

### Main files

- `app.py` — FastAPI routes and PWA home page.
- `data_sources.py` — external data providers and data quality.
- `docs/DATA_SOURCES.md` — provider coverage, NOAA token setup and scientific limitations.
- `planet_journal.py` — Dziennik Planety.
- `planet_agent.py` — optional AI agent.
- `security_guard.py` — deterministic security baseline.
- `analysis/trends.py` — trends and anomalies.
- `manifest.webmanifest` / `sw.js` — PWA.
- `tests/` — automated tests.

### Safe workflow

`main` → change → tests → GitHub CI → Render deploy → `/status` check.

**Database exports stay private and must not be committed to this public repository.**

---

OurPlanetAnalyzing is a FastAPI application and API for exploring climate, environmental and geophysical topics with explicit source metadata and a defensive application-security layer.

> **Current status:** working engineering prototype. Live NASA POWER temperature data is available for representative analysis points. Results are not automatically treated as scientific forecasts or area-weighted regional measurements.

## Features

- Web interface at `/`
- `POST /analyze` for deterministic topic analysis
- `POST /generate-report` for JSON or Markdown reports
- `POST /agent/analyze` for the Planet Agent (requires `X-API-Key`)
- `GET /status` health/status endpoint
- `GET /security/status` non-sensitive Security Guard telemetry
- `GET /security/events` recent redacted security events (requires `X-API-Key`)
- OpenAPI documentation at `/docs`
- Live NASA POWER temperature retrieval for Poland, Polish voivodeships, voivodeship-capital cities and Central/Eastern Europe
- `/sources` provider registry and optional authenticated NOAA NCEI CDO station-data adapter
- `/sources/noaa/station-data` for explicitly selected NOAA station/date-range queries
- Automated smoke tests and pytest
- Docker support
- Non-root container user and container health check
- Deterministic Security Guard for high-confidence request probes

## Planet Agent

The Planet Agent uses the OpenAI Agents SDK and defaults to the configured `OPENAI_MODEL` value, currently the configured `OPENAI_MODEL` value (the Render service currently has no `OPENAI_API_KEY` configured).. It has a deterministic NASA POWER data tool and is instructed to distinguish observations from interpretation, disclose data limitations and avoid inventing measurements or risk scores.

Set the API key only in the runtime environment; never commit it to GitHub. It is optional for the core application; the Planet Agent remains unavailable without it:

```text
OPENAI_API_KEY=<your key>
OPENAI_MODEL=<supported-model-id>
PLANET_AGENT_API_TOKEN=<at-least-32-character-random-token>
```

`PLANET_AGENT_API_TOKEN` protects the paid `/agent/analyze` endpoint. Use a randomly generated value of at least 32 characters and send it in the `X-API-Key` request header. If the token is missing or shorter than 32 characters, the endpoint fails closed with HTTP 503; missing or invalid caller tokens receive HTTP 401. Keep both secrets in the hosting provider's secret/environment settings, never in source control. The deterministic `/analyze` endpoint remains public for the browser interface.

## Security Guard

The application includes a defensive, deterministic request guard. It can block a limited set of high-confidence probes such as path traversal, common XSS/SQL-injection patterns, selected SSRF indicators and selected command-injection probes.

Security events are emitted as structured JSON log records and retained in a bounded in-process buffer (500 events). The authenticated `/security/events` endpoint exposes redacted metadata only; client addresses are replaced with process-scoped fingerprints, and request bodies and secret headers are never stored. For multi-replica production use, forward logs to a centralized access-controlled store with retention and integrity controls.

The guard is intentionally **not** described as protection against every known attack. It is a baseline layer. Production hardening should also include TLS/WAF/rate limiting at the edge, authentication for other privileged endpoints where required, dependency/container scanning, secret management, centralized immutable logs, alerting, backups and incident-response procedures.

The Security Guard does not give an AI model direct destructive control over the application. Security decisions are bounded by deterministic policy.

## Local development

### Windows

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Then open `http://127.0.0.1:8000` or `http://127.0.0.1:8000/docs`.

## Docker

```bash
docker compose up --build -d
```

Check health:

```bash
curl http://127.0.0.1:8000/status
```

Stop the service:

```bash
docker compose down
```

## Testing

```bash
python -m pytest -q
python smoke_test.py
```

CI compiles all application modules, runs pytest and the smoke test, and validates that generated OpenAPI JSON/YAML can be parsed.

## Data methodology

NASA POWER temperature data is fetched live for the configured analysis points for 2019–2025. A representative point is not an area-weighted polygon average. The application exposes retrieval timestamps and source URLs where applicable.

## Roadmap

1. Configure NOAA provider and caller tokens on Render, then validate station queries against a documented station.
2. Integrate Copernicus CDS with a selected dataset, credentials, reproducible retrieval and tests.
3. Add Polish hydrology observations from an appropriate national/EU source; USGS is primarily US coverage.
4. Add validated grid/polygon aggregation rather than presenting representative points as regional averages.
5. Extend data-quality, provenance, uncertainty and cross-source consistency tests.
6. Add external uptime/endpoint checks and centralized security event retention before scaling.

## Scientific-use disclaimer

This project is an engineering prototype. Live data retrieval does not by itself make the analysis a validated scientific forecast or environmental advisory service. Interpretations must respect the stated source, period, spatial method and uncertainty limitations.
