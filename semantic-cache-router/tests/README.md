# Tests

```text
tests/
├── conftest.py      # fresh async SQLite database per test; marks tests by folder
├── unit/            # one component at a time: cache, routing, costs, budget ledger, tokens, ...
└── integration/     # the FastAPI app over HTTP, plus opt-in real Redis / PostgreSQL / model tests
```

| Command | Runs |
| --- | --- |
| `python -m pytest` | everything that needs no external service |
| `python -m pytest -m unit` | unit tests only (about 8 s) |
| `python -m pytest -m integration` | HTTP/API integration tests |
| `python -m pytest --cov=app --cov-report=term-missing` | with coverage (`pip install -r requirements-dev.txt`) |

Every test uses `EMBEDDING_PROVIDER=hash` and the mock LLM provider, so no network or API key is needed.

## Opt-in tests against real services

These are skipped unless you point them at a **disposable** service:

| Test | Enable with |
| --- | --- |
| `integration/test_budget_postgres_integration.py` | `POSTGRES_TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/scr_test` |
| `integration/test_redis_statistics.py` | `RUN_REDIS_INTEGRATION=1` and `REDIS_URL` for a Redis Stack instance |
| `integration/test_semantic_validator_integration.py` | `RUN_CROSS_ENCODER_INTEGRATION=1` (downloads a model) |
| `unit/test_calibration.py` (real-model part) | `RUN_SEMANTIC_CALIBRATION=1` (downloads models) |

CI runs the PostgreSQL and Redis tests in a separate job using service containers.
