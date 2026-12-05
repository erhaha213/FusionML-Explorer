"""Validated settings for the illustrative animation, and the scene description built from them.

Adapted from the project's first prototype (``Trial Fismod.py``): the same beam fields and limits.
The hard-coded element list is replaced by any nuclide in AME2020 plus the particle catalog.

Everything here is visual only. Beam "width", "intensity" and "speed" are drawing parameters with
no physical meaning, and no physical beam, apparatus or operating condition is described.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from backend.errors import CatalogLookupError, UnsupportedCalculationError
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog

HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"
ILLUSTRATIVE_NOTICE = "Illustrative animation: not to scale and not a physical simulation. Visual parameters have no physical meaning."

# Default nucleus colours by element (visual only), with a fallback for all other elements.
_DEFAULT_COLORS = {0: "#9AA5B1", 1: "#64B5F6", 2: "#FFD166", 3: "#EF476F", 4: "#06D6A0", 5: "#B388FF", 6: "#9B59B6", 7: "#4DD0E1", 8: "#26A69A"}
PROTON_COLOR, NEUTRON_COLOR = "#FF6B6B", "#9AA5B1"


class TargetSettings(BaseModel):
    nuclide: str = Field(default="H-3", min_length=1, max_length=12, description="AME2020 nuclide label, e.g. 'H-3', 'He-3', 'B-11'.")
    visual_radius: float = Field(default=1.0, ge=0.2, le=5.0, description="Drawing scale of the nucleus (no physical meaning).")
    color: str | None = Field(default=None, pattern=HEX_COLOR, description="Override colour; default depends on the element.")


class BeamSettings(BaseModel):
    particle: str = Field(default="d", min_length=1, max_length=8, description="Particle catalog code: g, n, p, d, t, h, a.")
    color: str = Field(default="#00E5FF", pattern=HEX_COLOR)
    width: float = Field(default=2.0, ge=0.1, le=10.0, description="Visual width of the drawn stream.")
    animation_speed: float = Field(default=1.0, ge=0.0, le=5.0)
    visual_intensity: float = Field(default=0.7, ge=0.0, le=1.0, description="Glow of the drawn stream.")
    direction: Literal["left", "right", "up", "down"] = "right"
    enabled: bool = True


class SimulationConfig(BaseModel):
    target: TargetSettings = TargetSettings()
    beam: BeamSettings = BeamSettings()
    brightness: float = Field(default=1.0, ge=0.2, le=2.0, description="Scene brightness multiplier.")
    display_mode: Literal["3d", "2d"] = "3d"
    animation_state: Literal["playing", "paused", "stopped"] = "stopped"
    show_labels: bool = True


def default_color(Z: int) -> str:
    return _DEFAULT_COLORS.get(Z, "#A0A0A0")


def build_scene(config: SimulationConfig, table: NuclideTable, particles: ParticleCatalog, reactions: ReactionCatalog) -> dict:
    """Resolve a configuration into what the frontend draws. Unknown nuclides or particles raise errors (404/422)."""
    try:
        nuclide = table.lookup(config.target.nuclide)
    except ValueError as exc:
        raise UnsupportedCalculationError(str(exc)) from None
    particle = particles.find(config.beam.particle)
    if particle is None:
        raise CatalogLookupError(f"Unknown particle {config.beam.particle!r}. Known codes: {', '.join(p.code for p in particles)}")

    matching = [
        cr for cr in reactions
        if cr.reaction.target.key == (nuclide.Z, nuclide.A) and cr.reaction.projectile.key == (particle.Z, particle.A)
    ]  # fmt: skip
    return {
        "illustrative": True,
        "notice": ILLUSTRATIVE_NOTICE,
        "target": {
            "label": nuclide.label,
            "notation": nuclide.notation,
            "element_name": nuclide.element_name,
            "Z": nuclide.Z,
            "N": nuclide.N,
            "A": nuclide.A,
            "nucleons": {"protons": nuclide.Z, "neutrons": nuclide.N, "proton_color": PROTON_COLOR, "neutron_color": NEUTRON_COLOR},
            "visual_radius": config.target.visual_radius,
            "color": config.target.color or default_color(nuclide.Z),
        },
        "beam": {
            **config.beam.model_dump(),
            "particle": {"code": particle.code, "name": particle.name, "symbol": particle.symbol, "Z": particle.Z, "A": particle.A, "category": particle.category},
        },
        "brightness": config.brightness,
        "display_mode": config.display_mode,
        "animation_state": config.animation_state,
        "show_labels": config.show_labels,
        "catalog_reactions": [{"id": cr.id, "notation": cr.reaction.notation(), "ml_supported": cr.ml_supported} for cr in matching],
    }
