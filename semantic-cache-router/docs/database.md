# Database and cache schema

## SQL `request_events`

Each request produces one row. Request telemetry stores a bounded `query_preview` (not the full prompt/answer) for the request-history UI. Persistent conversations intentionally store user and assistant message content so the chat can be reloaded and backend context can be rebuilt; apply the same access controls, retention limits, and deletion obligations to those rows as to the cache.

| Column | Type | Meaning |
|---|---|---|
| `id` | UUID-like string | Request ID returned by the API. |
| `tenant_id` | varchar(128), indexed | Application tenant partition key. |
| `timestamp` | timezone-aware timestamp, indexed | Event time. |
| `model` | nullable varchar | Selected/reported provider model. |
| `provider` | nullable varchar, indexed | Provider adapter/mode (`mock`, `openai`, etc.). |
| `query_preview` | nullable varchar(500) | Bounded user-visible prompt preview for history/search. |
| `input_tokens`, `output_tokens` | integers | Provider usage if reported; otherwise estimated independently. |
| `estimated_cost_usd` | float | Configured price calculation; not provider invoice. |
| `estimated_savings_usd` | float | Estimated difference from configured large-model baseline. |
| `actual_cost_usd` | nullable float | Only an explicitly reported provider USD amount; null when unavailable. |
| `pricing_version` | nullable varchar | Configured pricing schedule used for the estimate. |
| `pricing_rule` | nullable varchar | Which pricing rule/alias resolved the provider model. |
| `usage_source` | nullable varchar | `provider`, `estimated`, `mixed`, `cache`, or `none`. |
| `cache_hit`, `cache_type` | bool/string | Exact or semantic hit classification. |
| `cache_entry_id` | nullable varchar | Cache record responsible for a hit. |
| `similarity` | nullable float | Similarity for a semantic/exact candidate. |
| `semantic_validation_score` | nullable float | Optional cross-encoder validation score. |
| `conversation_id` | nullable varchar, indexed | Conversation that produced the request, when chat-originated. |
| `embedding_ms`, `cache_lookup_ms`, `llm_ms`, `total_ms` | floats | Timing breakdown. |
| `routing` | JSON | Explainable decision record. |
| `status`, `error` | string/text | Outcome and exception class, not exception secrets/content. |

Migrations: `0001_request_events.py`, `0002_budget_accounting.py`, `0003_accounting_safety.py`, and `0004_unified_platform.py`. The latest migration adds conversation/tenant-budget tables and request telemetry fields. Local startup creates metadata and performs idempotent, nullable additive upgrades for older local databases (including the accounting provenance columns). Use `alembic upgrade head` in deployment and manage schema changes through migrations.

## Conversations

`conversations` stores one row per tenant-owned chat: `id`, `tenant_id`, `title`, bounded `preview`, `message_count`, `created_at`, and `updated_at`. `conversation_messages` stores ordered `user`/`assistant` turns with `content`, optional `request_id`, and a JSON `execution` snapshot. The snapshot is what powers the “How was this answered?” inspector without re-deriving historical routing. All reads/deletes validate tenant ownership. Follow-up turns are composed from a bounded transcript window; because contextual answers depend on prior messages, they set `cache_bypassed_for_context=true` and skip cache lookup. The first turn of a new conversation may still use exact caching.

## Tenant budget configuration

`tenant_budget_configs` stores a tenant’s runtime budget settings: whether enforcement is enabled, an optional monthly override, and an optional per-request cap. `BudgetPolicy` resolves these with the global `MONTHLY_BUDGET_USD` fallback so the query path and ledger statistics agree.

## Atomic monthly budget ledger

`tenant_budget_accounts` has one row per tenant and UTC `YYYY-MM` period, with committed estimated spend and outstanding reservations. `budget_reservations` records a request hold, its amount, final estimated charge, and reconciliation status. Before generation, a conditional SQL `UPDATE` increments reserved spend only when committed plus reserved plus this request fits the cap. The predicate is the atomic concurrency gate. Reservations use a conservative configured maximum-price estimate for the selected output cap and router input estimate; this can reject a request earlier than its eventual billable estimate but avoids optimistic admission. Success releases the hold and adds the final estimated usage; ordinary failures release it with zero charge. If a fallback costs more, its hold is atomically topped up before the provider call. Existing telemetry is summed when a period account is first created to include pre-ledger spend.

Reconcile, expire, and top-up conditionally claim/update the reservation row before changing the account, all in one database transaction. This gives competing operations a consistent reservation-first lock order and prevents duplicate reconciliation, double release, and top-up/reconcile races. A failed account update rolls back the reservation transition too. The ledger is based on configured estimates, not invoice dollars. Holds expire after a conservative request lease (at least five minutes); the next ledger read or reservation marks stale holds `expired` and releases reserved amount. Monitor old `status='reserved'` records if the service receives no further ledger requests after a crash. SQLite and PostgreSQL are supported; other dialects are rejected. SQLite unit races and optional real PostgreSQL integration races are separate tests. To run PostgreSQL tests safely, set `POSTGRES_TEST_DATABASE_URL` to a dedicated disposable database; each test creates and drops only a unique schema.

## Redis Stack hash

Key prefix: `semcache:` plus UUID. HNSW RediSearch index `semantic_cache_idx_v2` covers `tenant`, `version`, `provider`, `generation_config_hash`, model tier, and quality fields plus `embedding` as a FLOAT32 vector. Connection validates that the index dimension equals the active embedder dimension; stale or incompatible schemas fail Redis initialization instead of returning misleading matches. Each entry stores original query and answer, model/tier, requested quality, provider, generation config, metadata, timestamps and TTL. Redis expiration removes expired records from index searches.

Vector queries apply tenant, version, provider, generation-config hash, minimum quality rank and model-tier filters before KNN cosine distance. The `SEMANTIC_THRESHOLD` is similarity (one minus cosine distance), not Redis raw distance. Metadata dictionaries are compared for exact equality before returning candidates. Configure one consistent embedding model/dimension per index.

Cache statistics use Redis-shared per-tenant hash counters and a tenant-filtered RediSearch count while Redis is healthy. Responses identify `statistics_scope=redis_distributed`. If Redis is unavailable, the API reports only the current process's counters/entries with `statistics_scope=process_local_fallback` and `global_complete=false`; it never labels this partial view as global. Redis counters begin accumulating after this statistics version is deployed and are not retroactively reconstructed from older process-local counters.

## Isolation and privacy

The cache API always scopes reads/deletes by tenant and knowledge-base version; metadata must match exactly. A `tenant` header is only an app partition key. Map identity to tenant at a trusted gateway; do not accept arbitrary public client tenant IDs. Unsafe/private/context-dependent patterns bypass cache, but string blocklists are incomplete. Treat cache content as sensitive, secure Redis and backups, set retention policies, and support deletion obligations.
