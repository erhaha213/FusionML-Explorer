"""Physics calculations checked against independent references.

Reference values and their sources:
- Reaction Q-values: ENDF/B-VIII.0 deuteron sublibrary, MF3 QI field (Stage 1 probe).
- Deuteron binding energy: CODATA 2022 m_p + m_n − m_d = 2.2245664 MeV.
- ⁸Be ground state: about 92 keV above 2α (unbound), consistent with AME2020.
- Gamow constants B_G = √E_G: the values Bosch & Hale (1992) use for D–T and D–D.
"""

from __future__ import annotations

import math

import pytest

from backend.errors import ConservationError, NuclideNotFoundError, UnsupportedCalculationError
from backend.physics import calculations as C
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, Reaction, ReactionCatalog, resolve_species

ENDF_Q_MEV = {"dt": 17.5893, "dd_n": 3.2691, "dd_p": 4.0329, "d3he": 18.354}


def _sp(token: str, particles: ParticleCatalog):
    return resolve_species(token, particles)


# --- Q-values -------------------------------------------------------------------------------


@pytest.mark.parametrize(("reaction_id", "endf_q"), ENDF_Q_MEV.items())
def test_q_values_agree_with_endf(light_table: NuclideTable, reactions: ReactionCatalog, reaction_id: str, endf_q: float) -> None:
    result = C.q_value(reactions.get(reaction_id).reaction, light_table)
    assert result.q_MeV == pytest.approx(endf_q, abs=2e-3)  # 2 keV: older masses in the 1995–2001 evaluations
    assert result.exoergic
    assert 0 < result.q_uncertainty_MeV < 1e-5
    assert result.uses_estimated_masses is False


def test_q_value_equals_mass_difference_times_c2(light_table: NuclideTable, reactions: ReactionCatalog) -> None:
    r = C.q_value(reactions.get("dt").reaction, light_table)
    assert r.q_MeV == pytest.approx(r.mass_difference_u * 931.49410372, rel=1e-12)
    assert r.to_dict()["mass_source"] == "AME2020"
    assert any("atomic masses" in a for a in r.assumptions)


def test_electron_binding_difference_is_reported_and_tiny(light_table: NuclideTable, reactions: ReactionCatalog) -> None:
    r = C.q_value(reactions.get("dt").reaction, light_table)
    assert abs(r.electron_binding_difference_MeV) < 1e-4  # below 0.1 keV
    assert r.electron_binding_difference_MeV != 0.0


def test_non_conserving_reaction_is_rejected(particles: ParticleCatalog) -> None:
    with pytest.raises(ConservationError, match="ΔZ = \\+1"):
        Reaction(_sp("H-3", particles), _sp("d", particles), (_sp("p", particles), _sp("He-4", particles)))
    with pytest.raises(ConservationError, match="ΔA = -1"):
        Reaction(_sp("H-3", particles), _sp("d", particles), (_sp("He-4", particles),))


def test_missing_mass_refuses_calculation(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    reaction = Reaction(_sp("C-12", particles), _sp("p", particles), (_sp("N-13", particles), _sp("g", particles)))
    with pytest.raises(NuclideNotFoundError, match="N-13"):
        C.q_value(reaction, light_table)  # N-13 has A > 12 and is not in the fixture


def test_estimated_masses_are_flagged_or_refused(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    reaction = Reaction(_sp("He-3", particles), _sp("h", particles), (_sp("Be-5", particles), _sp("n", particles)))
    flagged = C.q_value(reaction, light_table)
    assert flagged.uses_estimated_masses is True
    assert flagged.estimated_nuclides == ["Be-5"]
    assert any("estimated" in a for a in flagged.assumptions)
    with pytest.raises(UnsupportedCalculationError, match="estimated"):
        C.q_value(reaction, light_table, allow_estimated=False)


def test_photon_products_are_massless(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    capture = Reaction(_sp("H-2", particles), _sp("p", particles), (_sp("He-3", particles), _sp("g", particles)))
    r = C.q_value(capture, light_table)
    assert capture.notation() == "²H(p,γ)³He"
    assert r.q_MeV == pytest.approx(5.4935, abs=1e-3)


# --- Energy sharing -------------------------------------------------------------------------


def test_dt_energy_sharing(light_table: NuclideTable, reactions: ReactionCatalog) -> None:
    dt = reactions.get("dt").reaction
    sharing = C.two_body_energy_sharing(dt, light_table)
    by_symbol = {p["symbol"]: p for p in sharing.products}
    n, alpha = by_symbol["n"]["kinetic_energy_MeV"], by_symbol["α"]["kinetic_energy_MeV"]
    assert n + alpha == pytest.approx(sharing.available_MeV, rel=1e-12)
    assert 14.0 < n < 14.1 and 3.5 < alpha < 3.6  # the textbook 14.1 / 3.5 MeV split
    assert by_symbol["n"]["fraction"] == pytest.approx(0.80, abs=0.01)
    # Closed form for decay at rest: T₃ = Q(Q + 2m₄)/(2W)
    m_n = light_table.lookup("n").nuclear_mass_mev
    m_a = light_table.lookup("He-4").nuclear_mass_mev
    q = sharing.available_MeV
    assert n == pytest.approx(q * (q + 2 * m_a) / (2 * (m_n + m_a + q)), rel=1e-12)
    assert by_symbol["n"]["nonrelativistic_estimate_MeV"] == pytest.approx(q * m_a / (m_n + m_a), rel=1e-12)


def test_energy_sharing_grows_with_incident_energy(light_table: NuclideTable, reactions: ReactionCatalog) -> None:
    dt = reactions.get("dt").reaction
    at_rest = C.two_body_energy_sharing(dt, light_table, 0.0).available_MeV
    assert C.two_body_energy_sharing(dt, light_table, 0.1).available_MeV == pytest.approx(at_rest + 0.1, rel=1e-12)


def test_energy_sharing_refuses_three_body_and_below_threshold(light_table: NuclideTable, reactions: ReactionCatalog, particles: ParticleCatalog) -> None:
    with pytest.raises(UnsupportedCalculationError, match="two-body"):
        C.two_body_energy_sharing(reactions.get("tt").reaction, light_table)
    endoergic = Reaction(_sp("H-3", particles), _sp("d", particles), (_sp("p", particles), _sp("H-4", particles)))
    with pytest.raises(UnsupportedCalculationError, match="below the threshold"):
        C.two_body_energy_sharing(endoergic, light_table, 1.0)
    with pytest.raises(UnsupportedCalculationError):
        C.two_body_energy_sharing(reactions.get("dt").reaction, light_table, -0.1)


# --- Kinematics -----------------------------------------------------------------------------


def test_lab_cm_conversion(light_table: NuclideTable, reactions: ReactionCatalog) -> None:
    dt = reactions.get("dt").reaction
    e_cm = C.reaction_cm_energy_from_lab(dt, 0.108, light_table)
    assert e_cm == pytest.approx(0.108 * 3.016 / 5.030, rel=1e-3)  # non-relativistic m_T/(m_d + m_T) ≈ 0.5996
    assert C.reaction_lab_energy_from_cm(dt, e_cm, light_table) == pytest.approx(0.108, rel=1e-12)
    with pytest.raises(UnsupportedCalculationError):
        C.cm_energy_from_lab(-1.0, 1.0, 1.0)


def test_inverse_kinematics_gives_same_cm_energy_for_same_velocity(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    # A ³He beam on a deuterium target and a deuteron beam on ³He reach the same E_cm at the same relative speed.
    m_d, m_h = light_table.lookup("H-2").nuclear_mass_mev, light_table.lookup("He-3").nuclear_mass_mev
    e_cm = 0.2
    t_d = C.lab_energy_from_cm(e_cm, m_d, m_h)
    t_h = C.lab_energy_from_cm(e_cm, m_h, m_d)
    assert t_h / t_d == pytest.approx(m_h / m_d, rel=1e-3)
    assert C.cm_energy_from_lab(t_h, m_h, m_d) == pytest.approx(e_cm, rel=1e-12)


# --- Coulomb barrier and Gamow factor -------------------------------------------------------


def test_coulomb_barrier_dt(particles: ParticleCatalog) -> None:
    rng = C.coulomb_barrier_range(_sp("d", particles), _sp("t", particles))
    assert rng["barrier_low_MeV"] < rng["barrier_high_MeV"]
    assert rng["barrier_high_MeV"] == pytest.approx(1.439965 / (1.2 * (2 ** (1 / 3) + 3 ** (1 / 3))), rel=1e-6)
    assert 0.3 < rng["barrier_low_MeV"] < rng["barrier_high_MeV"] < 0.5


def test_coulomb_barrier_neutron_and_photon(particles: ParticleCatalog) -> None:
    rng = C.coulomb_barrier_range(_sp("n", particles), _sp("Li-6", particles))
    assert rng["no_barrier"] is True and rng["barrier_high_MeV"] == 0.0
    with pytest.raises(UnsupportedCalculationError):
        C.coulomb_barrier_mev(_sp("g", particles), _sp("Li-6", particles), 1.2)


@pytest.mark.parametrize(("a", "b", "bosch_hale_bg"), [("d", "t", 34.3827), ("d", "d", 31.3970)])
def test_gamow_constant_matches_bosch_hale(light_table: NuclideTable, particles: ParticleCatalog, a: str, b: str, bosch_hale_bg: float) -> None:
    e_g_kev = C.gamow_energy_mev(_sp(a, particles), _sp(b, particles), light_table) * 1000
    assert math.sqrt(e_g_kev) == pytest.approx(bosch_hale_bg, abs=2e-3)


def test_sommerfeld_identity(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    d, t = _sp("d", particles), _sp("t", particles)
    e = 0.05
    eta = C.sommerfeld_parameter(d, t, e, light_table)
    assert 2 * math.pi * eta == pytest.approx(math.sqrt(C.gamow_energy_mev(d, t, light_table) / e), rel=1e-12)
    with pytest.raises(UnsupportedCalculationError):
        C.sommerfeld_parameter(d, t, 0.0, light_table)


# --- Channels, separation energies, breakup thresholds --------------------------------------


def test_be8_is_unbound_to_alpha_emission(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    be8 = light_table.lookup("Be-8")
    s_alpha = C.separation_energy(be8, _sp("a", particles), light_table)
    assert -0.093 < s_alpha < -0.091
    assert C.unbound_to(be8, light_table, particles) == ["a"]
    assert C.unbound_to(light_table.lookup("He-4"), light_table, particles) == []


def test_two_body_channels_for_d_plus_t(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    channels = C.two_body_channels(_sp("H-3", particles), _sp("d", particles), light_table, particles)
    by_notation = {c.notation: c for c in channels}
    assert channels[0].notation == "³H(d,n)⁴He"
    assert by_notation["³H(d,n)⁴He"].q_MeV == pytest.approx(17.5893, abs=2e-3)
    assert "He-5" in by_notation["³H(d,γ)⁵He"].unbound_products
    endo = by_notation["³H(d,p)⁴H"]
    assert endo.q_MeV < 0 and endo.threshold_E_cm_MeV == pytest.approx(-endo.q_MeV, abs=1e-5)
    assert all(sorted(c.products) != ["H-2", "H-3"] for c in channels)  # elastic channel omitted


def test_breakup_thresholds_and_training_windows(light_table: NuclideTable, particles: ParticleCatalog, reactions: ReactionCatalog) -> None:
    b_d = C.binding_energy(light_table.lookup("H-2"), light_table).binding_energy_MeV * 1000
    for rid in ("dt", "dd_n", "dd_p"):
        window = C.training_energy_window(reactions.get(rid).reaction, light_table, particles, 10)
        assert window["max_E_cm_keV"] == pytest.approx(b_d, abs=0.01)  # deuteron breakup
    d3he = C.training_energy_window(reactions.get("d3he").reaction, light_table, particles, 10)
    assert d3he["max_E_cm_keV"] == pytest.approx(1460.8, abs=0.2)
    assert d3he["limiting_channel"] == "³He(d,2p)³H"


def test_p11b_has_exoergic_three_body_channel(light_table: NuclideTable, particles: ParticleCatalog, reactions: ReactionCatalog) -> None:
    lowest = C.lowest_breakup_threshold(_sp("B-11", particles), _sp("p", particles), light_table, particles)
    assert lowest.products == ["He-4", "He-4", "He-4"]
    assert lowest.threshold_E_cm_MeV == 0.0 and lowest.q_MeV == pytest.approx(8.682, abs=2e-3)
    with pytest.raises(UnsupportedCalculationError, match="no clean two-body training window"):
        C.training_energy_window(reactions.get("p11b").reaction, light_table, particles, 10)
