"""Load the processed S-factor dataset (Stage 5) into model-ready arrays."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.errors import DataUnavailableError
from backend.ml.feature_engineering import ReactionDescriptor, build_features
from backend.settings import Settings

LN10 = math.log(10.0)


@dataclass(frozen=True)
class TrainingData:
    frame: pd.DataFrame  # training rows of sfactor_dataset.csv, index reset
    X: pd.DataFrame
    y: np.ndarray  # log10 S [keV·b]
    log_unc: np.ndarray  # 1σ uncertainty of y (dex); NaN where the experiment gives none
    groups: np.ndarray  # EXFOR entry
    folds: np.ndarray  # outer CV fold (0..4) assigned in Stage 5
    reaction_ids: np.ndarray
    dataset_sha256: str


def load_training_data(settings: Settings, descriptors: dict[str, ReactionDescriptor]) -> TrainingData:
    path = settings.processed_dataset
    if not path.is_file():
        raise DataUnavailableError(f"{path} not found. Run: python scripts/build_dataset.py")
    raw = path.read_bytes()
    frame = pd.read_csv(path)
    frame = frame[frame["use_for_training"]].reset_index(drop=True)
    if frame["fold"].isna().any():
        raise DataUnavailableError("Training rows without a CV fold; rebuild the dataset")
    unknown = set(frame["reaction_id"]) - set(descriptors)
    if unknown:
        raise DataUnavailableError(f"Dataset contains reactions without descriptors: {sorted(unknown)}")
    log_unc = (frame["dS_keVb"] / frame["S_keVb"] / LN10).to_numpy(dtype=float)
    return TrainingData(
        frame=frame,
        X=build_features(frame["reaction_id"], frame["E_cm_keV"], descriptors),
        y=frame["log10_S_keVb"].to_numpy(dtype=float),
        log_unc=np.where(np.isfinite(log_unc) & (log_unc > 0), log_unc, np.nan),
        groups=frame["exfor_entry"].to_numpy(),
        folds=frame["fold"].astype(int).to_numpy(),
        reaction_ids=frame["reaction_id"].to_numpy(),
        dataset_sha256=hashlib.sha256(raw).hexdigest(),
    )
