"""Shared fixtures. Each test app gets its own empty directories so tests never depend on local data."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog, default_particle_catalog, default_reaction_catalog
from backend.settings import PROJECT_ROOT, Settings

FIXTURES = Path(__file__).parent / "fixtures"
AME_FIXTURE = FIXTURES / "ame2020_A_le_12.txt"
FULL_AME = PROJECT_ROOT / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"


@pytest.fixture(scope="session")
def light_table() -> NuclideTable:
    """AME2020 rows with A ≤ 12 (committed fixture)."""
    return NuclideTable.from_file(AME_FIXTURE)


@pytest.fixture(scope="session")
def full_table() -> NuclideTable:
    """The complete AME2020 table; tests using it are skipped until it has been fetched."""
    if not FULL_AME.is_file():
        pytest.skip("full AME2020 table not fetched (python scripts/fetch_data.py ame2020)")
    return NuclideTable.from_file(FULL_AME)


@pytest.fixture(scope="session")
def particles() -> ParticleCatalog:
    return default_particle_catalog()


@pytest.fixture(scope="session")
def reactions() -> ReactionCatalog:
    return default_reaction_catalog()


@pytest.fixture
def isolated_settings(tmp_path: Path) -> Settings:
    for sub in ("data", "models", "frontend"):
        (tmp_path / sub).mkdir()
    return Settings(
        project_root=PROJECT_ROOT,
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        frontend_dir=tmp_path / "frontend",
    )


@pytest.fixture
def client(isolated_settings: Settings) -> TestClient:
    return TestClient(create_app(isolated_settings))
