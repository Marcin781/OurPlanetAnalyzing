# Repository guidance for coding agents

## Project scope

OurPlanetAnalyzing is a FastAPI-based environmental and climate-data prototype. Preserve the existing API contracts, PWA behavior, Planet Journal, Legnica modules, and defensive Security Guard unless a task explicitly requires changing them.

## Before changing code

1. Read the relevant implementation, tests, and documentation before editing.
2. Check the current branch and working tree. Make changes on a feature or maintenance branch, never directly on `main`.
3. Identify the source, units, spatial/temporal coverage, retrieval time, and limitations of any external data being introduced.
4. Do not invent measurements, source coverage, scientific certainty, or deployment status.

## Implementation standards

- Keep API keys and credentials in environment variables or the hosting provider's secret store. Never commit secrets, tokens, private exports, or production data.
- Validate external input at API boundaries and return appropriate HTTP status codes.
- Handle provider timeouts, HTTP errors, malformed responses, missing values, and rate limits explicitly.
- Keep provider provenance with returned data: provider, dataset/parameter, location or station, period, units, retrieval timestamp, and source URL where available.
- Distinguish observations, forecasts, reanalysis, derived indicators, and model interpretations. Label indicative scores as indicative; do not present them as verified observations.
- Do not silently combine measurements with different units, temporal resolutions, spatial footprints, or methodologies. Normalize and document them first.
- Keep security controls deterministic and bounded. Do not give an AI agent unrestricted destructive access to the application or infrastructure.
- Update relevant documentation, API descriptions, and smoke tests when behavior or endpoints change.

## Validation before opening or updating a pull request

Run the checks relevant to the change, and normally run the full project checks:

```bash
python -m compileall -q .
python -m pytest -q
python smoke_test.py
```

If a check cannot be run locally, state that clearly in the PR. Never report a test as passing unless its result is available and corresponds to the latest commit.

After pushing a commit:

1. Wait for GitHub Actions checks for the exact latest head SHA.
2. Inspect the complete CI result and fix failures before describing the PR as ready.
3. Review all Sourcery feedback on the pull request, including inline comments and the overall review.
4. Address actionable findings in code or documentation. If a finding is not applicable, explain why in a concise PR reply rather than silently ignoring it.
5. After fixes, push the changes and wait for CI and the automated review to run again. Re-check the latest commit SHA; results for an older commit do not validate newer changes.
6. Summarize unresolved findings, skipped checks, and deployment blockers explicitly.

## Pull requests and releases

- Use focused branches and descriptive commit messages.
- Include the purpose, implementation details, tests run, data limitations, and operational impact in the PR description.
- Do not merge a PR, change production settings, or trigger a production deployment unless the user explicitly authorizes that action.
- A successful CI run is not proof that a cloud deployment succeeded. Verify deployment health separately through the hosting provider and the application's health endpoint.
- Keep Render as the primary deployment target unless the project owner changes that decision. Treat Azure as secondary until its OIDC configuration and deployed revision have been verified.
