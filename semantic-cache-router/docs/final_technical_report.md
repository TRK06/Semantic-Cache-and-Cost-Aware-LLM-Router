# Reliability, cost-accounting, and semantic-cache safety report

## Summary

The existing Semantic Cache and Cost-Aware LLM Router was extended in place. The work adds concurrency-safe monthly budget reservations and reconciliation, traceable cost provenance, in-process cache-miss coalescing, isolated async database fixtures, safer exact-first cache behavior, default-off semantic reuse, richer safety telemetry, and a larger held-out semantic evaluation.

The overall backend suite, actual PostgreSQL and Redis integrations, real learned-model calibration, expanded multi-model evaluation, dashboard build, and Alembic migrations all passed as recorded in [`verification_output.txt`](verification_output.txt). Semantic cache evaluation remains poor out of sample; the application therefore keeps semantic answer reuse disabled by default. Exact normalized cache reuse remains enabled and does not depend on embeddings.

## Reliability and implementation changes

### Atomic monthly budget enforcement

`BudgetLedger` reserves estimated spend per tenant and UTC month using a conditional SQL update, so concurrent requests cannot independently consume the same balance. Holds are conservatively sized at the highest configured input and output rates applied independently to the router input estimate and configured maximum output tokens. This can reject a request sooner than a narrower estimate would, but provides a safer pre-call upper-bound hold. More expensive fallback models must atomically top up before the second provider call.

Reconcile, expire, and top-up conditionally claim reservation state before adjusting account totals, within one transaction. This prevents duplicate reconciliation/release and top-up-versus-reconcile races; a failed account change rolls the reservation transition back. Success releases the hold and commits final estimated usage; ordinary failures release unused holds. Abandoned holds expire after a conservative lease on a later ledger operation. Actual provider invoice spend remains outside the ledger's guarantee.

### Cost accounting and provenance

Unknown requested/configured model names raise instead of returning zero. Configured provider IDs, date/version suffixes, and explicit `MODEL_PRICE_ALIASES` resolve to versioned pricing profiles. Provider-returned model IDs are preserved. If a provider returns an unknown ID, QueryService explicitly uses the highest configured input and output rates independently and records `conservative_max_configured_rates_unknown_provider_model` plus a `conservative-max:` version marker.

Each request stores estimated USD, nullable provider-reported actual USD, pricing version/rule, model ID, and usage source separately. Missing provider token usage is estimated per missing dimension and labeled `estimated` or `mixed`; actual USD remains null unless an explicit USD-named provider field is returned. Generic ambiguous `cost` values are not treated as invoice amounts.

### Cache stampede prevention

Eligible concurrent identical misses coalesce within a process under a bounded asynchronous lock. Waiters recheck cache after leader completion; timeout is explicit. The lock includes tenant, query, metadata, KB version, provider, quality, and generation-configuration fingerprint. It is process-local, not a distributed lock.

### Exact-first safety and semantic policy

Exact normalized lookup and exact Redis-key indexing are independent of vector embeddings. Exact cache search works when embeddings are unavailable. Semantic matching/reuse and semantic candidate search are explicitly experimental and default off via `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=false`. When opted in, non-exact candidates pass compatibility, deterministic intent/direction conflict checks, cosine threshold, and optional bounded CrossEncoder validation. Validator errors, invalid scores, and rejection fail closed for semantic reuse; exact matches remain available. API and dashboard expose effective policy, safety rejection counters, budget holds, and estimated-versus-actual accounting without high-cardinality prompt/tenant labels in Prometheus.

### Test database isolation and integrations

Every default test receives a fresh initialized async SQLite database and clean disposal. PostgreSQL integration tests are opt-in and operate only in a dedicated disposable database using temporary schemas. Real Redis Stack and Sentence Transformers checks were run independently; hash embeddings were used only for the Redis integration harness, not for the learned-model evaluation.

## Verification evidence

| Check | Result |
|---|---|
| Full default pytest suite | **90 passed, 6 skipped** (`pytest -q`, re-verified 2026-12-02); opt-in live integrations also run separately below. |
| Monthly-budget concurrency stress | **5/5** additional isolated repetitions passed; mixed admissions/rejections and spend-under-cap assertions. |
| Real PostgreSQL 16.15 | **2 passed** on disposable PostgreSQL; concurrent reservations and top-up/duplicate-reconciliation serialization. |
| Real Redis Stack 7.4.0-v3 | **4 passed**; shared stats/expiry, Redis filter construction, and cross-instance exact hit without an embedding vector. |
| Real Sentence Transformers integration | **1 passed**; learned MiniLM model loaded, 384-dimension checks and labeled-pair separation; 3 other tests deselected. |
| Expanded real-model evaluation | **96 held-out pairs** scored with MiniLM, MPNet, and CrossEncoder; raw scores and report saved. |
| React dashboard production build | **Passed** (`tsc --noEmit && vite build`). |
| Python compilation | **Passed** (`python -m compileall -q app scripts tests`). |
| Alembic migrations | **Passed** through `0004_unified_platform` on a fresh disposable SQLite database (re-verified 2026-12-02). |
| Docker Compose live smoke test | Previously captured health-check and API/dashboard run succeeded using a temporary host-network workaround; see caveat below. Not rerun in this continuation. |
| Live external LLM provider | **Not run**. |

Full commands, concise outputs, and the Compose caveat are in [`docs/verification_output.txt`](verification_output.txt). The prior Compose smoke used PostgreSQL, Redis Stack, dashboard, a mock LLM, and hash embeddings in its API container; it proved service health, budget/telemetry, repeat exact hit, Redis-distributed stats, and dashboard HTTP 200. The sandbox's default Docker bridge could not initialize because the kernel lacks the iptables raw table. The committed Compose file was not changed for the workaround.

## Expanded semantic evaluation and conclusion

The existing 40-pair calibration data and 48-pair final evaluation file were preserved. A new balanced 48-pair held-out challenge dataset adds 24 paraphrases and 24 hard negatives, including enable/disable, increase/decrease, deposit/withdraw, source/destination, cache policy, provider-cost provenance, scope, and routing contrasts. The evaluator checks normalized query-text disjointness across calibration, both final-evaluation sets, and five retained development sets. Only the 40-pair calibration split selects thresholds.

On the combined 96-pair held-out final set, calibration-selected thresholds with the explicit conflict guard gave:

| Model / threshold selected from calibration | Precision (95% Wilson CI) | Recall | False-positive rate | Pair-level hit coverage |
|---|---:|---:|---:|---:|
| MiniLM cosine `0.8982` | 0.0% (0–39.0%) | 0.0% | 12.5% | 6.3% |
| MPNet cosine `0.8097` | 30.8% (12.7–57.6%) | 8.3% | 18.8% | 13.5% |
| STS CrossEncoder `0.6722` | 54.5% (34.7–73.1%) | 25.0% | 20.8% | 22.9% |
| MiniLM `0.88` + CrossEncoder `0.9404` cascade | No candidates accepted; precision not estimable | 0.0% | 0.0% | 0.0% |

The CrossEncoder's pair-level Wilson intervals were 14.9–38.8% for recall, 11.7–34.3% for FPR, and 15.6–32.3% for coverage. The interval and sample limitations do not account for correlated topics or label subjectivity. The calibration-selected CrossEncoder achieved 91.7% precision on only 12 calibration candidates but fell to 54.5% on held-out data, illustrating overfitting. Its STS score estimates relatedness, not answer equivalence.

No tested threshold or model is production-safe from this evidence. Semantic reuse stays off by default. Evaluation labels are hand/agent-authored, not independently adjudicated, and the balanced constructed pairs are not traffic-weighted production samples. A substantially larger domain dataset with reviewed answer-interchangeability labels is required before enabling semantic reuse.

Full methodology, per-category results, measured CPU overhead, confidence intervals, and limitations are in [`docs/semantic_cache_evaluation.md`](semantic_cache_evaluation.md). Per-pair scores and summary artifacts are [`data/semantic_match_raw_scores_extended.json`](../data/semantic_match_raw_scores_extended.json) and [`data/semantic_match_comparison_extended.json`](../data/semantic_match_comparison_extended.json).

## Modified and added files

### Application and configuration

- `.env.example`, `docker-compose.yml`
- `app/api/health.py`, `app/api/routes.py`
- `app/cache/embeddings.py`, `app/cache/intent_safety.py`, `app/cache/redis_client.py`, `app/cache/semantic_cache.py`, `app/cache/semantic_validator.py`
- `app/config.py`, `app/core/exceptions.py`
- `app/database/connection.py`, `app/database/models.py`, `app/database/migrations/versions/0002_budget_accounting.py`, `app/database/migrations/versions/0003_accounting_safety.py`, `app/database/migrations/versions/0004_unified_platform.py`
- `app/llm/cost_calculator.py`, `app/llm/provider.py`, `app/monitoring/metrics.py`
- `app/routing/router.py`, `app/services/budget_ledger.py`, `app/services/query_service.py`
- `dashboard/src/App.tsx`, `dashboard/src/styles.css`

### Regression tests

- `tests/conftest.py`, `tests/integration/test_api.py`, `tests/integration/test_budget_postgres_integration.py`, `tests/unit/test_budget_reservations.py`
- `tests/unit/test_cache.py`, `tests/unit/test_cache_coalescing.py`, `tests/unit/test_cost_accounting.py`
- `tests/unit/test_query_service.py`, `tests/unit/test_query_service_reliability.py`, `tests/integration/test_redis_statistics.py`
- `tests/unit/test_semantic_validation.py`, `tests/integration/test_semantic_validator_integration.py`
- `scripts/evaluate_semantic_matching.py` — separate-split scoring, normalized overlap checks, and pair-level confidence intervals.

### Evaluation data, artifacts, and documentation

- Added `data/semantic_match_additional_final_evaluation.json`.
- Generated `data/semantic_match_raw_scores_extended.json` and `data/semantic_match_comparison_extended.json`; previous calibration/final/development datasets and prior evaluation artifacts remain preserved.
- Updated `README.md`, `docs/api_reference.md`, `docs/architecture.md`, `docs/cache_algorithm.md`, `docs/cost_calculation.md`, `docs/database.md`, `docs/deployment.md`, `docs/final_technical_report.md`, `docs/routing_and_cost.md`, `docs/semantic_cache_evaluation.md`, and `docs/verification_output.txt`.

## Remaining boundaries

The SQL ledger protects this service's estimated cost accounting, not provider invoices or external callers. Provider timeouts can be billing-ambiguous; actual USD is recorded only when explicitly supplied. Cache-miss coalescing and rate limiting are process-local. Tenant IDs require trusted gateway authentication. Sensitive-query string guards are incomplete. Semantic reuse is disabled by default because current measurements are inadequate. The project is not certified production-ready, and the external provider path was not exercised in this verification run.
