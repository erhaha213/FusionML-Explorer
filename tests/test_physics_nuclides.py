"""Nuclide table: lookups, symbols, nuclear masses and agreement with AME's own columns."""

from __future__ import annotations

import pytest
from scipy.constants import physical_constants as pc

from backend.errors import NuclideNotFoundError
from backend.physics.calculations import binding_energy
from backend.physics.constants import AME2020_U_TO_KEV
from backend.physics.nuclear_properties import ELEMENT_NAMES, ELEMENT_SYMBOLS, NuclideTable, parse_nuclide_label


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("He-4", (2, 4)), ("he4", (2, 4)), ("4He", (2, 4)), ("4-He", (2, 4)), ("n", (0, 1)), ("B-11", (5, 11)),
        ("U-238", (92, 238)), ("N-13", (7, 13)), ("14N", (7, 14)), ("n-1", (0, 1)),
    ],  # fmt: skip
)
def test_parse_valid_labels(label: str, expected: tuple[int, int]) -> None:
    assert parse_nuclide_label(label) == expected


@pytest.mark.parametrize("label", ["Xx-4", "He-1", "2n", "n-2", "helium", "", "He--4"])
def test_parse_invalid_labels(label: str) -> None:
    with pytest.raises(ValueError):
        parse_nuclide_label(label)


def test_lookup_and_composition(light_table: NuclideTable) -> None:
    he4 = light_table.lookup("He-4")
    assert (he4.Z, he4.N, he4.A) == (2, 2, 4)
    assert he4.composition() == {"protons": 2, "neutrons": 2, "nucleons": 4}
    assert he4.notation == "⁴He"
    assert he4.element_name == "Helium"
    assert he4.to_dict()["mass_source"] == "AME2020"


def test_missing_nuclide_is_refused_not_invented(light_table: NuclideTable) -> None:
    with pytest.raises(NuclideNotFoundError, match="No AME2020 mass"):
        light_table.get(0, 2)  # the dineutron has no AME2020 mass
    with pytest.raises(NuclideNotFoundError):
        light_table.lookup("C-14")  # A > 12 is not in the fixture


def test_estimated_flag_is_exposed(light_table: NuclideTable) -> None:
    be5 = light_table.lookup("Be-5")
    assert be5.estimated is True
    assert "estimated" in be5.data_quality
    assert light_table.lookup("Be-8").estimated is False


@pytest.mark.parametrize(
    ("label", "codata_key"),
    [
        ("n", "neutron mass energy equivalent in MeV"),
        ("H-1", "proton mass energy equivalent in MeV"),
        ("H-2", "deuteron mass energy equivalent in MeV"),
        ("H-3", "triton mass energy equivalent in MeV"),
        ("He-3", "helion mass energy equivalent in MeV"),
        ("He-4", "alpha particle mass energy equivalent in MeV"),
    ],
)
def test_nuclear_masses_agree_with_codata_particle_masses(light_table: NuclideTable, label: str, codata_key: str) -> None:
    # AME atomic mass − Z·mₑ + B_e(Z) against CODATA 2022's independently adjusted particle masses.
    # The tolerance (5 eV) covers the approximate electron-binding fit.
    assert light_table.lookup(label).nuclear_mass_mev == pytest.approx(pc[codata_key][0], abs=5e-6)


def test_binding_energy_matches_ame_column_for_light_nuclides(light_table: NuclideTable) -> None:
    checked = 0
    for nuclide in light_table:
        if nuclide.A < 2 or nuclide.estimated or nuclide.ame_binding_energy_per_nucleon_keV is None:
            continue
        ours = binding_energy(nuclide, light_table).binding_energy_per_nucleon_MeV * 1000
        assert ours == pytest.approx(nuclide.ame_binding_energy_per_nucleon_keV, abs=1e-3), nuclide.label
        checked += 1
    assert checked > 30


def test_mass_excess_matches_ame_column(light_table: NuclideTable) -> None:
    # AME prints each column rounded to a precision set by its uncertainty. For Li-8, for example, the
    # atomic mass has 0.001 µu ≈ 0.9 eV resolution, so the two columns can differ by up to about 2 eV.
    for nuclide in light_table:
        if nuclide.estimated:
            continue
        ours = (nuclide.atomic_mass_u - nuclide.A) * AME2020_U_TO_KEV
        assert ours == pytest.approx(nuclide.mass_excess_keV, abs=2e-3), nuclide.label


def test_deuteron_binding_energy(light_table: NuclideTable) -> None:
    b = binding_energy(light_table.lookup("H-2"), light_table)
    assert b.binding_energy_MeV == pytest.approx(2.224566, abs=2e-6)


def test_symbols_and_names_cover_all_elements(full_table: NuclideTable) -> None:
    assert len(ELEMENT_SYMBOLS) == len(ELEMENT_NAMES) == 119
    mismatches = {(n.Z, n.symbol) for n in full_table if n.symbol != ELEMENT_SYMBOLS[n.Z]}
    assert mismatches == set()
    assert len(full_table.elements()) == 119


def test_binding_energy_matches_ame_column_full_table(full_table: NuclideTable) -> None:
    worst = 0.0
    for nuclide in full_table:
        if nuclide.A < 2 or nuclide.estimated or nuclide.ame_binding_energy_per_nucleon_keV is None:
            continue
        ours = binding_energy(nuclide, full_table).binding_energy_per_nucleon_MeV * 1000
        worst = max(worst, abs(ours - nuclide.ame_binding_energy_per_nucleon_keV))
    assert worst < 1e-3  # keV per nucleon; confirms AME's B/A is the atomic-mass convention
