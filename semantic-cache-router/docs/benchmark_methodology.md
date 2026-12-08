# Benchmark methodology and evidence

Run `python scripts/benchmark.py`. The script writes `data/benchmark_report.json` including the fixed workload, configuration outcomes and method labels. It does not contact any LLM or create provider-derived answers.

## Workload

Nine requests include a definition, a paraphrase, repeated exact questions, complex comparison/design tasks, a hard negative, and a context-dependent prompt. The identical ordered workload is replayed across:

A. Large model for every request.
B. Small model for every request.
C. Semantic cache with large-model fallback.
D. Semantic cache with cost-aware router.
E. Exact-match cache with cost-aware router.

The offline script uses deterministic response stubs and configurable token/cost arithmetic. Cache hit counts and model distributions are reproducible given the same settings and embedding implementation. Pricing changes should be recorded with `PRICING_VERSION`.

## What is and isn't measured

The report labels itself `simulated_offline_mock_replay`, sets `provider_calls` to 0, records the local harness's wall-clock p50/p95, and sets answer correctness/relevance to null. Local timings are not representative of service latency, network/provider latency, cold model loads, queueing, or production load. Costs are estimates from configurable rates and token heuristics. There are no verified quality or real-provider cost-savings claims.

A fair production experiment should use identical request traffic, provider/model versions, prompt/token settings, region, warm-up, concurrency, retry policy, time window, price sheet, and output validation. Keep raw per-request traces. Evaluate quality with domain reference answers and human review or a validated rubric; pre-register acceptance thresholds, hard negatives and safety/privacy cases. Report cache precision/recall and quality degradation with confidence intervals. Compare experimental cost and p50/p95 latency only after measured runs and identify sample count, failures and uncached exclusions.
