"""Stage 11: the committed model artifacts agree with each other and with the data and code.

- The trained model was fitted on exactly the committed dataset (SHA-256 recorded at training).
- models/model_card.json is the card of the committed model bundle.
- docs/MODEL_EVALUATION.md is exactly what backend/ml/report.py generates from
  models/evaluation/ (no hand edits, no drift after code changes).

Skipped when the trained model or processed dataset is absent.
"""

from __future__ import annotations

import hashlib
import json

import pandas as pd
import pytest

from backend.ml.model_registry import load_bundle, model_card
from backend.ml.report import build_report
from backend.settings import PROJECT_ROOT, Settings

SETTINGS = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=PROJECT_ROOT / "frontend")
EVALUATION = PROJECT_ROOT / "models" / "evaluation"


@pytest.fixture(scope="module")
def bundle() -> dict:
    if not (SETTINGS.model_file.is_file() and SETTINGS.processed_dataset.is_file()):
        pytest.skip("trained model or processed dataset missing")
    return load_bundle(SETTINGS)


def test_model_was_trained_on_the_committed_dataset(bundle: dict) -> None:
    digest = hashlib.sha256(SETTINGS.processed_dataset.read_bytes()).hexdigest()
    assert bundle["dataset"]["sha256"] == digest, "retrain: python scripts/train.py"
    results = json.loads((EVALUATION / "results.json").read_text(encoding="utf-8"))
    assert results["data"]["dataset_sha256"] == digest
    assert results["trained_at_utc"] == bundle["trained_at_utc"]


def test_model_card_matches_the_bundle(bundle: dict) -> None:
    committed = json.loads((PROJECT_ROOT / "models" / "model_card.json").read_text(encoding="utf-8"))
    card = model_card({k: v for k, v in bundle.items() if k != "load_warnings"})
    assert json.loads(json.dumps(card, ensure_ascii=False, default=str)) == committed


def test_evaluation_report_is_generated_not_edited() -> None:
    results_file = EVALUATION / "results.json"
    if not results_file.is_file():
        pytest.skip("evaluation results missing")
    results = json.loads(results_file.read_text(encoding="utf-8"))
    expected = build_report(results, pd.read_csv(EVALUATION / "experiment_offsets.csv"), pd.read_csv(EVALUATION / "energy_decades.csv"))
    actual = (PROJECT_ROOT / "docs" / "MODEL_EVALUATION.md").read_text(encoding="utf-8")
    assert actual == expected, "regenerate: python scripts/train.py --report-only"
