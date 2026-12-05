"""Validity domain of the trained model: where a prediction may be returned, and with what status.

| Status | Meaning | Value returned? |
|---|---|---|
| ``unsupported_reaction`` | the model was not trained on this reaction | no |
| ``out_of_domain`` | E_cm outside the training window, or outside the range covered by training data | no |
| ``sparse_data`` | inside the range, but the nearest training energy is more than ``SPARSE_GAP_DEX`` away | yes, with a warning |
| ``ok`` | inside the validated domain | yes |
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SPARSE_GAP_DEX = 0.15


@dataclass(frozen=True)
class ReactionDomain:
    reaction_id: str
    window_min_keV: float
    window_max_keV: float
    train_min_keV: float
    train_max_keV: float
    train_log10_energies: tuple[float, ...] = field(repr=False)

    def to_dict(self) -> dict:
        return {
            "reaction_id": self.reaction_id,
            "training_window_keV": [self.window_min_keV, self.window_max_keV],
            "training_data_range_keV": [self.train_min_keV, self.train_max_keV],
            "sparse_gap_threshold_dex": SPARSE_GAP_DEX,
        }


@dataclass(frozen=True)
class DomainCheck:
    status: str
    reasons: list[str]

    @property
    def returns_value(self) -> bool:
        return self.status in ("ok", "sparse_data")


def build_domain(reaction_id: str, e_cm_keV: np.ndarray, window_min: float, window_max: float) -> ReactionDomain:
    e = np.asarray(e_cm_keV, dtype=float)
    return ReactionDomain(reaction_id, window_min, window_max, float(e.min()), float(e.max()), tuple(np.unique(np.round(np.log10(e), 6))))


def check(domain: ReactionDomain | None, reaction_id: str, e_cm_keV: float) -> DomainCheck:
    if domain is None:
        return DomainCheck("unsupported_reaction", [f"The model was not trained on reaction '{reaction_id}'. No prediction is made."])
    if not np.isfinite(e_cm_keV) or e_cm_keV <= 0:
        return DomainCheck("out_of_domain", ["Energy must be a positive number."])
    if e_cm_keV < domain.window_min_keV:
        return DomainCheck("out_of_domain", [
            f"E_cm = {e_cm_keV:.4g} keV is below the {domain.window_min_keV:g} keV training cutoff. Laboratory data there include "
            "electron-screening enhancement, so the model is not validated at these energies."
        ])
    if e_cm_keV >= domain.window_max_keV:
        return DomainCheck("out_of_domain", [
            f"E_cm = {e_cm_keV:.4g} keV is at or above the lowest breakup threshold ({domain.window_max_keV:.1f} keV), where "
            "multi-body channels open. Outside the model's definition."
        ])
    if not (domain.train_min_keV <= e_cm_keV <= domain.train_max_keV):
        return DomainCheck("out_of_domain", [
            f"E_cm = {e_cm_keV:.4g} keV is outside the range covered by training data "
            f"({domain.train_min_keV:.4g}–{domain.train_max_keV:.4g} keV). The model does not extrapolate."
        ])
    gap = float(np.min(np.abs(np.asarray(domain.train_log10_energies) - np.log10(e_cm_keV))))
    if gap > SPARSE_GAP_DEX:
        return DomainCheck("sparse_data", [
            f"The nearest training energy is {gap:.2f} dex away (more than {SPARSE_GAP_DEX} dex). The prediction is an "
            "interpolation across a data gap and is less reliable."
        ])
    return DomainCheck("ok", [])
