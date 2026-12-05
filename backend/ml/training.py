"""Candidate models, nested grouped cross-validation, model selection and the final fit.

Protocol (docs/BLUEPRINT.md §5–6):

- **Outer loop:** the 5 grouped, reaction-stratified folds fixed in Stage 5 (one EXFOR entry is
  never split across folds). Every reported metric comes from outer-fold predictions.
- **Inner loop:** on each outer-training part, hyperparameters are chosen by grid search over
  ``StratifiedGroupKFold(4)``, again grouped by entry and stratified by reaction, scoring MAE in
  log₁₀ S.
- **Selection rule** (fixed before looking at results): take the lowest mean outer-fold MAE. If
  smooth models (polynomial M1 or Gaussian process M6) lie within one standard error of the best,
  take the best of them instead, because tree ensembles give piecewise-constant S(E).
- **Final model:** the selected candidate's hyperparameters are chosen by grid search over the 5
  outer folds on all training data, and the model is then refitted on all of it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from backend.ml.data_processing import TrainingData
from backend.ml.estimators import GlobalRegressor, PerReactionRegressor
from backend.ml.feature_engineering import GLOBAL_FEATURES, PER_REACTION_FEATURES
from backend.utils.logging_config import get_logger

log = get_logger("training")

RANDOM_STATE = 0
INNER_SPLITS = 4


@dataclass(frozen=True)
class Candidate:
    key: str
    name: str
    family: str
    smooth: bool
    make: Callable[[], object] = field(repr=False)
    grid: dict = field(default_factory=dict)
    search_jobs: int = -1  # parallel grid search, unless the estimator parallelises itself

    def build(self, params: dict | None = None):
        est = self.make()
        if params:
            est.set_params(**params)
        return est


def _gp():
    kernel = ConstantKernel(1.0, (1e-3, 1e3)) * RBF(length_scale=0.3, length_scale_bounds=(0.03, 5.0)) + WhiteKernel(1e-3, (1e-6, 1.0))
    return GaussianProcessRegressor(kernel=kernel, normalize_y=True, n_restarts_optimizer=3, random_state=RANDOM_STATE)


def candidates() -> list[Candidate]:
    per = PER_REACTION_FEATURES
    glob = tuple(GLOBAL_FEATURES)
    return [
        Candidate("M0", "Constant S per reaction (baseline)", "baseline", True, lambda: PerReactionRegressor(DummyRegressor(strategy="mean"), per)),
        Candidate(
            "M1",
            "Polynomial in log E per reaction (ridge)",
            "polynomial",
            True,
            lambda: PerReactionRegressor(make_pipeline(StandardScaler(), PolynomialFeatures(include_bias=False), Ridge()), per),
            {"base_estimator__polynomialfeatures__degree": [1, 2, 3, 4, 5, 6], "base_estimator__ridge__alpha": [1e-6, 1e-3, 1e-1]},
        ),
        Candidate(
            "M2",
            "k-nearest neighbours in log E per reaction",
            "knn",
            False,
            lambda: PerReactionRegressor(KNeighborsRegressor(), per),
            {"base_estimator__n_neighbors": [3, 5, 10, 20], "base_estimator__weights": ["uniform", "distance"]},
        ),
        Candidate(
            "M3",
            "Random forest (all reactions)",
            "random_forest",
            False,
            lambda: GlobalRegressor(RandomForestRegressor(n_estimators=300, random_state=RANDOM_STATE, n_jobs=-1), glob),
            {"base_estimator__min_samples_leaf": [1, 5, 10], "base_estimator__max_features": [1.0, 0.5]},
            search_jobs=1,
        ),
        Candidate(
            "M4",
            "Extra trees (all reactions)",
            "extra_trees",
            False,
            lambda: GlobalRegressor(ExtraTreesRegressor(n_estimators=300, random_state=RANDOM_STATE, n_jobs=-1), glob),
            {"base_estimator__min_samples_leaf": [1, 5, 10], "base_estimator__max_features": [1.0, 0.5]},
            search_jobs=1,
        ),
        Candidate(
            "M5",
            "Histogram gradient boosting (all reactions)",
            "hist_gradient_boosting",
            False,
            lambda: GlobalRegressor(HistGradientBoostingRegressor(max_iter=300, random_state=RANDOM_STATE), glob),
            {
                "base_estimator__learning_rate": [0.05, 0.1],
                "base_estimator__max_leaf_nodes": [7, 15, 31],
                "base_estimator__min_samples_leaf": [5, 20],
            },
        ),
        Candidate("M6", "Gaussian process in log E per reaction", "gaussian_process", True, lambda: PerReactionRegressor(_gp(), per)),
    ]


def candidate_by_key(key: str) -> Candidate:
    return next(c for c in candidates() if c.key == key)


@dataclass
class CVResult:
    key: str
    oof: np.ndarray
    params_per_fold: dict[int, dict]


def _search(candidate: Candidate, X, y, splits) -> tuple[object, dict]:
    if not candidate.grid:
        return candidate.build().fit(X, y), {}
    gs = GridSearchCV(candidate.build(), candidate.grid, scoring="neg_mean_absolute_error", cv=splits, n_jobs=candidate.search_jobs, refit=True, error_score="raise")
    gs.fit(X, y)
    return gs.best_estimator_, dict(gs.best_params_)


def _inner_splits(rids: np.ndarray, groups: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    cv = StratifiedGroupKFold(n_splits=INNER_SPLITS, shuffle=True, random_state=RANDOM_STATE)
    return list(cv.split(np.zeros(len(rids)), rids, groups))


def nested_cv(candidate: Candidate, data: TrainingData) -> CVResult:
    oof = np.full(len(data.y), np.nan)
    params: dict[int, dict] = {}
    for k in sorted(set(data.folds)):
        train, test = data.folds != k, data.folds == k
        Xtr = data.X[train].reset_index(drop=True)
        splits = _inner_splits(data.reaction_ids[train], data.groups[train])
        model, best = _search(candidate, Xtr, data.y[train], splits)
        oof[test] = model.predict(data.X[test].reset_index(drop=True))
        params[int(k)] = best
    log.info("%s: nested CV done", candidate.key)
    return CVResult(candidate.key, oof, params)


def fold_maes(data: TrainingData, oof: np.ndarray) -> np.ndarray:
    return np.array([np.mean(np.abs(oof[data.folds == k] - data.y[data.folds == k])) for k in sorted(set(data.folds))])


def select_model(data: TrainingData, results: dict[str, CVResult]) -> dict:
    cands = {c.key: c for c in candidates()}
    table = {}
    for key, res in results.items():
        f = fold_maes(data, res.oof)
        table[key] = {"mean_fold_mae": float(f.mean()), "se_fold_mae": float(f.std(ddof=1) / np.sqrt(len(f)))}
    best = min(table, key=lambda k: table[k]["mean_fold_mae"])
    limit = table[best]["mean_fold_mae"] + table[best]["se_fold_mae"]
    smooth_close = [k for k in table if cands[k].smooth and k != "M0" and table[k]["mean_fold_mae"] <= limit]
    chosen = min(smooth_close, key=lambda k: table[k]["mean_fold_mae"]) if smooth_close else best
    rule = (
        f"Lowest mean outer-fold MAE is {best} ({table[best]['mean_fold_mae']:.4f} ± {table[best]['se_fold_mae']:.4f} dex). "
        + (
            f"Smooth candidates within one standard error: {', '.join(sorted(smooth_close))}; selected {chosen}."
            if smooth_close
            else f"No smooth candidate within one standard error; selected {chosen}."
        )
    )
    return {"selected": chosen, "best_by_mae": best, "one_se_limit": limit, "per_candidate": table, "rule_applied": rule}


def final_fit(candidate: Candidate, data: TrainingData) -> tuple[object, dict]:
    """Choose hyperparameters over the 5 outer folds on all data, then refit on all of it."""
    splits = [(np.flatnonzero(data.folds != k), np.flatnonzero(data.folds == k)) for k in sorted(set(data.folds))]
    return _search(candidate, data.X, data.y, splits)
