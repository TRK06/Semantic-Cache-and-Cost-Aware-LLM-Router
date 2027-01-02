# Contributing

## Development setup

Follow [docs/installation.md](semantic-cache-router/docs/installation.md) (option A is enough), then install the test tools:

```bash
cd semantic-cache-router
pip install -r requirements-dev.txt
```

## Workflow

1. Create a branch from `main`: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`.
2. Make a focused change. Add or update tests with it:
   - logic inside one module → `tests/unit/`
   - behaviour seen through the HTTP API → `tests/integration/`
3. Run the checks CI runs:

   ```bash
   python -m pytest -m unit
   python -m pytest -m integration
   (cd dashboard && npm run build)
   ```

4. If you changed an endpoint, update [docs/api_reference.md](semantic-cache-router/docs/api_reference.md) and regenerate the schema with `python scripts/export_openapi.py`. The contract test in `tests/integration/test_user_journeys.py` lists the documented routes.
5. If you changed the database models, add an Alembic migration in `app/database/migrations/versions/`.
6. Add a line to [CHANGELOG.md](CHANGELOG.md) under **Unreleased**.
7. Open a pull request describing what changed and how you tested it.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org): one logical change per commit, a short imperative summary, and a body that explains *why* when it isn't obvious.

```text
<type>: <summary in the imperative, under 72 characters>

<optional body: what and why, wrapped at 72 characters>
```

| Type | For |
| --- | --- |
| `feat` | a new capability |
| `fix` | a bug fix |
| `test` | adding or reorganising tests |
| `docs` | documentation only |
| `build` | Dockerfiles, Compose, dependencies |
| `ci` | GitHub Actions |
| `refactor` | code change with no behaviour change |
| `perf` | performance improvement |
| `chore` | maintenance that fits nowhere else |

Examples from this repository:

```text
test: split suite into unit and integration layers
build: add production dashboard image and Compose override
docs: rewrite API reference with auth, errors and real examples
```

## Ground rules

- Never commit `.env`, API keys or real `API_KEYS` values.
- Keep the default setup offline: tests must pass with no network access and the mock provider.
- Don't present simulated numbers as real ones. The benchmark is labelled simulated; keep it that way.
- British spelling in documentation.
