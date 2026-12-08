# Operations and troubleshooting

- **Startup reports missing DB driver:** install `requirements.txt`; SQLite uses `aiosqlite`, PostgreSQL requires `asyncpg`.
- **Redis is offline:** default `REDIS_ENABLED=false` is valid. In enabled mode ensure Redis Stack / RediSearch is reachable and vector dimension matches `EMBEDDING_DIMENSIONS`; health reports cache mode. App falls back rather than failing requests.
- **Many cache misses:** verify `cache_enabled`, TTL, tenant, KB version, metadata filters, threshold, and whether safety rules intentionally bypass the query. Sentence Transformers is the default/recommended backend; hash embeddings are an explicit offline/test fallback and are not robust paraphrase models. Tune thresholds with labeled data.
- **Unexpected hit:** raise threshold, add missing metadata/context/version boundaries, review hard negatives, and disable cache for sensitive workloads. Do not rely on semantic score as a correctness guarantee.
- **502 from query:** inspect the request ID and structured log error class, provider key/base/model, timeout, and fallback availability. API response does not disclose secrets.
- **No dashboard records:** send requests using same tenant header; dashboard endpoints default to `default`. Ensure CORS permits the dashboard origin.
- **Docker command unavailable:** install Docker Engine + Compose plugin; the development sandbox used for implementation did not have Docker.
- **Database schema changes:** update SQLAlchemy model and Alembic migration; avoid relying on `create_all` for production upgrades.
- **Metrics differ from billing:** telemetry is based on provider token usage when available, approximate tokenizer otherwise, plus configured rates. Compare with provider invoice separately.

# Interview preparation

## 1. Why use semantic cache instead of exact cache?
Exact cache only reuses identical normalized text. Semantic cache can reuse paraphrases using vector similarity, increasing possible hits but introducing false-positive quality risk, so it needs conservative thresholds and hard-negative testing.

## 2. How do you prevent cross-tenant leakage?
Cache reads and invalidation are scoped by tenant and knowledge-base version; metadata is also filtered. However, the tenant header must be injected by trusted authenticated middleware. A header by itself is not authorization.

## 3. How is cost calculated?
Token count times configured per-million input/output rates, divided by one million. Provider-reported usage is used if supplied; fallback token estimation is approximate. Pricing has a version date. Cost and savings are labeled estimates.

## 4. How does routing work?
A rules classifier recognizes complex task cues and quality preferences, then picks among configured model profiles using cost and an optional per-request cap. It returns an explainable reason. More elaborate scoring should be validated against measured latency and quality data.

## 5. How do you avoid retry loops?
The query service permits only two total attempts and excludes the failed model from the fallback choice. It does not recursively retry or use unreliable self-confidence as a correctness measure.

## 6. How would you prove the cache is safe?
Build a labeled data set with semantically similar hard negatives, evaluate precision/recall per threshold and segment, measure downstream answer quality, and run shadow or canary deployment. Include privacy/context cases and require a minimum precision target before enabling reuse.

## 7. What are the biggest production gaps?
Trusted identity/auth, global rate limits, complete PII policy, robust embedding provider, calibrated quality evaluation, provider invoice reconciliation, distributed observability, production Redis/Postgres operations, and measured load/provider experiments.

## 8. What does the included benchmark establish?
Only deterministic offline behavior and estimated cost arithmetic under a mock workload. It does not establish real provider latency, correctness, relevance or cost savings; quality fields are null by design.
