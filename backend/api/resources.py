"""Lazily loaded, cached resources shared by the API routes.

Each file-backed resource is reloaded when its modification time changes, so a rebuilt dataset or a
retrained model is picked up without restarting the server. A missing file raises
DataUnavailableError or ModelUnavailableError (HTTP 503). A file that is present but unreadable,
or lacks the columns the API uses, raises DataIntegrityError (HTTP 500) naming the file and the
command that rebuilds it. Nothing is substituted.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import Request

from backend.errors import CatalogLookupError, DataIntegrityError, DataUnavailableError, ModelUnavailableError
from backend.ml.inference import SFactorPredictor
from backend.ml.model_registry import load_bundle
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import CatalogReaction, ParticleCatalog, ReactionCatalog, default_particle_catalog, default_reaction_catalog
from backend.settings import Settings


# Columns of the processed files that the API reads.
DATASET_COLUMNS = frozenset({
    "reaction_id", "exfor_entry", "exfor_entry_id", "first_author", "year", "reference", "quantity",
    "E_cm_keV", "dE_cm_keV", "sigma_b", "dsigma_b", "S_keVb", "dS_keVb", "in_training_window",
})  # fmt: skip
ENDF_CURVE_COLUMNS = frozenset({"reaction_id", "E_cm_keV", "sigma_b", "S_keVb", "point_type", "mat", "mt"})
BUILD = "python scripts/build_dataset.py"


def read_csv_checked(path: Path, required: frozenset[str], command: str) -> pd.DataFrame:
    try:
        frame = pd.read_csv(path)
    except ValueError as exc:  # pandas' ParserError, EmptyDataError and UnicodeDecodeError are ValueErrors
        raise DataIntegrityError(f"{path.name} is not a readable CSV file ({type(exc).__name__}). Rebuild it with: {command}") from None
    missing = required - set(frame.columns)
    if missing:
        raise DataIntegrityError(f"{path.name} lacks the columns {sorted(missing)}. Rebuild it with: {command}")
    return frame


def read_json_checked(path: Path, command: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        raise DataIntegrityError(f"{path.name} is not valid JSON ({type(exc).__name__}). Regenerate it with: {command}") from None


class Resources:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _cached(self, key: str, path: Path, loader: Callable[[], Any], missing: Callable[[], Exception]) -> Any:
        if not path.exists():
            raise missing()
        mtime = path.stat().st_mtime
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] == mtime:
                return hit[1]
        value = loader()
        with self._lock:
            self._cache[key] = (mtime, value)
        return value

    def _data_missing(self, path: Path, command: str) -> Callable[[], Exception]:
        return lambda: DataUnavailableError(f"{self.settings.display_path(path)} is not available. Run: {command}")

    # --- physics and catalogs ---------------------------------------------------------------

    def table(self) -> NuclideTable:
        p = self.settings.ame2020_mass_table
        return self._cached("ame", p, lambda: NuclideTable.from_file(p), self._data_missing(p, "python scripts/fetch_data.py ame2020"))

    @staticmethod
    def particles() -> ParticleCatalog:
        return default_particle_catalog()

    @staticmethod
    def reactions() -> ReactionCatalog:
        return default_reaction_catalog()

    def reaction(self, reaction_id: str) -> CatalogReaction:
        try:
            return self.reactions().get(reaction_id)
        except KeyError as exc:
            raise CatalogLookupError(exc.args[0]) from None

    # --- processed data ---------------------------------------------------------------------

    def dataset(self) -> pd.DataFrame:
        p = self.settings.processed_dataset
        return self._cached("dataset", p, lambda: read_csv_checked(p, DATASET_COLUMNS, BUILD), self._data_missing(p, BUILD))

    def endf_curves(self) -> pd.DataFrame:
        p = self.settings.data_dir / "processed" / "endf_reference_curves.csv"
        return self._cached("endf", p, lambda: read_csv_checked(p, ENDF_CURVE_COLUMNS, BUILD), self._data_missing(p, BUILD))

    def dataset_summary(self) -> dict:
        p = self.settings.data_dir / "processed" / "dataset_summary.json"
        return self._cached("summary", p, lambda: read_json_checked(p, BUILD), self._data_missing(p, BUILD))

    def sources_manifest(self) -> dict:
        p = self.settings.data_dir / "metadata" / "sources.json"
        return self._cached("sources", p, lambda: read_json_checked(p, "python scripts/fetch_data.py"), self._data_missing(p, "python scripts/fetch_data.py"))

    # --- model --------------------------------------------------------------------------------

    def predictor(self) -> SFactorPredictor:
        p = self.settings.model_file
        missing = lambda: ModelUnavailableError(f"No trained model at {self.settings.display_path(p)}. Train it with: python scripts/train.py")  # noqa: E731
        return self._cached("model", p, lambda: SFactorPredictor(load_bundle(self.settings)), missing)

    def evaluation_results(self) -> dict:
        p = self.settings.models_dir / "evaluation" / "results.json"
        return self._cached("evaluation", p, lambda: read_json_checked(p, "python scripts/train.py"), self._data_missing(p, "python scripts/train.py"))


def get_resources(request: Request) -> Resources:
    return request.app.state.resources
