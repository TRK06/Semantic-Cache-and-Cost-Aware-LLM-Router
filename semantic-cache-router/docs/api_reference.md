# API reference

- **Base URL:** `http://localhost:8000` locally. All application routes are under `/api/v1`.
- **Interactive docs:** Swagger UI at `/docs`, ReDoc at `/redoc`, raw schema at `/openapi.json`.
- **Static schema:** [`openapi.json`](openapi.json) is committed for import into Postman, Insomnia or any OpenAPI tool. Regenerate it with `python scripts/export_openapi.py`.
- **Format:** JSON request and response bodies (`Content-Type: application/json`), except the streaming endpoint, which returns Server-Sent Events.

The examples below were captured from a running server with the default mock provider, so answers are placeholders; all other fields are real.

## Contents

- [Authentication and tenants](#authentication-and-tenants)
- [Errors](#errors)
- [Query](#query) · [Chat and conversations](#chat-and-conversations) · [Compare models](#compare-models)
- [Cache](#cache) · [Request history](#request-history) · [Budget](#budget)
- [Models, providers and analytics](#models-providers-and-analytics) · [Health and metrics](#health-and-metrics)
- [Endpoint index](#endpoint-index)

## Authentication and tenants

Every request belongs to a **tenant**. Cache entries, conversations, request history and budgets are all isolated per tenant.

| Mode | How it works |
| --- | --- |
| **Auth off** (default, `API_KEYS` empty) | The tenant comes from the `X-Tenant-ID` header, defaulting to `default`. This is a convenience, **not** authentication: put the API behind a gateway that sets the header from a verified identity. |
| **Auth on** (`API_KEYS` set) | Send `Authorization: Bearer <key>` or `X-API-Key: <key>`. The tenant is taken from the key. Missing or wrong key → `401`; an `X-Tenant-ID` naming a different tenant → `403`. |

Create a key with `python scripts/generate_api_key.py <tenant>`. The server stores only the key's SHA-256 digest.

Tenant IDs must match `^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`; anything else returns `400`.

Rate limiting applies to `POST /query`, `/conversations/{id}/messages`, `/messages/stream`, `/compare` and `/providers/test`: `RATE_LIMIT_PER_MINUTE` requests per tenant (auth on) or per client IP (auth off). Over the limit → `429` with a `Retry-After` header.

## Errors

| Status | When | Body |
| --- | --- | --- |
| `400` | Invalid tenant identifier | `{"detail": "Invalid tenant identifier"}` |
| `401` | API keys enabled and key missing or invalid | `{"detail": "API key required"}` |
| `402` | No eligible model fits the per-request or monthly budget | `{"detail": {"code": "budget_exceeded", ...}}` (see below) |
| `403` | Key does not belong to the requested tenant | `{"detail": "API key is not authorised for the requested tenant"}` |
| `404` | Conversation, request or cache entry not found for this tenant | `{"detail": "Conversation not found"}` |
| `422` | Validation failed (empty query, bad enum, query too long) | FastAPI validation list |
| `429` | Rate limit exceeded | `{"detail": "Rate limit exceeded"}` + `Retry-After` |
| `502` | Unexpected upstream failure (details are logged, never returned) | `{"detail": "Upstream generation failed; request was recorded safely"}` |
| `503` | Provider not configured or unreachable, or a coalesced request timed out | `{"detail": {"code": "provider_not_configured" \| "provider_unavailable" \| "coalescing_timeout", "message": "..."}}` |

Budget error example:

```json
{
  "detail": {
    "code": "budget_exceeded",
    "budget_type": "request",
    "message": "request budget $0.00000000 is below the cheapest eligible model estimate $0.00021015",
    "limit_usd": 1e-12,
    "minimum_estimated_cost_usd": 0.00021015
  }
}
```

Validation error example (`{"query": ""}`):

```json
{"detail": [{"type": "string_too_short", "loc": ["body", "query"], "msg": "String should have at least 1 character", "input": "", "ctx": {"min_length": 1}}]}
```

## Query

### `POST /api/v1/query`

Answer one question. Tries the cache, then routes to a model.

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `query` | string | required | 1–12 000 characters (`REQUEST_MAX_CHARS` also applies) |
| `metadata` | object | `{}` | Flat string/number/boolean values. Part of the cache key: answers are reused only when metadata matches exactly. |
| `knowledge_base_version` | string | `"default"` | Part of the cache key. Bump it to invalidate answers after your source data changes. |
| `use_cache` | boolean | `true` | `false` always generates a fresh answer |
| `quality` | `economy` \| `balanced` \| `high` | `balanced` | A higher-quality request never reuses an answer from a lower tier |
| `routing_strategy` | `rules` \| `scoring` | `rules` | Both return an explanation in `routing` |
| `max_cost_usd` | number > 0 | none | Hard per-request cap on the estimated cost |

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H 'Content-Type: application/json' -H 'X-Tenant-ID: docs' \
  -d '{"query":"What is semantic caching?","quality":"balanced","metadata":{"product":"docs"}}'
```

Response (first call, cache miss):

```json
{
  "request_id": "fb70cb17-a243-4584-8360-4ca738c44afe",
  "answer": "…",
  "model": "gpt-4o-mini",
  "provider": "mock",
  "cache_hit": false,
  "cache_type": null,
  "cache_entry_id": "d0547205-8f8c-4a30-9947-4f7d7190a15c",
  "similarity": null,
  "semantic_validation_score": null,
  "input_tokens": 7,
  "output_tokens": 128,
  "estimated_cost_usd": 7.785e-05,
  "actual_cost_usd": null,
  "pricing_version": "2026-01",
  "pricing_rule": "configured_exact_model",
  "usage_source": "estimated",
  "estimated_savings_usd": 0.00121965,
  "latency_ms": 23.5,
  "routing": {
    "selected_model": "gpt-4o-mini",
    "reason": "Simple/moderate query routed to lower-cost model",
    "complexity": "simple",
    "estimated_cost_usd": 0.00021105,
    "fallback_model": "gpt-4o",
    "strategy": "rules",
    "estimated_input_tokens": 7,
    "estimated_output_tokens": 350,
    "budget_type": "monthly"
  },
  "status": "success"
}
```

The same request again returns `"cache_hit": true, "cache_type": "exact", "similarity": 1.0, "estimated_cost_usd": 0.0` with `estimated_savings_usd` > 0 and a latency of a few milliseconds.

Response fields worth knowing:

| Field | Meaning |
| --- | --- |
| `model` | Model ID the provider reported (may include a version suffix) |
| `cache_type` | `exact`, `semantic` (only if experimental semantic reuse is enabled) or `null` |
| `usage_source` | `provider` when the provider returned token counts, otherwise `estimated` |
| `estimated_cost_usd` | Cost from your configured prices. Zero on cache hits. |
| `actual_cost_usd` | Only set if the provider explicitly reports a USD amount; otherwise `null` |
| `estimated_savings_usd` | Estimated cost of always using the large model, minus this request's cost |
| `routing` | Selected model, reason, complexity, fallback model and strategy |

## Chat and conversations

Conversations store messages per tenant. The server builds the prompt from bounded history (`CONVERSATION_CONTEXT_MESSAGES`, `CONVERSATION_CONTEXT_MAX_CHARS`). **Follow-up turns skip the cache** because the same words can mean different things in different conversations; the first turn of a new conversation can still hit the cache.

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/conversations?search=&limit=50&offset=0` | List and search conversations |
| `POST /api/v1/conversations` | Create: `{"title": "optional"}` → `201` |
| `GET /api/v1/conversations/{id}` | Conversation with ordered messages and each answer's execution record |
| `PATCH /api/v1/conversations/{id}` | Rename: `{"title": "New title"}` |
| `DELETE /api/v1/conversations/{id}` | Delete the conversation and its messages |
| `POST /api/v1/conversations/{id}/messages` | Send a message and wait for the full answer |
| `POST /api/v1/conversations/{id}/messages/stream` | Send a message and stream the answer (SSE) |

Message body: `query` (required), plus optional `quality`, `routing_strategy`, `use_cache`, `max_cost_usd`, `knowledge_base_version` with the same meaning as `/query`.

```bash
CID=$(curl -s -X POST http://localhost:8000/api/v1/conversations \
  -H 'Content-Type: application/json' -d '{"title":"Docs demo"}' | python -c "import json,sys;print(json.load(sys.stdin)['id'])")
curl -X POST http://localhost:8000/api/v1/conversations/$CID/messages \
  -H 'Content-Type: application/json' -d '{"query":"Hello"}'
```

The non-streaming response has `conversation`, `user_message`, `assistant_message` and `execution`. `execution` holds the same fields as a `/query` response plus `conversation_context` (`included`, `cache_bypassed_for_context`, …).

### Streaming

`POST …/messages/stream` takes the same body and returns `text/event-stream`:

```text
event: model
data: {"model": "gpt-4o-mini", "attempt": 1, "reason": "Simple/moderate query routed to lower-cost model"}

event: token
data: {"text": "Hello! "}

event: token
data: {"text": "**Demo "}

…

event: done
data: { …same payload as the non-streaming endpoint… }
```

| Event | Data | Meaning |
| --- | --- | --- |
| `model` | `{model, attempt, reason}` | Model chosen for this attempt |
| `token` | `{text}` | Next piece of the answer |
| `reset` | `{}` | The first model failed mid-answer: discard the partial text; the fallback model's answer follows |
| `done` | full response | Exactly one `done` **or** `error` ends the stream |
| `error` | `{status, detail}` | Same status and detail the non-streaming endpoint would return |

An unknown conversation returns `404` before streaming starts. If the client disconnects, generation still finishes and the answer is stored.

## Compare models

### `POST /api/v1/compare`

`{"query": "..."}` → every configured model answers once. The cache is bypassed, budgets still apply, and each call appears in request history.

```json
{
  "query": "What are the trade-offs of caching LLM answers?",
  "results": [
    {"model": "gpt-4o-mini", "status": "success", "answer": "…", "request_id": "…", "estimated_cost_usd": 0.000079, "latency_ms": 37.9, "input_tokens": 12, "output_tokens": 128},
    {"model": "gpt-4o", "status": "success", "answer": "…", "estimated_cost_usd": 0.00131, "latency_ms": 42.6, "input_tokens": 12, "output_tokens": 128}
  ],
  "summary": {"cheapest_model": "gpt-4o-mini", "fastest_model": "gpt-4o-mini", "cost_difference_usd": 0.0012267, "savings_percent": 94.0, "cost_ratio": 16.67}
}
```

A model that fails reports `status` `error` or `budget_exceeded` in its own result; the others still succeed.

## Cache

| Method and path | Purpose |
| --- | --- |
| `POST /api/v1/cache/search` | Preview which cached entries would match a query. Body: `query`, optional `metadata`, `knowledge_base_version`, `quality`. Exact matches only while semantic reuse is off. |
| `GET /api/v1/cache/stats` | Hits, misses, hit rate, entry count, Redis state, embedding backend and effective semantic policy |
| `GET /api/v1/cache/entries?search=&limit=&offset=` | Paginated cache entries for this tenant |
| `GET /api/v1/cache/policy` | Effective policy: `exact_only` unless experimental semantic reuse is enabled and ready |
| `DELETE /api/v1/cache/{cache_id}` | Delete an entry. Another tenant's entry returns `404`. |

`GET /cache/stats` example (trimmed):

```json
{
  "hits": 1, "misses": 2, "exact_hits": 1, "semantic_hits": 0, "hit_rate": 0.333, "entries": 2,
  "redis_available": false, "statistics_scope": "process_local", "global_complete": false,
  "embedding_backend": "hash", "threshold": 0.88,
  "semantic_cache_policy": {"mode": "exact_only", "configured_enabled": false, "effective_semantic_enabled": false}
}
```

With Redis enabled, statistics are shared across API instances (`statistics_scope: "redis"`). Without Redis they are per-process and marked `global_complete: false`.

## Request history

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/requests` | Paginated history, newest first |
| `GET /api/v1/requests/options` | Distinct models, providers and statuses for filter drop-downs |
| `GET /api/v1/requests/{id}` | One request's full execution record |

Query parameters for `GET /requests`: `search` (query text, model, provider or request ID), `model`, `provider`, `status`, `cache_result` (`hit`, `miss`, `exact`, `semantic`), `date_from`, `date_to` (ISO date or datetime), `conversation_id`, `limit` (1–100, default 25), `offset`.

```json
{"items": [{"request_id": "…", "timestamp": "2027-01-02T16:10:53+00:00", "model": "gpt-4o-mini", "cache_hit": true, "cache_type": "exact", "total_tokens": 0, "estimated_cost_usd": 0.0, "latency_ms": 3.2, "routing_reason": "…", "cache_explanation": "No new model generation occurred; the answer was served from the cache."}],
 "total": 4, "limit": 1, "offset": 0, "has_more": true}
```

Prompts and answers are **not** stored in request history; only a short `query_preview`.

## Budget

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/budget` | Config, current month's estimated spend, reserved holds, remaining budget and recent rejections |
| `PUT /api/v1/budget/config` | Update this tenant's budget |
| `GET /api/v1/budget/stats` | Ledger figures only |

```bash
curl -X PUT http://localhost:8000/api/v1/budget/config -H 'Content-Type: application/json' -H 'X-Tenant-ID: docs' \
  -d '{"budget_enabled": true, "monthly_budget_usd": 25, "max_cost_usd_per_request": 0.01}'
```

- `budget_enabled: false` removes the monthly cap for this tenant.
- `monthly_budget_usd: null` falls back to the deployment default `MONTHLY_BUDGET_USD`.
- Negative or non-finite values, or a per-request cap ≤ 0, return `422`.

Before each generation the ledger atomically reserves the worst-case estimated cost for the tenant's month, then settles it to the final estimate. Spend figures are estimates from your configured prices, not invoices.

## Models, providers and analytics

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/models` | Configured models with tier and prices per million tokens |
| `GET /api/v1/providers` | Provider type, API base URL, whether a key is configured, models and routing settings (never the key itself) |
| `POST /api/v1/providers/test` | Live provider check (`GET /models` for OpenAI-compatible; no call for mock) |
| `GET /api/v1/metrics` | Request count, hit rate, estimated spend and savings, latency percentiles, error rate |
| `GET /api/v1/analytics` | Everything the dashboard needs: daily buckets, per-model and per-provider usage, cache analytics, recent requests |
| `GET /api/v1/system/info` | Non-secret environment information |
| `GET /api/v1/benchmarks` | Last saved offline benchmark report, or `{"available": false}` |

`GET /models` example:

```json
{"models": [
  {"name": "gpt-4o-mini", "tier": "small", "capability_rank": 1, "input_price_per_million": 0.15, "output_price_per_million": 0.6, "pricing_version": "2026-01"},
  {"name": "gpt-4o", "tier": "large", "capability_rank": 3, "input_price_per_million": 2.5, "output_price_per_million": 10.0, "pricing_version": "2026-01"}
 ], "provider": "mock"}
```

## Health and metrics

| Path | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | public | Liveness for load balancers and Docker |
| `GET /api/v1/health` | public (details need a key when auth is on) | Database, Redis, embeddings, cache policy and provider status |
| `GET /api/v1/system/health` | key when auth is on | Component-by-component health for the System Health page |
| `GET /metrics` | public | Prometheus metrics, e.g. `scr_cache_lookup_events_total`. Restrict at the network level. Tenant IDs and prompts are never used as labels. |

## Endpoint index

| Method | Path |
| --- | --- |
| POST | `/api/v1/query` |
| POST | `/api/v1/compare` |
| GET, POST | `/api/v1/conversations` |
| GET, PATCH, DELETE | `/api/v1/conversations/{conversation_id}` |
| POST | `/api/v1/conversations/{conversation_id}/messages` |
| POST | `/api/v1/conversations/{conversation_id}/messages/stream` |
| POST | `/api/v1/cache/search` |
| GET | `/api/v1/cache/stats`, `/api/v1/cache/entries`, `/api/v1/cache/policy` |
| DELETE | `/api/v1/cache/{cache_id}` |
| GET | `/api/v1/requests`, `/api/v1/requests/options`, `/api/v1/requests/{request_id}` |
| GET | `/api/v1/budget`, `/api/v1/budget/stats` |
| PUT | `/api/v1/budget/config` |
| GET | `/api/v1/models`, `/api/v1/providers`, `/api/v1/metrics`, `/api/v1/analytics`, `/api/v1/system/info`, `/api/v1/benchmarks` |
| POST | `/api/v1/providers/test` |
| GET | `/health`, `/api/v1/health`, `/api/v1/system/health`, `/metrics` |

`tests/integration/test_user_journeys.py::test_documented_endpoints_exist_in_openapi_schema` fails if a route listed here disappears from the app.
