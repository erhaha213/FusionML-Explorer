"""Deterministic nuclear-physics calculations.

Conventions
-----------
- Masses: AME2020 atomic masses (u). Energies: MeV, using 1 u = 931.49410372 MeV (CODATA 2022).
- Q-values use *atomic* masses. Total Z is conserved, so the electron masses cancel. The
  remaining electron-binding difference (tens of eV for light nuclei) is reported separately and
  not added, which matches the AME convention for reaction energies.
- Kinematics (centre-of-mass energy, thresholds, energy sharing) use *nuclear* masses and exact
  relativistic two-body formulas.
- Mass uncertainties are combined in quadrature, treating the AME2020 masses as uncorrelated.
  AME2020 correlations are not available in the mass table. For light nuclei every mass
  uncertainty is far below 1 eV, so this choice has no visible effect.
- Results that use an AME2020 *estimated* ('#') mass are flagged ``uses_estimated_masses``.
  ``allow_estimated=False`` refuses them instead.

Nothing here computes plasma conditions, reactivities or apparatus settings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations_with_replacement

from backend.errors import UnsupportedCalculationError
from backend.physics.constants import (
    CONSTANTS_SOURCE,
    COULOMB_MEV_FM,
    FINE_STRUCTURE,
    U_TO_MEV,
    U_TO_MEV_UNC,
    electron_binding_energy_mev,
)
from backend.physics.nuclear_properties import MASS_SOURCE, Nuclide, NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, Reaction, Species

LIGHT_EJECTILES = ("g", "n", "p", "d", "t", "h", "a")
BREAKUP_PARTICLES = ("n", "p", "d", "t", "h", "a")
DEFAULT_R0_RANGE_FM = (1.2, 1.5)

_ATOMIC_MASS_ASSUMPTION = (
    "Q from AME2020 atomic masses; electron masses cancel because charge is conserved. "
    "The electron-binding difference is reported separately and not included."
)
_UNCORRELATED_ASSUMPTION = "Mass uncertainties combined in quadrature (AME2020 correlations not included)."


# ---------------------------------------------------------------------------------------------
# Masses of species
# ---------------------------------------------------------------------------------------------


def nuclide_of(species: Species, table: NuclideTable) -> Nuclide | None:
    """The AME2020 nuclide for a massive species (None for a photon). Raises NuclideNotFoundError if missing."""
    return None if species.is_photon else table.get(species.Z, species.A)


def nuclear_mass_mev(species: Species, table: NuclideTable) -> float:
    nuclide = nuclide_of(species, table)
    return 0.0 if nuclide is None else nuclide.nuclear_mass_mev


def _estimated_labels(species: list[Species], table: NuclideTable) -> list[str]:
    labels = []
    for s in species:
        n = nuclide_of(s, table)
        if n is not None and n.estimated and n.label not in labels:
            labels.append(n.label)
    return labels


def _guard_estimated(labels: list[str], allow_estimated: bool) -> None:
    if labels and not allow_estimated:
        raise UnsupportedCalculationError(
            f"Refused: AME2020 gives only estimated (non-experimental) masses for {', '.join(labels)}."
        )


# ---------------------------------------------------------------------------------------------
# Q-value
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class QValueResult:
    notation: str
    equation: str
    q_MeV: float
    q_uncertainty_MeV: float
    mass_difference_u: float
    mass_difference_uncertainty_u: float
    electron_binding_difference_MeV: float
    uses_estimated_masses: bool
    estimated_nuclides: list[str]
    masses: list[dict]
    assumptions: list[str] = field(default_factory=list)

    @property
    def exoergic(self) -> bool:
        return self.q_MeV > 0

    def to_dict(self) -> dict:
        return {
            "notation": self.notation,
            "equation": self.equation,
            "q_value_MeV": self.q_MeV,
            "q_value_uncertainty_MeV": self.q_uncertainty_MeV,
            "mass_difference_u": self.mass_difference_u,
            "mass_difference_uncertainty_u": self.mass_difference_uncertainty_u,
            "exoergic": self.exoergic,
            "electron_binding_difference_MeV": self.electron_binding_difference_MeV,
            "uses_estimated_masses": self.uses_estimated_masses,
            "estimated_nuclides": self.estimated_nuclides,
            "masses": self.masses,
            "assumptions": self.assumptions,
            "mass_source": MASS_SOURCE,
            "constants_source": CONSTANTS_SOURCE,
        }


def q_value(reaction: Reaction, table: NuclideTable, *, allow_estimated: bool = True) -> QValueResult:
    """Q = (Σ m_initial − Σ m_final)·c², from AME2020 atomic masses."""
    initial, final = list(reaction.reactants), list(reaction.products)
    estimated = _estimated_labels(initial + final, table)
    _guard_estimated(estimated, allow_estimated)

    def side(species: list[Species]) -> tuple[float, list[float], list[dict]]:
        total, uncs, rows = 0.0, [], []
        for s in species:
            n = nuclide_of(s, table)
            if n is None:
                rows.append({"species": "γ", "atomic_mass_u": 0.0, "uncertainty_u": 0.0, "data_quality": "massless"})
                continue
            total += n.atomic_mass_u
            uncs.append(n.atomic_mass_unc_u)
            rows.append({"species": n.label, "atomic_mass_u": n.atomic_mass_u, "uncertainty_u": n.atomic_mass_unc_u, "data_quality": n.data_quality})
        return total, uncs, rows

    m_i, unc_i, rows_i = side(initial)
    m_f, unc_f, rows_f = side(final)
    dm = m_i - m_f
    dm_unc = math.sqrt(sum(u * u for u in unc_i + unc_f))
    q = dm * U_TO_MEV
    q_unc = math.hypot(dm_unc * U_TO_MEV, dm * U_TO_MEV_UNC)
    e_binding = sum(electron_binding_energy_mev(s.Z) for s in initial) - sum(electron_binding_energy_mev(s.Z) for s in final)

    assumptions = [_ATOMIC_MASS_ASSUMPTION, _UNCORRELATED_ASSUMPTION]
    if estimated:
        assumptions.append(f"Uses AME2020 estimated (non-experimental) masses for {', '.join(estimated)}.")
    for row, role in zip(rows_i + rows_f, ["initial"] * len(rows_i) + ["final"] * len(rows_f), strict=True):
        row["side"] = role
    return QValueResult(
        notation=reaction.notation(),
        equation=reaction.equation(),
        q_MeV=q,
        q_uncertainty_MeV=q_unc,
        mass_difference_u=dm,
        mass_difference_uncertainty_u=dm_unc,
        electron_binding_difference_MeV=e_binding,
        uses_estimated_masses=bool(estimated),
        estimated_nuclides=estimated,
        masses=rows_i + rows_f,
        assumptions=assumptions,
    )


# ---------------------------------------------------------------------------------------------
# Binding and separation energies
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BindingEnergyResult:
    label: str
    binding_energy_MeV: float
    binding_energy_uncertainty_MeV: float
    binding_energy_per_nucleon_MeV: float
    estimated: bool

    def to_dict(self) -> dict:
        return {
            "nuclide": self.label,
            "binding_energy_MeV": self.binding_energy_MeV,
            "binding_energy_uncertainty_MeV": self.binding_energy_uncertainty_MeV,
            "binding_energy_per_nucleon_MeV": self.binding_energy_per_nucleon_MeV,
            "estimated": self.estimated,
            "definition": "B = [Z·M(¹H) + N·M(n) − M(A,Z)]·c² with AME2020 atomic masses (AME convention)",
            "mass_source": MASS_SOURCE,
        }


def binding_energy(nuclide: Nuclide, table: NuclideTable) -> BindingEnergyResult:
    """Total binding energy from atomic masses, the convention used by AME2020's own B/A column."""
    hydrogen, neutron = table.get(1, 1), table.get(0, 1)
    b_u = nuclide.Z * hydrogen.atomic_mass_u + nuclide.N * neutron.atomic_mass_u - nuclide.atomic_mass_u
    unc_u = math.sqrt((nuclide.Z * hydrogen.atomic_mass_unc_u) ** 2 + (nuclide.N * neutron.atomic_mass_unc_u) ** 2 + nuclide.atomic_mass_unc_u**2)
    b = b_u * U_TO_MEV
    return BindingEnergyResult(nuclide.label, b, unc_u * U_TO_MEV, b / nuclide.A, nuclide.estimated)


def separation_energy(nuclide: Nuclide, emitted: Species, table: NuclideTable) -> float:
    """S_x = [M(daughter) + M(x) − M(parent)]·c² in MeV. Negative means the nucleus is unbound to emitting x."""
    daughter = table.get(nuclide.Z - emitted.Z, nuclide.A - emitted.A)
    x = table.get(emitted.Z, emitted.A)
    return (daughter.atomic_mass_u + x.atomic_mass_u - nuclide.atomic_mass_u) * U_TO_MEV


def unbound_to(nuclide: Nuclide, table: NuclideTable, particles: ParticleCatalog, codes: tuple[str, ...] = ("n", "p", "a")) -> list[str]:
    """Particle codes this nucleus can emit spontaneously (negative separation energy), e.g. ⁸Be → ['a']."""
    result = []
    for code in codes:
        p = particles.get(code)
        if nuclide.A <= p.A or (nuclide.Z, nuclide.A) == (p.Z, p.A):
            continue
        if not table.has(nuclide.Z - p.Z, nuclide.A - p.A) or nuclide.Z - p.Z < 0:
            continue
        if separation_energy(nuclide, Species(p.Z, p.A, p), table) < 0:
            result.append(code)
    return result


# ---------------------------------------------------------------------------------------------
# Kinematics
# ---------------------------------------------------------------------------------------------


def reduced_mass_mev(m1: float, m2: float) -> float:
    return m1 * m2 / (m1 + m2)


def cm_energy_from_lab(t_lab_mev: float, projectile_mass_mev: float, target_mass_mev: float) -> float:
    """Centre-of-mass kinetic energy for a projectile with lab kinetic energy T hitting a target at rest (exact)."""
    if t_lab_mev < 0:
        raise UnsupportedCalculationError("Kinetic energy cannot be negative")
    m1, m2 = projectile_mass_mev, target_mass_mev
    return math.sqrt((m1 + m2) ** 2 + 2.0 * m2 * t_lab_mev) - m1 - m2


def lab_energy_from_cm(e_cm_mev: float, projectile_mass_mev: float, target_mass_mev: float) -> float:
    """Inverse of :func:`cm_energy_from_lab`."""
    if e_cm_mev < 0:
        raise UnsupportedCalculationError("Kinetic energy cannot be negative")
    m1, m2 = projectile_mass_mev, target_mass_mev
    return ((e_cm_mev + m1 + m2) ** 2 - (m1 + m2) ** 2) / (2.0 * m2)


def reaction_cm_energy_from_lab(reaction: Reaction, t_lab_mev: float, table: NuclideTable) -> float:
    if reaction.projectile.is_photon:
        raise UnsupportedCalculationError("Lab-to-CM conversion here is for massive projectiles only")
    return cm_energy_from_lab(t_lab_mev, nuclear_mass_mev(reaction.projectile, table), nuclear_mass_mev(reaction.target, table))


def reaction_lab_energy_from_cm(reaction: Reaction, e_cm_mev: float, table: NuclideTable) -> float:
    if reaction.projectile.is_photon:
        raise UnsupportedCalculationError("CM-to-lab conversion here is for massive projectiles only")
    return lab_energy_from_cm(e_cm_mev, nuclear_mass_mev(reaction.projectile, table), nuclear_mass_mev(reaction.target, table))


@dataclass(frozen=True)
class EnergySharing:
    notation: str
    e_cm_MeV: float
    available_MeV: float
    products: list[dict]
    assumptions: list[str]

    def to_dict(self) -> dict:
        return {
            "notation": self.notation,
            "e_cm_MeV": self.e_cm_MeV,
            "total_product_kinetic_energy_MeV": self.available_MeV,
            "products": self.products,
            "assumptions": self.assumptions,
        }


def two_body_energy_sharing(reaction: Reaction, table: NuclideTable, e_cm_mev: float = 0.0) -> EnergySharing:
    """Kinetic energies of two reaction products in the centre-of-mass frame.

    Exact relativistic two-body result: with W = m₁ + m₂ + E_cm, product 3 gets
    T₃ = (W² + m₃² − m₄²)/(2W) − m₃. With E_cm = 0 this is the familiar momentum-sharing split,
    e.g. about 14.1 MeV (n) and 3.5 MeV (α) for D–T. The non-relativistic estimate
    T₃ ≈ (Q + E_cm)·m₄/(m₃ + m₄) is shown alongside for comparison.
    """
    if len(reaction.products) != 2:
        raise UnsupportedCalculationError(
            f"{reaction.notation()} has {len(reaction.products)} products; a unique energy split exists only for two-body final states."
        )
    if e_cm_mev < 0:
        raise UnsupportedCalculationError("Kinetic energy cannot be negative")
    m1, m2 = (nuclear_mass_mev(s, table) for s in reaction.reactants)
    p3, p4 = reaction.products
    m3, m4 = nuclear_mass_mev(p3, table), nuclear_mass_mev(p4, table)
    W = m1 + m2 + e_cm_mev
    available = W - m3 - m4
    if available < 0:
        raise UnsupportedCalculationError(
            f"E_cm = {e_cm_mev:.6g} MeV is below the threshold of {reaction.notation()} ({-(m1 + m2 - m3 - m4):.6g} MeV)."
        )
    t3 = (W * W + m3 * m3 - m4 * m4) / (2 * W) - m3
    t4 = (W * W + m4 * m4 - m3 * m3) / (2 * W) - m4
    nonrel = [available * m4 / (m3 + m4), available * m3 / (m3 + m4)]
    products = [
        {
            "species": s.label,
            "symbol": s.symbol,
            "kinetic_energy_MeV": t,
            "fraction": t / available if available > 0 else 0.0,
            "nonrelativistic_estimate_MeV": nr,
        }
        for s, t, nr in ((p3, t3, nonrel[0]), (p4, t4, nonrel[1]))
    ]
    return EnergySharing(
        notation=reaction.notation(),
        e_cm_MeV=e_cm_mev,
        available_MeV=available,
        products=products,
        assumptions=[
            "Centre-of-mass frame, exact relativistic two-body kinematics with nuclear masses.",
            "Products assumed in their ground states.",
        ],
    )


# ---------------------------------------------------------------------------------------------
# Coulomb barrier and Gamow factor (educational)
# ---------------------------------------------------------------------------------------------


def coulomb_barrier_mev(a: Species, b: Species, r0_fm: float) -> float:
    """Touching-spheres estimate V_C = e²/(4πε₀)·Z₁Z₂ / [r₀(A₁^⅓ + A₂^⅓)]. Educational, not a precise barrier."""
    if a.is_photon or b.is_photon:
        raise UnsupportedCalculationError("A photon has no Coulomb barrier")
    if r0_fm <= 0:
        raise UnsupportedCalculationError("r0 must be positive")
    radius = r0_fm * (a.A ** (1 / 3) + b.A ** (1 / 3))
    return COULOMB_MEV_FM * a.Z * b.Z / radius


def coulomb_barrier_range(a: Species, b: Species, r0_range_fm: tuple[float, float] = DEFAULT_R0_RANGE_FM) -> dict:
    r_small, r_large = sorted(r0_range_fm)
    high, low = coulomb_barrier_mev(a, b, r_small), coulomb_barrier_mev(a, b, r_large)
    return {
        "pair": f"{a.symbol} + {b.nuclide_notation}",
        "barrier_low_MeV": low,
        "barrier_high_MeV": high,
        "r0_range_fm": [r_small, r_large],
        "coulomb_constant_MeV_fm": COULOMB_MEV_FM,
        "no_barrier": a.Z * b.Z == 0,
        "assumptions": [
            "Touching uniform spheres, R = r₀·A^⅓; the result depends on r₀, so a range is shown.",
            "Educational estimate. Fusion at lower energies proceeds by quantum tunnelling.",
        ],
        "constants_source": CONSTANTS_SOURCE,
    }


def gamow_energy_mev(a: Species, b: Species, table: NuclideTable) -> float:
    """E_G = 2μc²(παZ₁Z₂)², so that σ ∝ exp(−√(E_G/E)) at low E (the S-factor convention)."""
    if a.is_photon or b.is_photon:
        raise UnsupportedCalculationError("The Gamow energy is defined for two charged massive particles")
    mu = reduced_mass_mev(nuclear_mass_mev(a, table), nuclear_mass_mev(b, table))
    return 2.0 * mu * (math.pi * FINE_STRUCTURE * a.Z * b.Z) ** 2


def sommerfeld_parameter(a: Species, b: Species, e_cm_mev: float, table: NuclideTable) -> float:
    """η = αZ₁Z₂·√(μc²/(2E)); note 2πη = √(E_G/E)."""
    if e_cm_mev <= 0:
        raise UnsupportedCalculationError("The Sommerfeld parameter needs E_cm > 0")
    mu = reduced_mass_mev(nuclear_mass_mev(a, table), nuclear_mass_mev(b, table))
    return FINE_STRUCTURE * a.Z * b.Z * math.sqrt(mu / (2.0 * e_cm_mev))


# ---------------------------------------------------------------------------------------------
# Channel enumeration and breakup thresholds
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Channel:
    notation: str
    products: list[str]
    q_MeV: float
    threshold_E_cm_MeV: float
    threshold_E_lab_MeV: float | None
    uses_estimated_masses: bool
    unbound_products: dict[str, list[str]]

    @property
    def exoergic(self) -> bool:
        return self.q_MeV > 0

    def to_dict(self) -> dict:
        return {
            "notation": self.notation,
            "products": self.products,
            "q_value_MeV": self.q_MeV,
            "exoergic": self.exoergic,
            "threshold_E_cm_MeV": self.threshold_E_cm_MeV,
            "threshold_E_lab_MeV": self.threshold_E_lab_MeV,
            "uses_estimated_masses": self.uses_estimated_masses,
            "unbound_products": self.unbound_products,
            "status": "energetically allowed" if self.exoergic else "energetically allowed above threshold",
        }


def _channel(target: Species, projectile: Species, products: tuple[Species, ...], table: NuclideTable, particles: ParticleCatalog) -> Channel:
    reaction = Reaction(target, projectile, products)
    q = q_value(reaction, table)
    m_initial = sum(nuclear_mass_mev(s, table) for s in reaction.reactants)
    m_final = sum(nuclear_mass_mev(s, table) for s in products)
    threshold_cm = max(0.0, m_final - m_initial)
    threshold_lab = None
    if not projectile.is_photon:
        m1, m2 = nuclear_mass_mev(projectile, table), nuclear_mass_mev(target, table)
        threshold_lab = max(0.0, (m_final**2 - (m1 + m2) ** 2) / (2.0 * m2))
    unbound = {}
    for s in products:
        n = nuclide_of(s, table)
        if n is not None:
            codes = unbound_to(n, table, particles)
            if codes:
                unbound[n.label] = codes
    return Channel(
        notation=reaction.notation(),
        products=[s.label for s in products],
        q_MeV=q.q_MeV,
        threshold_E_cm_MeV=threshold_cm,
        threshold_E_lab_MeV=threshold_lab,
        uses_estimated_masses=q.uses_estimated_masses,
        unbound_products=unbound,
    )


def _species(Z: int, A: int, particles: ParticleCatalog) -> Species:
    return Species(Z, A, particles.by_za(Z, A))


def two_body_channels(target: Species, projectile: Species, table: NuclideTable, particles: ParticleCatalog) -> list[Channel]:
    """All two-body final states 'light ejectile + residual' allowed by Z/A conservation and AME2020.

    The light ejectiles are γ, n, p, d, t, ³He and α. The elastic channel is omitted. A channel is
    listed when both products have AME2020 masses. "Energetically allowed" says nothing about how
    likely the channel is.
    """
    nuclide_of(target, table), nuclide_of(projectile, table)  # refuse early if a reactant has no mass
    Z, A = target.Z + projectile.Z, target.A + projectile.A
    reactant_keys = sorted([target.key, projectile.key])
    seen: set[tuple] = set()
    channels: list[Channel] = []
    for code in LIGHT_EJECTILES:
        e = particles.get(code)
        z_res, a_res = Z - e.Z, A - e.A
        if a_res < 1 or z_res < 0 or z_res > a_res or not table.has(z_res, a_res):
            continue
        products = (Species(e.Z, e.A, e), _species(z_res, a_res, particles))
        key = tuple(sorted(p.key for p in products))
        if key in seen or list(key) == reactant_keys:
            continue
        seen.add(key)
        channels.append(_channel(target, projectile, products, table, particles))
    return sorted(channels, key=lambda c: -c.q_MeV)


def three_body_channels(target: Species, projectile: Species, table: NuclideTable, particles: ParticleCatalog) -> list[Channel]:
    """Three-body final states: two light particles (n, p, d, t, ³He, α) plus any residual in AME2020."""
    nuclide_of(target, table), nuclide_of(projectile, table)
    Z, A = target.Z + projectile.Z, target.A + projectile.A
    seen: set[tuple] = set()
    channels: list[Channel] = []
    for c1, c2 in combinations_with_replacement(BREAKUP_PARTICLES, 2):
        p1, p2 = particles.get(c1), particles.get(c2)
        z_res, a_res = Z - p1.Z - p2.Z, A - p1.A - p2.A
        if a_res < 1 or z_res < 0 or z_res > a_res or not table.has(z_res, a_res):
            continue
        products = (Species(p1.Z, p1.A, p1), Species(p2.Z, p2.A, p2), _species(z_res, a_res, particles))
        key = tuple(sorted(p.key for p in products))
        if key in seen:
            continue
        seen.add(key)
        channels.append(_channel(target, projectile, products, table, particles))
    return sorted(channels, key=lambda c: -c.q_MeV)


def lowest_breakup_threshold(target: Species, projectile: Species, table: NuclideTable, particles: ParticleCatalog) -> Channel:
    """The three-body channel that opens at the lowest centre-of-mass energy.

    If that channel is exoergic (threshold 0, as for p + ¹¹B → 3α), multi-body final states are
    open at every energy.
    """
    channels = three_body_channels(target, projectile, table, particles)
    if not channels:
        raise UnsupportedCalculationError("No three-body channel with AME2020 masses exists for this pair")
    return min(channels, key=lambda c: (c.threshold_E_cm_MeV, -c.q_MeV))


def training_energy_window(reaction: Reaction, table: NuclideTable, particles: ParticleCatalog, min_e_cm_kev: float) -> dict:
    """ML training window: from ``min_e_cm_kev`` up to the lowest breakup threshold (blueprint §4.4)."""
    breakup = lowest_breakup_threshold(reaction.target, reaction.projectile, table, particles)
    upper_kev = breakup.threshold_E_cm_MeV * 1000.0
    if upper_kev <= min_e_cm_kev:
        raise UnsupportedCalculationError(
            f"{reaction.notation()}: a multi-body channel ({breakup.notation}) is open below {min_e_cm_kev} keV, "
            "so no clean two-body training window exists."
        )
    return {
        "notation": reaction.notation(),
        "min_E_cm_keV": float(min_e_cm_kev),
        "max_E_cm_keV": upper_kev,
        "limiting_channel": breakup.notation,
        "limiting_channel_q_MeV": breakup.q_MeV,
    }
