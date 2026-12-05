"""Domain exceptions.

Every refusal in the physics, data and ML layers raises one of these, with a message that says
what is missing and why no value is returned. The API layer (Stage 7) maps them to HTTP errors.
"""

from __future__ import annotations


class FusionMLError(Exception):
    """Base class for all application errors."""


class DataUnavailableError(FusionMLError):
    """A required data file has not been downloaded or built yet."""


class DataIntegrityError(FusionMLError):
    """A data file exists but does not match its expected checksum or format."""


class CatalogLookupError(FusionMLError, LookupError):
    """Unknown reaction id or particle code."""


class NuclideNotFoundError(FusionMLError, LookupError):
    """The requested nuclide has no mass in AME2020, so nothing can be calculated for it."""


class ConservationError(FusionMLError, ValueError):
    """A proposed reaction does not conserve charge (Z) or nucleon number (A)."""


class UnsupportedCalculationError(FusionMLError, ValueError):
    """The calculation is not defined or not supported for these inputs."""


class ModelUnavailableError(FusionMLError):
    """No trained model is installed, or the saved model cannot be used."""
