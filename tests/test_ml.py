"""Stage 6: features, estimators, protocol (incl. a leakage test), metrics, conformal intervals,
selection rule, validity domain, persistence and inference. Synthetic data keep these fast; the
real trained model is checked at the end if it exists."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone
from sklearn.linear_model import LinearRegression

from backend.errors import ModelUnavailableError, UnsupportedCalculationError
from backend.ml import evaluation as E
from backend.ml import training as T
from backend.ml.data_processing import TrainingData
from backend.ml.domain import SPARSE_GAP_DEX, build_domain, check
from backend.ml.estimators import GlobalRegressor, PerReactionRegressor
from backend.ml.feature_engineering import GLOBAL_FEATURES, build_features, reaction_descriptors
from backend.ml.inference import SFactorPredictor
from backend.ml.model_registry import MODEL_FORMAT_VERSION, load_bundle, save_bundle
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog
from backend.settings import PROJECT_ROOT, Settings

RIDS = ["dt", "dd_n", "dd_p", "d3he"]


@pytest.fixture(scope="module")
def descriptors(light_table: NuclideTable, particles: ParticleCatalog, reactions: ReactionCatalog):
    return reaction_descriptors(light_table, particles, reactions)


def _true_log_s(rid: str, log_e: np.ndarray) -> np.ndarray:
    # Smooth synthetic S-factor shapes in log E, different for each reaction.
    centre = {"dt": 1.7, "dd_n": 2.5, "dd_p": 2.3, "d3he": 2.4}[rid]
    return {"dt": 4.4, "dd_n": 2.0, "dd_p": 1.9, "d3he": 4.0}[rid] - 0.5 * (log_e - centre) ** 2


def _synthetic(descriptors, n_entries: int = 40, seed: int = 0, offset_sd: float = 0.03) -> TrainingData:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n_entries):
        rid = RIDS[i % 4]
        offset = rng.normal(0, offset_sd)  # experiment normalisation
        for e in np.geomspace(12, 900, int(rng.integers(5, 15))) * rng.uniform(0.9, 1.1):
            rows.append({"reaction_id": rid, "exfor_entry": f"E{i:03d}", "E_cm_keV": e, "year": 1950 + i, "first_author": f"A{i}", "offset": offset})
    f = pd.DataFrame(rows)
    f["fold"] = f["exfor_entry"].str[1:].astype(int) % 5
    log_e = np.log10(f["E_cm_keV"].to_numpy())
    y = np.array([_true_log_s(r, np.array([le]))[0] for r, le in zip(f["reaction_id"], log_e, strict=True)]) + f["offset"] + rng.normal(0, 0.01, len(f))
    unc = np.where(np.arange(len(f)) % 2 == 0, 0.02, np.nan)
    return TrainingData(
        frame=f,
        X=build_features(f["reaction_id"], f["E_cm_keV"], descriptors),
        y=y.to_numpy() if hasattr(y, "to_numpy") else y,
        log_unc=unc,
        groups=f["exfor_entry"].to_numpy(),
        folds=f["fold"].to_numpy(),
        reaction_ids=f["reaction_id"].to_numpy(),
        dataset_sha256="synthetic",
    )


# --- features -------------------------------------------------------------------------------


def test_descriptors(descriptors) -> None:
    assert set(descriptors) == set(RIDS)
    assert descriptors["d3he"].Z1Z2 == 2 and descriptors["dt"].Z1Z2 == 1
    assert descriptors["dt"].q_value_MeV == pytest.approx(17.5893, abs=2e-3)
    assert descriptors["dt"].ejectile_is_neutron == 1 and descriptors["dd_p"].ejectile_is_neutron == 0
    assert descriptors["d3he"].window_max_keV == pytest.approx(1460.8, abs=0.2)
    assert math.sqrt(descriptors["dt"].gamow_energy_keV) == pytest.approx(34.3827, abs=2e-3)


def test_build_features(descriptors) -> None:
    X = build_features(["dt", "d3he"], [100.0, 100.0], descriptors)
    assert list(X.columns) == ["reaction_id", *GLOBAL_FEATURES]
    assert X["log10_E_keV"].tolist() == [2.0, 2.0]
    assert X.loc[0, "two_pi_eta"] == pytest.approx(math.sqrt(descriptors["dt"].gamow_energy_keV / 100.0))
    with pytest.raises(KeyError):
        build_features(["p11b"], [100.0], descriptors)
    with pytest.raises(ValueError):
        build_features(["dt"], [0.0], descriptors)


# --- estimators -----------------------------------------------------------------------------


def test_per_reaction_regressor_routes_by_reaction(descriptors) -> None:
    X = build_features(["dt"] * 5 + ["dd_n"] * 5, list(range(20, 70, 10)) * 2, descriptors)
    log_e = X["log10_E_keV"].to_numpy()
    y = np.where(X["reaction_id"] == "dt", 1 + 2 * log_e, 5 - log_e)  # a different straight line per reaction
    model = PerReactionRegressor(LinearRegression(), ("log10_E_keV",)).fit(X, y)
    assert model.reactions_ == ("dd_n", "dt")
    np.testing.assert_allclose(model.predict(X), y, atol=1e-9)
    with pytest.raises(UnsupportedCalculationError):
        model.predict(build_features(["d3he"], [50.0], descriptors))
    assert clone(model).get_params()["features"] == ("log10_E_keV",)


def test_global_regressor_refuses_unseen_reactions_unless_allowed(descriptors) -> None:
    X = build_features(["dt"] * 4, [20, 40, 60, 80], descriptors)
    model = GlobalRegressor(LinearRegression(), tuple(GLOBAL_FEATURES)).fit(X, np.arange(4.0))
    with pytest.raises(UnsupportedCalculationError):
        model.predict(build_features(["dd_n"], [50.0], descriptors))
    model.set_params(allow_unseen_reactions=True)
    assert np.isfinite(model.predict(build_features(["dd_n"], [50.0], descriptors))).all()


# --- protocol -------------------------------------------------------------------------------


def test_nested_cv_has_no_leakage_from_the_test_fold(descriptors) -> None:
    data = _synthetic(descriptors)
    m1 = T.candidate_by_key("M1")
    base = T.nested_cv(m1, data)
    assert np.isfinite(base.oof).all()
    # Change every target in fold 0. Out-of-fold predictions for fold 0 must not change.
    y2 = data.y.copy()
    y2[data.folds == 0] += 5.0
    changed = T.nested_cv(m1, replace(data, y=y2))
    np.testing.assert_allclose(changed.oof[data.folds == 0], base.oof[data.folds == 0])
    assert not np.allclose(changed.oof[data.folds != 0], base.oof[data.folds != 0])


def test_smooth_models_beat_the_baseline_on_smooth_data(descriptors) -> None:
    data = _synthetic(descriptors)
    maes = {k: T.fold_maes(data, T.nested_cv(T.candidate_by_key(k), data).oof).mean() for k in ("M0", "M1")}
    assert maes["M1"] < 0.5 * maes["M0"]
    assert maes["M1"] < 0.06  # ≈ experiment offsets (0.03) plus noise


def test_selection_rule_prefers_smooth_within_one_se(descriptors) -> None:
    data = _synthetic(descriptors)
    y = data.y

    def result(key, fold_errors):
        oof = y.copy()
        for k, err in enumerate(fold_errors):
            oof[data.folds == k] += err
        return T.CVResult(key, oof, {})

    close = {"M3": result("M3", [0.040, 0.045, 0.050, 0.035, 0.060]), "M6": result("M6", [0.050, 0.045, 0.052, 0.040, 0.058])}
    assert T.select_model(data, close)["selected"] == "M6"
    far = {"M3": result("M3", [0.040, 0.041, 0.039, 0.040, 0.040]), "M6": result("M6", [0.080, 0.081, 0.079, 0.080, 0.080])}
    assert T.select_model(data, far)["selected"] == "M3"


# --- metrics and conformal ------------------------------------------------------------------


def test_point_metrics() -> None:
    y = np.array([1.0, 2.0, 3.0, 4.0])
    m = E.point_metrics(y, y + np.array([0.1, -0.1, 0.1, -0.1]), np.array([0.1, 0.1, np.nan, 0.05]))
    assert m["mae_dex"] == pytest.approx(0.1) and m["rmse_dex"] == pytest.approx(0.1) and m["bias_dex"] == pytest.approx(0.0)
    assert m["typical_factor"] == pytest.approx(10**0.1)
    assert m["r2_log10_S"] == pytest.approx(1 - 0.04 / 5.0)
    assert m["uncertainty_normalised"]["n_with_uncertainty"] == 3
    assert m["uncertainty_normalised"]["mean_z2"] == pytest.approx((1 + 1 + 4) / 3)


def test_conformal_quantile() -> None:
    r = np.arange(1.0, 10.0)  # n = 9
    assert E.conformal_quantile(r, 0.68) == 7.0  # ceil(10 · 0.68) = 7th smallest
    assert E.conformal_quantile(r, 0.90) == 9.0
    assert math.isinf(E.conformal_quantile(np.array([1.0, 2.0]), 0.90))


def test_conformal_calibration_validates_exchangeable_residuals(descriptors) -> None:
    data = _synthetic(descriptors, n_entries=200, seed=1)
    rng = np.random.default_rng(2)
    good = E.conformal_calibration(data, data.y + rng.normal(0, 0.05, len(data.y)))
    assert all(v["validated"] for v in good["reactions"].values())
    # Residuals much larger in one fold than in the others: coverage fails for that reaction set.
    bad_oof = data.y + rng.normal(0, 0.01, len(data.y))
    bad_oof[data.folds == 0] += rng.normal(0, 0.5, int((data.folds == 0).sum()))
    bad = E.conformal_calibration(data, bad_oof)
    assert not all(v["validated"] for v in bad["reactions"].values())


# --- validity domain ------------------------------------------------------------------------


def test_domain_statuses() -> None:
    dom = build_domain("dt", np.array([12.0, 15.0, 20.0, 30.0, 400.0, 500.0]), 10.0, 2224.6)
    assert check(None, "p11b", 100.0).status == "unsupported_reaction"
    assert check(dom, "dt", 5.0).status == "out_of_domain" and "screening" in check(dom, "dt", 5.0).reasons[0]
    assert check(dom, "dt", 3000.0).status == "out_of_domain" and "breakup" in check(dom, "dt", 3000.0).reasons[0]
    assert check(dom, "dt", 11.0).status == "out_of_domain"  # inside the window, below the training data
    assert check(dom, "dt", 600.0).status == "out_of_domain"
    assert check(dom, "dt", 100.0).status == "sparse_data"  # log gap to 30 keV = 0.52 dex > SPARSE_GAP_DEX
    assert check(dom, "dt", 25.0).status == "ok"
    assert SPARSE_GAP_DEX == 0.15


# --- persistence and inference --------------------------------------------------------------


def _bundle(descriptors, validated: bool = True) -> dict:
    data = _synthetic(descriptors)
    model = T.candidate_by_key("M1").build({"base_estimator__polynomialfeatures__degree": 2}).fit(data.X, data.y)
    domains = {}
    for rid in RIDS:
        m = data.reaction_ids == rid
        dom = build_domain(rid, data.frame.loc[m, "E_cm_keV"].to_numpy(), descriptors[rid].window_min_keV, descriptors[rid].window_max_keV)
        domains[rid] = {"reaction_id": rid, "window_min_keV": dom.window_min_keV, "window_max_keV": dom.window_max_keV,
                        "train_min_keV": dom.train_min_keV, "train_max_keV": dom.train_max_keV, "train_log10_energies": list(dom.train_log10_energies)}
    levels = {"0.68": {"half_width_dex": 0.05, "cv_coverage": 0.69, "within_tolerance": True}, "0.90": {"half_width_dex": 0.1, "cv_coverage": 0.9, "within_tolerance": True}}
    import sklearn

    return {
        "format_version": MODEL_FORMAT_VERSION, "model_name": "test", "model_version": "0", "selected_candidate": "M1", "selected_candidate_name": "poly",
        "trained_at_utc": "2026-12-01T00:00:00+00:00", "versions": {"scikit-learn": sklearn.__version__}, "model": model,
        "descriptors": {k: v.to_dict() for k, v in descriptors.items()}, "domains": domains,
        "conformal": {"method": "test", "reactions": {rid: {"levels": levels, "validated": validated and rid != "dd_n"} for rid in RIDS}},
    }


def test_inference_statuses_values_and_intervals(descriptors) -> None:
    p = SFactorPredictor(_bundle(descriptors))
    ok = p.predict("dt", 50.0)
    assert ok["status"] in ("ok", "sparse_data") and ok["prediction"] is not None
    s, e, eg = ok["prediction"]["S_keVb"], ok["E_cm_keV"], descriptors["dt"].gamow_energy_keV
    assert ok["prediction"]["sigma_b"] == pytest.approx(s / e * math.exp(-math.sqrt(eg / e)), rel=1e-12)
    lo, hi = ok["uncertainty"]["intervals"]["0.90"]["S_keVb"]
    assert lo < s < hi and hi / lo == pytest.approx(10 ** 0.2, rel=1e-9)
    lab = p.predict("dt", ok["E_lab_keV"], frame="lab")
    assert lab["E_cm_keV"] == pytest.approx(50.0, rel=1e-9) and lab["prediction"]["S_keVb"] == pytest.approx(s, rel=1e-9)
    assert p.predict("dd_n", 50.0)["uncertainty"]["available"] is False  # coverage not validated → no interval
    refused = p.predict("dt", 5.0)
    assert refused["status"] == "out_of_domain" and refused["prediction"] is None
    assert p.predict("p11b", 100.0)["status"] == "unsupported_reaction"
    with pytest.raises(UnsupportedCalculationError):
        p.predict("dt", 50.0, frame="other")
    curve = p.predict_curve("d3he", 50)
    assert len(curve["E_cm_keV"]) == 50 and set(curve["bands"]) == {"0.68", "0.90"}
    assert p.predict_curve("dd_n", 10)["bands"] == {}


def test_registry_roundtrip_and_errors(descriptors, isolated_settings: Settings) -> None:
    with pytest.raises(ModelUnavailableError, match="train.py"):
        load_bundle(isolated_settings)
    bundle = _bundle(descriptors)
    save_bundle(bundle, isolated_settings)
    loaded = load_bundle(isolated_settings)
    assert loaded["load_warnings"] == []
    X = build_features(["dt"], [40.0], descriptors)
    assert loaded["model"].predict(X) == pytest.approx(bundle["model"].predict(X))
    card = (isolated_settings.models_dir / "model_card.json").read_text(encoding="utf-8")
    assert "train_log10_energies" not in card and '"model":' not in card
    save_bundle({**bundle, "versions": {"scikit-learn": "0.0"}}, isolated_settings)
    assert "retrain" in load_bundle(isolated_settings)["load_warnings"][0]
    save_bundle({**bundle, "format_version": 99}, isolated_settings)
    with pytest.raises(ModelUnavailableError, match="format"):
        load_bundle(isolated_settings)


# --- the real trained model (if present) ----------------------------------------------------


@pytest.fixture(scope="module")
def real_predictor() -> SFactorPredictor:
    settings = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=PROJECT_ROOT / "frontend")
    if not settings.model_file.is_file():
        pytest.skip("no trained model (python scripts/train.py)")
    return SFactorPredictor(load_bundle(settings))


def test_real_model_near_the_dt_maximum(real_predictor: SFactorPredictor) -> None:
    r = real_predictor.predict("dt", 64.8)
    assert r["status"] == "ok"
    # ENDF/B-VIII.0 has σ ≈ 5.0 b here; the data-driven model must be in the same place (within 20 %).
    assert r["prediction"]["sigma_b"] == pytest.approx(5.0, rel=0.2)


def test_real_model_refuses_outside_its_domain(real_predictor: SFactorPredictor) -> None:
    assert real_predictor.predict("dt", 5.0)["status"] == "out_of_domain"
    assert real_predictor.predict("dt", 3000.0)["status"] == "out_of_domain"
    assert real_predictor.predict("p11b", 500.0)["status"] == "unsupported_reaction"
    assert real_predictor.supported_reactions == sorted(RIDS)


def test_report_builds_from_saved_artifacts() -> None:
    import json

    from backend.ml.report import build_report

    ev = PROJECT_ROOT / "models" / "evaluation"
    if not (ev / "results.json").is_file():
        pytest.skip("no saved evaluation (python scripts/train.py)")
    results = json.loads((ev / "results.json").read_text(encoding="utf-8"))
    text = build_report(results, pd.read_csv(ev / "experiment_offsets.csv"), pd.read_csv(ev / "energy_decades.csv"))
    for heading in ("## 1. Summary", "## 3. Candidate comparison", "## 6. Prediction intervals", "## 7. Generalisation studies", "## 8. Validity domain"):
        assert heading in text
    for bad in ("nan", "None", "inf"):
        assert f" {bad} " not in text and f"| {bad} |" not in text
    assert results["selection"]["selected"] in text
