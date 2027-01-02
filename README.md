# Semantic Cache & Cost-Aware LLM Router

[![CI](https://github.com/TRK06/Semantic-Cache-and-Cost-Aware-LLM-Router/actions/workflows/ci.yml/badge.svg)](https://github.com/TRK06/Semantic-Cache-and-Cost-Aware-LLM-Router/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![React](https://img.shields.io/badge/dashboard-React%20%2B%20TypeScript-61dafb)

A FastAPI service that sits between your application and an LLM provider and **cuts cost**:

1. **Cache first.** Repeat questions are answered from a tenant-isolated cache: no model call, no cost, a few milliseconds.
2. **Cheapest model that fits.** Cache misses are routed to a small or large model based on the query, the requested quality and a hard budget, with an explanation for every decision.
3. **Measure everything.** Tokens, estimated cost, savings and latency are recorded per request and shown in a React dashboard with a ChatGPT-style chat.

It works offline out of the box (mock provider) and connects to OpenAI, any OpenAI-compatible API, or a local Ollama model.

![Demo: chat, execution inspector, dashboard, model comparison, request history and budget](semantic-cache-router/docs/demo/demo.gif)

<sub>30-second walkthrough with the mock provider ([MP4 version](semantic-cache-router/docs/demo/demo.mp4)). Answers are placeholders in demo mode; routing, cache, cost and latency figures are real.</sub>

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Screenshots](#screenshots)
- [API at a glance](#api-at-a-glance)
- [Tests](#tests)
- [Deployment](#deployment)
- [Documentation](#documentation)
- [Project layout](#project-layout)
- [Limitations](#limitations)
- [Contributing](#contributing)

## Features

| Area | What you get |
| --- | --- |
| **Caching** | Exact-match cache keyed by tenant, knowledge-base version, metadata, quality tier and generation settings. Redis Stack (shared, with TTL) or in-memory. Identical concurrent misses share one model call. Experimental semantic (similar-question) reuse with safety checks, **off by default**. |
| **Routing** | Rule-based or scoring router picks the small or large model, filters out models that would break the budget, and falls back once on provider errors. Every response explains the choice. |
| **Budgets** | Per-tenant monthly and per-request caps. A SQL ledger atomically reserves the worst-case cost before each call and settles it afterwards, so concurrent requests can't overspend. |
| **Chat** | Persistent multi-turn conversations, streamed answers (Server-Sent Events), Markdown rendering and a "How was this answered?" inspector. |
| **Compare** | Send one question to every model and see answers, cost, latency and the percentage saved side by side. |
| **Observability** | Savings dashboard, request history with filters, Prometheus `/metrics`, JSON logs, health checks. |
| **Security** | Optional API keys (stored as SHA-256 digests) that bind callers to a tenant, rate limiting, CORS allow-list, non-root containers. |
| **Providers** | Mock (offline), OpenAI, any OpenAI-compatible API (Groq, OpenRouter, Together, …), Ollama. |

## Architecture

![System architecture](semantic-cache-router/docs/architecture.svg)

A request is authenticated and validated, then the query service checks the cache. On a hit it returns immediately. On a miss it routes to a model, reserves budget, calls the provider (streaming if asked), caches the answer and records telemetry. Details, a sequence diagram and a deployment diagram are in [docs/architecture.md](semantic-cache-router/docs/architecture.md).

**Stack:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy (async) with Alembic, PostgreSQL or SQLite, Redis Stack (RediSearch), Sentence Transformers (optional), Prometheus client, React 19 + TypeScript + Vite + TanStack Query, Docker.

## Quick start

Requires Python 3.11+ and Node.js 20+. Runs fully offline.

```bash
git clone https://github.com/TRK06/Semantic-Cache-and-Cost-Aware-LLM-Router.git
cd Semantic-Cache-and-Cost-Aware-LLM-Router/semantic-cache-router
python3 -m venv .venv && source .venv/bin/activate      # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                     # then set EMBEDDING_PROVIDER=hash in .env
python -m uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd semantic-cache-router/dashboard
npm install
npm run dev
```

- Dashboard: <http://localhost:5173>
- API docs (Swagger): <http://localhost:8000/docs>

Ask the same question twice and watch the second one come from the cache:

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H 'Content-Type: application/json' -H 'X-Tenant-ID: demo' \
  -d '{"query":"What is semantic caching?"}'
```

**Prefer Docker?** `cp .env.example .env && docker compose up --build` starts the API, dashboard, PostgreSQL and Redis Stack.

**Want real answers?** Set `LLM_PROVIDER=openai` and `LLM_API_KEY` in `.env` (or point `LLM_API_BASE` at Ollama) and restart.

Full instructions for every platform and option: **[docs/installation.md](semantic-cache-router/docs/installation.md)**.

## Screenshots

| Chat with execution inspector | Savings dashboard |
| --- | --- |
| ![Chat](semantic-cache-router/docs/screenshots/chat.png) | ![Dashboard](semantic-cache-router/docs/screenshots/dashboard.png) |
| **Compare models** | **Request history** |
| ![Compare models](semantic-cache-router/docs/screenshots/compare.png) | ![Request history](semantic-cache-router/docs/screenshots/requests.png) |
| **Usage & costs** | **Cache manager** |
| ![Usage](semantic-cache-router/docs/screenshots/usage.png) | ![Cache](semantic-cache-router/docs/screenshots/cache.png) |
| **Budget manager** | **System health** |
| ![Budget](semantic-cache-router/docs/screenshots/budget.png) | ![Health](semantic-cache-router/docs/screenshots/health.png) |

More: [models](semantic-cache-router/docs/screenshots/models.png), [settings](semantic-cache-router/docs/screenshots/settings.png).

## API at a glance

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/query` | Answer a question (cache → route → generate) |
| `POST` | `/api/v1/conversations/{id}/messages/stream` | Chat turn, streamed as Server-Sent Events |
| `POST` | `/api/v1/compare` | Same question to every model, side by side |
| `GET` | `/api/v1/requests` | Filterable request history |
| `GET` / `PUT` | `/api/v1/budget`, `/api/v1/budget/config` | Tenant budget and spend |
| `GET` | `/api/v1/cache/stats` | Hit rate, entries, backend state |
| `GET` | `/api/v1/analytics` | Everything the dashboard shows |
| `GET` | `/health`, `/metrics` | Liveness and Prometheus metrics |

Example response (trimmed):

```json
{
  "answer": "…",
  "model": "gpt-4o-mini",
  "cache_hit": false,
  "input_tokens": 7,
  "output_tokens": 128,
  "estimated_cost_usd": 0.0000779,
  "estimated_savings_usd": 0.0012197,
  "latency_ms": 23.5,
  "routing": {"selected_model": "gpt-4o-mini", "reason": "Simple/moderate query routed to lower-cost model", "fallback_model": "gpt-4o"}
}
```

Complete reference with authentication, errors and examples for every endpoint: **[docs/api_reference.md](semantic-cache-router/docs/api_reference.md)**. The OpenAPI schema is in [docs/openapi.json](semantic-cache-router/docs/openapi.json).

## Tests

```bash
cd semantic-cache-router
pip install -r requirements-dev.txt
python -m pytest                  # 136 passed, 6 skipped: no network or API key needed
python -m pytest -m unit          # component tests (tests/unit)
python -m pytest -m integration   # HTTP API and end-to-end journeys (tests/integration)
```

- **Unit tests** cover the cache, router, cost calculator, budget ledger and policy, token counting, request history and semantic validation.
- **Integration tests** drive the FastAPI app over HTTP: chat and streaming, model comparison, auth and rate limits, cache lifecycle, budget enforcement, and a contract test that every documented endpoint exists.
- **Service tests** run against real PostgreSQL and Redis Stack in CI (skipped locally unless configured).

GitHub Actions runs everything on Python 3.11–3.13, builds the dashboard, builds both Docker images and smoke-tests the API container. See [tests/README.md](semantic-cache-router/tests/README.md).

## Deployment

```bash
cd semantic-cache-router
cp .env.example .env     # set POSTGRES_PASSWORD, API_KEYS, LLM settings, CORS_ORIGINS
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The production override runs database migrations before the API starts, serves the dashboard as a static nginx build, keeps Redis private and requires a real database password. Put TLS in front.

Step-by-step guides for a single server, managed cloud platforms and Kubernetes, plus a pre-deployment checklist: **[docs/deployment.md](semantic-cache-router/docs/deployment.md)**.

## Documentation

| Guide | What's in it |
| --- | --- |
| [Installation](semantic-cache-router/docs/installation.md) | Local, Docker, connecting models, API keys |
| [Architecture](semantic-cache-router/docs/architecture.md) | Components, request flow, diagrams, failure behaviour |
| [API reference](semantic-cache-router/docs/api_reference.md) | Every endpoint with examples |
| [Deployment](semantic-cache-router/docs/deployment.md) | Production setups and checklist |
| [Cache algorithm](semantic-cache-router/docs/cache_algorithm.md) | Cache keys, safety checks, semantic mode |
| [Routing and cost](semantic-cache-router/docs/routing_and_cost.md) · [Cost calculation](semantic-cache-router/docs/cost_calculation.md) | How models are chosen and costs estimated |
| [Database](semantic-cache-router/docs/database.md) | Tables and migrations |
| [Semantic cache evaluation](semantic-cache-router/docs/semantic_cache_evaluation.md) | Why semantic reuse is off by default |
| [Benchmark methodology](semantic-cache-router/docs/benchmark_methodology.md) · [Technical report](semantic-cache-router/docs/final_technical_report.md) | Offline benchmark and measured results |
| [Troubleshooting](semantic-cache-router/docs/troubleshooting.md) | Common problems |
| [Usage guide](semantic-cache-router/USAGE_GUIDE.md) · [Dashboard](semantic-cache-router/dashboard/README.md) | Day-to-day use |

## Project layout

```text
semantic-cache-router/
├── app/
│   ├── api/            REST routes, SSE streaming, health
│   ├── cache/          exact + semantic cache, Redis Stack adapter, embeddings, safety checks
│   ├── routing/        cost-aware model router
│   ├── llm/            providers (mock, OpenAI-compatible), streaming, tokens, costs
│   ├── services/       query pipeline, conversations, compare, budget ledger and policy
│   ├── database/       SQLAlchemy models and Alembic migrations
│   ├── core/           auth, rate limiting, logging, errors
│   └── monitoring/     Prometheus metrics
├── dashboard/          React + TypeScript chat and monitoring app
├── tests/unit/         component tests
├── tests/integration/  HTTP and real-service tests
├── scripts/            benchmark, calibration, load test, API keys, OpenAPI export, demo recording
├── data/               evaluation datasets and benchmark results
├── docs/               guides, diagrams, screenshots, demo
├── Dockerfile  docker-compose.yml  docker-compose.prod.yml
└── .env.example
```

## Limitations

This is a well-tested reference implementation, not a certified production product. Be aware that:

- **Semantic reuse is off by default.** On a 96-pair held-out evaluation the best configuration reached only 54.5% precision (95% CI 34.7–73.1%), which is not safe for reusing answers. Exact caching is always on. See the [evaluation](semantic-cache-router/docs/semantic_cache_evaluation.md).
- **Costs are estimates** from the prices you configure; they are not reconciled against provider invoices.
- **The offline benchmark is simulated** (mock provider) and is not evidence of real-provider savings or answer quality.
- **Some pieces are per process:** the rate limiter and concurrent-miss coalescing are not coordinated across API instances.
- **Authentication is basic:** static API keys without rotation, expiry or scopes. For anything public, put an identity-aware gateway in front.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development workflow and commit conventions, and [CHANGELOG.md](CHANGELOG.md) for notable changes.
