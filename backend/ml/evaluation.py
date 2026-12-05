"""Metrics, conformal prediction intervals, and generalisation studies.

All residuals are r = ŷ − y in log₁₀ S (dex). At fixed energy this equals the residual in log₁₀ σ,
so "10^MAE" is the typical multiplicative error of the predicted cross-section.

R² is computed in S-space. In σ-space the analytic Gamow factor would dominate the variance and
make R² close to 1 for any model.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from backend.ml.data_processing import TrainingData
from backend.ml.training import Candidate

COVERAGE_LEVELS = (0.68, 0.90)
COVERAGE_TOLERANCE = 0.05
EXTRAPOLATION_FRACTION = 0.15
CHRONOLOGY_SPLIT_YEAR = 1990


# --- point metrics --------------------------------------------------------------------------


def point_metrics(y: np.ndarray, yhat: np.ndarray, log_unc: np.ndarray | None = None) -> dict:
    r = yhat - y
    n = len(r)
    if n == 0:
        return {"n": 0}
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    mae = float(np.mean(np.abs(r)))
    out = {
        "n": n,
        "mae_dex": mae,
        "rmse_dex": float(np.sqrt(np.mean(r**2))),
        "bias_dex": float(np.mean(r)),
        "r2_log10_S": float(1 - np.sum(r**2) / ss_tot) if ss_tot > 0 and n > 1 else None,
        "typical_factor": 10**mae,
        "median_abs_pct_error_sigma": float(np.median(np.abs(10**r - 1)) * 100),
    }
    if log_unc is not None:
        ok = np.isfinite(log_unc) & (log_unc > 0)
        if ok.sum() >= 3:
            z = r[ok] / log_unc[ok]
            out["uncertainty_normalised"] = {
                "n_with_uncertainty": int(ok.sum()),
                "mean_z2": float(np.mean(z**2)),
                "median_abs_z": float(np.median(np.abs(z))),
                "fraction_abs_z_below_1": float(np.mean(np.abs(z) < 1)),
                "fraction_abs_z_below_2": float(np.mean(np.abs(z) < 2)),
            }
    return out


def evaluate_oof(data: TrainingData, oof: np.ndarray) -> dict:
    """Complete metric set for one candidate's out-of-fold predictions."""
    folds = sorted(set(data.folds))
    fold_mae = np.array([np.mean(np.abs(oof[data.folds == k] - data.y[data.folds == k])) for k in folds])
    out = {
        "overall": point_metrics(data.y, oof, data.log_unc),
        "fold_mae_dex": fold_mae.tolist(),
        "mean_fold_mae_dex": float(fold_mae.mean()),
        "se_fold_mae_dex": float(fold_mae.std(ddof=1) / math.sqrt(len(fold_mae))),
        "per_reaction": {},
    }
    for rid in sorted(set(data.reaction_ids)):
        m = data.reaction_ids == rid
        out["per_reaction"][rid] = point_metrics(data.y[m], oof[m], data.log_unc[m])
    return out


def per_experiment_offsets(data: TrainingData, oof: np.ndarray) -> pd.DataFrame:
    """Median residual per EXFOR entry and reaction: how far each experiment sits from the model."""
    f = data.frame.assign(residual=oof - data.y, log_unc=data.log_unc, z=(oof - data.y) / data.log_unc)
    g = f.groupby(["reaction_id", "exfor_entry"]).agg(
        first_author=("first_author", "first"),
        year=("year", "first"),
        n=("residual", "size"),
        median_residual_dex=("residual", "median"),
        median_stated_unc_dex=("log_unc", "median"),
        mean_z2=("z", lambda s: float(np.nanmean(s**2)) if s.notna().any() else np.nan),
    )
    return g.reset_index().sort_values(["reaction_id", "median_residual_dex"])


def per_energy_decade(data: TrainingData, oof: np.ndarray) -> pd.DataFrame:
    f = data.frame.assign(abs_res=np.abs(oof - data.y), decade=np.floor(np.log10(data.frame["E_cm_keV"])).astype(int))
    g = f.groupby(["reaction_id", "decade"]).agg(n=("abs_res", "size"), mae_dex=("abs_res", "mean")).reset_index()
    g["E_range_keV"] = [f"{10**d:g}–{10**(d + 1):g}" for d in g["decade"]]
    return g


def endf_comparison(data: TrainingData, oof: np.ndarray, curves: pd.DataFrame) -> dict:
    """ML and ENDF/B-VIII.0 metrics on the same held-out points (those inside the ENDF energy range).

    ENDF was fitted to many of these experiments, so it is not an independent benchmark. It is
    reported for context only.
    """
    out = {}
    for rid in sorted(set(data.reaction_ids)):
        c = curves[(curves["reaction_id"] == rid) & (curves["point_type"] == "interpolated")].sort_values("E_cm_keV")
        m = data.reaction_ids == rid
        e = data.frame.loc[m, "E_cm_keV"].to_numpy()
        inside = (e >= c["E_cm_keV"].min()) & (e <= c["E_cm_keV"].max())
        endf_log_s = np.interp(np.log(e[inside]), np.log(c["E_cm_keV"]), np.log10(c["S_keVb"]))
        y, ml = data.y[m][inside], oof[m][inside]
        out[rid] = {"n": int(inside.sum()), "ml": point_metrics(y, ml), "endf": point_metrics(y, endf_log_s)}
    return out


# --- conformal intervals --------------------------------------------------------------------


def conformal_quantile(abs_residuals: np.ndarray, level: float) -> float:
    """Split-conformal quantile: the ⌈(n+1)·level⌉-th smallest |residual| (infinite if n is too small)."""
    r = np.sort(np.asarray(abs_residuals, dtype=float))
    k = math.ceil((len(r) + 1) * level)
    return float(r[k - 1]) if 1 <= k <= len(r) else math.inf


def conformal_calibration(data: TrainingData, oof: np.ndarray) -> dict:
    """Per-reaction conformal half-widths in log₁₀ S, with grouped cross-validated coverage checks.

    Coverage check: for each outer fold k, the quantile is computed from the out-of-fold residuals
    of the *other* folds and applied to fold k, whose experiments it has never seen. An interval is
    marked validated for a reaction only if its empirical coverage at both levels is within ±5
    percentage points of nominal.

    Interpretation: the interval says where a new, independent experiment's measurement is
    expected to fall, including the normalisation scatter between experiments. It is not a
    confidence interval for the "true" S.
    """
    abs_res = np.abs(oof - data.y)
    folds = sorted(set(data.folds))
    out = {}
    for rid in sorted(set(data.reaction_ids)):
        m = data.reaction_ids == rid
        levels = {}
        for level in COVERAGE_LEVELS:
            hits, total = 0, 0
            for k in folds:
                calib = m & (data.folds != k)
                test = m & (data.folds == k)
                q = conformal_quantile(abs_res[calib], level)
                hits += int(np.sum(abs_res[test] <= q))
                total += int(test.sum())
            coverage = hits / total
            levels[f"{level:.2f}"] = {
                "half_width_dex": conformal_quantile(abs_res[m], level),
                "cv_coverage": coverage,
                "within_tolerance": abs(coverage - level) <= COVERAGE_TOLERANCE,
            }
        out[rid] = {"levels": levels, "validated": all(v["within_tolerance"] for v in levels.values()), "n_calibration": int(m.sum())}
    return {
        "method": "grouped split-conformal on out-of-fold residuals, per reaction; coverage cross-validated over the 5 grouped folds",
        "tolerance": COVERAGE_TOLERANCE,
        "reactions": out,
    }


# --- generalisation studies -----------------------------------------------------------------


def energy_extrapolation(candidate: Candidate, params: dict, data: TrainingData) -> dict:
    """For each reaction, train without the lowest and highest 15 % of its log-energy range and
    predict those segments. This measures extrapolation, which the validity domain refuses."""
    out = {}
    log_e = data.X["log10_E_keV"].to_numpy()
    for rid in sorted(set(data.reaction_ids)):
        m = data.reaction_ids == rid
        lo, hi = log_e[m].min(), log_e[m].max()
        cut_lo, cut_hi = lo + EXTRAPOLATION_FRACTION * (hi - lo), hi - EXTRAPOLATION_FRACTION * (hi - lo)
        low, high = m & (log_e < cut_lo), m & (log_e > cut_hi)
        train = ~(low | high)
        model = candidate.build(params).fit(data.X[train].reset_index(drop=True), data.y[train])
        res = {}
        for name, seg in (("low", low), ("high", high)):
            pred = model.predict(data.X[seg].reset_index(drop=True))
            res[name] = {**point_metrics(data.y[seg], pred), "E_cm_keV_range": [float(10 ** log_e[seg].min()), float(10 ** log_e[seg].max())]}
        out[rid] = res
    return out


def chronological(candidate: Candidate, params: dict, data: TrainingData) -> dict:
    """Train on experiments published up to 1990 and test on later ones."""
    years = data.frame["year"].to_numpy()
    train, test = years <= CHRONOLOGY_SPLIT_YEAR, years > CHRONOLOGY_SPLIT_YEAR
    model = candidate.build(params).fit(data.X[train].reset_index(drop=True), data.y[train])
    out = {}
    for rid in sorted(set(data.reaction_ids)):
        m = test & (data.reaction_ids == rid)
        if not m.any():
            out[rid] = {"n": 0, "note": f"no experiments after {CHRONOLOGY_SPLIT_YEAR}"}
            continue
        out[rid] = {**point_metrics(data.y[m], model.predict(data.X[m].reset_index(drop=True))), "test_entries": int(len(set(data.groups[m])))}
    return out


def leave_one_reaction_out(candidate: Candidate, params: dict, data: TrainingData) -> dict | None:
    """Global models only: train on three reactions and predict the fourth. Expected to fail with
    four reactions, which is the evidence for refusing unseen reactions."""
    if candidate.family not in ("random_forest", "extra_trees", "hist_gradient_boosting"):
        return None
    out = {}
    for rid in sorted(set(data.reaction_ids)):
        test = data.reaction_ids == rid
        model = candidate.build({**params, "allow_unseen_reactions": True}).fit(data.X[~test].reset_index(drop=True), data.y[~test])
        out[rid] = point_metrics(data.y[test], model.predict(data.X[test].reset_index(drop=True)))
    return out
