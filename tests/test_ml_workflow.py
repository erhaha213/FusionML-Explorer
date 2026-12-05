"""Stage 11: the full training workflow behind ``scripts/train.py`` runs end to end.

It uses the real processed dataset, but only the two cheapest candidates (M0 constant, M1
polynomial), and writes into a temporary model folder. The committed model is never touched.

The test checks that:
- every artifact is written;
- the model is selected only from the candidates that were run;
- every evaluation study produces results;
- the saved bundle loads, and its predictions refuse inputs outside the validated domain.

Skipped when the processed dataset or the AME2020 table is missing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from backend.errors import DataUnavailableError
from backend.ml.data_processing import load_training_data
from backend.ml.inference import SFactorPredictor
from backend.ml.model_registry import load_bundle
from backend.ml.workflow import run_training
from backend.settings import PROJECT_ROOT, Settings

REACTIONS = {"dt", "dd_n", "dd_p", "d3he"}


def _settings(models_dir: Path, data_dir: Path = PROJECT_ROOT / "data") -> Settings:
    return Settings(project_root=PROJECT_ROOT, data_dir=data_dir, models_dir=models_dir, frontend_dir=PROJECT_ROOT / "frontend")


@pytest.fixture(scope="module")
def run(tmp_path_factory) -> tuple[Settings, dict]:
    settings = _settings(tmp_path_factory.mktemp("models"))
    if not settings.processed_dataset.is_file() or not settings.ame2020_mass_table.is_file():
        pytest.skip("processed dataset or AME2020 table missing (run scripts/fetch_data.py and scripts/build_dataset.py)")
    return settings, run_training(settings, candidate_keys=["M0", "M1"])


def test_every_artifact_is_written(run) -> None:
    settings, _ = run
    out = settings.models_dir / "evaluation"
    for path in [settings.model_file, settings.models_dir / "model_card.json", out / "results.json", out / "oof_predictions.csv", out / "experiment_offsets.csv", out / "energy_decades.csv"]:
        assert path.is_file() and path.stat().st_size > 0, path
    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert set(results["candidates"]) == {"M0", "M1"}
    oof = pd.read_csv(out / "oof_predictions.csv")
    assert {"pred_M0", "pred_M1"} <= set(oof.columns) and oof[["pred_M0", "pred_M1"]].notna().all().all()


def test_selection_and_metrics_use_only_the_candidates_run(run) -> None:
    _, results = run
    assert results["selection"]["selected"] in {"M0", "M1"}
    for key in ("M0", "M1"):
        m = results["metrics"][key]
        assert len(m["fold_mae_dex"]) == 5 and m["mean_fold_mae_dex"] > 0
        assert set(m["per_reaction"]) == REACTIONS
    # The polynomial follows the energy dependence; a constant per reaction cannot.
    assert results["metrics"]["M1"]["mean_fold_mae_dex"] < results["metrics"]["M0"]["mean_fold_mae_dex"]
    assert results["data"]["points"] > 1000 and results["data"]["experiments"] > 40


def test_studies_conformal_and_domains_are_complete(run) -> None:
    _, results = run
    for key in ("M0", "M1"):
        study = results["studies"][key]
        assert study["energy_extrapolation"] and study["chronological"]
        assert "leave_one_reaction_out" in study  # None is allowed for per-reaction models
    conformal = results["conformal"]["reactions"]
    assert set(conformal) == REACTIONS
    for rid in REACTIONS:
        levels = conformal[rid]["levels"]
        assert set(levels) == {"0.68", "0.90"}
        assert 0 < levels["0.68"]["half_width_dex"] < levels["0.90"]["half_width_dex"]
    assert set(results["domains"]) == REACTIONS
    # One row per (reaction, EXFOR entry): a D+D entry can report both branches.
    offsets = results["_experiment_offsets"]
    assert offsets["exfor_entry"].nunique() == results["data"]["experiments"]
    assert not offsets.duplicated(["reaction_id", "exfor_entry"]).any()


def test_saved_bundle_loads_and_predicts_inside_the_domain_only(run) -> None:
    settings, results = run
    bundle = load_bundle(settings)
    assert bundle["selected_candidate"] == results["selection"]["selected"]
    assert bundle["load_warnings"] == []
    predictor = SFactorPredictor(bundle)
    assert set(predictor.supported_reactions) == REACTIONS
    inside = predictor.predict("dt", 50.0)
    assert inside["status"] in {"ok", "sparse_data"}
    assert inside["prediction"]["S_keVb"] > 0 and inside["uncertainty"]
    refused = predictor.predict("dt", 5.0)  # below the 10 keV training window
    assert refused["status"] == "out_of_domain" and refused["prediction"] is None
    unsupported = predictor.predict("pb11", 500.0)
    assert unsupported["status"] == "unsupported_reaction" and unsupported["prediction"] is None


def test_training_refuses_to_run_without_data(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "models", data_dir=tmp_path / "data")
    with pytest.raises(DataUnavailableError, match="build_dataset"):
        load_training_data(settings, {})
