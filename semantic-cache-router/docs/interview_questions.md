# Interview preparation: semantic cache and cost-aware routing

## 1. What problem does the service solve?
It reduces avoidable model calls by safely reusing prior answers and selecting a less expensive model when the task permits. It also makes routing, cost assumptions, cache use, latency and failures observable.

## 2. Why not always use exact-match caching?
It misses natural paraphrases. Vector similarity can find related phrasing, but similar wording may ask for a different fact. A semantic threshold trades recall for precision and must be calibrated on representative positive/negative examples.

## 3. Describe cosine similarity.
It is the dot product of vectors divided by their magnitudes. For normalized embeddings the dot product equals cosine similarity; values closer to 1 indicate more similar vector direction. Similarity is a retrieval signal, not proof two answers are interchangeable.

## 4. How is isolation enforced?
Cache reads/deletes check tenant, KB version and requested metadata. The service uses `X-Tenant-ID` as a partition field, but a trusted authenticated gateway must map user identity to that value. A client-controlled header is not authentication.

## 5. How would you select a threshold?
Create reviewed paraphrase pairs and hard negatives; sweep thresholds; measure precision/recall and downstream answer correctness by task and tenant; choose a conservative point that meets quality targets; monitor drift and run shadow/canary experiments.

## 6. How does cost accounting work?
Input and output tokens are multiplied by configured USD-per-million rates and divided by one million. Provider token usage supersedes rough character estimates. Pricing has an explicit version. Savings compare with a chosen large-model baseline and are therefore estimates until measured against invoices and quality-equivalent outputs.

## 7. What does the router use besides query length?
Task complexity cues, quality preference, model capability tier, price, request budget and failed-model state. The decision exposes selected model, reason, estimated cost and fallback. A future scorer can add empirically measured latency and calibrated quality.

## 8. How do you prevent retry loops?
A bounded two-attempt loop tries at most one alternate. It does not recursively retry. Empty output is treated as failure. Self-reported model confidence is not assumed reliable.

## 9. How would you handle monthly budgets robustly?
This project uses an atomic tenant/month SQL ledger. Before generation it conditionally reserves a conservative estimated hold (`spent + reserved + hold <= cap`), so concurrent requests cannot independently spend the same remaining balance; a successful request reconciles the hold to final estimated spend, a failed request releases it, and a more expensive fallback must atomically top up first. Remaining gaps for strict financial accounting are price/version accuracy, provider invoice reconciliation, idempotency across retries, and explicit behavior for external callers that bypass the ledger.

## 10. What happens if Redis fails?
The service falls back to process-local memory so queries remain available. That fallback is volatile and not shared between workers; production canary/alerts should ensure an unnoticed Redis outage does not silently degrade cache effectiveness.

## 11. What does the benchmark prove?
The included fixed dataset exercises mock behavior and arithmetic only. It makes zero provider calls, reports local harness time only, and leaves correctness/relevance null. It does not prove real savings, response quality or network latency.

## 12. What are the main production gaps?
Authentication/authorization, robust data classification, calibrated learned embeddings, distributed rate limiting, provider price/invoice reconciliation, Redis/Postgres operational security, load testing and quality evaluation.

## 13. How would you test tenant isolation?
Test same query across tenants, KB versions, metadata and cache IDs; require no cross-scope hit or deletion. Add concurrent requests and integration tests against a real Redis Stack index. Include tests after application restart to verify persistent records preserve filters.

## 14. How would you roll out a cache safely?
Start with shadow lookups that do not serve cached answers, label match quality, inspect hard negatives, then enable a small canary subset with conservative thresholds. Define rollback controls and track precision and quality, not only hit rate.
