"""End-to-end training and evaluation run.

1. Nested grouped CV of every candidate (M0–M6).
2. Model selection with the pre-registered rule.
3. Final fit of the selected model.
4. Conformal calibration with grouped coverage checks.
5. Generalisation studies (energy extrapolation, chronology, leave-one-reaction-out).
6. ENDF context, then save the model bundle and evaluation artifacts.
"""

from __future__ import annotations

import json
import platform
from dataclasses import asdict
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import scipy
import sklearn

from backend.ml import evaluation as E
from backend.ml import training as T
from backend.ml.data_processing import load_training_data
from backend.ml.domain import build_domain
from backend.ml.estimators import PerReactionRegressor
from backend.ml.feature_engineering import GLOBAL_FEATURES, PER_REACTION_FEATURES, reaction_descriptors
from backend.ml.model_registry import MODEL_FORMAT_VERSION, MODEL_NAME, save_bundle
from backend.physics.nuclear_properties import load_nuclide_table
from backend.physics.reaction_properties import default_particle_catalog, default_reaction_catalog
from backend.settings import Settings
from backend.utils.logging_config import get_logger

log = get_logger("workflow")

MODEL_VERSION = "1.0.0"

LIMITATIONS = [
    "Valid only for ³H(d,n)⁴He, ²H(d,n)³He, ²H(d,p)³H and ³He(d,p)⁴He, between 10 keV and each reaction's breakup threshold, "
    "and only inside the energy range covered by training data. Other inputs are refused.",
    "Learns a consensus of experiments that disagree in normalisation; it is not an evaluation and does not replace ENDF/B or R-matrix analyses.",
    "Electron screening below 10 keV is not modelled; target-material effects are not features.",
    "Experimental uncertainties are not used as fit weights (about half of the points have none); they are used only in diagnostics.",
    "Intervals are conformal prediction intervals for a new measurement, validated per reaction on held-out experiments, not confidence intervals for the true S.",
]


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return None if not np.isfinite(obj) else float(obj)
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    return obj


def describe_fitted(model) -> dict[str, dict]:
    """Human-readable fitted components, e.g. the Gaussian-process kernel learned for each reaction.

    With ``normalize_y=True`` the GP kernel acts on standardised targets. The white-noise level is
    therefore a fraction of the reaction's target variance; √noise · σ_y converts it to dex.
    """
    if not isinstance(model, PerReactionRegressor):
        return {"all reactions": {"model": str(model.model_)}}
    out = {}
    for rid, est in model.models_.items():
        entry = {"model": str(getattr(est, "kernel_", None) or est)}
        params = est.kernel_.get_params() if hasattr(est, "kernel_") else {}
        noise = params.get("k2__noise_level")
        y_std = float(np.atleast_1d(getattr(est, "_y_train_std", np.nan))[0])
        if noise is not None and np.isfinite(y_std):
            entry["noise_sd_dex"] = float(np.sqrt(noise) * y_std)
            entry["length_scale_log10E"] = float(params.get("k1__k2__length_scale", np.nan))
        out[rid] = entry
    return out


def run_training(settings: Settings, *, candidate_keys: list[str] | None = None, write: bool = True) -> dict:
    table = load_nuclide_table(str(settings.ame2020_mass_table))
    catalog = default_reaction_catalog()
    descriptors = reaction_descriptors(table, default_particle_catalog(), catalog)
    data = load_training_data(settings, descriptors)
    cands = [c for c in T.candidates() if candidate_keys is None or c.key in candidate_keys]
    log.info("Training data: %d points, %d experiments, %d reactions", len(data.y), len(set(data.groups)), len(set(data.reaction_ids)))

    cv = {c.key: T.nested_cv(c, data) for c in cands}
    metrics = {k: E.evaluate_oof(data, r.oof) for k, r in cv.items()}
    selection = T.select_model(data, cv)
    chosen = T.candidate_by_key(selection["selected"])

    final_params = {}
    final_models = {}
    for c in cands:
        final_models[c.key], final_params[c.key] = T.final_fit(c, data)
    model = final_models[chosen.key]

    curves_path = settings.data_dir / "processed" / "endf_reference_curves.csv"
    curves = pd.read_csv(curves_path)
    studies = {
        c.key: {
            "energy_extrapolation": E.energy_extrapolation(c, final_params[c.key], data),
            "chronological": E.chronological(c, final_params[c.key], data),
            "leave_one_reaction_out": E.leave_one_reaction_out(c, final_params[c.key], data),
        }
        for c in cands
    }
    oof_sel = cv[chosen.key].oof
    conformal = E.conformal_calibration(data, oof_sel)
    endf = {k: E.endf_comparison(data, r.oof, curves) for k, r in cv.items()}

    domains = {}
    for rid in sorted(set(data.reaction_ids)):
        m = data.reaction_ids == rid
        d = descriptors[rid]
        dom = build_domain(rid, data.frame.loc[m, "E_cm_keV"].to_numpy(), d.window_min_keV, d.window_max_keV)
        domains[rid] = {**asdict(dom), "train_log10_energies": list(dom.train_log10_energies)}

    summary_file = settings.data_dir / "processed" / "dataset_summary.json"
    dataset_summary = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.is_file() else {}
    trained_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    bundle = {
        "format_version": MODEL_FORMAT_VERSION,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "model_type": f"{chosen.name} ({type(model.base_estimator).__name__} inside {type(model).__name__})",
        "selected_candidate": chosen.key,
        "selected_candidate_name": chosen.name,
        "hyperparameters": final_params[chosen.key],
        "fitted_components": describe_fitted(model),
        "target": "log10 S(E_cm), S in keV·b; σ(E) = S/E·exp(−√(E_G/E))",
        "features": list(PER_REACTION_FEATURES) if chosen.family in ("baseline", "polynomial", "knn", "gaussian_process") else list(GLOBAL_FEATURES),
        "model": model,
        "descriptors": {rid: d.to_dict() for rid, d in descriptors.items()},
        "domains": domains,
        "conformal": conformal,
        "selection": selection,
        "cv_metrics": metrics[chosen.key],
        "trained_at_utc": trained_at,
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__},
        "dataset": {
            "path": settings.display_path(settings.processed_dataset),
            "sha256": data.dataset_sha256,
            "training_points": len(data.y),
            "training_experiments": len(set(data.groups)),
            "sources": dataset_summary.get("sources", []),
            "description": "EXFOR experimental σ and S-factor data for four light-ion fusion reactions after quality control (docs/DATASET_DOCUMENTATION.md).",
        },
        "limitations": LIMITATIONS,
    }
    results = {
        "trained_at_utc": trained_at,
        "model_version": MODEL_VERSION,
        "candidates": {c.key: {"name": c.name, "family": c.family, "smooth": c.smooth, "grid": c.grid} for c in cands},
        "metrics": metrics,
        "params_per_fold": {k: r.params_per_fold for k, r in cv.items()},
        "final_params": final_params,
        "fitted_components": describe_fitted(model),
        "selection": selection,
        "conformal": conformal,
        "studies": studies,
        "endf_comparison": endf,
        "data": {"points": len(data.y), "experiments": len(set(data.groups)), "fraction_with_uncertainty": float(np.isfinite(data.log_unc).mean()), "dataset_sha256": data.dataset_sha256},
        "domains": {rid: {k: v for k, v in d.items() if k != "train_log10_energies"} for rid, d in domains.items()},
        "versions": bundle["versions"],
    }
    if write:
        save_bundle(bundle, settings)
        out = settings.models_dir / "evaluation"
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(_jsonable(results), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        oof = data.frame[["reaction_id", "exfor_entry", "exfor_entry_id", "first_author", "year", "fold", "E_cm_keV", "log10_S_keVb"]].copy()
        for k, r in cv.items():
            oof[f"pred_{k}"] = r.oof
        oof.to_csv(out / "oof_predictions.csv", index=False, float_format="%.6g")
        E.per_experiment_offsets(data, oof_sel).to_csv(out / "experiment_offsets.csv", index=False, float_format="%.4g")
        E.per_energy_decade(data, oof_sel).to_csv(out / "energy_decades.csv", index=False, float_format="%.4g")
    results["_experiment_offsets"] = E.per_experiment_offsets(data, oof_sel)
    results["_energy_decades"] = E.per_energy_decade(data, oof_sel)
    return results
