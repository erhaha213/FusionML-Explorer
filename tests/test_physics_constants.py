"""Constants must be the CODATA 2022 values. Reference strings copied from NIST's table
https://physics.nist.gov/cuu/Constants/Table/allascii.txt ("2022 CODATA adjustment"), 2026-11-30."""

from __future__ import annotations

import pytest

from backend.physics import constants as K


def test_constants_are_codata_2022() -> None:
    assert K.U_TO_MEV == pytest.approx(931.49410372, rel=0, abs=1e-12)
    assert K.ELECTRON_MASS_MEV == pytest.approx(0.51099895069, rel=0, abs=1e-15)
    assert K.ELECTRON_MASS_U == pytest.approx(5.485799090441e-4, rel=1e-12)
    assert K.FINE_STRUCTURE == pytest.approx(7.2973525643e-3, rel=1e-12)
    assert K.HBAR_C_MEV_FM == pytest.approx(197.3269804, abs=1e-7)  # exact; NIST prints it truncated "197.326 980 4..."


def test_coulomb_constant() -> None:
    # e²/(4πε₀) = αħc ≈ 1.439965 MeV·fm (often rounded to 1.44 MeV·fm)
    assert K.COULOMB_MEV_FM == pytest.approx(1.439965, abs=1e-6)


def test_ame_internal_conversion_is_codata_2018_and_close_to_2022() -> None:
    assert abs(K.AME2020_U_TO_KEV - K.U_TO_MEV * 1000) < 0.002  # keV per u


def test_electron_binding_fit_is_close_to_known_totals() -> None:
    # Total electron binding energies: H 13.6057 eV; He 24.5874 + 54.4178 = 79.0052 eV (sum of ionisation energies).
    assert K.electron_binding_energy_mev(1) * 1e6 == pytest.approx(13.6057, abs=1.0)
    assert K.electron_binding_energy_mev(2) * 1e6 == pytest.approx(79.0052, abs=4.0)
    assert K.electron_binding_energy_mev(0) == 0.0
    with pytest.raises(ValueError):
        K.electron_binding_energy_mev(-1)
