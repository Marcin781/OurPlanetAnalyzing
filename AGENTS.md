# Repository guidance for coding agents

## Project scope
OurPlanetAnalyzing is a FastAPI-based environmental and climate-data prototype. Preserve the existing API contracts, PWA behavior, Planet Journal, Legnica modules, and defensive Security Guard unless a task explicitly requires changing them.

## Before changing code
1. Read the relevant implementation, tests, and documentation before editing.
2. Make changes on a feature or maintenance branch, never directly on `main`.
3. Identify the source, units, spatial/temporal coverage, retrieval time, and limitations of external data.
4. Do not invent measurements, source coverage, scientific certainty, or deployment status.

## Implementation standards
- Keep API keys and credentials in environment variables or the hosting provider's secret store. Never commit secrets, tokens, private exports, or production data.
- Validate external input at API boundaries and return appropriate HTTP status codes.
- Handle provider timeouts, HTTP errors, malformed responses, missing values, and rate limits explicitly.
- Preserve provenance: provider, dataset/parameter, location or station, period, units, retrieval timestamp, and source URL where available.
- Distinguish observations, forecasts, reanalysis, derived indicators, and model interpretations. Label indicative scores as indicative.
- Do not silently combine measurements with different units, temporal resolutions, spatial footprints, or methodologies.
- Keep security controls deterministic and bounded. Do not give an AI agent unrestricted destructive access to application or infrastructure.
- Update relevant documentation, API descriptions, and smoke tests when behavior or endpoints change.

## Validation
Normally run:
```bash
python -m compileall -q .
python -m pytest -q
python smoke_test.py
```
Never report a check as passing unless its result corresponds to the latest commit.

After pushing a commit, wait for GitHub Actions on the exact head SHA, inspect all results, address actionable automated-review feedback, and re-check the latest SHA after fixes. State skipped checks and blockers explicitly.

## Pull requests and releases
- Use focused branches and descriptive commit messages.
- Include purpose, implementation details, tests, data limitations, and operational impact in PR descriptions.
- Do not merge a PR, change production settings, or trigger production deployment without explicit project-owner authorization.
- CI success is not proof of cloud deployment. Verify hosting-provider deployment and application health separately.
- Keep Render as the primary deployment target. Treat Azure as secondary until OIDC and its deployed revision are verified.
