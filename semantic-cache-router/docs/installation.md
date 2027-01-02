# Installation

Three ways to run the project, from quickest to most complete. All of them work offline with the default mock provider; [connect a real model](#connect-a-real-model) when you want real answers.

| Option | You need | You get |
| --- | --- | --- |
| [A. Local, lightweight](#a-local-lightweight-about-2-minutes) | Python 3.11+, Node.js 20+ | API + dashboard, SQLite, in-memory cache, no model downloads |
| [B. Local, full embeddings](#b-local-with-learned-embeddings) | as A, ~2 GB disk | Sentence Transformers embeddings for the experimental semantic cache |
| [C. Docker Compose](#c-docker-compose-full-stack) | Docker Engine + Compose v2.24+ | API, dashboard, PostgreSQL and Redis Stack in containers |

All commands below run from the `semantic-cache-router/` folder unless stated otherwise.

```bash
git clone https://github.com/TRK06/Semantic-Cache-and-Cost-Aware-LLM-Router.git
cd Semantic-Cache-and-Cost-Aware-LLM-Router/semantic-cache-router
```

## A. Local, lightweight (about 2 minutes)

### 1. Backend

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope Process Bypass` first (current window only).

Open `.env` and set `EMBEDDING_PROVIDER=hash` (the lightweight install does not include Sentence Transformers). Then start the API:

```bash
python -m uvicorn app.main:app --reload
```

Check it:

```bash
curl http://localhost:8000/health
```

Swagger UI is at <http://localhost:8000/docs>. The SQLite database file `semantic_cache.db` is created on first start.

### 2. Dashboard

In a second terminal:

```bash
cd dashboard
npm install
npm run dev
```

Open <http://localhost:5173>. The dashboard talks to `http://localhost:8000` by default.

### 3. Try it

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H 'Content-Type: application/json' -H 'X-Tenant-ID: demo' \
  -d '{"query":"What is semantic caching?"}'
```

Send the same request twice: the second response has `"cache_hit": true` and `"estimated_cost_usd": 0.0`.

## B. Local with learned embeddings

Same as A, but install the embeddings extra and keep the default `EMBEDDING_PROVIDER=sentence-transformers` in `.env`:

```bash
pip install -r requirements-embeddings.txt
```

The first start downloads `sentence-transformers/all-MiniLM-L6-v2` (about 90 MB, plus PyTorch). If the model can't load, `/api/v1/health` reports the embedding backend as degraded and exact caching keeps working.

Semantic (similar-question) reuse stays **off** until you set `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=true`. Read [semantic_cache_evaluation.md](semantic_cache_evaluation.md) before turning it on.

## C. Docker Compose (full stack)

```bash
cp .env.example .env
docker compose up --build
```

| Service | URL |
| --- | --- |
| API | <http://localhost:8000> (docs at `/docs`) |
| Dashboard (Vite dev server) | <http://localhost:5173> |
| Redis Stack | `localhost:6379` |
| PostgreSQL | internal to the Compose network |

The sample `.env` sets `INSTALL_EMBEDDINGS=true`, so the first build downloads PyTorch and the embedding model. For a faster, smaller image set `INSTALL_EMBEDDINGS=false` and `EMBEDDING_PROVIDER=hash` in `.env`.

The Compose PostgreSQL password is for local development only. For a server deployment use the production override described in [deployment.md](deployment.md).

Stop with `Ctrl+C`; remove containers and data volumes with `docker compose down -v`.

## Connect a real model

Edit `.env` and restart the API. Never commit `.env`.

**OpenAI**

```dotenv
LLM_PROVIDER=openai
LLM_API_KEY=sk-...
SMALL_MODEL=gpt-4o-mini
LARGE_MODEL=gpt-4o
```

**Any OpenAI-compatible service** (Groq, OpenRouter, Together, Azure-compatible gateways, …): set `LLM_PROVIDER=openai`, `LLM_API_BASE` to the service's `/v1` URL, `LLM_API_KEY`, model IDs the service offers, and its prices in the `*_PRICE_PER_MILLION` settings so cost figures are right.

**Free local model with [Ollama](https://ollama.com)**

```bash
ollama pull llama3.2
```

```dotenv
LLM_PROVIDER=openai
LLM_API_BASE=http://localhost:11434/v1
SMALL_MODEL=llama3.2
LARGE_MODEL=llama3.2
```

From inside Docker use `LLM_API_BASE=http://host.docker.internal:11434/v1`.

Check the connection on the dashboard's **Model & Provider** page or with `curl -X POST http://localhost:8000/api/v1/providers/test`.

## Optional: API keys

```bash
python scripts/generate_api_key.py demo
```

Copy the printed `API_KEYS=...` line into `.env` and restart. Clients then send `Authorization: Bearer <key>`. For the dashboard, put `VITE_API_KEY=<key>` in `dashboard/.env.local` (only for internal dashboards: anything in a browser bundle is visible to its users).

## Run the tests

```bash
pip install -r requirements-dev.txt
python -m pytest              # everything (no network or API key needed)
python -m pytest -m unit      # unit tests only
python -m pytest -m integration
```

See [tests/README.md](../tests/README.md) for the opt-in PostgreSQL, Redis and model tests.

## Common problems

| Symptom | Fix |
| --- | --- |
| `ModuleNotFoundError: sentence_transformers` or health shows embeddings degraded | Install `requirements-embeddings.txt`, or set `EMBEDDING_PROVIDER=hash` |
| Port 8000 already in use | `python -m uvicorn app.main:app --reload --port 8001` and set `VITE_API_BASE_URL=http://localhost:8001` for the dashboard |
| Dashboard shows "Backend unreachable" | Check the API is running and that the dashboard's origin is allowed (`CORS_ORIGINS`) |
| Chat shows a "Demo mode" banner | Expected with `LLM_PROVIDER=mock`; [connect a model](#connect-a-real-model) |
| `/query` returns `503 provider_not_configured` | `LLM_PROVIDER=openai` but no key or base URL; see above |

More in [troubleshooting.md](troubleshooting.md).
