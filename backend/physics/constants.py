"""Physical constants (CODATA 2022) and the electron-binding correction used for nuclear masses.

The values come from ``scipy.constants``. SciPy 1.16.2 carries the CODATA 2022 adjustment; this
was checked against NIST's table (https://physics.nist.gov/cuu/Constants/Table/allascii.txt) on
2026-11-30, and ``tests/test_physics_constants.py`` guards it. Mohr, Newell, Taylor & Tiesinga
(2025), Rev. Mod. Phys. 97, 025002.
"""

from __future__ import annotations

from scipy.constants import physical_constants as _pc

CONSTANTS_SOURCE = "CODATA 2022 (Mohr et al., 2025) via scipy.constants"

U_TO_MEV: float = _pc["atomic mass constant energy equivalent in MeV"][0]
"""1 u in MeV/c² (931.49410372 MeV)."""

U_TO_MEV_UNC: float = _pc["atomic mass constant energy equivalent in MeV"][2]

ELECTRON_MASS_U: float = _pc["electron mass in u"][0]
ELECTRON_MASS_MEV: float = _pc["electron mass energy equivalent in MeV"][0]
FINE_STRUCTURE: float = _pc["fine-structure constant"][0]
HBAR_C_MEV_FM: float = _pc["reduced Planck constant times c in MeV fm"][0]

COULOMB_MEV_FM: float = FINE_STRUCTURE * HBAR_C_MEV_FM
"""e²/(4πε₀) in MeV·fm (≈ 1.439965 MeV·fm)."""

KEV_PER_MEV = 1000.0

# Conversion constant used *inside* the AME2020 tables for their keV columns (implied by the
# neutron and ¹H rows: mass excess / (atomic mass - A)). It equals CODATA 2018. We only use it
# to compare against AME's tabulated keV columns; all our energies use U_TO_MEV (CODATA 2022).
AME2020_U_TO_KEV = 931494.10242


def electron_binding_energy_mev(Z: int) -> float:
    """Total binding energy of all Z electrons in the neutral atom (MeV).

    Uses the fit B_e(Z) = 14.4381·Z^2.39 + 1.55468×10⁻⁶·Z^5.35 eV, attributed to Lunney, Pearson &
    Thibault (2003), Rev. Mod. Phys. 75, 1021. The coefficients were cross-checked in later
    literature (e.g. arXiv:1906.06282). It is an approximation: about 15 eV for H, against the
    exact 13.6 eV. That error is far below anything relevant here (≤ 10⁻⁸ of a light nuclear mass).
    """
    if Z < 0:
        raise ValueError("Z must be non-negative")
    if Z == 0:
        return 0.0
    return (14.4381 * Z**2.39 + 1.55468e-6 * Z**5.35) * 1e-6
