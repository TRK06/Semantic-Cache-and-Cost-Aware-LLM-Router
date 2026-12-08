# Semantic cache matching: evaluation and findings

## Executive finding

The core mismatch remains: sentence encoders and an STS cross-encoder estimate broad semantic relatedness, while safe cache reuse requires answer-equivalent intent. Pairs that share entities and a task frame but differ in negation, direction, action polarity, scope, or role can score as related. The original poor result at cosine `0.88` was not solved by changing the threshold.

This update adds 48 separately authored, balanced challenge pairs to the untouched 48-pair final set, freezes thresholds from the independent 40-pair calibration set, and reports raw scores plus pair-level Wilson intervals. On the combined 96-pair held-out set, even the best calibration-selected standalone result (STS CrossEncoder plus the explicit conflict guard) reached only 54.5% precision (95% CI 34.7–73.1%) with 20.8% FPR. The MiniLM + CrossEncoder cascade accepted no candidates. **No result supports production-safe semantic answer reuse.** Exact matching remains the default-safe path.

## What was inspected and changed

The default encoder is `sentence-transformers/all-MiniLM-L6-v2`. Preprocessing collapses whitespace only; it preserves case, punctuation, negation, word order, and direction terms. The model's tokenizer still applies its own tokenization/truncation, so long text can lose trailing context. Exact normalized lookup happens before semantic matching and remains available even when embeddings are unavailable.

A high-confidence deterministic conflict guard checks explicit action opposites and source/destination changes before non-exact reuse. The optional STS CrossEncoder scores only a bounded top candidate shortlist at runtime. If it rejects candidates, errors, or is unavailable while configured, semantic lookup fails closed. Neither the guard nor the learned score is a complete contradiction detector.

The new held-out challenge file contains 24 paraphrases and 24 hard negatives spanning cost provenance, tenant scope, timeout scope, policy mode, TTL, routing, budget operations, sensitive-data handling, and explicit enable/disable, increase/decrease, deposit/withdraw, and source/destination reversals. It is not used for threshold selection. Labels are agent-authored and have not been independently adjudicated.

## Data separation and protocol

| Split | File(s) | Pairs | Positive / negative | Use |
|---|---|---:|---:|---|
| Calibration | `data/semantic_match_calibration.json` | 40 | 20 / 20 | Select optional thresholds only |
| Existing final evaluation | `data/semantic_match_final_evaluation.json` | 48 | 24 / 24 | Held-out measurement |
| Supplementary final evaluation | `data/semantic_match_additional_final_evaluation.json` | 48 | 24 / 24 | New held-out challenge measurement |
| Combined final evaluation | Both final files above | 96 | 48 / 48 | Reported held-out metrics |
| Development | `data/semantic_match_development*.json` | 5 sets × 48 | varied | Development only; excluded from threshold fitting and final metrics |

The evaluator canonicalizes query text by case-folding and collapsing whitespace, then rejects any cross-split query-text overlap across calibration, final evaluation, and the retained development sets. Calibration and both held-out final files remain separate on disk. Pair IDs and labels are stored in the source JSON and repeated with raw model scores.

Threshold selection maximizes calibration candidate coverage under a minimum calibration precision constraint of `0.90`, after the guard. Selected thresholds are then frozen. Calibration achieved at those selected points: MiniLM 2 TP / 0 FP (10.0% recall); MPNet 10 TP / 1 FP (50.0% recall); CrossEncoder 11 TP / 1 FP (55.0% recall). These small calibration counts can overfit and did not transfer to the held-out challenge set.

Reported precision, recall, false-positive rate (FPR), and cache-hit coverage are pair-level. The report includes two-sided 95% Wilson score intervals. Those intervals do not account for topic/pair dependence, subjective labels, or uncertainty between annotators. Coverage is the share of constructed pair comparisons accepted, not a production traffic-weighted cache-hit rate.

## Held-out results

All rows below use the combined 96-pair final evaluation. `+ guard` means explicit conflict checks are applied. Candidate coverage is `predicted hits / 96`.

| Model / decision rule | TP / FP / TN / FN | Precision (95% CI) | Recall | FPR | Candidate coverage |
|---|---:|---:|---:|---:|---:|
| MiniLM cosine `0.88`, no guard | 0 / 26 / 22 / 48 | 0.0% (0–12.9%) | 0.0% | 54.2% | 27.1% |
| MiniLM cosine `0.88` + guard | 0 / 6 / 42 / 48 | 0.0% (0–39.0%) | 0.0% | 12.5% | 6.3% |
| MiniLM calibration-selected `0.8982` + guard | 0 / 6 / 42 / 48 | 0.0% (0–39.0%) | 0.0% | 12.5% | 6.3% |
| MPNet cosine `0.88`, no guard | 1 / 27 / 21 / 47 | 3.6% (0.6–17.7%) | 2.1% | 56.3% | 29.2% |
| MPNet cosine `0.88` + guard | 1 / 6 / 42 / 47 | 14.3% (2.6–51.3%) | 2.1% | 12.5% | 7.3% |
| MPNet calibration-selected `0.8097` + guard | 4 / 9 / 39 / 44 | 30.8% (12.7–57.6%) | 8.3% | 18.8% | 13.5% |
| STS CrossEncoder score `0.80`, no guard | 4 / 13 / 35 / 44 | 23.5% (9.6–47.3%) | 8.3% | 27.1% | 17.7% |
| STS CrossEncoder score `0.80` + guard | 4 / 4 / 44 / 44 | 50.0% (21.5–78.5%) | 8.3% | 8.3% | 8.3% |
| STS CrossEncoder calibration-selected `0.6722` + guard | 12 / 10 / 38 / 36 | 54.5% (34.7–73.1%) | 25.0% | 20.8% | 22.9% |
| MiniLM `0.88` → CrossEncoder calibration-selected `0.9404` + guard | 0 / 0 / 48 / 48 | Not estimable (no predicted hits) | 0.0% | 0.0% | 0.0% |

For the selected CrossEncoder row, 95% Wilson intervals are: recall 14.9–38.8%, FPR 11.7–34.3%, and coverage 15.6–32.3%. For selected MPNet: recall 3.3–19.6%, FPR 10.2–31.9%, and coverage 8.1–21.8%. For MiniLM: recall 0–7.4%, FPR 5.9–24.7%, and coverage 2.9–13.0%. A zero observed false-positive rate in a small sample must not be read as zero risk.

The calibration-selected cascade had perfect observed precision on calibration (2/2 predicted candidates correct) but no accepted final candidates; that is a conservative but ineffective operating point. The new deterministic guard blocked all 25 final pairs it recognized as explicit conflicts (including 19 of 22 labeled opposite-intent pairs), did not block labeled positives in this set, and still cannot cover every contradiction or context shift.

## Models and measured overhead

The real learned models were used for this run (not hash embeddings or mocks): MiniLM (384 dimensions), MPNet (768 dimensions), and `cross-encoder/stsb-roberta-base`. CPU-only local measurements, with model files already cached:

| Model | Load time | Inference work | Mean measured work |
|---|---:|---:|---:|
| MiniLM bi-encoder | 3.78 s | 0.68 s for 272 unique texts | 2.50 ms / text |
| MPNet bi-encoder | 4.01 s | 4.06 s for 272 unique texts | 14.91 ms / text |
| STS CrossEncoder | 3.21 s | 1.29 s / 40 calibration pairs; 2.01 s / 96 final pairs | 32.20 ms / calibration pair; 20.94 ms / final pair |

This is a single cached-model CPU run. It excludes cold downloads, production hardware, request concurrency, Redis/network/provider latency, and candidate-length variation. MPNet required roughly six times MiniLM's measured text encoding time here. A runtime CrossEncoder adds model memory/startup cost and scores a bounded candidate shortlist; it is more expensive than a single bi-encoder query embedding. Real runtime and quality must be measured on representative workload and deployment hardware.

## Operational conclusion and limitations

Keep `SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=false` unless a product explicitly accepts the residual risk and has suitable domain validation. Exact normalized cache lookup continues to work without the embedding model. Semantic search/reuse is opt-in; a failed configured validator returns no semantic hit. Semantic similarity is not an answer-equivalence certificate, and the conflict rules do not recognize all negation, scope, implication, entity, authorization, or time-dependent changes.

Before any production activation, collect privacy-safe, domain-representative query pairs; adjudicate whether answers are interchangeable; define the cost of false reuse; tune only on calibration data; and validate once on a substantially larger untouched set. Monitor reviewed false reuse and provide a simple disable/invalidation path. The evaluation set is small, manually labeled, balanced by construction, and not representative of real traffic; the result is diagnostic, not a production quality estimate.

## Reproduce

From the repository root, with the embedding dependencies installed and real model files available:

```bash
python scripts/evaluate_semantic_matching.py --minimum-precision 0.90 --batch-size 32
```

The command keeps `semantic_match_calibration.json` as the only threshold-selection split, combines the existing and supplementary final-evaluation files, checks normalized text disjointness against all development splits, and writes:

- `data/semantic_match_raw_scores_extended.json` — per-pair scores for both encoders and CrossEncoder, labels, intent-guard decisions, and source split metadata.
- `data/semantic_match_comparison_extended.json` — frozen calibration thresholds, held-out metrics, Wilson intervals, category results, and timing.

The original `data/semantic_match_final_evaluation.json`, prior comparison artifacts, and all development files are preserved.
