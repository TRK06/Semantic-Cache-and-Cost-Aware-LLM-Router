# Troubleshooting guide

## API fails during startup

- Confirm the active virtual environment and install `pip install -r requirements-embeddings.txt` for the default Sentence Transformers backend (or base `requirements.txt` plus explicit `EMBEDDING_PROVIDER=hash` for offline use).
- Verify `DATABASE_URL` driver matches installed dependencies (`sqlite+aiosqlite` locally, `postgresql+asyncpg` for PostgreSQL).
- Check whether another process is using the port: `uvicorn app.main:app --reload --port 8001`.

## Redis is unavailable or no semantic matches appear

- The default is `REDIS_ENABLED=false`; in that mode memory caching is expected.
- Enabled mode needs Redis Stack/RediSearch, not plain Redis. Check `/api/v1/health` for Redis state.
- Ensure `REDIS_URL` is reachable and index vector dimensions match the embedder.
- Check `/api/v1/health`: a model load error or dimension mismatch reports `embedding_backend=unavailable`, marks health degraded, and bypasses caching; the service will not silently use hashes.
- Memory fallback has no cross-process persistence. A successful fallback should not be interpreted as Redis integration verification.
- Check tenant, `knowledge_base_version`, exact metadata equality and `SEMANTIC_THRESHOLD`. Hash embeddings are a simple explicit offline/test fallback. Use Sentence Transformers and calibrate against reviewed labeled positives and hard negatives.

## Cache hit looks unsafe

A vector score is not a correctness guarantee. Increase threshold or disable caching; make sure every changing context is represented in metadata/version/tenant. Cache safety examples use an incomplete text blocklist, not a PII classifier. Add explicit application policies and labeled regression tests before live reuse.

## Query returns 502

Check provider selection and key/base/model configuration. The API response intentionally hides exception internals. Logs record request ID and exception type (not prompt, response, or secret). The application makes at most one fallback attempt. Try mock mode first to separate service plumbing from provider credentials.

## Query returns 402

The per-request limit or remaining monthly estimated-cost limit is below every model satisfying the requested quality. Review `detail.budget_type`, `limit_usd`, and `minimum_estimated_cost_usd`. No over-budget model is selected. Monthly accounting uses an atomic tenant/month SQL ledger: concurrent requests contend on the same conditional reservation, so they cannot independently spend the same remaining balance. Amounts remain estimates, not invoice reconciliation.

## Dashboard shows blank or missing values

Start backend and dashboard separately; check API base URL in `dashboard/.env.local`. Confirm browser CORS access and matching tenant selection (`default` unless header is set). Health and analytics have independent error states. Empty KPI values mean the API did not return data or no requests have been recorded.

## Migration failures

Use a clean test DB to validate migrations. Avoid applying `alembic upgrade head` to a schema created by `Base.metadata.create_all` without an Alembic version table. For local experiments, use a distinct `DATABASE_URL` path and remove the file after validation.

## Compose/Docker failures

Docker was unavailable in the implementation environment. Install Docker Engine with Compose plugin, run `docker compose config`, then `docker compose up --build`. PostgreSQL credentials in Compose are demo-only; replace them for any shared environment.

## Costs don't match invoices

The service uses configured model rates and provider token usage where supplied; other cases estimate tokens as characters divided by four. Check the model, effective date, cache hits, pricing version, configured output-token cap, provider discounts and invoice units. Telemetry `estimated_cost_usd` is not actual billed cost. `/api/v1/cache/stats` labels Redis-distributed counts separately from incomplete process-local fallback data.
