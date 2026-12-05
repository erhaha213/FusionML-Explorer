"""Catalog and physics endpoints: elements, nuclides, particles, reactions, Q-values, kinematics.

All values come from backend.physics (AME2020 masses, CODATA 2022 constants). A missing mass
gives 404, a non-conserving or unsupported request gives 422, and missing data give 503.
"""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, Path, Query

from backend.api.resources import Resources, get_resources
from backend.api.schemas import (
    ElementInfo,
    EnergyConversionRequest,
    ErrorResponse,
    NuclideDetail,
    NuclideInfo,
    ParticleInfo,
    QValueRequest,
    ReactionRequest,
    ReactionSummary,
)
from backend.errors import DataUnavailableError, UnsupportedCalculationError
from backend.physics import calculations as C
from backend.physics.reaction_properties import Reaction, Species, check_conservation, resolve_species

catalog_router = APIRouter()
router = APIRouter()
ERRORS = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


def _species(res: Resources, token: str) -> Species:
    species = resolve_species(token, res.particles())
    C.nuclide_of(species, res.table())  # 404 if the nuclide has no AME2020 mass
    return species


def _species_info(res: Resources, s: Species) -> dict:
    if s.is_photon:
        return {"label": "g", "symbol": "γ", "notation": "γ", "name": "photon", "Z": 0, "A": 0, "N": 0, "particle": "g", "rest_mass_MeV": 0.0, "estimated": False}
    n = res.table().get(s.Z, s.A)
    return {
        "label": n.label,
        "symbol": s.symbol,
        "notation": n.notation,
        "name": s.particle.name if s.particle else f"{n.element_name}-{n.A}",
        "Z": n.Z,
        "A": n.A,
        "N": n.N,
        "particle": s.particle.code if s.particle else None,
        "rest_mass_MeV": n.nuclear_mass_mev,
        "atomic_mass_u": n.atomic_mass_u,
        "atomic_mass_uncertainty_u": n.atomic_mass_unc_u,
        "estimated": n.estimated,
        "data_quality": n.data_quality,
    }


def _catalog_match(res: Resources, reaction: Reaction) -> str | None:
    key = (reaction.target.key, reaction.projectile.key, Counter(s.key for s in reaction.products))
    for cr in res.reactions():
        r = cr.reaction
        if (r.target.key, r.projectile.key, Counter(s.key for s in r.products)) == key:
            return cr.id
    return None


# --- catalogs ---------------------------------------------------------------------------------


@catalog_router.get("/elements", response_model=list[ElementInfo], responses=ERRORS, summary="Elements with AME2020 masses")
def elements(res: Resources = Depends(get_resources)) -> list[dict]:
    return res.table().elements()


@catalog_router.get("/nuclides", response_model=list[NuclideInfo], responses=ERRORS, summary="Isotopes of one element")
def nuclides(
    Z: int = Query(ge=0, le=118, description="Atomic number (0 = free neutron)."),
    measured_only: bool = Query(default=False, description="Exclude AME2020 estimated ('#') masses."),
    res: Resources = Depends(get_resources),
) -> list[dict]:
    return [n.to_dict() for n in res.table().isotopes(Z) if not (measured_only and n.estimated)]


@catalog_router.get("/nuclides/{label}", response_model=NuclideDetail, responses=ERRORS, summary="One nuclide with derived properties")
def nuclide(label: str = Path(min_length=1, max_length=12, description="e.g. He-4, 4He, B-11, n"), res: Resources = Depends(get_resources)) -> dict:
    try:
        n = res.table().lookup(label)
    except ValueError as exc:
        raise UnsupportedCalculationError(str(exc)) from None
    table = res.table()
    binding = C.binding_energy(n, table) if n.A >= 2 else None
    particle = res.particles().by_za(n.Z, n.A)
    return {
        **n.to_dict(),
        "binding_energy_MeV": binding.binding_energy_MeV if binding else None,
        "binding_energy_per_nucleon_MeV": binding.binding_energy_per_nucleon_MeV if binding else None,
        "unbound_to_emission_of": C.unbound_to(n, table, res.particles()),
        "particle": particle.code if particle else None,
    }


@catalog_router.get("/particles", response_model=list[ParticleInfo], responses=ERRORS, summary="Conceptual particle catalog (illustrative only)")
def particles(res: Resources = Depends(get_resources)) -> list[dict]:
    table = res.table()
    out = []
    for p in res.particles():
        mass = 0.0 if p.A == 0 else table.get(p.Z, p.A).nuclear_mass_mev
        out.append({**p.to_dict(), "rest_mass_MeV": mass})
    return out


@catalog_router.get("/supported-reactions", response_model=list[ReactionSummary], responses=ERRORS, summary="Curated reactions and their ML support")
def supported_reactions(res: Resources = Depends(get_resources)) -> list[dict]:
    table, parts, catalog = res.table(), res.particles(), res.reactions()
    try:
        summary = res.dataset_summary()["reactions"]
    except DataUnavailableError:
        summary = {}
    out = []
    for cr in catalog:
        window = None
        if cr.ml_supported:
            w = C.training_energy_window(cr.reaction, table, parts, float(catalog.training_window_policy["min_E_cm_keV"]))
            window = [w["min_E_cm_keV"], w["max_E_cm_keV"]]
        s = summary.get(cr.id)
        out.append({
            **cr.to_dict(),
            "q_value_MeV": C.q_value(cr.reaction, table).q_MeV,
            "training_window_keV": window,
            "data_available": {"training_points": s["training_points"], "training_experiments": s["training_entries"]} if s else None,
        })
    return out


# --- physics ----------------------------------------------------------------------------------


@router.post("/physics/reaction", responses=ERRORS, summary="Analyse a reaction: conservation, Q-value, channels, kinematics, Coulomb barrier")
def analyse_reaction(req: ReactionRequest, res: Resources = Depends(get_resources)) -> dict:
    table, parts = res.table(), res.particles()
    target, projectile = _species(res, req.target), _species(res, req.projectile)
    out: dict = {
        "reactants": [_species_info(res, projectile), _species_info(res, target)],
        "coulomb_barrier": None,
        "gamow_energy_keV": None,
        "two_body_channels": [c.to_dict() for c in C.two_body_channels(target, projectile, table, parts)],
        "lowest_breakup": None,
        "illustrative_note": "Calculated properties only. This tool does not describe or recommend any real apparatus or operating conditions.",
    }
    if not (projectile.is_photon or target.is_photon):
        out["coulomb_barrier"] = C.coulomb_barrier_range(projectile, target)
        if projectile.Z * target.Z > 0:
            out["gamow_energy_keV"] = C.gamow_energy_mev(projectile, target, table) * 1000.0
    try:
        out["lowest_breakup"] = C.lowest_breakup_threshold(target, projectile, table, parts).to_dict()
    except UnsupportedCalculationError:
        pass
    if req.products:
        products = tuple(_species(res, t) for t in req.products)
        reaction = Reaction(target, projectile, products)  # ConservationError → 422
        q = C.q_value(reaction, table, allow_estimated=req.allow_estimated)
        out.update({
            "notation": reaction.notation(),
            "equation": reaction.equation(),
            "products": [_species_info(res, s) for s in products],
            "conservation": check_conservation(reaction.reactants, reaction.products),
            "q_value": q.to_dict(),
            "catalog_reaction_id": _catalog_match(res, reaction),
        })
        try:
            out["energy_sharing"] = {"available": True, **C.two_body_energy_sharing(reaction, table, req.e_cm_keV / 1000.0).to_dict()}
        except UnsupportedCalculationError as exc:
            out["energy_sharing"] = {"available": False, "reason": str(exc)}
    return out


@router.post("/physics/q-value", responses=ERRORS, summary="Q-value from AME2020 masses")
def q_value(req: QValueRequest, res: Resources = Depends(get_resources)) -> dict:
    target, projectile = _species(res, req.target), _species(res, req.projectile)
    products = tuple(_species(res, t) for t in req.products)
    return C.q_value(Reaction(target, projectile, products), res.table(), allow_estimated=req.allow_estimated).to_dict()


@router.post("/physics/convert-energy", responses=ERRORS, summary="Lab ↔ centre-of-mass energy for a catalog reaction")
def convert_energy(req: EnergyConversionRequest, res: Resources = Depends(get_resources)) -> dict:
    cr = res.reaction(req.reaction_id)
    rx = cr.reaction
    if rx.projectile.is_photon:
        raise UnsupportedCalculationError("Energy conversion is defined here for massive projectiles only")
    table = res.table()
    m1, m2 = C.nuclear_mass_mev(rx.projectile, table), C.nuclear_mass_mev(rx.target, table)
    if req.frame == "lab":
        e_lab, e_cm = req.energy_keV, C.cm_energy_from_lab(req.energy_keV / 1000.0, m1, m2) * 1000.0
    else:
        e_cm, e_lab = req.energy_keV, C.lab_energy_from_cm(req.energy_keV / 1000.0, m1, m2) * 1000.0
    return {
        "reaction_id": cr.id,
        "notation": rx.notation(),
        "E_lab_keV": e_lab,
        "E_cm_keV": e_cm,
        "note": f"Lab energy of the {rx.projectile.symbol} projectile with the {rx.target.nuclide_notation} target at rest; exact relativistic kinematics.",
    }
