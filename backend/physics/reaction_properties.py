"""Particles, reaction species, conservation checks, reaction notation and the curated catalogs.

Reaction notation is always generated from the species (target, projectile, products), for
example ``³H(d,n)⁴He``, so that the displayed notation cannot disagree with the physics.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from backend.errors import ConservationError, UnsupportedCalculationError
from backend.physics.nuclear_properties import ELEMENT_SYMBOLS, parse_nuclide_label, superscript

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalog"


@dataclass(frozen=True)
class Particle:
    code: str
    name: str
    symbol: str
    category: str
    Z: int
    A: int
    nuclide: str | None
    aliases: tuple[str, ...] = ()
    visual: dict = field(default_factory=dict, compare=False, hash=False)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "symbol": self.symbol,
            "category": self.category,
            "Z": self.Z,
            "A": self.A,
            "nuclide": self.nuclide,
            "aliases": list(self.aliases),
            "visual": dict(self.visual),
            "illustrative_only": True,
        }


class ParticleCatalog:
    def __init__(self, particles: list[Particle]):
        self._particles = particles
        self._index: dict[str, Particle] = {}
        for p in particles:
            for key in (p.code, *p.aliases):
                if key in self._index and self._index[key] is not p:
                    raise ValueError(f"Particle alias {key!r} is used twice")
                self._index[key] = p
        self._by_za = {(p.Z, p.A): p for p in particles}

    @classmethod
    def from_file(cls, path: Path) -> ParticleCatalog:
        raw = json.loads(path.read_text(encoding="utf-8"))
        particles = []
        for entry in raw["particles"]:
            p = Particle(
                code=entry["code"],
                name=entry["name"],
                symbol=entry["symbol"],
                category=entry["category"],
                Z=entry["Z"],
                A=entry["A"],
                nuclide=entry["nuclide"],
                aliases=tuple(entry.get("aliases", ())),
                visual=entry.get("visual", {}),
            )
            if p.nuclide is not None and parse_nuclide_label(p.nuclide) != (p.Z, p.A):
                raise ValueError(f"Particle {p.code!r}: nuclide {p.nuclide!r} does not match Z={p.Z}, A={p.A}")
            particles.append(p)
        return cls(particles)

    def __iter__(self):
        return iter(self._particles)

    def find(self, token: str) -> Particle | None:
        return self._index.get(token) or self._index.get(token.lower())

    def get(self, token: str) -> Particle:
        particle = self.find(token)
        if particle is None:
            raise KeyError(f"Unknown particle {token!r}. Known codes: {', '.join(p.code for p in self._particles)}")
        return particle

    def by_za(self, Z: int, A: int) -> Particle | None:
        return self._by_za.get((Z, A))


@dataclass(frozen=True)
class Species:
    """A reaction participant: a nucleus (Z, A ≥ 1), the free neutron, or a photon (A = 0)."""

    Z: int
    A: int
    particle: Particle | None = field(default=None, compare=False, hash=False)

    def __post_init__(self) -> None:
        photon = self.A == 0 and self.Z == 0
        nucleus_or_neutron = self.A >= 1 and 0 <= self.Z <= self.A
        if not (photon or nucleus_or_neutron):
            raise UnsupportedCalculationError(f"Not a valid species: Z={self.Z}, A={self.A}")

    @property
    def key(self) -> tuple[int, int]:
        return (self.Z, self.A)

    @property
    def is_photon(self) -> bool:
        return self.A == 0

    @property
    def symbol(self) -> str:
        """Short symbol used for projectiles and ejectiles: γ, n, p, d, t, ³He, α, or nuclide notation."""
        return self.particle.symbol if self.particle else self.nuclide_notation

    @property
    def nuclide_notation(self) -> str:
        """Notation used for targets and residual nuclei, e.g. '³H', '⁴He'; 'n' for the neutron, 'γ' for a photon."""
        if self.is_photon:
            return "γ"
        if self.key == (0, 1):
            return "n"
        return f"{superscript(self.A)}{ELEMENT_SYMBOLS[self.Z]}"

    @property
    def label(self) -> str:
        if self.is_photon:
            return "g"
        if self.key == (0, 1):
            return "n"
        return f"{ELEMENT_SYMBOLS[self.Z]}-{self.A}"


def resolve_species(token: str, particles: ParticleCatalog) -> Species:
    """Turn a particle code/alias ('d', 'alpha', 'g') or a nuclide label ('He-4') into a :class:`Species`."""
    particle = particles.find(token)
    if particle is not None:
        return Species(particle.Z, particle.A, particle)
    try:
        Z, A = parse_nuclide_label(token)
    except ValueError as exc:
        raise UnsupportedCalculationError(str(exc)) from None
    return Species(Z, A, particles.by_za(Z, A))


def check_conservation(reactants: tuple[Species, ...], products: tuple[Species, ...]) -> dict:
    dz = sum(s.Z for s in products) - sum(s.Z for s in reactants)
    da = sum(s.A for s in products) - sum(s.A for s in reactants)
    return {"delta_Z": dz, "delta_A": da, "charge_conserved": dz == 0, "nucleon_number_conserved": da == 0, "conserved": dz == 0 and da == 0}


@dataclass(frozen=True)
class Reaction:
    """target + projectile → products, validated for charge and nucleon-number conservation."""

    target: Species
    projectile: Species
    products: tuple[Species, ...]

    def __post_init__(self) -> None:
        if self.target.A < 1:
            raise UnsupportedCalculationError("The target must be a nucleus or a neutron, not a photon")
        if not self.products:
            raise UnsupportedCalculationError("A reaction needs at least one product")
        balance = check_conservation(self.reactants, self.products)
        if not balance["conserved"]:
            raise ConservationError(
                f"Reaction does not conserve charge and/or nucleon number "
                f"(ΔZ = {balance['delta_Z']:+d}, ΔA = {balance['delta_A']:+d}); it is not a valid nuclear reaction."
            )

    @property
    def reactants(self) -> tuple[Species, Species]:
        return (self.target, self.projectile)

    @property
    def residual(self) -> Species:
        massive = [s for s in self.products if not s.is_photon] or list(self.products)
        return max(massive, key=lambda s: (s.A, s.Z))

    @property
    def ejectiles(self) -> list[Species]:
        rest = list(self.products)
        rest.remove(self.residual)
        return rest

    def notation(self) -> str:
        """Standard compact notation, e.g. ³H(d,n)⁴He, ³H(t,2n)⁴He, ¹¹B(p,2α)⁴He."""
        counts = Counter(s.key for s in self.ejectiles)
        seen: list[tuple[int, int]] = []
        for s in self.ejectiles:
            if s.key not in seen:
                seen.append(s.key)
        symbols = {s.key: s.symbol for s in self.ejectiles}
        outgoing = "".join(f"{counts[k] if counts[k] > 1 else ''}{symbols[k]}" for k in seen) or "γ"
        return f"{self.target.nuclide_notation}({self.projectile.symbol},{outgoing}){self.residual.nuclide_notation}"

    def equation(self) -> str:
        left = " + ".join(s.nuclide_notation for s in (self.projectile, self.target))
        right = " + ".join(s.nuclide_notation for s in self.products)
        return f"{left} → {right}"


@dataclass(frozen=True)
class CatalogReaction:
    id: str
    short_label: str
    reaction: Reaction
    ml_supported: bool
    evaluated_reference: dict | None
    exfor_tables: tuple[dict, ...]
    references: tuple[str, ...]
    unsupported_reason: str | None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "short_label": self.short_label,
            "notation": self.reaction.notation(),
            "equation": self.reaction.equation(),
            "target": self.reaction.target.label,
            "projectile": self.reaction.projectile.label,
            "products": [s.label for s in self.reaction.products],
            "ml_supported": self.ml_supported,
            "unsupported_reason": self.unsupported_reason,
            "evaluated_reference": self.evaluated_reference,
            "references": list(self.references),
        }


class ReactionCatalog:
    def __init__(self, reactions: list[CatalogReaction], training_window_policy: dict):
        ids = [r.id for r in reactions]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate reaction ids in catalog")
        self._reactions = {r.id: r for r in reactions}
        self.training_window_policy = training_window_policy

    @classmethod
    def from_file(cls, path: Path, particles: ParticleCatalog) -> ReactionCatalog:
        raw = json.loads(path.read_text(encoding="utf-8"))
        reactions = []
        for entry in raw["reactions"]:
            reaction = Reaction(
                target=resolve_species(entry["target"], particles),
                projectile=resolve_species(entry["projectile"], particles),
                products=tuple(resolve_species(t, particles) for t in entry["products"]),
            )
            if entry["ml_supported"] and (not entry.get("evaluated_reference") or not entry.get("exfor_tables")):
                raise ValueError(f"ML reaction {entry['id']!r} needs evaluated_reference and exfor_tables")
            if not entry["ml_supported"] and not entry.get("unsupported_reason"):
                raise ValueError(f"Reaction {entry['id']!r} is not ML-supported but gives no unsupported_reason")
            reactions.append(
                CatalogReaction(
                    id=entry["id"],
                    short_label=entry["short_label"],
                    reaction=reaction,
                    ml_supported=entry["ml_supported"],
                    evaluated_reference=entry.get("evaluated_reference"),
                    exfor_tables=tuple(entry.get("exfor_tables", ())),
                    references=tuple(entry.get("references", ())),
                    unsupported_reason=entry.get("unsupported_reason"),
                )
            )
        return cls(reactions, raw["training_window_policy"])

    def __iter__(self):
        return iter(self._reactions.values())

    def get(self, reaction_id: str) -> CatalogReaction:
        try:
            return self._reactions[reaction_id]
        except KeyError:
            raise KeyError(f"Unknown reaction {reaction_id!r}. Known: {', '.join(self._reactions)}") from None

    def ml_supported(self) -> list[CatalogReaction]:
        return [r for r in self._reactions.values() if r.ml_supported]


@lru_cache(maxsize=1)
def default_particle_catalog() -> ParticleCatalog:
    return ParticleCatalog.from_file(CATALOG_DIR / "particles.json")


@lru_cache(maxsize=1)
def default_reaction_catalog() -> ReactionCatalog:
    return ReactionCatalog.from_file(CATALOG_DIR / "reactions.json", default_particle_catalog())
