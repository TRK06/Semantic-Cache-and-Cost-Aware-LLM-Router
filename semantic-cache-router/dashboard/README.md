# Semantic Cache Router Dashboard

An integrated React + TypeScript workspace for the Semantic Cache Router backend. It provides a ChatGPT-style chat, persistent conversation history, an execution inspector, and monitoring/management pages for requests, usage, cache, models, budget, and system health.

Every number and status comes from the backend API. The UI does not generate fake models, costs, latencies, cache hits, or provider status.

## Pages

| Page | Purpose |
|---|---|
| Chat | Send messages, stream the pending state, view Markdown answers, inspect "How was this answered?" and cache/context behavior. |
| Dashboard | Request totals, cache hit rate, estimated cost/savings, tokens, latency, model and provider usage, recent requests. |
| Usage & Costs | Daily usage, model distribution, provider costs, cache analytics/savings, pricing version. |
| Request History | Filter by search/model/provider/status/cache/date/conversation; open persisted execution details. |
| Cache Manager | Actual cache policy, exact/semantic mode, tenant entries, delete entries. |
| Model & Provider | Configured models, routing, provider health, and a real provider test. |
| Budget Manager | Tenant budget enable/disable, monthly override, per-request cap, current spend. |
| System Health | Component-level health, provider check, database/Redis/embedding/cache status, deployment information. |
| Settings | Theme, API base URL, tenant ID, and environment details. |

## Run locally

Start the backend first in a separate terminal. From this `dashboard/` directory, move up to the project root and run:

```powershell
cd ..\
python -m uvicorn app.main:app --reload
```

Then in this directory:

```powershell
npm install
npm run dev
```

Vite serves the app at `http://localhost:5173`. The default API base is `http://localhost:8000` and the frontend appends `/api/v1`.

## API configuration

Create `.env.local` to point at another backend or tenant:

```dotenv
VITE_API_BASE_URL=http://localhost:8000
VITE_TENANT_ID=default
# Only when the backend has API_KEYS enabled; visible to anyone who loads the bundle.
# VITE_API_KEY=
```

Requests send `X-Tenant-ID` from `VITE_TENANT_ID`. This header is a local tenancy convention, not authentication. When the backend sets `API_KEYS`, `VITE_API_KEY` is sent as `X-API-Key` and the backend derives the tenant from it; for public deployments prefer a trusted gateway so no key ships in the bundle.

## Build

```powershell
npm run build
npm run preview
```

`npm run build` runs `tsc --noEmit` and a production Vite build.

## Endpoints used

- `GET /api/v1/health`, `GET /api/v1/system/health`, `GET /api/v1/metrics`
- `GET /api/v1/analytics`, `GET /api/v1/metrics`
- `GET /api/v1/requests`, `GET /api/v1/requests/options`, `GET /api/v1/requests/{id}`
- `GET|POST /api/v1/conversations`, `GET|PATCH|DELETE /api/v1/conversations/{id}`
- `POST /api/v1/conversations/{id}/messages`
- `GET /api/v1/cache/entries`, `GET /api/v1/cache/policy`, `DELETE /api/v1/cache/{id}`
- `GET /api/v1/providers`, `POST /api/v1/providers/test`, `GET /api/v1/system/info`
- `GET /api/v1/budget`, `PUT /api/v1/budget/config`, `GET /api/v1/budget/stats`

## Notes

- Multi-turn context is assembled by the backend. Follow-up turns bypass the cache because the answer depends on the transcript; the first message of a new conversation can still use exact caching.
- Semantic reuse is experimental and off by default. The UI displays the actual policy (`exact_only` when disabled) and never implies a semantic hit.
- Provider API keys are never returned to the browser.
- The default provider is `mock`, so chat works fully offline with no external cost.
