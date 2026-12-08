# Implementation guide from zero knowledge

## Start-up path

`app.main:create_app()` assembles the FastAPI application, routes, CORS rules, logging, SQL metadata, cache, and `QueryService`. FastAPI's lifespan creates the database tables for local use and tries to connect to Redis only when enabled. The API is independently usable through REST/Swagger without the dashboard.

## Request path in code

1. `app/schemas/request.py` validates input and limits query size/quality options.
2. `app/core/security.py` applies process-local rate limiting and selects the tenant header. It is partitioning, not authentication.
3. `app/services/query_service.py` asks the cache embedding service to encode a query, records latency, and calls `SemanticCache.lookup`.
4. `app/cache/embeddings.py` uses Sentence Transformers (`all-MiniLM-L6-v2`) by default; deterministic hashing is available only when `EMBEDDING_PROVIDER=hash` is explicitly selected for offline/test use.
5. `app/cache/semantic_cache.py` enforces the cache policy, exact match, vector similarity, metadata and tenant filters, TTL and deletion. It uses memory unless Redis Stack is configured.
6. `app/routing/router.py` classifies task complexity and creates an explainable decision. `rules` is default; `scoring` is optional.
7. `app/llm/provider.py` selects mock or HTTP provider. `QueryService` retries only once through the other configured model after failure/empty output.
8. `app/llm/cost_calculator.py` estimates token usage and configured-price costs. Provider usage is used when present.
9. `app/database/models.py` and `connection.py` persist non-content request telemetry. `app/api/routes.py` aggregates these events for metrics and dashboard use.
10. `dashboard/` displays data fetched from the analytics/health endpoints.

## Development milestones represented in this repository

The modules are intentionally separable: API/config and local mock first; provider/embedding adapters next; cache policies and routing next; telemetry and evaluation next; dashboard, tests, migrations and Compose last. Run the test suite before changing an interface. Document model/pricing/embedding changes and their effective version.

## Extension points

- `app/llm/token_counter.py` optionally uses `tiktoken` when installed and otherwise exposes the explicit character-based approximation; provider-reported usage takes precedence.
- Add models and capability/pricing profiles in settings and `ModelRouter.models()`; avoid embedding model names in service logic.
- Add reviewed task classifiers and latency/quality profiles in the router.
- Add cache namespaces for auth roles, locale, prompt version, tool context, and tenant configuration.
- Add a provider adapter by implementing the async `generate(query, model)` contract and returning usage and latency.
- Add quality evaluation with labeled fixtures and human review, not a generic confidence score.

## Local verification

`pytest -q` runs unit and API tests with deterministic mocks. `python scripts/benchmark.py` creates the explicitly simulated report. `npm run build` validates dashboard compilation. `alembic upgrade head` applies DB schema changes explicitly. Docker Compose requires Docker installed and is not a substitute for cloud security configuration.
