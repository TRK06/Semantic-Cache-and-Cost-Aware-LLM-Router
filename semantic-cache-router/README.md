# semantic-cache-router

The application folder: FastAPI backend, React dashboard, tests, scripts and docs. The project overview, demo and screenshots are in the [top-level README](../README.md).

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt                          # or requirements-embeddings.txt for learned embeddings
cp .env.example .env                                     # set EMBEDDING_PROVIDER=hash for the lightweight install
python -m uvicorn app.main:app --reload                  # API on :8000, docs at /docs
```

```bash
cd dashboard && npm install && npm run dev               # dashboard on :5173
```

Or everything in containers: `docker compose up --build`.

## Common tasks

| Task | Command |
| --- | --- |
| All tests | `python -m pytest` |
| Unit / integration only | `python -m pytest -m unit` / `python -m pytest -m integration` |
| Coverage | `pip install -r requirements-dev.txt && python -m pytest --cov=app` |
| Apply database migrations | `python -m alembic upgrade head` |
| Create an API key for a tenant | `python scripts/generate_api_key.py <tenant>` |
| Regenerate `docs/openapi.json` | `python scripts/export_openapi.py` |
| Offline benchmark (simulated) | `python scripts/benchmark.py` |
| Semantic matching evaluation | `python scripts/evaluate_semantic_matching.py` |
| Load test an API you are allowed to test | `python scripts/load_test.py --requests 100 --concurrency 10` |
| Build the dashboard | `cd dashboard && npm run build` |
| Production stack on one server | `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` |

## Configuration

All settings are environment variables, read from `.env`. [`.env.example`](.env.example) lists every one with its default and a comment. The defaults run offline: `LLM_PROVIDER=mock`, SQLite, in-memory cache, exact caching only.

## Documentation

- [Installation](docs/installation.md): local, Docker, connecting OpenAI / compatible APIs / Ollama, API keys
- [Architecture](docs/architecture.md): components, diagrams, failure behaviour
- [API reference](docs/api_reference.md): every endpoint with examples; schema in [docs/openapi.json](docs/openapi.json)
- [Deployment](docs/deployment.md): single server, managed cloud, Kubernetes, checklist
- [Tests](tests/README.md): layout and opt-in service tests
- [Cache algorithm](docs/cache_algorithm.md), [routing and cost](docs/routing_and_cost.md), [cost calculation](docs/cost_calculation.md), [database](docs/database.md)
- [Semantic cache evaluation](docs/semantic_cache_evaluation.md), [benchmark methodology](docs/benchmark_methodology.md), [technical report](docs/final_technical_report.md)
- [Troubleshooting](docs/troubleshooting.md), [usage guide](USAGE_GUIDE.md), [dashboard](dashboard/README.md)
