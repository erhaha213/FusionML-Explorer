"""Application settings and the canonical locations of every data and model artifact.

Paths default to folders inside the project and can be overridden with environment variables:

- ``FUSIONML_DATA_DIR``: root of ``raw/``, ``processed/`` and ``metadata/`` (default ``<project>/data``)
- ``FUSIONML_MODELS_DIR``: trained model artifacts (default ``<project>/models``)
- ``FUSIONML_FRONTEND_DIR``: static frontend served at ``/`` (default ``<project>/frontend``)
- ``FUSIONML_LOG_LEVEL``: ``DEBUG``, ``INFO`` (default), ``WARNING`` or ``ERROR``
- ``FUSIONML_CORS_ORIGINS``: comma-separated origins allowed to call the API from another
  origin, for example a separate frontend dev server. Empty by default, because the frontend
  is served from the same origin as the API.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration. Build it with :meth:`from_environment` in production."""

    project_root: Path
    data_dir: Path
    models_dir: Path
    frontend_dir: Path
    log_level: str = "INFO"
    cors_origins: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.log_level not in _LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_LOG_LEVELS)}, got {self.log_level!r}")

    @classmethod
    def from_environment(cls) -> Settings:
        env = os.environ
        origins = tuple(o.strip() for o in env.get("FUSIONML_CORS_ORIGINS", "").split(",") if o.strip())
        return cls(
            project_root=PROJECT_ROOT,
            data_dir=Path(env.get("FUSIONML_DATA_DIR", PROJECT_ROOT / "data")),
            models_dir=Path(env.get("FUSIONML_MODELS_DIR", PROJECT_ROOT / "models")),
            frontend_dir=Path(env.get("FUSIONML_FRONTEND_DIR", PROJECT_ROOT / "frontend")),
            log_level=env.get("FUSIONML_LOG_LEVEL", "INFO").upper(),
            cors_origins=origins,
        )

    # Artifact locations. Later stages read and write exactly these paths.
    @property
    def ame2020_mass_table(self) -> Path:
        """AME2020 ``mass_1.mas20.txt`` (Stage 4)."""
        return self.data_dir / "raw" / "ame2020" / "mass_1.mas20.txt"

    @property
    def exfor_tables_dir(self) -> Path:
        """Pinned sparse checkout of IAEA-NDS ``exfortables_py`` (Stage 5)."""
        return self.data_dir / "raw" / "exfortables_py"

    @property
    def endf_deuteron_dir(self) -> Path:
        """ENDF/B-VIII.0 incident-deuteron sublibrary (Stage 5)."""
        return self.data_dir / "raw" / "endf-b-viii.0" / "deuterons"

    @property
    def processed_dataset(self) -> Path:
        """Quality-checked S-factor training table (Stage 5)."""
        return self.data_dir / "processed" / "sfactor_dataset.csv"

    @property
    def model_file(self) -> Path:
        """Trained S-factor regression model (Stage 6)."""
        return self.models_dir / "sfactor_model.joblib"

    @property
    def frontend_index(self) -> Path:
        return self.frontend_dir / "index.html"

    def display_path(self, path: Path) -> str:
        """Path relative to the project root when possible, so API responses don't expose machine-specific paths."""
        try:
            return path.resolve().relative_to(self.project_root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()
