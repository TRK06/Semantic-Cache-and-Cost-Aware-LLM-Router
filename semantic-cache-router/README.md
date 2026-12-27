# Semantic Cache and Cost-Aware LLM Routing Platform

A portfolio-grade AI backend and integrated chat workspace demonstrating a practical optimization layer in front of configurable LLM providers. It combines tenant-scoped exact response caching (semantic reuse is experimental and off by default), explainable model selection, bounded fallback, configurable pricing, request telemetry, a REST API, persistent multi-turn conversations, an execution inspector, a React monitoring/management dashboard, and an offline benchmark harness.

The dashboard is a working ChatGPT-style client, not a separate mock: chat answers, conversation history, cache decisions, token/cost/latency fields, provider status, and budget figures all come from the same FastAPI backend and persisted telemetry.

> **Evidence note:** The default is `LLM_PROVIDER=mock`; no external LLM calls are made. `scripts/benchmark.py` produces a clearly labeled **simulated offline replay**, not evidence of real-provider savings, answer quality, or network latency. Savings in online telemetry are estimates using your configured prices and a large-model baseline. Cache precision and answer correctness require labeled evaluation data and are not claimed by this application.

## Why this exists

A production application may send repetitive or simple queries to an expensive, slow model even when a previous safe answer can be reused or a smaller model would suffice. This service sits between the application and provider. It tries an isolated cache first, then chooses a model from configurable cost/capability profiles, measures usage, and returns a decision record with the answer.

## Features

- **Live streaming answers:** chat replies type out token by token over Server-Sent Events from any OpenAI-compatible provider (including Ollama), with the routed model shown while it writes. If the first model fails mid-answer, the partial text is discarded and the fallback model's answer streams in its place.
- **Compare Models page:** one question answered by every configured model side by side, with cost, latency, tokens and the percentage saved by the cheaper model. Every call is budgeted and recorded like any other request.
- **Savings dashboard:** headline estimated savings against always using the large model, split into cache savings and cheaper-routing savings, plus a cumulative savings chart with hover details and a data-table view.
- FastAPI REST API with Pydantic validation, Swagger at `/docs`, health and Prometheus endpoints.
- Sentence Transformers (`sentence-transformers/all-MiniLM-L6-v2`) is the recommended/default semantic backend. Deterministic feature hashing is available only when explicitly selected with `EMBEDDING_PROVIDER=hash`; it is an offline/test fallback, not a semantic model.
- In-memory development cache and optional Redis Stack / RediSearch HNSW vector index; exact lookup remains available without embeddings, while experimental cosine-based reuse is opt-in.
- Exact-match baseline, strict exact metadata equality, knowledge-base versioning, tenant partitioning, invalidation, and blocklist-based avoidance of common sensitive/context-dependent queries.
- Experimental semantic reuse is disabled by default. When deliberately enabled, explicit opposite-action/source-destination checks reject recognized contradictions and an optional second-stage STS CrossEncoder validates candidates. Rejected or unavailable validation never returns a semantic hit; exact matches remain available.
- Quality/provider/generation-config-compatible cache reuse; higher-quality requests cannot reuse lower-tier entries.
- Rule-based and scoring routers apply hard estimated-cost filters. A tenant/month SQL ledger atomically reserves spend before generation and reconciles holds on completion or failure.
- Identical eligible cache misses coalesce within one process; waiters recheck cache after the leader completes and have a configurable timeout.
- Mock provider by default; configurable OpenAI-compatible chat-completions provider.
- Persistent, tenant-isolated conversations with backend-built context. Follow-up turns bypass the cache because the answer depends on the transcript; the first turn of a new conversation can still use the exact-cache path.
- ChatGPT-style chat UI with optimistic pending state, Markdown rendering, token/cost/latency/model metadata, and a "How was this answered?" execution inspector backed by the persisted request record.
- Dashboard pages for overview, usage/costs, request history, cache manager, models/provider, budget, system health, and settings, with light/dark themes and responsive layout.
- Tenant budget configuration: enable/disable, optional monthly override, optional per-request cap, and current spend from the shared ledger.
- Provider health is real: mock is reported as connected without an external call; the OpenAI-compatible provider performs an authenticated `GET /models` check (cached briefly).
- Async SQLAlchemy telemetry (SQLite locally, PostgreSQL in Compose), Alembic migrations, request IDs, token-usage provenance, pricing version, separate estimated and nullable provider-reported actual USD costs, latency, and estimated baseline savings.
- Tenant-scoped API analytics, Prometheus metrics, unit/API tests, five-scenario offline benchmark report.

## Architecture

```mermaid
flowchart LR
 Client[Chat UI / Client + X-Tenant-ID] --> API[FastAPI validation / rate limiter]
 API --> Chat[Conversation service]
 Chat --> DB[(PostgreSQL / SQLite telemetry + conversations)]
 Chat --> QS[Query service]
 API --> QS
 QS --> E[Embedding service]
 E --> Cache{Cache lookup: tenant + KB version + metadata}
 Cache -->|safe exact/semantic hit| Return[Return cached response]
 Cache -->|miss / unsafe query / contextual turn| Router[Explainable model router]
 Router --> Small[Configured economical model]
 Router --> Large[Configured capable model]
 Small --> Fallback[Bounded fallback on provider error / empty answer]
 Large --> Fallback
 Fallback --> Store[Cache safe response with TTL]
 Store --> Redis[(Redis Stack vector index)]
 Cache --> Memory[(In-process dev cache)]
 QS --> DB
 QS --> Obs[Prometheus metrics + structured logs]
 DB --> Analytics[Dashboard / chat history / execution inspector]
```

See [`docs/architecture.md`](docs/architecture.md), [`docs/database.md`](docs/database.md), and [`docs/api_reference.md`](docs/api_reference.md) for detailed flow, data model, and endpoints.

## Quick start (local, offline)

Requirements: Python 3.11+ (tested with Python 3.12 and 3.14), pip, and Node.js 20+ for the dashboard.

```powershell
cd semantic-cache-router
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-embeddings.txt # recommended semantic embeddings
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload
```

On macOS/Linux use `source .venv/bin/activate` and `cp .env.example .env`. If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process Bypass` for the current shell only.

The API starts on `http://localhost:8000`; docs at `http://localhost:8000/docs`. SQLite creates its table automatically on startup. The LLM provider defaults to mock; Sentence Transformers downloads the configured model on first startup. If the package/model cannot load, health reports degraded semantic availability; exact normalized matches continue to work and semantic reuse remains unavailable rather than silently substituting hashes. For an explicitly offline setup, install only `requirements.txt` and set `EMBEDDING_PROVIDER=hash` in `.env`.

Example query:

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H 'Content-Type: application/json' -H 'X-Tenant-ID: demo' \
  -d '{"query":"What is semantic caching?","quality":"balanced","metadata":{"product":"docs"}}'
```

Repeat the request with the same tenant, knowledge-base version, and metadata to exercise exact caching. Change the tenant to see partitioning. Do **not** treat a caller-controlled tenant header as authentication: put this service behind a trusted gateway that derives tenant IDs from authenticated identity.

### Dashboard / chat workspace

In another terminal:

```powershell
cd dashboard
npm install
npm run dev
```

Open `http://localhost:5173`. The workspace includes Chat, Dashboard, Usage & Costs, Request History, Cache Manager, Model & Provider, Budget Manager, System Health, and Settings. Set `VITE_API_BASE_URL` when the API is hosted elsewhere, `VITE_TENANT_ID` for a non-default tenant and `VITE_API_KEY` when the backend requires API keys. If the frontend and backend are cross-origin, add that origin to the backend `CORS_ORIGINS` before deployment.

The backend permits local Vite origins (`5173`) and preview origins (`4173`) by default. Chat context is built and persisted by the backend; the browser never needs provider API keys.

### Getting real answers (connect a model)

With the default `LLM_PROVIDER=mock` the app runs offline in **demo mode**: routing, cost and cache telemetry are real, but replies are placeholders, never real answers. The chat shows a banner while in demo mode. To get answers to your questions, connect a model in the backend `.env` (never commit it) and restart the API:

| Option | Settings |
| --- | --- |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_API_KEY=<your key>`, `SMALL_MODEL=gpt-4o-mini`, `LARGE_MODEL=gpt-4o` |
| Any OpenAI-compatible service (Groq, OpenRouter, Together, Azure-compatible gateways, …) | `LLM_PROVIDER=openai`, `LLM_API_BASE=<service /v1 URL>`, `LLM_API_KEY=<key>`, model IDs that service offers, and its prices |
| Free local model with [Ollama](https://ollama.com) | `ollama pull llama3.2`, then `LLM_PROVIDER=openai`, `LLM_API_BASE=http://localhost:11434/v1`, `SMALL_MODEL=llama3.2`, `LARGE_MODEL=llama3.2` (no key needed for local servers; from Docker use `http://host.docker.internal:11434/v1`) |

There is no silent fallback to placeholder answers. If the key is missing or rejected, or the server can't be reached, the chat shows a clear error, `/query` returns `503` with `code` `provider_not_configured` or `provider_unavailable`, and System Health reports the problem.

### Real provider details

Configure `LLM_PROVIDER=openai`, `LLM_API_KEY`, and `LLM_API_BASE` in a local `.env`; never commit it. Choose `SMALL_MODEL` and `LARGE_MODEL` names and set current input/output prices per million tokens with a `PRICING_VERSION`; configure exact provider deployment IDs in `MODEL_PRICE_ALIASES` when needed. The adapter expects an OpenAI-compatible `/chat/completions` endpoint. Provider model IDs and token usage are preserved; missing usage is estimated and labeled. Unknown requested models raise rather than returning zero; an unrecognized returned provider ID is costed at the highest configured input and output rates and labeled with conservative pricing provenance. Actual cost remains null unless the provider explicitly supplies a USD-named amount.

### Embeddings and threshold calibration

Sentence Transformers is the default/recommended backend. For Compose, the sample `.env` sets `INSTALL_EMBEDDINGS=true`; first image build and model startup require network access and additional memory. Embedding input is whitespace-canonicalized only; words, negation, direction markers, case, and punctuation are retained, and the model library applies its tokenizer/truncation. A model load or dimension mismatch marks the embedding backend unavailable and cache reuse is bypassed. To use hashing deliberately for offline development, set `EMBEDDING_PROVIDER=hash`.

For semantic intent evaluation, use `python scripts/evaluate_semantic_matching.py`. The script compares `all-MiniLM-L6-v2`, `all-mpnet-base-v2`, and `cross-encoder/stsb-roberta-base` using a 40-pair calibration split and a combined 96-pair held-out evaluation (the original 48 pairs plus `data/semantic_match_additional_final_evaluation.json`). Five development sets remain excluded. Normalized query text is checked for overlap across all splits. The evaluator reports precision, recall, false-positive rate, pair-level coverage, Wilson confidence intervals, score/category diagnostics, and timing. Thresholds are selected from calibration only. Current held-out precision is poor and no threshold is production-safe; see [`docs/semantic_cache_evaluation.md`](docs/semantic_cache_evaluation.md). Raw scores and summary are written to `data/semantic_match_raw_scores_extended.json` and `data/semantic_match_comparison_extended.json`. These hand-written sets are diagnostic, not production proof. The STS cross-encoder is a relatedness score, not a guarantee that two prompts can safely share an answer.

Semantic reuse is separately opt-in with `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=true`. Only after deliberate domain evaluation, enable the optional cross-encoder with `SEMANTIC_VALIDATOR_ENABLED=true`, then configure `SEMANTIC_VALIDATOR_MODEL`, `SEMANTIC_VALIDATOR_THRESHOLD`, and `SEMANTIC_VALIDATOR_MAX_CANDIDATES`. It adds model load/memory cost and per-candidate inference latency. If enabled but unavailable or failing, semantic reuse fails closed; exact normalized matches continue to work. Do not copy a threshold from this small evaluation as a production-safe value.

## Configuration

See [`.env.example`](.env.example). Notable controls: `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED` (default false), `SEMANTIC_THRESHOLD` (0–1), `SEMANTIC_VALIDATOR_ENABLED`, `SEMANTIC_VALIDATOR_MODEL`, `SEMANTIC_VALIDATOR_THRESHOLD`, `SEMANTIC_VALIDATOR_MAX_CANDIDATES`, `CACHE_TTL_SECONDS`, `REDIS_ENABLED`, `REDIS_URL`, `DATABASE_URL`, `LLM_PROVIDER`, model identifiers/prices and `MODEL_PRICE_ALIASES`, `PRICING_VERSION`, `MONTHLY_BUDGET_USD`, `CONVERSATION_CONTEXT_MESSAGES`, `CONVERSATION_CONTEXT_MAX_CHARS`, `REQUEST_TIMEOUT_SECONDS`, `REQUEST_COALESCE_TIMEOUT_SECONDS`, `RATE_LIMIT_PER_MINUTE`, and `REQUEST_MAX_CHARS`.

`MONTHLY_BUDGET_USD` is the global default. A tenant can enable or disable budget enforcement, override the monthly cap, and set a per-request cap at runtime through `PUT /api/v1/budget/config`. The policy is resolved consistently by both the query path and the ledger stats. Conversation context is bounded by message count and characters; follow-up turns are marked `cache_bypassed_for_context: true` in the execution record.

Redis mode requires Redis Stack / RediSearch (the Compose service supplies it); plain Redis without vector search is insufficient. The service checks the RediSearch index dimension against the active embedder. Redis statistics are shared across workers and report Redis scope; when Redis is unavailable, process-local fallback counts are explicitly marked incomplete. Tune thresholds using labeled positives and hard negatives; there is no universal safe threshold.

## API surface

- `POST /api/v1/query` — direct query with metadata, version, quality, routing strategy and optional budget cap.
- `POST /api/v1/cache/search` — inspect tenant-scoped matches; exact-only when experimental semantic reuse is off.
- `GET /api/v1/cache/stats` — cache counts and backend state for the tenant.
- `GET /api/v1/cache/entries` — paginated/searchable cache entries for the cache manager.
- `GET /api/v1/cache/policy` — actual effective cache policy (`exact_only`, semantic readiness, failure policy).
- `DELETE /api/v1/cache/{cache_id}` — invalidate a cache record owned by the tenant.
- `GET|POST /api/v1/conversations` — list/search and create persistent conversations.
- `GET|PATCH|DELETE /api/v1/conversations/{id}` — load messages, rename, or delete a conversation.
- `POST /api/v1/conversations/{id}/messages` — send a message; the backend stores it, builds bounded context, calls the query service, and returns the persisted execution record.
- `GET /api/v1/requests`, `GET /api/v1/requests/options`, `GET /api/v1/requests/{id}` — request history, filter options, and full execution detail.
- `GET /api/v1/providers`, `POST /api/v1/providers/test` — configured provider model/routing info and a real health test.
- `GET /api/v1/models` — model names and configured price profiles.
- `GET /api/v1/metrics` — JSON usage, estimated cost/savings and latency aggregates.
- `GET /api/v1/analytics` — dashboard payload with daily/model/provider/cache aggregates and recent requests.
- `GET /api/v1/budget`, `PUT /api/v1/budget/config`, `GET /api/v1/budget/stats` — tenant budget configuration and spend.
- `GET /api/v1/system/info` — non-secret environment/platform information.
- `GET /api/v1/benchmarks` — last saved benchmark report if generated.
- `GET /api/v1/health`, `GET /api/v1/system/health` — application/dependency/provider/cache health.
- `GET /metrics` — Prometheus exposition; `GET /docs` — Swagger UI.

All request endpoints accept optional `X-Tenant-ID` (defaults to `default` for local convenience). Authentication and identity-to-tenant mapping belong at a trusted gateway and are a production prerequisite.

## Tests and benchmark

```powershell
python -m pytest -q
python scripts/benchmark.py
```

The test suite uses an isolated initialized async SQLite database per test and deterministic providers for unit coverage. It includes SQLite budget races, cost provenance, cache-miss coalescing/timeouts, API behavior, exact-only and fail-closed semantic policies, conversation persistence/context/cache-bypass, tenant isolation for conversations and requests, budget configuration, provider health, and split/interval regressions. Current local result: **90 passed, 6 skipped**. Optional real PostgreSQL ledger integration tests run with `POSTGRES_TEST_DATABASE_URL` set to a dedicated disposable database. Offline benchmarks remain simulated and set answer correctness/relevance to `null`; they are not real provider savings/quality evidence. See [`docs/benchmark_methodology.md`](docs/benchmark_methodology.md).

## Docker Compose

With Docker Engine and Compose installed:

```bash
cp .env.example .env
# optional set LLM_PROVIDER, LLM_API_KEY and model/pricing settings
# optionally refresh the included benchmark report
python scripts/benchmark.py
docker compose up --build
```

Services: API `:8000`, dashboard `:5173`, PostgreSQL `:5432` (internal), Redis Stack `:6379` (published for local dev). Compose uses demo-only Postgres credentials; replace them and use secrets for any real deployment. Health checks wait for PostgreSQL and check API liveness. The stack was verified in the sandbox with a temporary host-network override because its default Docker bridge could not initialize without the kernel's iptables raw table; the committed Compose configuration was not changed for that environment workaround. Redis Stack integration and the real Sentence Transformers model also passed separately. See [`docs/final_technical_report.md`](docs/final_technical_report.md) and [`docs/verification_output.txt`](docs/verification_output.txt) for test evidence.

## Authentication (optional API keys)

By default the API trusts the `X-Tenant-ID` header, which is convenient locally but is **not** authentication. To require API keys, generate one per tenant:

```bash
python scripts/generate_api_key.py acme
```

The script prints a plaintext key (give it to the client once) and an `API_KEYS` entry containing only the key's SHA-256 digest. Set `API_KEYS` in the server environment (a JSON object of digest → tenant; merge entries for several tenants). When `API_KEYS` is non-empty:

- every `/api/v1` route (and `/api/v1/system/health`) requires `Authorization: Bearer <key>` or `X-API-Key: <key>`, otherwise `401`;
- the tenant is taken from the key; an `X-Tenant-ID` header naming a different tenant gets `403`;
- rate limits are counted per authenticated tenant (per client IP when auth is off), so rotating the tenant header cannot bypass them;
- `/health` and `/api/v1/health` stay public but return only `{"status": ...}` without a valid key (full component details with one); `/metrics` stays public for Prometheus, so restrict it at the network level if needed.
- with auth off, rate limits are per client IP, so clients behind one proxy/NAT share a limit.

Keep real keys and `API_KEYS` values in a local `.env` or a secret manager; never commit them. Set `CORS_ORIGINS` (JSON list) to allow a deployed dashboard origin. For the dashboard, `VITE_API_KEY` in `dashboard/.env.local` sends the key; anything in a browser bundle is visible to its users, so use that only for internal/self-hosted dashboards.

## Deployment and reliability notes

Use managed PostgreSQL and Redis Stack with TLS, backups, network controls, and proper credentials. Enable `API_KEYS` (or an authenticated reverse proxy/API gateway) to enforce tenant identity, configure `CORS_ORIGINS` narrowly, and use a distributed rate limiter before exposing publicly. Add secret management, tracing, alerting, resource limits, retention policies, and proper migrations/rollbacks. In-memory cache and in-memory rate limit are development fallbacks only. Rate limiting is process-local and not globally coordinated. SQLAlchemy table creation is convenient for local runs; run `alembic upgrade head` for explicit schema management in deployed environments.

## Limitations and future improvements

This is production-oriented but **not certified production-ready**. Semantic reuse is off by default because the expanded 96-pair evaluation remains unsafe (selected CrossEncoder precision 54.5%, 95% CI 34.7–73.1%); see the report. Sentence Transformers requires extra dependencies and a downloaded model; hashing is only an explicit fallback. Blocklist checks cannot replace data classification. Tenant separation is only authenticated when `API_KEYS` is configured; keys are static (no rotation, expiry or scopes). Conversation context is derived from stored messages and bounded by configuration; follow-up turns intentionally bypass cache because the transcript changes the meaning of the prompt. The SQL monthly ledger atomically reserves conservative configured estimates but cannot guarantee invoice totals or account for external callers. Actual cost is null unless the provider reports it. Cache coalescing and the rate limiter are process-local, not coordinated across workers. Redis Stack, real PostgreSQL, and learned-model integration tests have passed in this sandbox, but an external LLM provider was not tested. The offline benchmark has zero provider calls and is not cost/quality evidence.

Next steps: OAuth/JWT identity and key rotation/scopes, distributed coalescing for multi-worker deployments, distributed rate limiting, invoice reconciliation, reservation recovery policy, circuit breakers, background retention, measured latency-aware scoring, and human-reviewed quality evaluation.

## Project layout

```text
app/                 FastAPI, cache, routing, LLM providers, persistence, monitoring
app/database/migrations/  Alembic migrations
tests/               Unit and API integration tests
scripts/benchmark.py Fixed offline benchmark harness
data/                Labeled evaluation splits, raw scores, and benchmark artifacts
dashboard/           React + TypeScript chat and monitoring/management workspace
docs/                Architecture, APIs, algorithms, operations, interview guide
Dockerfile           API image
docker-compose.yml   API + PostgreSQL + Redis Stack + dashboard
```

## Further documentation

- [Implementation guide](docs/implementation.md)
- [Deployment guide](docs/deployment.md)
- [Troubleshooting guide](docs/troubleshooting.md)
- [Cost calculation](docs/cost_calculation.md)
- [Semantic cache evaluation and comparison](docs/semantic_cache_evaluation.md)
- [Model routing](docs/routing_and_cost.md)
- [Interview questions and answers](docs/interview_questions.md)

The query body also accepts `routing_strategy: "rules"` (default) or `"scoring"`; both produce an explainable decision. See [routing documentation](docs/routing_and_cost.md).

GitHub Actions runs backend tests and the dashboard build on pushes and pull requests. For an authorized running API, `python scripts/load_test.py --requests 100 --concurrency 10` produces raw observed client timings in `data/load_test_report.json`; do not direct it at an unapproved target.

- [Final technical report and measured offline results](docs/final_technical_report.md)
