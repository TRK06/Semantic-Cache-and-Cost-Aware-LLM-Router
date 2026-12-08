import os
from pathlib import Path

import pytest

from scripts.calibrate_threshold import (
    DEFAULT_THRESHOLDS,
    calculate_metrics,
    load_dataset,
    parse_thresholds,
    run_calibration,
)
from app.cache.embeddings import EmbeddingService

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "data" / "threshold_calibration_pairs.json"


def test_metric_calculation_is_deterministic_without_loading_a_model():
    # At threshold 0.8: one true positive, one false positive (including a
    # score equal to the threshold), one true negative, and one false negative.
    metrics = calculate_metrics(
        labels=[1, 1, 0, 0],
        similarities=[0.9, 0.79, 0.8, 0.79],
        threshold=0.8,
    )

    assert metrics == {
        "precision": 0.5,
        "recall": 0.5,
        "false_positive_rate": 0.5,
        "tp": 1,
        "fp": 1,
        "tn": 1,
        "fn": 1,
    }


def test_metric_calculation_has_documented_zero_denominator_behavior():
    metrics = calculate_metrics(labels=[0, 0], similarities=[0.1, 0.2], threshold=0.8)
    assert metrics == {
        "precision": 0.0,
        "recall": 0.0,
        "false_positive_rate": 0.0,
        "tp": 0,
        "fp": 0,
        "tn": 2,
        "fn": 0,
    }


def test_threshold_grid_and_curated_dataset_are_explicit():
    assert DEFAULT_THRESHOLDS == (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)
    assert parse_thresholds("0.65, 0.8,0.95") == [0.65, 0.8, 0.95]
    dataset = load_dataset(DATASET_PATH)
    assert len(dataset["pairs"]) == 24
    assert sum(pair["label"] == 1 for pair in dataset["pairs"]) == 12
    assert sum(pair["label"] == 0 for pair in dataset["pairs"]) == 12
    assert dataset["reference_and_limitations"]["provenance"]
    assert dataset["reference_and_limitations"]["limitations"]


@pytest.mark.skipif(
    os.environ.get("RUN_SEMANTIC_CALIBRATION") != "1",
    reason="set RUN_SEMANTIC_CALIBRATION=1 to load/use the configured sentence-transformers model",
)
def test_configured_sentence_transformers_calibration_integration(monkeypatch):
    from types import SimpleNamespace
    from app.config import get_settings
    dataset = load_dataset(DATASET_PATH)
    settings = get_settings()
    monkeypatch.setattr(
        "app.cache.embeddings.get_settings",
        lambda: SimpleNamespace(
            embedding_provider="sentence-transformers",
            embedding_model=settings.embedding_model,
            embedding_dimensions=settings.embedding_dimensions,
        ),
    )
    service = EmbeddingService()
    assert service.backend == "sentence-transformers", (
        "Integration calibration requires a successfully initialized sentence-transformers "
        "backend; hash fallback is intentionally rejected."
    )

    records, summary = run_calibration(dataset, service, [0.7, 0.8, 0.9])
    assert len(records) == len(dataset["pairs"])
    assert summary["backend"] == "sentence-transformers"
    assert [row["threshold"] for row in summary["results"]] == [0.7, 0.8, 0.9]
    assert all(-1.0 <= row["cosine_similarity"] <= 1.0 for row in records)
    positives = [row["cosine_similarity"] for row in records if row["label"] == 1]
    hard_negatives = [row["cosine_similarity"] for row in records if row["label"] == 0]
    assert sum(positives) / len(positives) > sum(hard_negatives) / len(hard_negatives)
    assert all({"precision", "recall", "false_positive_rate"} <= row.keys()
               for row in summary["results"])
