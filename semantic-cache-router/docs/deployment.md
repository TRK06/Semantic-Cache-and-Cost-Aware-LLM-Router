# Deployment guide

## Local container stack

Requires Docker Engine and Docker Compose plugin. In the project root:

```bash
cp .env.example .env
# The sample enables INSTALL_EMBEDDINGS=true and EMBEDDING_PROVIDER=sentence-transformers.
python scripts/benchmark.py   # optional: refresh the simulated offline report
# docker compose config
docker compose up --build
```

The first image build installs Sentence Transformers and first model initialization may download weights; plan for network, memory, disk, and cold-start time. For an explicit lightweight offline fallback, use `EMBEDDING_PROVIDER=hash` and set `INSTALL_EMBEDDINGS=false`. If the learned model is missing, fails to load, or has the wrong dimension, health reports degraded semantic availability; exact normalized lookup and exact cache search continue, while semantic reuse remains unavailable. The service does not silently claim hash embeddings are semantic. Semantic reuse is separately opt-in with `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=true` and should remain off until representative answer-equivalence evaluation supports enabling it.

API is port 8000, dashboard port 5173. Compose starts PostgreSQL, Redis Stack and the API; Redis Stack provides RediSearch vector index commands. If Redis is unavailable, the process-local cache is used; exact operations work without embeddings, while semantic operations require an available configured embedding backend and explicit opt-in. Redis index dimension/schema is validated at connection; old or incompatible indexes require an explicit migration/recreation. The local Postgres user/password in Compose are development-only.

## Managed deployment outline

1. Provision PostgreSQL and Redis Stack/RediSearch with private networking, TLS, least-privilege credentials, persistence, backup/restore, retention and alerting.
2. Use a secret manager for DB/Redis/provider credentials. Do not bake `.env` or API keys into the image.
3. Set `DATABASE_URL`, `REDIS_ENABLED=true`, `REDIS_URL`, model identifiers and effective prices, `MODEL_PRICE_ALIASES`, `PRICING_VERSION`, embedding model/dimensions, semantic policy (off by default), output-token cap, temperature, request/coalescing timeouts, TTL, and budget settings identically across instances.
4. Apply schema with `alembic upgrade head` as a controlled release step. Avoid ad hoc `create_all` schema changes in production.
5. Put the API behind authenticated gateway identity. Derive tenant scope from verified claims and overwrite the tenant header. Configure CORS to exact frontend origin(s).
6. Configure distributed rate limits, request/response size limits, atomic tenant budget reservations for strict financial caps, deletion workflows and sensitive-data rules.
7. Add resource requests, concurrency/worker settings, liveness/readiness checks, structured log forwarding, Prometheus scraping, dashboard and alert rules. Redis cache counters are distributed; Redis-unavailable metrics explicitly become incomplete process-local values.
8. Load test with real workload distributions; benchmark quality and cost on representative labeled data before enabling semantic reuse.
9. Rotate credentials; secure and test restores; define incident/rollback plans.

## Operational caveats

The current rate limiter and cache-miss coalescing locks are process-local. Identical misses coalesce only within one API process; multiple workers may still generate duplicates. SQL telemetry stores identifiers and estimated usage but not prompts/responses; Redis contains cached answer text and embeddings and must be treated as sensitive. The per-request cap hard-filters models against a configured estimate and returns 402 if none fit. The SQL monthly ledger atomically reserves conservative maximum configured rates by tenant and UTC month, then commits final estimated usage or releases each hold. This does not account for external callers, ambiguous provider timeouts, estimate error, or invoices. `actual_cost_usd` stays null unless the provider explicitly reports an amount in USD; provider invoices are not independently reconciled. Use TLS and network controls in deployment.
