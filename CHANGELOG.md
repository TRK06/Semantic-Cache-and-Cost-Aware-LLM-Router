# Changelog

Notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Top-level README with demo GIF, architecture diagram, screenshot gallery, quick start and documentation index.
- `docs/architecture.svg` system diagram, plus Mermaid request-sequence and deployment diagrams.
- `docs/installation.md`: lightweight, full-embeddings and Docker setups; connecting OpenAI, compatible APIs and Ollama.
- `docs/deployment.md`: single-server, managed cloud and Kubernetes guides with a pre-deployment checklist, TLS, updates and backups.
- Rewritten `docs/api_reference.md` covering authentication, errors and examples for every endpoint; committed `docs/openapi.json` and `scripts/export_openapi.py`.
- Demo recording (`docs/demo/`) and `scripts/record_demo.js`; Compare Models screenshot.
- Production dashboard image (`dashboard/Dockerfile`, nginx) and `docker-compose.prod.yml` with a migration step.
- Tests: budget policy, request history, token counting, end-to-end user journeys and an API-docs contract test (113 → 136 passing).
- `requirements-dev.txt`, `tests/README.md`, `CONTRIBUTING.md`.

### Changed

- Tests split into `tests/unit` and `tests/integration`, selectable with `pytest -m unit` / `-m integration`.
- CI runs unit and integration tests separately, publishes coverage, runs PostgreSQL and Redis Stack tests in service containers, applies Alembic migrations to PostgreSQL, builds the dashboard image and smoke-tests the API container.
- `semantic-cache-router/README.md` is now a short guide to the application folder.

## 2026-12-27

### Added

- Live streaming answers over Server-Sent Events, Compare Models page and savings dashboard.
- Optional API-key authentication, per-tenant rate limiting, CORS allow-list, non-root Docker image.
- Real answers from OpenAI-compatible providers and Ollama; clear errors instead of placeholder answers when a provider is misconfigured.

### Fixed

- Failing tests, CI workflow location and configuration hygiene.
- Health diagnostics hidden from unauthenticated callers.

## 2026-12-08 – 2026-12-22

- Initial platform: exact and experimental semantic cache, cost-aware router, budget ledger, telemetry, React dashboard, offline benchmark and evaluation datasets.
