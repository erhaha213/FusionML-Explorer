"""Particle and reaction catalogs: consistency, scope and reference integrity."""

from __future__ import annotations

import re

import pytest

from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog, check_conservation
from backend.settings import PROJECT_ROOT

CORE_ML_REACTIONS = {"dt", "dd_n", "dd_p", "d3he"}


def test_particle_catalog(particles: ParticleCatalog) -> None:
    codes = [p.code for p in particles]
    assert codes == ["g", "n", "p", "d", "t", "h", "a"]
    assert particles.get("alpha").code == "a"
    assert particles.get("γ").A == 0
    assert all(p.to_dict()["illustrative_only"] for p in particles)
    with pytest.raises(KeyError):
        particles.get("muon")


def test_ml_scope_is_the_approved_core_four(reactions: ReactionCatalog) -> None:
    assert {r.id for r in reactions.ml_supported()} == CORE_ML_REACTIONS


@pytest.mark.parametrize(
    ("reaction_id", "notation"),
    [
        ("dt", "³H(d,n)⁴He"),
        ("dd_n", "²H(d,n)³He"),
        ("dd_p", "²H(d,p)³H"),
        ("d3he", "³He(d,p)⁴He"),
        ("tt", "³H(t,2n)⁴He"),
        ("p11b", "¹¹B(p,2α)⁴He"),
        ("p7li", "⁷Li(p,α)⁴He"),
    ],
)
def test_generated_notation(reactions: ReactionCatalog, reaction_id: str, notation: str) -> None:
    assert reactions.get(reaction_id).reaction.notation() == notation


def test_every_catalog_reaction_conserves_charge_and_nucleons(reactions: ReactionCatalog) -> None:
    for entry in reactions:
        r = entry.reaction
        assert check_conservation(r.reactants, r.products)["conserved"], entry.id


def test_ml_reactions_name_their_data(reactions: ReactionCatalog) -> None:
    for entry in reactions.ml_supported():
        ref = entry.evaluated_reference
        assert ref["library"] == "ENDF/B-VIII.0" and ref["mf"] == 3 and ref["mt"] in (50, 600)
        assert entry.exfor_tables and all(t["path"].endswith("/xs") for t in entry.exfor_tables)
    for entry in reactions:
        if not entry.ml_supported:
            assert entry.unsupported_reason


def test_reference_keys_resolve_to_references_doc(reactions: ReactionCatalog) -> None:
    doc = (PROJECT_ROOT / "docs" / "REFERENCES.md").read_text(encoding="utf-8")
    for entry in reactions:
        for key in entry.references:
            author = key.split(" &")[0].split(" et al.")[0].strip()
            year = re.search(r"\d{4}", key).group(0)
            assert f"**{author}" in doc and f"({year})" in doc, f"{entry.id}: {key!r} not found in REFERENCES.md"
