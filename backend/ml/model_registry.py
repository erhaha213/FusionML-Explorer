"""Saving and loading the trained model bundle, and its human-readable model card.

The bundle is a joblib file holding the fitted estimator and everything inference needs:
reaction descriptors, validity domains, conformal half-widths and their validation flags, and
provenance.

joblib files are Python pickles. Only load model files produced by ``scripts/train.py`` from a
trusted source.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import sklearn

from backend.errors import ModelUnavailableError
from backend.settings import Settings
from backend.utils.logging_config import get_logger

log = get_logger("model_registry")

MODEL_FORMAT_VERSION = 1
MODEL_NAME = "FusionML S-factor regressor"


def model_card_path(settings: Settings) -> Path:
    return settings.models_dir / "model_card.json"


def model_card(bundle: dict) -> dict:
    """Everything in the bundle except the estimator object, in JSON-friendly form."""
    return {k: v for k, v in bundle.items() if k not in ("model", "domains")} | {
        "domains": {rid: {k: v for k, v in d.items() if k != "train_log10_energies"} for rid, d in bundle["domains"].items()}
    }


def save_bundle(bundle: dict, settings: Settings) -> Path:
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, settings.model_file, compress=3)
    model_card_path(settings).write_text(json.dumps(model_card(bundle), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log.info("Saved model to %s", settings.display_path(settings.model_file))
    return settings.model_file


def load_bundle(settings: Settings) -> dict:
    path = settings.model_file
    if not path.is_file():
        raise ModelUnavailableError(f"No trained model at {settings.display_path(path)}. Train it with: python scripts/train.py")
    try:
        bundle = joblib.load(path)
    except Exception as exc:  # a truncated or foreign file can fail to unpickle in many ways
        raise ModelUnavailableError(
            f"The model file {settings.display_path(path)} cannot be read ({type(exc).__name__}: {exc}). Retrain it with: python scripts/train.py"
        ) from None
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise ModelUnavailableError(f"{settings.display_path(path)} is not a FusionML model bundle. Retrain it with: python scripts/train.py")
    if bundle.get("format_version") != MODEL_FORMAT_VERSION:
        raise ModelUnavailableError(f"Model file format {bundle.get('format_version')} is not supported (expected {MODEL_FORMAT_VERSION}); retrain the model.")
    trained_with = bundle.get("versions", {}).get("scikit-learn")
    bundle["load_warnings"] = []
    if trained_with != sklearn.__version__:
        message = f"Model was trained with scikit-learn {trained_with}, but {sklearn.__version__} is installed; retrain to be safe."
        bundle["load_warnings"].append(message)
        log.warning(message)
    return bundle
