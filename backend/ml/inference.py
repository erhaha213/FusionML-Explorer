"""Predictions from the trained S-factor model, with validity-domain checks and validated intervals.

A prediction is returned only inside the validity domain (see :mod:`backend.ml.domain`). An
uncertainty interval is attached only for reactions whose conformal coverage was validated on
held-out experiments. Otherwise the result says why it is absent.
"""

from __future__ import annotations

import math

import numpy as np

from backend.errors import UnsupportedCalculationError
from backend.ml.domain import ReactionDomain, check
from backend.ml.feature_engineering import ReactionDescriptor, build_features
from backend.physics.calculations import cm_energy_from_lab, lab_energy_from_cm

DISCLAIMER = (
    "Machine-learning estimate learned from EXFOR experimental data. It is not an evaluated nuclear-data value and "
    "is valid only inside the stated domain. Intervals, when shown, describe where a new independent measurement "
    "is expected to fall, including the scatter between experiments."
)


class SFactorPredictor:
    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.model = bundle["model"]
        self.descriptors = {rid: ReactionDescriptor(**d) for rid, d in bundle["descriptors"].items()}
        self.domains = {rid: ReactionDomain(**{**d, "train_log10_energies": tuple(d["train_log10_energies"])}) for rid, d in bundle["domains"].items()}
        self.conformal = bundle["conformal"]["reactions"]

    @property
    def supported_reactions(self) -> list[str]:
        return sorted(self.domains)

    def model_info(self) -> dict:
        b = self.bundle
        return {
            "name": b["model_name"],
            "version": b["model_version"],
            "candidate": b["selected_candidate"],
            "candidate_name": b["selected_candidate_name"],
            "trained_at_utc": b["trained_at_utc"],
            "load_warnings": b.get("load_warnings", []),
        }

    def _to_cm(self, reaction_id: str, energy_keV: float, frame: str) -> tuple[float, float]:
        d = self.descriptors[reaction_id]
        if frame == "cm":
            return energy_keV, lab_energy_from_cm(energy_keV / 1000.0, d.projectile_mass_MeV, d.target_mass_MeV) * 1000.0
        if frame == "lab":
            return cm_energy_from_lab(energy_keV / 1000.0, d.projectile_mass_MeV, d.target_mass_MeV) * 1000.0, energy_keV
        raise UnsupportedCalculationError("frame must be 'cm' or 'lab'")

    def _uncertainty(self, reaction_id: str, log_s: float, e_cm: float) -> dict:
        info = self.conformal[reaction_id]
        if not info["validated"]:
            return {"available": False, "reason": "Conformal coverage for this reaction was not within ±5 percentage points of nominal on held-out experiments, so no interval is shown."}
        g = math.exp(-math.sqrt(self.descriptors[reaction_id].gamow_energy_keV / e_cm)) / e_cm
        intervals = {}
        for level, v in info["levels"].items():
            q = v["half_width_dex"]
            lo, hi = 10 ** (log_s - q), 10 ** (log_s + q)
            intervals[level] = {"half_width_dex": q, "S_keVb": [lo, hi], "sigma_b": [lo * g, hi * g], "cv_coverage": v["cv_coverage"]}
        return {"available": True, "method": self.bundle["conformal"]["method"], "intervals": intervals}

    def predict(self, reaction_id: str, energy_keV: float, frame: str = "cm") -> dict:
        domain = self.domains.get(reaction_id)
        base = {"reaction_id": reaction_id, "input": {"energy_keV": energy_keV, "frame": frame}, "model": self.model_info(), "disclaimer": DISCLAIMER}
        if domain is None:
            verdict = check(None, reaction_id, energy_keV)
            return {**base, "status": verdict.status, "reasons": verdict.reasons, "prediction": None, "uncertainty": None}
        e_cm, e_lab = self._to_cm(reaction_id, float(energy_keV), frame)
        verdict = check(domain, reaction_id, e_cm)
        result = {
            **base,
            "notation": self.descriptors[reaction_id].notation,
            "status": verdict.status,
            "reasons": verdict.reasons,
            "E_cm_keV": e_cm,
            "E_lab_keV": e_lab,
            "lab_frame_note": f"Lab energy of a {self.descriptors[reaction_id].projectile} projectile on a {self.descriptors[reaction_id].target} target at rest.",
            "domain": domain.to_dict(),
            "prediction": None,
            "uncertainty": None,
        }
        if not verdict.returns_value:
            return result
        log_s = float(self.model.predict(build_features([reaction_id], [e_cm], self.descriptors))[0])
        s = 10**log_s
        sigma = s / e_cm * math.exp(-math.sqrt(self.descriptors[reaction_id].gamow_energy_keV / e_cm))
        result["prediction"] = {"log10_S_keVb": log_s, "S_keVb": s, "S_MeVb": s / 1000.0, "sigma_b": sigma}
        result["uncertainty"] = self._uncertainty(reaction_id, log_s, e_cm)
        return result

    def predict_curve(self, reaction_id: str, n: int = 200) -> dict:
        """Prediction on a log-spaced E_cm grid across the training-data range, for plotting."""
        domain = self.domains.get(reaction_id)
        if domain is None:
            raise UnsupportedCalculationError(f"The model was not trained on reaction '{reaction_id}'")
        if not 2 <= n <= 2000:
            raise UnsupportedCalculationError("n must be between 2 and 2000")
        e = np.geomspace(domain.train_min_keV, domain.train_max_keV, n)
        log_s = self.model.predict(build_features([reaction_id] * n, e, self.descriptors))
        d = self.descriptors[reaction_id]
        gamow = np.exp(-np.sqrt(d.gamow_energy_keV / e)) / e
        statuses = [check(domain, reaction_id, float(x)).status for x in e]
        out = {
            "reaction_id": reaction_id,
            "notation": d.notation,
            "E_cm_keV": e.tolist(),
            "S_keVb": (10**log_s).tolist(),
            "sigma_b": (10**log_s * gamow).tolist(),
            "status": statuses,
            "domain": domain.to_dict(),
            "model": self.model_info(),
            "bands": {},
        }
        info = self.conformal[reaction_id]
        if info["validated"]:
            for level, v in info["levels"].items():
                q = v["half_width_dex"]
                out["bands"][level] = {"S_keVb": [(10 ** (log_s - q)).tolist(), (10 ** (log_s + q)).tolist()], "half_width_dex": q}
        return out
