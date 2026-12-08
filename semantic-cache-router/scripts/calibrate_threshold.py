#!/usr/bin/env python3
"""Calibrate semantic-cache thresholds against a small labeled query-pair set.

This is an offline evaluation of embedding similarity only. It requires the
configured sentence-transformers backend to initialize successfully; the
EmbeddingService's deterministic hash fallback is deliberately rejected.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.cache.embeddings import EmbeddingService, cosine_similarity  # noqa: E402
from app.config import get_settings  # noqa: E402

DEFAULT_DATASET = ROOT / "data" / "threshold_calibration_pairs.json"
DEFAULT_SCORES = ROOT / "data" / "threshold_calibration_scores.json"
DEFAULT_SUMMARY = ROOT / "data" / "threshold_calibration_summary.json"
DEFAULT_THRESHOLDS = tuple(round(x / 100, 2) for x in range(50, 100, 5))


def calculate_metrics(
    labels: Sequence[int], similarities: Sequence[float], threshold: float
) -> dict[str, int | float]:
    """Return confusion counts and precision, recall, and false-positive rate.

    A pair is predicted positive when similarity >= threshold. Undefined ratios
    (no predicted positives, no actual positives, or no actual negatives) are
    reported as 0.0 so output remains finite and machine-readable.
    """
    if len(labels) != len(similarities):
        raise ValueError("labels and similarities must have the same length")
    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be a finite number in [0, 1]")
    if any(label not in (0, 1) for label in labels):
        raise ValueError("labels must contain only 0 or 1")
    if any(not math.isfinite(score) for score in similarities):
        raise ValueError("similarities must all be finite numbers")

    tp = fp = tn = fn = 0
    for label, similarity in zip(labels, similarities):
        predicted_positive = similarity >= threshold
        if label == 1 and predicted_positive:
            tp += 1
        elif label == 0 and predicted_positive:
            fp += 1
        elif label == 0:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    false_positive_rate = fp / (fp + tn) if fp + tn else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "false_positive_rate": false_positive_rate,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
    }


def parse_thresholds(value: str | Iterable[float]) -> list[float]:
    """Parse and validate a comma-separated threshold grid or numeric iterable."""
    if isinstance(value, str):
        try:
            thresholds = [float(part.strip()) for part in value.split(",") if part.strip()]
        except ValueError as exc:
            raise ValueError("thresholds must be comma-separated numbers") from exc
    else:
        thresholds = [float(part) for part in value]
    if not thresholds:
        raise ValueError("provide at least one threshold")
    if any(not math.isfinite(item) or not 0.0 <= item <= 1.0 for item in thresholds):
        raise ValueError("every threshold must be a finite number in [0, 1]")
    if len(set(thresholds)) != len(thresholds):
        raise ValueError("thresholds must be unique")
    return thresholds


def load_dataset(path: Path) -> dict[str, Any]:
    dataset = json.loads(path.read_text(encoding="utf-8"))
    pairs = dataset.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("dataset must contain a non-empty 'pairs' array")
    seen_ids: set[str] = set()
    for index, pair in enumerate(pairs):
        if not isinstance(pair, dict):
            raise ValueError(f"pair at index {index} must be an object")
        pair_id = pair.get("id")
        if not isinstance(pair_id, str) or not pair_id or pair_id in seen_ids:
            raise ValueError(f"pair at index {index} must have a unique non-empty id")
        seen_ids.add(pair_id)
        if pair.get("label") not in (0, 1):
            raise ValueError(f"pair {pair_id!r} label must be 0 or 1")
        if any(not isinstance(pair.get(key), str) or not pair[key].strip()
               for key in ("query_a", "query_b")):
            raise ValueError(f"pair {pair_id!r} must have non-empty query_a and query_b")
    return dataset


def score_pairs(service: EmbeddingService, pairs: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Encode unique query strings once and produce score records per pair."""
    encoded: dict[str, list[float]] = {}
    for pair in pairs:
        for key in ("query_a", "query_b"):
            text = pair[key]
            if text not in encoded:
                encoded[text] = service.encode(text)

    records = []
    for pair in pairs:
        similarity = cosine_similarity(encoded[pair["query_a"]], encoded[pair["query_b"]])
        record = dict(pair)
        record["cosine_similarity"] = similarity
        records.append(record)
    return records


def build_summary(
    dataset: dict[str, Any], records: Sequence[dict[str, Any]], thresholds: Sequence[float],
    *, backend: str, model_name: str
) -> dict[str, Any]:
    labels = [record["label"] for record in records]
    similarities = [record["cosine_similarity"] for record in records]
    label_counts = {"positive_paraphrases": sum(label == 1 for label in labels),
                    "hard_negatives": sum(label == 0 for label in labels)}
    return {
        "title": "Semantic-cache threshold calibration",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "measurement_type": "labeled_embedding_cosine_similarity_calibration",
        "backend": backend,
        "model": model_name,
        "dataset_id": dataset.get("dataset_id"),
        "dataset_title": dataset.get("title"),
        "pair_count": len(records),
        "label_counts": label_counts,
        "reference_and_limitations": dataset.get("reference_and_limitations", {}),
        "methodology": {
            "score": "cosine similarity between the configured EmbeddingService vectors",
            "decision_rule": "predict same-intent (positive) when similarity >= threshold",
            "threshold_grid": list(thresholds),
            "precision": "TP / (TP + FP), or 0.0 when denominator is zero",
            "recall": "TP / (TP + FN), or 0.0 when denominator is zero",
            "false_positive_rate": "FP / (FP + TN), or 0.0 when denominator is zero",
            "counts": "TP=true positive, FP=false positive, TN=true negative, FN=false negative",
            "scope": "Embedding similarity only; no cache lookup, answer quality, user impact, or production traffic was evaluated.",
        },
        "results": [
            {"threshold": threshold,
             **calculate_metrics(labels, similarities, threshold)}
            for threshold in thresholds
        ],
    }


def run_calibration(
    dataset: dict[str, Any], service: EmbeddingService, thresholds: Sequence[float]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score pairs and summarize them; caller must enforce the real backend."""
    records = score_pairs(service, dataset["pairs"])
    settings = get_settings()
    summary = build_summary(dataset, records, thresholds,
                            backend=service.backend, model_name=settings.embedding_model)
    return records, summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET,
                        help=f"labeled-pair JSON file (default: {DEFAULT_DATASET})")
    parser.add_argument("--thresholds", default=",".join(map(str, DEFAULT_THRESHOLDS)),
                        help="comma-separated unique thresholds in [0,1] (default: 0.50 through 0.95 by 0.05)")
    parser.add_argument("--scores-output", type=Path, default=DEFAULT_SCORES,
                        help=f"raw per-pair scores JSON (default: {DEFAULT_SCORES})")
    parser.add_argument("--summary-output", type=Path, default=DEFAULT_SUMMARY,
                        help=f"metrics summary JSON (default: {DEFAULT_SUMMARY})")
    args = parser.parse_args(argv)

    try:
        thresholds = parse_thresholds(args.thresholds)
        dataset = load_dataset(args.dataset)
        service = EmbeddingService()
        if service.backend != "sentence-transformers":
            raise RuntimeError(
                "Calibration requires an active 'sentence-transformers' backend; "
                f"EmbeddingService selected {service.backend!r}. Check embedding_provider, "
                "model availability, and dependencies. The hash fallback is not a semantic model."
            )
        records, summary = run_calibration(dataset, service, thresholds)
        raw_output = {
            "measurement_type": "labeled_embedding_cosine_similarity_raw_scores",
            "backend": service.backend,
            "model": get_settings().embedding_model,
            "dataset_id": dataset.get("dataset_id"),
            "reference_and_limitations": dataset.get("reference_and_limitations", {}),
            "pairs": records,
        }
        for output_path, payload in ((args.scores_output, raw_output),
                                     (args.summary_output, summary)):
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf-8")
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        parser.exit(2, f"error: {exc}\n")

    print(json.dumps({
        "backend": service.backend,
        "model": get_settings().embedding_model,
        "pairs_scored": len(records),
        "scores_output": str(args.scores_output.resolve()),
        "summary_output": str(args.summary_output.resolve()),
        "results": summary["results"],
        "limitations": summary["reference_and_limitations"].get("limitations"),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
