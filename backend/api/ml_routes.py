"""Machine-learning, data-provenance and graph endpoints.

- ``/ml/predict`` returns a value only inside the validated domain.
- ``/ml/plot-data`` keeps experimental, evaluated and ML layers separate and labelled.
- If the model or processed data are missing, the affected parts say so; nothing is substituted.
"""

from __future__ import annotations

import math

import numpy as np
from fastapi import APIRouter, Depends

from backend.api.resources import Resources, get_resources
from backend.api.schemas import ErrorResponse, PlotDataRequest, PredictRequest, PredictResponse
from backend.errors import DataUnavailableError, ModelUnavailableError

ml_router = APIRouter()
data_router = APIRouter()
ERRORS = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}

EXFOR_URL = "https://nds.iaea.org/EXFOR/{entry}"
LAYER_LABELS = {
    "experimental": "EXFOR experimental data (measured)",
    "endf": "ENDF/B-VIII.0 (evaluated nuclear data)",
    "ml": "Machine-learning prediction",
}


def _num(x) -> float | None:
    """JSON-safe float: NaN and infinities become null."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


# --- prediction -------------------------------------------------------------------------------


@ml_router.post("/ml/predict", response_model=PredictResponse, responses=ERRORS, summary="Predict S(E) and σ(E) for a supported reaction")
def predict(req: PredictRequest, res: Resources = Depends(get_resources)) -> dict:
    cr = res.reaction(req.reaction_id)  # 404 for an unknown id
    if not cr.ml_supported:
        return {
            "reaction_id": cr.id,
            "notation": cr.reaction.notation(),
            "status": "unsupported_reaction",
            "reasons": [f"No model is trained for {cr.reaction.notation()}: {cr.unsupported_reason}"],
            "prediction": None,
            "uncertainty": None,
        }
    return res.predictor().predict(cr.id, req.energy_keV, req.frame)


@ml_router.get("/ml/model-info", responses=ERRORS, summary="Model card: type, version, data, domain, uncertainty validation, limitations")
def model_info(res: Resources = Depends(get_resources)) -> dict:
    p = res.predictor()
    b = p.bundle
    return {
        **p.model_info(),
        "model_type": b["model_type"],
        "target": b["target"],
        "features": b["features"],
        "hyperparameters": b["hyperparameters"],
        "fitted_components": b.get("fitted_components", {}),
        "selection": b["selection"]["rule_applied"],
        "training_data": b["dataset"],
        "supported_reactions": [
            {"reaction_id": rid, "notation": p.descriptors[rid].notation, **p.domains[rid].to_dict(), "interval_validated": p.conformal[rid]["validated"]}
            for rid in p.supported_reactions
        ],
        "cross_validated_metrics": {
            "mean_fold_mae_dex": b["cv_metrics"]["mean_fold_mae_dex"],
            "se_fold_mae_dex": b["cv_metrics"]["se_fold_mae_dex"],
            "typical_factor": b["cv_metrics"]["overall"]["typical_factor"],
            "per_reaction_mae_dex": {r: v["mae_dex"] for r, v in b["cv_metrics"]["per_reaction"].items()},
            "per_reaction_r2_log10_S": {r: v["r2_log10_S"] for r, v in b["cv_metrics"]["per_reaction"].items()},
        },
        "uncertainty_method": b["conformal"]["method"],
        "limitations": b["limitations"],
        "versions": b["versions"],
        "evaluation_report": "docs/MODEL_EVALUATION.md",
    }


@ml_router.get("/ml/metrics", responses=ERRORS, summary="Cross-validated comparison of all candidate models and studies")
def metrics(res: Resources = Depends(get_resources)) -> dict:
    r = res.evaluation_results()
    selected = r["selection"]["selected"]
    return {
        "selected": selected,
        "selection": r["selection"],
        "candidates": {
            k: {
                **r["candidates"][k],
                "mean_fold_mae_dex": m["mean_fold_mae_dex"],
                "se_fold_mae_dex": m["se_fold_mae_dex"],
                "fold_mae_dex": m["fold_mae_dex"],
                "overall": m["overall"],
                "per_reaction": m["per_reaction"],
            }
            for k, m in r["metrics"].items()
        },
        "conformal": r["conformal"],
        "endf_comparison_selected": r["endf_comparison"][selected],
        "studies": r["studies"],
        "data": r["data"],
        "trained_at_utc": r["trained_at_utc"],
        "note": "All metrics are in log10 S (dex) on experiments held out by grouped cross-validation. See docs/MODEL_EVALUATION.md.",
    }


# --- graph data -------------------------------------------------------------------------------


def _experimental_layer(res: Resources, reaction_id: str, value_col: str, err_col: str, include_outside: bool) -> dict:
    try:
        d = res.dataset()
    except DataUnavailableError as exc:
        return {"available": False, "reason": str(exc), "series": []}
    d = d[d["reaction_id"] == reaction_id]
    if not include_outside:
        d = d[d["in_training_window"]]
    if d.empty:
        return {"available": False, "reason": "No processed experimental data for this reaction (outside the v1 data scope).", "series": []}
    series = []
    for entry_id, g in d.sort_values("E_cm_keV").groupby("exfor_entry_id", sort=True):
        first = g.iloc[0]
        series.append({
            "exfor_entry_id": entry_id,
            "label": f"{first['first_author']} ({int(first['year'])})",
            "first_author": first["first_author"],
            "year": int(first["year"]),
            "reference": first["reference"],
            "reported_quantity": first["quantity"],
            "exfor_url": EXFOR_URL.format(entry=first["exfor_entry"]),
            "points": [
                {"E_cm_keV": _num(r.E_cm_keV), "dE_cm_keV": _num(r.dE_cm_keV), "value": _num(getattr(r, value_col)), "uncertainty": _num(getattr(r, err_col)),
                 "in_training_window": bool(r.in_training_window)}
                for r in g.itertuples()
            ],
        })
    return {"available": True, "label": LAYER_LABELS["experimental"], "series": series, "n_points": int(len(d)), "n_experiments": len(series)}


def _endf_layer(res: Resources, reaction_id: str, value_col: str) -> dict:
    try:
        c = res.endf_curves()
    except DataUnavailableError as exc:
        return {"available": False, "reason": str(exc)}
    c = c[(c["reaction_id"] == reaction_id) & (c["point_type"] == "interpolated")].sort_values("E_cm_keV")
    if c.empty:
        return {"available": False, "reason": "No evaluated reference curve is used for this reaction."}
    return {
        "available": True,
        "label": LAYER_LABELS["endf"],
        "library": "ENDF/B-VIII.0",
        "mat": int(c["mat"].iloc[0]),
        "mt": int(c["mt"].iloc[0]),
        "E_cm_keV": [_num(x) for x in c["E_cm_keV"]],
        "values": [_num(x) for x in c[value_col]],
        "note": "Evaluated data (R-matrix fit to many of the same experiments). Shown for reference; never used as training data.",
    }


def _ml_layer(res: Resources, cr, quantity: str, n: int) -> dict:
    if not cr.ml_supported:
        return {"available": False, "reason": f"No model is trained for {cr.reaction.notation()}: {cr.unsupported_reason}"}
    try:
        p = res.predictor()
    except ModelUnavailableError as exc:
        return {"available": False, "reason": str(exc)}
    curve = p.predict_curve(cr.id, n)
    s = np.array(curve["S_keVb"])
    values = s if quantity == "S" else np.array(curve["sigma_b"])
    scale = values / s  # σ = S·g(E); bands scale by the same factor
    bands = {
        level: {"lower": [_num(x) for x in np.array(b["S_keVb"][0]) * scale], "upper": [_num(x) for x in np.array(b["S_keVb"][1]) * scale], "half_width_dex": b["half_width_dex"]}
        for level, b in curve["bands"].items()
    }
    return {
        "available": True,
        "label": f"{LAYER_LABELS['ml']} ({curve['model']['candidate_name']})",
        "E_cm_keV": curve["E_cm_keV"],
        "values": [_num(x) for x in values],
        "status": curve["status"],
        "bands": bands,
        "bands_note": "Conformal prediction intervals for a new measurement, validated on held-out experiments." if bands else "No validated interval for this reaction.",
        "domain": curve["domain"],
        "model": curve["model"],
    }


@ml_router.post("/ml/plot-data", responses=ERRORS, summary="Graph-ready layers: experimental points, ENDF curve, ML curve with bands")
def plot_data(req: PlotDataRequest, res: Resources = Depends(get_resources)) -> dict:
    cr = res.reaction(req.reaction_id)
    value_col, err_col, unit = ("S_keVb", "dS_keVb", "keV·b") if req.quantity == "S" else ("sigma_b", "dsigma_b", "b")
    layers = {
        "experimental": _experimental_layer(res, cr.id, value_col, err_col, req.include_outside_window) if req.include_experimental else None,
        "endf": _endf_layer(res, cr.id, value_col) if req.include_endf else None,
        "ml": _ml_layer(res, cr, req.quantity, req.n_points) if req.include_ml else None,
    }
    return {
        "reaction_id": cr.id,
        "notation": cr.reaction.notation(),
        "quantity": req.quantity,
        "axes": {
            "x": {"label": "Centre-of-mass energy E_cm", "unit": "keV", "scale": "log"},
            "y": {"label": "Astrophysical S-factor S(E)" if req.quantity == "S" else "Cross-section σ(E)", "unit": unit, "scale": "log"},
        },
        "layers": layers,
        "training_window_keV": (layers["ml"] or {}).get("domain", {}).get("training_window_keV"),
        "provenance": "Experimental points: EXFOR via IAEA-NDS exfortables_py (CC BY-SA 4.0), quality-checked (docs/DATASET_DOCUMENTATION.md). "
        "Evaluated curve: ENDF/B-VIII.0. ML: docs/MODEL_EVALUATION.md.",
    }


# --- data provenance --------------------------------------------------------------------------


@data_router.get("/data/sources", responses=ERRORS, summary="Provenance of every external data source")
def data_sources(res: Resources = Depends(get_resources)) -> dict:
    manifest = res.sources_manifest()
    return {
        "sources": manifest["sources"],
        "references": "docs/REFERENCES.md",
        "note": "Each source is verified against a pinned SHA-256 or git blob id on download (scripts/fetch_data.py).",
    }


@data_router.get("/data/available", responses=ERRORS, summary="What processed data exist, per reaction")
def data_available(res: Resources = Depends(get_resources)) -> dict:
    s = res.dataset_summary()
    return {
        "generated_at_utc": s["generated_at_utc"],
        "units": s["units"],
        "training_window_policy": s["training_window_policy"],
        "reactions": s["reactions"],
        "totals": s["totals"],
        "exclusions_by_reason": s["exclusions_by_reason"],
        "review": s["review"],
        "splits": {k: v for k, v in s["splits"].items() if k != "points_per_fold_and_reaction"},
        "documentation": "docs/DATASET_DOCUMENTATION.md",
    }
