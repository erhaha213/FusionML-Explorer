"""Pydantic response models for the service-level endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ComponentStatus(BaseModel):
    """Whether one data or model artifact needed by a feature is present on disk."""

    name: str = Field(description="Stable identifier of the component.")
    description: str
    path: str = Field(description="Expected location, relative to the project root when possible.")
    available: bool = Field(description="True only if the file or directory exists. Presence is not a validity check.")
    provided_by_stage: int = Field(description="Development stage that produces this artifact.")
    required_for: list[str] = Field(description="Features that cannot run without this component.")


class HealthResponse(BaseModel):
    status: Literal["ok"] = Field(description="'ok' means the API process is running and answering requests.")
    ready: bool = Field(description="True only when every component listed below is available.")
    app: str
    version: str
    python: str
    libraries: dict[str, str] = Field(description="Installed versions of the scientific and web libraries.")
    components: list[ComponentStatus]
    missing: list[str] = Field(description="Names of unavailable components.")


class ServiceInfo(BaseModel):
    """Returned at ``/`` when no frontend is installed, and at ``/api`` always."""

    app: str
    version: str
    description: str
    docs_url: str
    health_url: str
    frontend_available: bool


# ---------------------------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------------------------

def _token():
    return Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9αγ³\-]+$", description="Particle code (n, p, d, t, h, a, g) or nuclide label (e.g. 'He-4', '11B').")


class ErrorDetail(BaseModel):
    type: str = Field(description="Error class, e.g. NuclideNotFoundError, ConservationError, ModelUnavailableError.")
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


# ---------------------------------------------------------------------------------------------
# Catalogs
# ---------------------------------------------------------------------------------------------


class ElementInfo(BaseModel):
    Z: int
    symbol: str
    name: str
    isotopes_with_mass: int = Field(description="Number of isotopes with an AME2020 mass (measured or estimated).")


class NuclideInfo(BaseModel):
    label: str
    notation: str
    element_name: str
    symbol: str
    Z: int
    A: int
    N: int
    composition: dict[str, int]
    atomic_mass_u: float
    atomic_mass_uncertainty_u: float
    mass_excess_keV: float
    mass_excess_uncertainty_keV: float
    estimated: bool = Field(description="True if AME2020 gives only an estimate from systematics ('#'), not a measurement.")
    data_quality: str
    mass_source: str
    reference_url: str


class NuclideDetail(NuclideInfo):
    binding_energy_MeV: float | None
    binding_energy_per_nucleon_MeV: float | None
    unbound_to_emission_of: list[str] = Field(description="Particle codes this nucleus can emit spontaneously (negative separation energy).")
    particle: str | None = Field(description="Particle code if this nuclide is also a catalog particle (e.g. He-4 → a).")


class ParticleInfo(BaseModel):
    code: str
    name: str
    symbol: str
    category: str
    Z: int
    A: int
    nuclide: str | None
    aliases: list[str]
    visual: dict
    illustrative_only: bool
    rest_mass_MeV: float | None = Field(description="Nuclear rest energy from AME2020 (0 for the photon).")


class ReactionSummary(BaseModel):
    id: str
    short_label: str
    notation: str
    equation: str
    target: str
    projectile: str
    products: list[str]
    q_value_MeV: float
    ml_supported: bool
    unsupported_reason: str | None
    training_window_keV: list[float] | None = Field(description="ML training window [10 keV, lowest breakup threshold] (ML reactions only).")
    data_available: dict | None = Field(description="Experimental training points and experiments (ML reactions with a built dataset).")
    evaluated_reference: dict | None
    references: list[str]


# ---------------------------------------------------------------------------------------------
# Physics
# ---------------------------------------------------------------------------------------------


class ReactionRequest(BaseModel):
    target: str = _token()
    projectile: str = _token()
    products: list[str] | None = Field(default=None, min_length=1, max_length=6, description="Optional final state. If omitted, possible two-body channels are listed.")
    e_cm_keV: float = Field(default=0.0, ge=0.0, le=1.0e5, description="Centre-of-mass kinetic energy used for the two-body energy split (default 0).")
    allow_estimated: bool = Field(default=True, description="Allow AME2020 estimated ('#') masses; results are flagged when used.")

    model_config = {"json_schema_extra": {"examples": [{"target": "H-3", "projectile": "d", "products": ["n", "He-4"]}]}}


class QValueRequest(BaseModel):
    target: str = _token()
    projectile: str = _token()
    products: list[str] = Field(min_length=1, max_length=6)
    allow_estimated: bool = True

    model_config = {"json_schema_extra": {"examples": [{"target": "B-11", "projectile": "p", "products": ["a", "a", "a"]}]}}


class EnergyConversionRequest(BaseModel):
    reaction_id: str = Field(min_length=1, max_length=16)
    energy_keV: float = Field(gt=0, le=1.0e5)
    frame: Literal["lab", "cm"] = "lab"


# ---------------------------------------------------------------------------------------------
# Machine learning
# ---------------------------------------------------------------------------------------------


class PredictRequest(BaseModel):
    reaction_id: str = Field(min_length=1, max_length=16, description="Catalog reaction id, e.g. 'dt', 'dd_n', 'dd_p', 'd3he'.")
    energy_keV: float = Field(gt=0, le=1.0e5, description="Energy in keV, in the frame given by 'frame'.")
    frame: Literal["cm", "lab"] = Field(default="cm", description="'cm' = centre-of-mass; 'lab' = deuteron kinetic energy with the target at rest.")

    model_config = {"json_schema_extra": {"examples": [{"reaction_id": "dt", "energy_keV": 64.8, "frame": "cm"}]}}


class PredictResponse(BaseModel):
    reaction_id: str
    status: Literal["ok", "sparse_data", "out_of_domain", "unsupported_reaction"]
    reasons: list[str]
    notation: str | None = None
    input: dict | None = None
    E_cm_keV: float | None = None
    E_lab_keV: float | None = None
    lab_frame_note: str | None = None
    prediction: dict | None = Field(description="log10_S_keVb, S_keVb, S_MeVb, sigma_b; null when the input is outside the validity domain.")
    uncertainty: dict | None = Field(description="Validated conformal intervals, or the reason none is shown.")
    domain: dict | None = None
    model: dict | None = None
    disclaimer: str | None = None


class PlotDataRequest(BaseModel):
    reaction_id: str = Field(min_length=1, max_length=16)
    quantity: Literal["S", "sigma"] = Field(default="S", description="'S' = astrophysical S-factor (keV·b); 'sigma' = cross-section (b).")
    include_experimental: bool = True
    include_endf: bool = True
    include_ml: bool = True
    include_outside_window: bool = Field(default=True, description="Include experimental points outside the ML training window (flagged).")
    n_points: int = Field(default=200, ge=10, le=1000)
