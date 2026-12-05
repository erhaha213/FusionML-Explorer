"""Physics-informed features for the S-factor model.

Target: y = log₁₀ S(E_cm) with S in keV·b (see docs/BLUEPRINT.md §4).

Energy features:

- ``log10_E_keV``: log₁₀ of the centre-of-mass energy.
- ``two_pi_eta``: √(E_G/E), the Coulomb-penetration scale.
- ``log10_E_over_VC``: position relative to a Coulomb-barrier scale V_C, a touching-spheres
  estimate with the fixed convention r₀ = 1.2 fm. Only the scale matters for the model.

Reaction descriptors: Z₁Z₂, reduced mass, Q-value, compound-nucleus Z and A, and the ejectile
type. With only four reactions these act as identifiers and do not support prediction for new
reactions. The validity domain refuses such requests.

Descriptors are computed once from AME2020 masses at training time and stored with the model,
so inference does not need the mass table.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from backend.physics.calculations import coulomb_barrier_mev, gamow_energy_mev, nuclear_mass_mev, q_value, reduced_mass_mev, training_energy_window
from backend.physics.constants import U_TO_MEV
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog

R0_FEATURE_FM = 1.2
ENERGY_FEATURES = ["log10_E_keV", "two_pi_eta", "log10_E_over_VC"]
DESCRIPTOR_FEATURES = ["Z1Z2", "reduced_mass_u", "q_value_MeV", "compound_Z", "compound_A", "ejectile_is_neutron"]
GLOBAL_FEATURES = ENERGY_FEATURES + DESCRIPTOR_FEATURES
PER_REACTION_FEATURES = ["log10_E_keV"]


@dataclass(frozen=True)
class ReactionDescriptor:
    reaction_id: str
    notation: str
    Z1Z2: int
    reduced_mass_u: float
    q_value_MeV: float
    compound_Z: int
    compound_A: int
    ejectile_is_neutron: int
    gamow_energy_keV: float
    coulomb_scale_keV: float
    projectile: str
    target: str
    projectile_mass_MeV: float
    target_mass_MeV: float
    window_min_keV: float
    window_max_keV: float

    def to_dict(self) -> dict:
        return asdict(self)


def reaction_descriptors(table: NuclideTable, particles: ParticleCatalog, catalog: ReactionCatalog) -> dict[str, ReactionDescriptor]:
    min_e = float(catalog.training_window_policy["min_E_cm_keV"])
    out = {}
    for cr in catalog.ml_supported():
        rx = cr.reaction
        a, b = rx.projectile, rx.target
        m1, m2 = nuclear_mass_mev(a, table), nuclear_mass_mev(b, table)
        window = training_energy_window(rx, table, particles, min_e)
        out[cr.id] = ReactionDescriptor(
            reaction_id=cr.id,
            notation=rx.notation(),
            Z1Z2=a.Z * b.Z,
            reduced_mass_u=reduced_mass_mev(m1, m2) / U_TO_MEV,
            q_value_MeV=q_value(rx, table).q_MeV,
            compound_Z=a.Z + b.Z,
            compound_A=a.A + b.A,
            ejectile_is_neutron=int(rx.ejectiles[0].key == (0, 1)),
            gamow_energy_keV=gamow_energy_mev(a, b, table) * 1000.0,
            coulomb_scale_keV=coulomb_barrier_mev(a, b, R0_FEATURE_FM) * 1000.0,
            projectile=a.label,
            target=b.label,
            projectile_mass_MeV=m1,
            target_mass_MeV=m2,
            window_min_keV=window["min_E_cm_keV"],
            window_max_keV=window["max_E_cm_keV"],
        )
    return out


def build_features(reaction_ids, e_cm_keV, descriptors: dict[str, ReactionDescriptor]) -> pd.DataFrame:
    """Feature table with a ``reaction_id`` column plus the numeric features."""
    rids = np.asarray(reaction_ids, dtype=object)
    e = np.asarray(e_cm_keV, dtype=float)
    if rids.shape != e.shape:
        raise ValueError("reaction_ids and energies must have the same length")
    if np.any(~np.isfinite(e)) or np.any(e <= 0):
        raise ValueError("energies must be finite and positive")
    unknown = set(rids) - set(descriptors)
    if unknown:
        raise KeyError(f"No descriptor for reaction(s) {sorted(unknown)}")
    d = [descriptors[r] for r in rids]
    frame = pd.DataFrame({
        "reaction_id": rids,
        "log10_E_keV": np.log10(e),
        "two_pi_eta": np.sqrt(np.array([x.gamow_energy_keV for x in d]) / e),
        "log10_E_over_VC": np.log10(e / np.array([x.coulomb_scale_keV for x in d])),
    })
    for name in DESCRIPTOR_FEATURES:
        frame[name] = [float(getattr(x, name)) for x in d]
    return frame
