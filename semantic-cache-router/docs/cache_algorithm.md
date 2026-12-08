# Cache algorithm

## Lookup sequence and effective policy

1. If caching is disabled or the query is classified as sensitive/context-dependent, bypass reuse. Otherwise compute a stable exact key from whitespace-normalized query, tenant, knowledge-base version, exact metadata, provider, and generation-configuration fingerprint.
2. Check an eligible normalized exact match in memory and the Redis exact index. This path does not need an embedding model and remains available when embeddings are unavailable. Exact hits do not pass through the semantic validator because the normalized query and generation context match.
3. By default, stop after the exact check. `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=false` means no semantic candidate is reused; the auxiliary cache-search API likewise returns exact matches only. To enable semantic reuse explicitly, set the flag to true after domain-specific evaluation.
4. When experimental semantic reuse is enabled, embed the query and retrieve candidates (Redis Stack RediSearch HNSW or in-process scan). Require tenant, KB version, exact metadata equality, provider, generation configuration, requested quality, and minimum model-tier compatibility.
5. Reject candidates identified by the deterministic intent/direction guard. Apply the cosine threshold to remaining candidates. If the optional cross-encoder is configured, validate only the bounded top-candidate shortlist. Reject all candidates on validator errors, invalid scores, or unavailable required validation. Only then return a semantic hit.

Embeddings use `sentence-transformers/all-MiniLM-L6-v2` by default. Preprocessing collapses whitespace only and preserves case, punctuation, negation, token order, and direction terms; the tokenizer may still truncate long inputs. Hash embeddings are available only when `EMBEDDING_PROVIDER=hash` is explicitly selected for tests/offline use.

## Compatibility and isolation

Metadata dictionaries must match exactly in both Redis and in-memory modes. An entry stored with `{"workspace":"alpha","role":"admin"}` cannot match a request that omits `role`; extra keys also prevent a match. Tenant and KB version are independent exact filters. Applications must supply all answer-changing context and bind tenant IDs to authenticated identity at a trusted gateway.

Each entry also stores requested quality (`economy`, `balanced`, `high`), model capability tier, provider, max output tokens, temperature, prompt version, and generation-config fingerprint. A request can reuse an entry only when provider/config match and the model/quality ranks are sufficient. Older Redis records lacking these fields are rejected as incompatible.

## Thresholds and safety

Semantic reuse is off by default because the evaluation demonstrates unreliable intent equivalence. On 96 balanced held-out pairs, calibration-selected MiniLM plus the explicit guard had 0.0% precision, MPNet had 30.8%, and the STS CrossEncoder had 54.5% (95% Wilson interval 34.7–73.1%); the MiniLM→CrossEncoder cascade returned no candidates. These are diagnostic pair-level results, not traffic-weighted estimates. See [`semantic_cache_evaluation.md`](semantic_cache_evaluation.md), [`../data/semantic_match_raw_scores_extended.json`](../data/semantic_match_raw_scores_extended.json), and [`../data/semantic_match_comparison_extended.json`](../data/semantic_match_comparison_extended.json).

The deterministic guard catches explicit action/polarity pairs and some source/destination swaps, but not all contradictions. The STS CrossEncoder measures relatedness rather than answer equivalence. It adds model startup/resident memory and candidate-pair inference. Keep the setting off unless representative, independently reviewed domain data supports a deliberate risk decision. If a configured validator rejects a candidate or fails, no semantic answer is returned. Exact matches remain available.

## Expiry, invalidation, and statistics

TTL and tenant-owned invalidation apply to Redis and memory entries. The Redis exact-key index is independent of vectors, so exact operations continue when embeddings are unavailable. Redis-shared hit/miss and safety counters are reported as `redis_distributed`; if Redis fails, API statistics are process-local and marked incomplete. Semantic-disabled attempts and intent/validator rejection/error outcomes have separate counters.

## Safety notes

A short blocklist catches common examples such as passwords, access tokens, personal financial/medical data, and context references. It is not comprehensive PII detection. Production policies still need explicit cacheability, data classification, privacy filtering, authorization, and retention/deletion controls. Treat cached answer text and embeddings as sensitive.
