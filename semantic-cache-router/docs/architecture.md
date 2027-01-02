# Architecture

![System architecture](architecture.svg)

The diagram above is a static SVG so it renders in any viewer. The sections below explain each part, followed by Mermaid diagrams of a single request and of a deployment.

## Components and responsibilities

| Component | Responsibility |
|---|---|
| FastAPI routes | Validate requests, apply process-local rate limiting, scope to `X-Tenant-ID`, and return stable HTTP behavior. |
| Query service | Orchestrate exact-first cache lookup, in-process request coalescing, model selection, bounded fallback, budget reservations, telemetry, and response assembly. |
| Conversation service | Persist tenant-owned chats, build bounded multi-turn context, call the query service, and store the execution snapshot. Follow-up turns bypass cache because the transcript changes the prompt. |
| Budget policy | Resolve tenant budget enabled/monthly/per-request settings consistently for the query path and ledger statistics. |
| Provider health | Report mock provider status without an external call, or authenticate and query an OpenAI-compatible `/models` endpoint with a short cache. |
| Request reader | Serialize/filter persisted request telemetry for history and the execution inspector. |
| Embedding service | Default to Sentence Transformers `all-MiniLM-L6-v2`; hash vectors require explicit offline/test selection. |
| Semantic cache | Exact normalized lookup works without embeddings. Non-exact semantic reuse is experimental and off by default; when opted in, enforce intent safety, similarity/validator policy, tenant/version/metadata and generation compatibility. |
| Redis Stack adapter | Store versioned hashes, binary vectors, exact-key index and TTL; validate vector schema; share counters and tenant-indexed counts. |
| Router | Filter candidates using request/month-to-date configured cost estimates before rules/scoring selection. |
| Budget ledger | Reserve and reconcile monthly estimated spend with atomic SQLite/PostgreSQL transactions; expire abandoned holds by lease. |
| Provider | Mock generator for reproducible local tests or async OpenAI-compatible HTTP provider with timeout. |
| SQLAlchemy persistence | Store request-level usage/cost provenance, conversations/messages, tenant budget configuration, and budget ledger rows; SQLite local, PostgreSQL deployment target. |
| Monitoring | Privacy-bounded Prometheus counters, JSON logs, analytics/health endpoints, and the React chat/monitoring workspace. |
| Evaluation | Offline workload replay plus real learned-model semantic pair evaluation; these make no provider quality/cost claims. |

## Request data flow

1. Validate bounded query, metadata, quality preference and optional request budget; derive tenant from trusted `X-Tenant-ID` (the header alone is not authentication).
2. If caching is requested and the query is eligible, check normalized exact matches using tenant, KB version, exact metadata, provider, quality/model tier, and generation fingerprint. This path does not require embeddings.
3. If exact lookup misses, semantic candidate retrieval proceeds only when `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=true`. It applies candidate compatibility filters, deterministic intent conflict checks, cosine threshold, and optionally a bounded cross-encoder. Validation rejection/error returns no semantic hit. Default is exact-only.
4. Eligible identical concurrent cache misses coalesce within this process; waiters recheck the cache after the leader completes. The lock is not distributed and has a timeout.
5. The router selects a configured model. The SQL ledger atomically reserves a conservative maximum estimated amount for the selected model before provider generation. Fallback must increase the same reservation before a more expensive call.
6. After generation, provider usage or independent token estimates feed estimated USD accounting. Explicit provider-reported USD is separate `actual_cost_usd`; unreported actual cost remains null. The ledger releases the hold and commits the final estimate in the same database transaction.
7. Store eligible successful responses, then persist request event/provenance and return the answer. Cache hits record zero current generation cost and estimated avoided baseline cost.

## Chat data flow

1. The workspace creates or opens a tenant-owned conversation through `/api/v1/conversations`.
2. `POST /api/v1/conversations/{id}/messages` persists the user turn, loads the bounded prior-message window, and builds a transcript prompt on the server.
3. The first turn of a new conversation can use normal cache lookup. A follow-up turn has `use_cache=false` and is marked `cache_bypassed_for_context` because the same question can mean different things in different transcripts.
4. The query service performs routing, budget enforcement, generation, and telemetry exactly as for `/api/v1/query`.
5. The assistant turn stores the answer, request ID, and the full execution snapshot. The chat UI can reload the conversation and inspect the persisted decision without re-running the model.

## Sequence: one query, cache miss then hit

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as FastAPI
    participant Q as QueryService
    participant K as Cache (Redis / memory)
    participant R as Router
    participant L as Budget ledger (SQL)
    participant P as LLM provider
    participant D as Telemetry (SQL)

    C->>A: POST /api/v1/query (Bearer key or X-Tenant-ID)
    A->>A: authenticate, rate-limit, validate
    A->>Q: answer(query, tenant, quality, metadata)
    Q->>K: exact lookup (tenant, KB version, metadata, generation config)
    K-->>Q: miss
    Q->>R: choose model (quality, cost limits)
    R-->>Q: gpt-4o-mini + reason
    Q->>L: reserve estimated maximum cost
    Q->>P: chat completion
    P-->>Q: answer + token usage
    Q->>L: reconcile reservation with final estimate
    Q->>K: store answer with TTL
    Q->>D: request event (tokens, cost, savings, latency, routing)
    Q-->>C: answer + decision record (cache_hit=false)

    C->>A: same request again
    A->>Q: answer(...)
    Q->>K: exact lookup
    K-->>Q: hit
    Q->>D: request event (zero cost, estimated savings)
    Q-->>C: cached answer (cache_hit=true, cache_type=exact)
```

## Deployment topology

```mermaid
flowchart LR
  User((Browser)) -->|HTTPS| Proxy[TLS reverse proxy / load balancer]
  Proxy -->|/| Dash[Dashboard container<br/>nginx :8080]
  Proxy -->|/api, /docs| API1[API container :8000]
  Proxy -.-> API2[API replica :8000]
  API1 --> PG[(PostgreSQL)]
  API2 --> PG
  API1 --> RS[(Redis Stack)]
  API2 --> RS
  API1 -->|HTTPS| LLM[LLM provider API]
  Migrate[migrate job<br/>alembic upgrade head] --> PG
  Prom[Prometheus] -->|scrape /metrics| API1
```

See [deployment.md](deployment.md) for the step-by-step guide.

## Flowchart: cache and routing decisions

```mermaid
flowchart TD
 Client[Chat workspace / API client + trusted tenant identity] --> API[FastAPI validation / rate limit]
 API --> Chat[Conversation service]
 Chat --> ConvDB[(Conversations + messages)]
 Chat --> QS[QueryService]
 API --> QS
 QS --> Exact[Exact key lookup: memory / Redis]
 Exact -->|hit| Return[Response + telemetry]
 Exact -->|miss| Flag{Experimental semantic reuse enabled?}
 Flag -->|no| Route[Model router]
 Flag -->|yes| Embed[Embedding + candidate retrieval]
 Embed --> Guard[Intent guard / cosine threshold / optional cross-encoder]
 Guard -->|safe candidate| Return
 Guard -->|rejected or miss| Route
 Route --> Decision[Explainable model decision]
 Decision --> Reserve[Atomic monthly SQL reservation]
 Reserve --> Provider[LLM provider]
 Provider -->|failure/empty once| Fallback[Top up then fallback model]
 Provider --> Store[Store eligible response]
 Fallback --> Store
 Store --> Return
Return --> DB[(Request events + budget ledger + conversations)]
Return --> Obs[Prometheus + bounded operational counters]
DB --> Analytics[Analytics API + chat/execution inspector + dashboard]
```

## Failure behavior and boundaries

- Embedding load/dimension error: report degraded semantic availability. Exact matching and exact cache search continue; semantic matching is unavailable. Never silently substitute hash vectors.
- Redis unavailable: process-local exact cache is used; stats are marked local/incomplete. Exact Redis operations do not rely on vector decoding.
- Configured semantic validator rejects, errors, returns invalid scores, or is unavailable: no semantic hit. Exact matches remain available.
- Budget reservation cannot be created or increased: provider generation is not started. If generation completed but final reconciliation fails, a reconciliation metric/log is emitted and the reservation lease is the recovery mechanism.
- LLM error: one configured alternate model may be attempted after an atomic top-up. No unbounded retry.
- SQL request telemetry failure: answer path remains usable and emits structured warning/error logging; metrics may have gaps.
- Provider timeout: configured HTTP timeout; provider billing can remain ambiguous after a network interruption.
- Tenant isolation depends on authenticated gateway identity and strict application filters.
- Cache precision is not known from similarity/hit-rate alone. The expanded 96-pair held-out evaluation still shows unsafe out-of-sample reuse; semantic mode remains off by default.

## Scalability decisions

The in-memory cache, coalescing locks and rate limiter are single-process conveniences. Multi-worker deployments still share Redis vectors and SQL reservations, but duplicate cache misses can occur across processes; add a distributed coalescing mechanism if required. Use a distributed rate limiter, API gateway auth, index migration/versioning, DB pooling, monitoring, and operational SLOs. Keep model IDs/prices and embedding model/dimension consistent across instances.
