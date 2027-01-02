# Semantic Cache and Cost-Aware LLM Router — Usage Guide

This project is a portfolio-grade AI backend with an integrated chat workspace. It provides:

- **ChatGPT-style chat** with persistent conversations and a "How was this answered?" execution inspector
- **Tenant-scoped exact + semantic response caching** (with Redis Stack vector search; semantic reuse off by default)
- **Explainable, cost-aware model routing** (rules or scoring strategy)
- **Telemetry & analytics** (SQLite locally, PostgreSQL in production)
- **React + TypeScript workspace** for chat, monitoring, cache/model/budget/health management
- **Offline benchmark harness** for comparing routing configurations

---

## 🚀 Quick Start (Local, Offline, Mock)

This requires no external credentials — everything runs locally with mock data.

```powershell
cd semantic-cache-router

# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1         # Windows PowerShell
# source .venv/bin/activate          # macOS/Linux

# 2. Install dependencies
# Recommended: learned semantic embeddings (downloads a model on first start)
pip install -r requirements-embeddings.txt
# Lightweight offline alternative: pip install -r requirements.txt
#   then set EMBEDDING_PROVIDER=hash in .env

# 3. Copy example env file and adjust
Copy-Item .env.example .env
# Edit .env as needed. The example defaults to sentence-transformers.
# For a fully offline/hash setup, set EMBEDDING_PROVIDER=hash.

# 4. Start the FastAPI server
python -m uvicorn app.main:app --reload

# 5. In another terminal, start the dashboard
cd dashboard
npm install          # first time only
npm run dev          # starts on http://localhost:5173
```

- API: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- Workspace: `http://localhost:5173`
- The default provider is `mock`, so chat works offline with no external cost.

---

## 📡 Using the API

### Main Endpoint: `POST /api/v1/query`

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H 'Content-Type: application/json' -H 'X-Tenant-ID: demo' \
  -d '{"query":"What is semantic caching?","quality":"balanced","metadata":{"product":"docs"}}'
```

**Request body (`QueryRequest`):**

| Field | Required | Description |
|-------|----------|-------------|
| `query` | ✅ | The text query (1–12000 chars) |
| `metadata` | optional | Key-value filters for cache matching |
| `knowledge_base_version` | optional | Version string (default: `"default"`, pattern: `^[A-Za-z0-9][A-Za-z0-9_-]*$`) |
| `use_cache` | optional | If `true`, tries exact/semantic cache first (default: `true`) |
| `quality` | optional | `economy`, `balanced`, or `high` (default: `balanced`) |
| `routing_strategy` | optional | `rules` (default) or `scoring` |
| `max_cost_usd` | optional | Soft budget cap per request (float > 0) |

**Response fields:**

| Field | Meaning |
|-------|---------|
| `request_id` | UUID for tracing |
| `answer` | The model's response text |
| `model` | Which model served the answer |
| `cache_hit` | `true`/`false` |
| `cache_type` | `"exact"` or `"semantic"` or `null` |
| `similarity` | Cosine similarity score (0–1) |
| `input_tokens`, `output_tokens` | Token counts |
| `estimated_cost_usd` | Cost of this request at configured prices |
| `estimated_savings_usd` | Savings vs. using large model as baseline |
| `latency_ms` | Total wall-clock latency |
| `routing` | Explainable routing decision (selected_model, reason, complexity, etc.) |
| `status` | `"success"` or `"error"` |

**Example response (cache hit):**

```json
{
  "request_id": "b9e9...",
  "answer": "Semantic caching is a technique...",
  "model": "gpt-4o-mini",
  "cache_hit": true,
  "cache_type": "exact",
  "similarity": 1.0,
  "input_tokens": 0,
  "output_tokens": 0,
  "estimated_cost_usd": 0.0,
  "estimated_savings_usd": 1.52,
  "latency_ms": 12.3,
  "routing": {
    "selected_model": "gpt-4o-mini",
    "reason": "Safe cache match",
    "complexity": "simple",
    "estimated_cost_usd": 0,
    "fallback_model": null
  },
  "status": "success"
}
```

**Example response (cache miss → LLM call):**

```json
{
  "request_id": "d3f2...",
  "answer": "Based on the context...",
  "model": "gpt-4o",
  "cache_hit": false,
  "cache_type": null,
  "similarity": null,
  "input_tokens": 12,
  "output_tokens": 245,
  "estimated_cost_usd": 2.45,
  "estimated_savings_usd": 7.55,
  "latency_ms": 892.0,
  "routing": {
    "selected_model": "gpt-4o",
    "reason": "Complex or multi-step query",
    "complexity": "complex",
    "estimated_cost_usd": 2.45,
    "fallback_model": "gpt-4o-mini"
  },
  "status": "success"
}
```

---

### Other API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `POST /api/v1/cache/search` | Inspect nearest cache entries for a query (with similarity scores, metadata filtering) |
| `GET /api/v1/cache/stats` | Hit/miss counts, backend state, effective semantic policy |
| `GET /api/v1/cache/entries` | Paginated/searchable tenant cache entries for the cache manager |
| `GET /api/v1/cache/policy` | Actual cache policy (`exact_only` when semantic reuse is disabled) |
| `DELETE /api/v1/cache/{cache_id}` | Invalidate a cache entry (must match tenant) |
| `GET /api/v1/conversations` | List/search persistent conversations |
| `POST /api/v1/conversations` | Create a conversation |
| `GET /api/v1/conversations/{id}` | Load conversation with stored messages and execution records |
| `PATCH /api/v1/conversations/{id}` | Rename a conversation |
| `DELETE /api/v1/conversations/{id}` | Delete a conversation and its messages |
| `POST /api/v1/conversations/{id}/messages` | Send a chat message and persist the exchange |
| `GET /api/v1/requests` | Filter/search persisted request telemetry |
| `GET /api/v1/requests/options` | Available request filter values |
| `GET /api/v1/requests/{id}` | Full execution detail for one request |
| `GET /api/v1/providers` | Provider/model/routing information (no secrets) |
| `POST /api/v1/providers/test` | Perform a real provider health test |
| `GET /api/v1/models` | List configured model names and pricing |
| `GET /api/v1/metrics` | Aggregated tenant telemetry (total requests, cost, cache hit rate, latency) |
| `GET /api/v1/analytics` | Dashboard payload (daily buckets, model/provider usage, cache analytics, recent requests) |
| `GET /api/v1/budget` | Tenant budget configuration |
| `PUT /api/v1/budget/config` | Enable/disable budget, set monthly override and per-request cap |
| `GET /api/v1/budget/stats` | Current spend, holds and reservation states |
| `GET /api/v1/system/info` | Non-secret environment/platform information |
| `GET /api/v1/benchmarks` | Cached benchmark report (generated offline) |
| `GET /api/v1/health` / `GET /api/v1/system/health` | Component health, provider check, cache/embedding status |
| `GET /metrics` | Prometheus metrics |

---

## 🏗️ Configuration

### `.env` File

Copy `.env.example` and adjust the following key controls:

| Variable | Purpose | Typical Values |
|----------|---------|----------------|
| `ENVIRONMENT` | `development` | `production` in prod |
| `LLM_PROVIDER` | `mock` (default) or `openai` | Use `openai` with valid API key |
| `LLM_API_KEY` | OpenAI API key (required if `LLM_PROVIDER=openai`) | Leave blank for mock |
| `SMALL_MODEL` / `LARGE_MODEL` | Model names for routing | Default: `gpt-4o-mini` / `gpt-4o` |
| `SMALL_INPUT_PRICE_PER_MILLION` / `SMALL_OUTPUT_PRICE_PER_MILLION` / `LARGE_*` | Configured pricing (per million tokens) | Default mock prices in code |
| `PRICING_VERSION` | Audit trail version string | `2026-01` |
| `REDIS_ENABLED` | `true`/`false` | `true` requires Redis Stack with HNSW |
| `DATABASE_URL` | `sqlite+aiosqlite:///./semantic_cache.db` or PostgreSQL DSN | Default SQLite for local |
| `SEMANTIC_THRESHOLD` | Cosine similarity cutoff for semantic cache | `0.88` (0–1) |
| `CACHE_TTL_SECONDS` | TTL for cache entries | `3600` (1 hour) |
| `RATE_LIMIT_PER_MINUTE` | Process-local rate limit | `60` |
| `REQUEST_MAX_CHARS` | Max query length | `12000` |
| `ESTIMATED_OUTPUT_TOKENS` | Default output tokens for cost estimation | `350` |
| `EMBEDDING_PROVIDER` | `sentence-transformers` (default/recommended) or `hash` (explicit offline/test fallback) | Use learned embeddings with model download |
| `EMBEDDING_MODEL` | SentenceTransformer model name | `all-MiniLM-L6-v2` (384-dim) |
| `EMBEDDING_DIMENSIONS` | Vector dimension size | `384` |
| `CONVERSATION_CONTEXT_MESSAGES` | Max prior messages included in chat context | `12` (0–50) |
| `CONVERSATION_CONTEXT_MAX_CHARS` | Character budget for the context transcript | `8000` |

### Key Configuration Notes

1. **Mock vs real provider**: `LLM_PROVIDER=mock` needs no credentials. Set to `openai` with `LLM_API_KEY` for real calls.

2. **Redis Stack vs in-memory**: `REDIS_ENABLED=false` starts with the in-process cache only (ephemeral, not shared across workers). `true` requires Redis Stack / RediSearch with an HNSW vector index.

3. **Embedding provider**: `hash` is deterministic and offline-friendly but **not semantic** — it only detects near-duplicate queries. `sentence-transformers` provides actual semantic similarity but downloads a model on first startup and requires more memory.

4. **Tenant isolation**: The `X-Tenant-ID` header defaults to `"default"` for local convenience. In production, a trusted gateway should derive tenant IDs from authenticated identity — the service **does not** authenticate users itself.

5. **Budget enforcement**: The tenant budget can be enabled/disabled at runtime. A monthly override and per-request cap are optional. The SQL ledger atomically reserves conservative estimates before generation and reconciles holds afterward; this is still an estimate, not an invoice guarantee.

6. **Cache safety**: `cache_safe()` blocks queries containing sensitive patterns (passwords, SSNs, API keys, etc.) from being cached. This is a **best-effort** blocklist, not a replacement for proper data classification.

7. **Conversation context**: Follow-up chat turns are composed on the backend from stored messages and bypass the cache because the transcript changes the prompt meaning. The first message of a new conversation can still use exact caching.

---

## 📊 Running the Benchmark

The offline benchmark compares 5 routing configurations on a fixed 9-query workload. It **does not** call live providers — all results are simulated mock replay.

```bash
cd semantic-cache-router
python scripts/benchmark.py
```

Output: `data/benchmark_report.json` is generated with results for:

| Label | Strategy |
|-------|----------|
| `A_large_every` | Always large model |
| `B_small_every` | Always small model |
| `C_semantic_cache_large_fallback` | Cache → large on miss |
| `D_semantic_cache_cost_router` | Cache → cost router on miss |
| `E_exact_cache_cost_router` | Exact-match cache → cost router |

Each configuration records: requests, LLM calls, cache hit rate, estimated cost, p50/p95 latency, model distribution, and more.

**Important caveats** (from the report):
- Results are **simulated offline mock replay**
- No real provider calls, answer quality, or network latency
- Cache precision, model escalation rates, and answer correctness are all `None`
- Benchmark must not be used as a cost/quality claim

---

## 📈 Chat & Dashboard Workspace

The React + TypeScript workspace is the main user interface:

```powershell
cd dashboard
npm install          # first time only
npm run dev          # starts on http://localhost:5173
```

**Pages:**

- **Chat** — create conversations, send messages, render Markdown/code, and inspect how each answer was produced (cache hit/miss, model, provider, tokens, cost, latency, routing, context inclusion).
- **Dashboard** — request totals, cache hit rate, estimated cost/savings, token usage, latency, model/provider distribution, recent requests.
- **Usage & Costs** — daily usage, model costs, provider costs, cache analytics.
- **Request History** — filter by search/model/provider/status/cache/date/conversation and open full execution details.
- **Cache Manager** — actual cache policy, exact/semantic mode, tenant entries, delete entries.
- **Model & Provider** — configured models/pricing, routing, real provider health test.
- **Budget Manager** — enable/disable budget, monthly override, per-request cap, current spend.
- **System Health** — component status, database/Redis/embedding/cache/provider health.
- **Settings** — theme, API base URL, tenant ID.

The workspace consumes the platform API above. Chat messages are persisted; dashboard metrics come from the same request telemetry. Set `VITE_API_BASE_URL` and `VITE_TENANT_ID` in `dashboard/.env.local` when needed.

---

## 🧪 Running Tests

```powershell
cd semantic-cache-router
python -m pytest -q
```

The test suite uses deterministic mocked providers and isolated SQLite databases. It covers:
- Exact and semantic cache paths
- Hard negatives and expiry
- Invalidation, metadata, and tenant isolation
- Model routing, cost formula, and fallback
- Concurrent queries, API validation/analytics
- Persistent conversations, context building, cache bypass, ownership isolation
- Budget configuration/policy and provider health
- Benchmark labeling

Current local result: **90 passed, 6 skipped**.

---

## 🐳 Docker Compose (Optional)

```bash
cd semantic-cache-router
cp .env.example .env
# Optional: set LLM_PROVIDER, LLM_API_KEY and model/pricing settings
# Optional: refresh benchmark report
python scripts/benchmark.py
docker compose up --build
```

**Services:**
- API: `:8000`
- Dashboard: `:5173`
- PostgreSQL: `:5432` (internal, demo credentials only)
- Redis Stack: `:6379` (published for local dev, demo credentials only)

**⚠️ Notes:**
- Docker Compose was not available in the authoring environment — verify on a Docker-capable host
- Demo credentials should be replaced with secrets for any real deployment
- Health checks wait for PostgreSQL and check API liveness

---

## 🛠️ Extension & Development

### Adding a New Model

1. Add model name to `Settings` in `app/config.py`
2. Add pricing in `CostCalculator.__init__` (`app/llm/cost_calculator.py`)
3. The router auto-discovers models via `ModelRouter.models()`

### Adding a New Routing Strategy

Implement the `choose()` method on a router class, or add a new `strategy` branch in `ModelRouter.choose()` (`app/routing/router.py`).

### Adding a Provider Adapter

Implement the async `generate(query, model)` contract returning an `LLMResult` (`app/llm/provider.py`). Register it in `Provider.__init__()`.

### Adding Cache Namespaces

Extend metadata fields in `CacheEntry` and the safety gate / metadata matching in `SemanticCache` (`app/cache/semantic_cache.py`).

### Adding Quality Evaluation

Use labeled fixtures and human review — not generic confidence scores (`docs/implementation.md`).

---

## 📁 Project Layout

```
semantic-cache-router/
├── app/                       # FastAPI backend
│   ├── api/                   # Route endpoints
│   ├── cache/                 # Semantic cache + Redis
│   ├── config.py              # Pydantic Settings
│   ├── database/              # SQLAlchemy models + migrations
│   ├── llm/                   # LLM provider + cost calc
│   ├── monitoring/            # Prometheus metrics
│   ├── routing/               # Model router
│   └── services/              # Query, conversation, budget, provider health, request reader
├── dashboard/                 # React + TS chat/monitoring workspace
├── data/                      # Benchmark report (generated)
├── docs/                      # Documentation
├── scripts/                   # Benchmark + load test harnesses
├── tests/                     # unit/ and integration/ tests
├── .env.example               # Configuration template
├── requirements.txt           # Python deps
└── README.md                  # Project overview
```

---

## 📄 License & Limitations

This is **portfolio-grade, not certified production-ready**. Key limitations:

- Semantic reuse is off by default and the expanded evaluation is not production-safe; exact normalized caching remains available.
- If Sentence Transformers is not installed/loaded, embeddings are unavailable and semantic reuse is bypassed rather than silently substituting hashes.
- Blocklist safety checks cannot replace data classification
- Tenant separation is application-level (not auth — requires trusted gateway)
- Redis results/TTL behavior should be tested against your exact Redis Stack release
- Per-request and month-to-date budget checks use conservative estimates and ledger holds, not invoice reconciliation
- Conversation context is bounded and follow-up turns bypass cache by design
- The benchmark has **zero real provider calls** and must not be used as a cost/quality claim

For production, add: OAuth/JWT gateway identity, multi-tenant Redis cluster strategy, configurable task classifiers, provider-specific tokenizers/pricing ingestion, invoice reconciliation, circuit breakers, richer retries, background retention, migration-based startup, latency-aware scoring, dashboard trends, and human-reviewed quality evaluation.

---

## 🙏 Acknowledgments

This is a portfolio project demonstrating a practical optimization layer in front of configurable LLM providers. Inspired by the need to avoid sending repetitive or simple queries to expensive, slow models when a previous safe answer can be reused or a smaller model would suffice.

---

**Need help with a specific aspect?** Let me know if you want to dive into:
- Redis Stack deployment
- SentenceTransformers embedding setup
- Custom routing strategy
- Dashboard customization
- Provider adapter development
- Deployment hardening