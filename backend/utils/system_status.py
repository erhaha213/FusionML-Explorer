"""Inspect which data and model artifacts are present, for the health endpoint.

This module only reports what exists on disk. It never fills in a missing artifact and never
claims that a present file is scientifically valid. Validation belongs to the pipelines that
create each file.
"""

from __future__ import annotations

import platform
from importlib import metadata
from pathlib import Path

from backend.api.schemas import ComponentStatus
from backend.settings import Settings

_LIBRARIES = ("fastapi", "pydantic", "numpy", "pandas", "scipy", "scikit-learn", "joblib")


def library_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for name in _LIBRARIES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def python_version() -> str:
    return platform.python_version()


def _exists(path: Path) -> bool:
    if path.is_dir():
        return any(path.iterdir())
    return path.is_file()


def component_statuses(settings: Settings) -> list[ComponentStatus]:
    specs = [
        ("ame2020_mass_table", "AME2020 atomic mass table (mass_1.mas20.txt)", settings.ame2020_mass_table, 4,
         ["nuclide catalog", "Q-value calculation", "reaction kinematics"]),
        ("exfor_tables", "EXFOR experimental cross-section tables (IAEA-NDS exfortables_py, pinned commit)",
         settings.exfor_tables_dir, 5, ["ML training data", "experimental points on graphs"]),
        ("endf_deuteron_sublibrary", "ENDF/B-VIII.0 incident-deuteron evaluated data", settings.endf_deuteron_dir, 5,
         ["evaluated reference curves on graphs"]),
        ("processed_dataset", "Quality-checked S-factor training table", settings.processed_dataset, 5,
         ["model training", "data availability endpoint"]),
        ("trained_model", "S-factor regression model", settings.model_file, 6, ["ML predictions"]),
        ("frontend", "Static web interface (index.html)", settings.frontend_index, 8, ["browser user interface"]),
    ]
    return [
        ComponentStatus(
            name=name,
            description=description,
            path=settings.display_path(path),
            available=_exists(path),
            provided_by_stage=stage,
            required_for=required_for,
        )
        for name, description, path, stage, required_for in specs
    ]
