"""scikit-learn compatible wrappers that route rows by ``reaction_id``.

- :class:`PerReactionRegressor` fits an independent copy of a base estimator for each reaction,
  on the chosen features. Used for the constant baseline, polynomial, kNN and Gaussian-process
  models.
- :class:`GlobalRegressor` fits one estimator on all reactions with the numeric features. Used for
  the tree ensembles. It refuses reactions it was not trained on, unless that is explicitly
  allowed for the leave-one-reaction-out study.

Both are importable classes so that a model saved with joblib can be loaded again.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone

from backend.errors import UnsupportedCalculationError


def _frame(X) -> pd.DataFrame:
    if not isinstance(X, pd.DataFrame) or "reaction_id" not in X.columns:
        raise TypeError("X must be a DataFrame with a 'reaction_id' column (see build_features)")
    return X


class PerReactionRegressor(RegressorMixin, BaseEstimator):
    def __init__(self, base_estimator=None, features=("log10_E_keV",)):
        self.base_estimator = base_estimator
        self.features = features

    def fit(self, X, y):
        X = _frame(X)
        y = np.asarray(y, dtype=float)
        rids = X["reaction_id"].to_numpy()
        self.models_ = {}
        for rid in sorted(set(rids)):
            mask = rids == rid
            est = clone(self.base_estimator)
            est.fit(X.loc[mask, list(self.features)].to_numpy(), y[mask])
            self.models_[rid] = est
        self.reactions_ = tuple(sorted(self.models_))
        return self

    def predict(self, X):
        X = _frame(X)
        rids = X["reaction_id"].to_numpy()
        unknown = set(rids) - set(self.models_)
        if unknown:
            raise UnsupportedCalculationError(f"Model was not trained on reaction(s) {sorted(unknown)}")
        out = np.empty(len(X))
        for rid in set(rids):
            mask = rids == rid
            out[mask] = self.models_[rid].predict(X.loc[mask, list(self.features)].to_numpy())
        return out


class GlobalRegressor(RegressorMixin, BaseEstimator):
    def __init__(self, base_estimator=None, features=(), allow_unseen_reactions=False):
        self.base_estimator = base_estimator
        self.features = features
        self.allow_unseen_reactions = allow_unseen_reactions

    def fit(self, X, y):
        X = _frame(X)
        self.model_ = clone(self.base_estimator).fit(X[list(self.features)].to_numpy(), np.asarray(y, dtype=float))
        self.reactions_ = tuple(sorted(set(X["reaction_id"])))
        return self

    def predict(self, X):
        X = _frame(X)
        unknown = set(X["reaction_id"]) - set(self.reactions_)
        if unknown and not self.allow_unseen_reactions:
            raise UnsupportedCalculationError(f"Model was not trained on reaction(s) {sorted(unknown)}")
        return self.model_.predict(X[list(self.features)].to_numpy())
