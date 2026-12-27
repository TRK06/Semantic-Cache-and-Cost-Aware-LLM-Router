# API reference

Interactive OpenAPI/Swagger is served at `/docs`; OpenAPI JSON at `/openapi.json`. Invalid Pydantic input returns 422. A configured hard estimated-cost limit with no eligible model returns HTTP 402; upstream failures return generic 502 and do not leak provider detail.

## `POST /api/v1/query`

```json
{
  "query": "What is semantic caching?",
  "metadata": {"product":"docs"},
  "knowledge_base_version": "v3",
  "use_cache": true,
  "quality": "balanced",
  "routing_strategy": "rules",
  "max_cost_usd": 0.02
}
```

Header: `X-Tenant-ID` (local default `default`); tenant IDs and knowledge-base versions are bounded safe identifiers. `quality`: `economy`, `balanced`, or `high`. `routing_strategy`: `rules` (default) or `scoring`. Positive `max_cost_usd` is a hard filter against configured pre-call input/output estimates. A tenant/month SQL ledger separately reserves a conservative estimated maximum before generation and reconciles it afterward. Response fields include `request_id`, `answer`, provider-reported `model`, `cache_hit`, `cache_type`, `similarity`, nullable `semantic_validation_score`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, nullable `actual_cost_usd`, `pricing_version`, `pricing_rule`, `usage_source`, `estimated_savings_usd`, `latency_ms`, `routing`, and `status`. Unknown configured model prices are errors, not zero; an unknown provider-returned identifier uses the documented conservative fallback only when enabled. Provider aliases require an exact configured mapping or supported version suffix. Missing token counts are estimated and labeled; `actual_cost_usd` is populated only for an explicit provider USD amount. A cache hit reports zero generation tokens/cost for this request and null actual cost. `semantic_validation_score` is null for exact hits, normal generation and when the optional validator is disabled.

## Other endpoints

| Method/path | Purpose |
|---|---|
| `POST /api/v1/conversations/{id}/messages/stream` | Same body as `.../messages`; responds with Server-Sent Events: `model` (`{model, attempt}`), `token` (`{text}`), `reset` (discard partial text before a fallback), then exactly one `done` (the non-streaming response payload) or `error` (`{status, detail}`). Unknown conversations return 404 before streaming starts. If the client disconnects, generation finishes and the answer is still stored. |
| `POST /api/v1/compare` | `{query}` → `{query, results[], summary}`. Each configured model answers once (cache bypassed, budgets enforced, recorded in history); `summary` names the cheapest and fastest model and the cost difference. Per-model failures are reported in that model's result with `status` `error` or `budget_exceeded`. |
| `POST /api/v1/cache/search` | Preview tenant-scoped matches. When semantic reuse is off, returns exact matches only and does not require embeddings; metadata must match exactly. |
| `GET /api/v1/cache/stats` | Tenant cache counts and safety-rejection counters, effective semantic policy, `statistics_scope`, `global_complete`, active embedder, threshold, optional validator readiness, and Redis state. Redis mode is distributed; fallback process-local values are marked incomplete. |
| `GET /api/v1/cache/entries` | Paginated/searchable tenant cache entries for the cache manager. |
| `GET /api/v1/cache/policy` | Effective cache policy (`exact_only` when semantic reuse is disabled), failure policy, and validator readiness. |
| `DELETE /api/v1/cache/{cache_id}` | Delete only when the entry belongs to the requested tenant; 404 otherwise. |
| `GET /api/v1/conversations` | List/search tenant-owned conversations with bounded pagination. |
| `POST /api/v1/conversations` | Create a conversation (`title` optional). |
| `GET /api/v1/conversations/{id}` | Load a conversation with ordered messages and persisted execution snapshots. |
| `PATCH /api/v1/conversations/{id}` | Rename a conversation. |
| `DELETE /api/v1/conversations/{id}` | Delete a conversation and its messages after tenant ownership check. |
| `POST /api/v1/conversations/{id}/messages` | Persist a user message, build bounded server-side context, run the query service, and persist the assistant message plus execution record. Follow-up turns bypass cache. |
| `GET /api/v1/requests` | Filter tenant request history by search/model/provider/status/cache/date/conversation with pagination. |
| `GET /api/v1/requests/options` | Available models/providers/statuses for filter controls. |
| `GET /api/v1/requests/{id}` | Full persisted execution detail for one request. |
| `GET /api/v1/providers` | Configured provider/model/routing information without secrets. |
| `POST /api/v1/providers/test` | Real provider health test; mock reports local mode without an external call. |
| `GET /api/v1/models` | Configured model IDs and per-million input/output prices and pricing version. |
| `GET /api/v1/metrics` | JSON counts, estimated spend/savings, provider-reported actual-cost total and coverage, hit rate, latency percentiles and error rate by tenant. |
| `GET /api/v1/analytics` | Dashboard aggregate model/provider usage, daily buckets, cache analytics, separate estimate/actual totals, token source, pricing version, recent requests and measurement labels. Cache precision is null until evaluated. |
| `GET /api/v1/budget` | Tenant budget configuration (enabled, monthly override, per-request cap). |
| `PUT /api/v1/budget/config` | Update tenant budget configuration. |
| `GET /api/v1/budget/stats` | Tenant/month estimated spend, outstanding reserved holds and reservation states. |
| `GET /api/v1/system/info` | Non-secret platform/environment information. |
| `GET /api/v1/benchmarks` | Generated offline report or `available:false`. |
| `GET /api/v1/health`, `GET /api/v1/system/health` | Application/dependency/provider/cache health components. |
| `GET /metrics` | Prometheus exposition format. |

## Example

```bash
curl -X POST http://localhost:8000/api/v1/query \
 -H 'Content-Type: application/json' -H 'X-Tenant-ID: acme' \
 -d '{"query":"Explain exact cache matching","quality":"economy"}'
curl http://localhost:8000/api/v1/analytics -H 'X-Tenant-ID: acme'
```

Chat:

```bash
curl -X POST http://localhost:8000/api/v1/conversations \
 -H 'Content-Type: application/json' -H 'X-Tenant-ID: acme' \
 -d '{"title":"Cache questions"}'
curl -X POST http://localhost:8000/api/v1/conversations/<conversation-id>/messages \
 -H 'Content-Type: application/json' -H 'X-Tenant-ID: acme' \
 -d '{"query":"What is semantic caching?","quality":"balanced","use_cache":true}'
```

Rate-limit rejection uses HTTP 429. Request body validation uses HTTP 422. Budget rejection uses 402 with `code`, `budget_type`, `limit_usd`, and `minimum_estimated_cost_usd`. An identical eligible in-flight cache miss is coalesced in-process; if the wait exceeds `REQUEST_COALESCE_TIMEOUT_SECONDS`, the waiter receives 503 with `code=coalescing_timeout`. Semantic reuse is off by default (`SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=false`); exact matches and exact cache search remain available. Cache deletion returns 404 if missing or not owned by the caller's tenant, avoiding ownership disclosure. Without `API_KEYS` the `X-Tenant-ID` convention is not authentication. With `API_KEYS` configured, all `/api/v1` routes require `Authorization: Bearer <key>` or `X-API-Key` (401 if missing/invalid), the tenant comes from the key, and a conflicting `X-Tenant-ID` returns 403. `GET /api/v1/analytics` includes `savings` (`baseline_model`, `baseline_cost_usd`, `actual_estimated_cost_usd`, `total_savings_usd`, `cache_savings_usd`, `routing_savings_usd`, `savings_percent`), and each `daily` point includes `estimated_savings_usd`, `cache_savings_usd` and `routing_savings_usd`. Rate-limit responses (429) include `Retry-After`. If the LLM provider can't answer, the response is 503 with `detail.code` `provider_not_configured` (missing/rejected key, unknown model) or `provider_unavailable` (unreachable, timeout, provider error) and a human-readable `detail.message`; the API never substitutes placeholder text for a real provider's answer.
