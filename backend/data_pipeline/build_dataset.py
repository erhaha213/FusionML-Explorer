"""Build the quality-checked S-factor dataset from EXFOR, with ENDF/B-VIII.0 reference curves.

Inputs (``data/raw``, see ``scripts/fetch_data.py``): AME2020, the pinned ``exfortables_py``
tables and the ENDF/B-VIII.0 deuteron sublibrary.

Outputs (``data/processed``):

- ``sfactor_dataset.csv``: one row per accepted experimental point, with E_cm, σ, S, provenance,
  training-window flag and CV fold.
- ``qa_log.csv``: one row per EXFOR table, with status, the rule or decision behind it, point
  counts and the ENDF consistency diagnostic.
- ``endf_reference_curves.csv``: evaluated σ(E) and S(E) for graphs (evaluated data, never
  training data).
- ``splits.csv``: grouped cross-validation folds (one row per EXFOR entry).
- ``dataset_summary.json``: versions, counts, exclusions and split details.

Units: E_cm in keV, σ in b, S in keV·b, with S = σ·E·exp(√(E_G/E)).
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from backend.data_pipeline.endf import EndfCrossSection, parse_endf_file
from backend.data_pipeline.exfor_tables import ExforTable, parse_exfor_table
from backend.data_pipeline.qa import EXFOR_PARTICLE_CODE, QaDecisions, classify_table
from backend.errors import DataUnavailableError
from backend.physics.calculations import cm_energy_from_lab, gamow_energy_mev, lab_energy_from_cm, nuclear_mass_mev, training_energy_window
from backend.physics.nuclear_properties import NuclideTable, load_nuclide_table
from backend.physics.reaction_properties import CatalogReaction, ParticleCatalog, ReactionCatalog, default_particle_catalog, default_reaction_catalog, resolve_species
from backend.settings import Settings
from backend.utils.logging_config import get_logger

log = get_logger("dataset")

PIPELINE_VERSION = "1.0"
N_FOLDS = 5
INVERSE_DT_FOLDER = "t/H-2/t-n/xs"  # added after the Stage 1 probe; excluded from the probe-reproduction counts


@dataclass
class _Point:
    row: int
    E_reported_MeV: float
    dE_reported_MeV: float
    E_cm_keV: float
    dE_cm_keV: float
    sigma_b: float
    dsigma_b: float
    S_keVb: float
    dS_keVb: float
    duplicate_of: str | None = None


@dataclass
class _Table:
    reaction_id: str
    folder: str
    table: ExforTable
    projectile: str
    target: str
    quantity: str | None
    status: str = "included"
    rule: str | None = None
    reason: str | None = None
    decision_note: str | None = None
    n_missing: int = 0
    n_nonpositive: int = 0
    points: list[_Point] = field(default_factory=list)
    endf_median_dex: float | None = None
    endf_n_compared: int = 0
    endf_flag: bool = False  # deviates from ENDF/B-VIII.0 by more than the threshold
    reviewed: bool = False  # a curated decision exists for this table
    overlaps: list[str] = field(default_factory=list)
    overlap_unresolved: bool = False

    @property
    def review_needed(self) -> bool:
        return (self.endf_flag and not self.reviewed) or self.overlap_unresolved


def _require(path: Path, source_id: str) -> None:
    if not path.exists() or (path.is_dir() and not any(path.iterdir())):
        raise DataUnavailableError(f"{path} is missing. Run: python scripts/fetch_data.py {source_id}")


def _gamow_factor(e_keV: float, e_g_keV: float) -> float:
    return math.exp(math.sqrt(e_g_keV / e_keV))


def _convert(t: _Table, m1: float, m2: float, e_g_keV: float) -> None:
    """Fill t.points from the raw rows (rules P1, P2), converting to E_cm, σ and S."""
    lab = t.table.energy_frame == "lab"
    for i, (x, dx, y, dy) in enumerate(t.table.rows):
        if not (math.isfinite(x) and math.isfinite(y)) or x <= 0:
            t.n_missing += 1
            continue
        if y <= 0:
            t.n_nonpositive += 1
            continue
        if lab:
            e_cm = cm_energy_from_lab(x, m1, m2) * 1000.0
            de_cm = dx * m2 / math.sqrt((m1 + m2) ** 2 + 2 * m2 * x) * 1000.0 if dx > 0 else math.nan
        else:
            e_cm, de_cm = x * 1000.0, dx * 1000.0 if dx > 0 else math.nan
        g = _gamow_factor(e_cm, e_g_keV)
        rel = dy / y if math.isfinite(dy) and dy > 0 else math.nan
        if t.quantity == "SIG":
            sigma, s = y, y * e_cm * g
        else:  # SFC in b·eV → keV·b
            s = y / 1000.0
            sigma = s / e_cm / g
        if not (math.isfinite(sigma) and math.isfinite(s)) or sigma <= 0:
            t.n_missing += 1
            continue
        t.points.append(_Point(i, x, dx, e_cm, de_cm, sigma, sigma * rel, s, s * rel))


def _deduplicate(tables: list[_Table]) -> None:
    """Rule P3. Mutates point.duplicate_of; tables must already be in priority order."""
    sig_by_entry: dict[str, list[tuple[_Point, str]]] = defaultdict(list)
    for t in tables:
        if t.status == "included" and t.quantity == "SIG":
            sig_by_entry[t.table.entry].extend((p, t.table.entry_id) for p in t.points)
    for t in tables:
        if t.status != "included" or t.quantity != "SFC":
            continue
        for p in t.points:
            for q, qid in sig_by_entry.get(t.table.entry, []):
                if abs(p.E_cm_keV - q.E_cm_keV) <= 1e-3 * q.E_cm_keV and abs(math.log10(p.sigma_b / q.sigma_b)) < 0.02:
                    p.duplicate_of = f"same measurement given as cross-section in {qid}"
                    break
    # Exact repeats inside one EXFOR entry (e.g. two pointers of the same subentry). Across
    # entries, identical values can be coincidences of coarse rounding, so they are flagged by
    # _cross_entry_overlaps for a curated decision instead of being removed here.
    seen: dict[tuple[str, float, float], str] = {}
    for t in tables:
        if t.status != "included":
            continue
        for p in t.points:
            if p.duplicate_of:
                continue
            key = (t.table.entry, round(math.log10(p.E_cm_keV), 6), round(math.log10(p.sigma_b), 6))
            if key in seen and seen[key] != t.table.entry_id:
                p.duplicate_of = f"identical (E, σ) already in {seen[key]} (same EXFOR entry)"
            else:
                seen.setdefault(key, t.table.entry_id)


OVERLAP_E_REL, OVERLAP_SIGMA_REL, OVERLAP_MIN_POINTS = 0.01, 0.005, 2


def _cross_entry_overlaps(tables: list[_Table]) -> list[tuple[str, str, int]]:
    """Pairs of included tables from *different* EXFOR entries with at least OVERLAP_MIN_POINTS
    near-identical points (|ΔE|/E ≤ 1 % and |Δσ|/σ ≤ 0.5 %).

    Such pairs may be one measurement compiled twice, which would put copies of the same data in
    different cross-validation groups. They may also be coincidences of coarse rounding. Each
    pair is therefore flagged for a curated decision.
    """
    included = [t for t in tables if t.status == "included" and t.points]
    pairs = []
    for i, a in enumerate(included):
        ea = np.array([p.E_cm_keV for p in a.points if not p.duplicate_of])
        sa = np.array([p.sigma_b for p in a.points if not p.duplicate_of])
        for b in included[i + 1 :]:
            if a.table.entry == b.table.entry or not len(ea):
                continue
            matches = 0
            for p in b.points:
                if p.duplicate_of:
                    continue
                close = (np.abs(ea - p.E_cm_keV) <= OVERLAP_E_REL * p.E_cm_keV) & (np.abs(sa - p.sigma_b) <= OVERLAP_SIGMA_REL * p.sigma_b)
                matches += bool(close.any())
            if matches >= OVERLAP_MIN_POINTS:
                pairs.append((a.table.entry_id, b.table.entry_id, matches))
    return pairs


def _endf_sigma_at_cm(endf: EndfCrossSection, e_cm_keV: np.ndarray, m_d: float, m_target: float) -> np.ndarray:
    lab_eV = np.array([lab_energy_from_cm(e / 1000.0, m_d, m_target) * 1e6 for e in e_cm_keV])
    return endf(lab_eV)


def _endf_curve(cr: CatalogReaction, endf: EndfCrossSection, m_d: float, m_target: float, e_g_keV: float) -> pd.DataFrame:
    rows = []
    tab_cm = np.array([cm_energy_from_lab(e / 1e6, m_d, m_target) * 1000.0 for e in endf.energies_eV])
    lo = max(tab_cm[0], 1.0)
    grid = np.geomspace(lo, tab_cm[-1], 300)
    for kind, energies in (("tabulated", tab_cm[tab_cm >= lo]), ("interpolated", grid)):
        sig = _endf_sigma_at_cm(endf, energies, m_d, m_target)
        for e, s in zip(energies, sig, strict=True):
            if not math.isfinite(s) or s <= 0:
                continue
            rows.append({
                "reaction_id": cr.id,
                "E_cm_keV": e,
                "E_lab_deuteron_keV": lab_energy_from_cm(e / 1000.0, m_d, m_target) * 1000.0,
                "sigma_b": s,
                "S_keVb": s * e * _gamow_factor(e, e_g_keV),
                "point_type": kind,
                "library": "ENDF/B-VIII.0",
                "mat": endf.mat,
                "mt": endf.mt,
            })
    return pd.DataFrame(rows).sort_values(["point_type", "E_cm_keV"]).reset_index(drop=True)


SEED_SEARCH = 200


def _assign_folds(train: pd.DataFrame, reaction_ids: list[str]) -> tuple[dict[str, int], int, float]:
    """Grouped, reaction-stratified folds.

    Among seeds 0…SEED_SEARCH−1 whose folds each contain every reaction, pick the one with the most
    even fold sizes (smallest max/min ratio of points per fold; the lowest seed wins ties). Only
    group sizes and reaction labels are used, never target values, so this cannot leak information
    about the S-factors.
    """
    groups, labels = train["exfor_entry"].to_numpy(), train["reaction_id"].to_numpy()
    best: tuple[float, int, dict[str, int]] | None = None
    for seed in range(SEED_SEARCH):
        cv = StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=seed)
        fold_of: dict[str, int] = {}
        for fold, (_, test_idx) in enumerate(cv.split(np.zeros(len(train)), labels, groups)):
            for g in set(groups[test_idx]):
                fold_of[g] = fold
        assigned = train.assign(fold=train["exfor_entry"].map(fold_of))
        per_fold = assigned.groupby("fold")["reaction_id"].agg(set)
        if len(per_fold) != N_FOLDS or not all(set(reaction_ids) <= s for s in per_fold):
            continue
        sizes = assigned.groupby("fold").size()
        ratio = float(sizes.max() / sizes.min())
        if best is None or ratio < best[0]:
            best = (ratio, seed, fold_of)
    if best is None:
        raise RuntimeError(f"No seed below {SEED_SEARCH} gives every reaction in every fold")
    return best[2], best[1], best[0]


def _process_reaction(
    cr: CatalogReaction, settings: Settings, table: NuclideTable, particles: ParticleCatalog, decisions: QaDecisions, min_e_cm_keV: float
) -> tuple[list[_Table], dict, pd.DataFrame]:
    rx = cr.reaction
    window = training_energy_window(rx, table, particles, min_e_cm_keV)
    e_g_keV = gamow_energy_mev(rx.projectile, rx.target, table) * 1000.0
    ejectile = EXFOR_PARTICLE_CODE[rx.ejectiles[0].particle.code]
    m_d, m_target = nuclear_mass_mev(rx.projectile, table), nuclear_mass_mev(rx.target, table)
    ref = cr.evaluated_reference
    endf = parse_endf_file(settings.endf_deuteron_dir / ref["file"]).mf3(ref["mt"])

    tables: list[_Table] = []
    for spec in cr.exfor_tables:
        proj, targ = resolve_species(spec["projectile"], particles), resolve_species(spec["target"], particles)
        m1, m2 = nuclear_mass_mev(proj, table), nuclear_mass_mev(targ, table)
        folder = settings.exfor_tables_dir / spec["path"]
        _require(folder, "exfortables")
        process = f"{EXFOR_PARTICLE_CODE[proj.particle.code]},{ejectile}"
        for path in sorted(folder.glob("*.txt")):
            et = parse_exfor_table(path)
            verdict = classify_table(et, process, (targ.Z, targ.A))
            t = _Table(cr.id, spec["path"], et, spec["projectile"], spec["target"], verdict.quantity)
            if not verdict.accepted:
                t.status, t.rule, t.reason = "excluded", verdict.rule, verdict.reason
            else:
                _convert(t, m1, m2, e_g_keV)
            matched = decisions.for_table(et.entry_id)
            if matched:
                t.reviewed = True
                t.decision_note = " | ".join(f"{d.action}: {d.reason}" for d in matched)
                excl = [d for d in matched if d.action == "exclude"]
                if excl and t.status == "included":
                    t.status, t.rule, t.reason = "excluded", "T6", " ".join(d.reason for d in excl)
            tables.append(t)

    tables.sort(key=lambda t: (t.quantity != "SIG", t.table.entry_id, t.folder))
    _deduplicate(tables)
    by_id = {t.table.entry_id: t for t in tables}
    for a, b, n in _cross_entry_overlaps(tables):
        resolved = decisions.overlap_reviewed(a, b)
        for this, other in ((a, b), (b, a)):
            by_id[this].overlaps.append(f"{other} ({n} near-identical points)")
            by_id[this].overlap_unresolved |= not resolved

    lo, hi = window["min_E_cm_keV"], window["max_E_cm_keV"]
    for t in tables:
        pts = [p for p in t.points if not p.duplicate_of and lo <= p.E_cm_keV < hi]
        if not pts:
            continue
        e = np.array([p.E_cm_keV for p in pts])
        ref_sigma = _endf_sigma_at_cm(endf, e, m_d, m_target)
        ok = np.isfinite(ref_sigma) & (ref_sigma > 0)
        if ok.any():
            dex = np.log10(np.array([p.sigma_b for p in pts])[ok] / ref_sigma[ok])
            t.endf_median_dex, t.endf_n_compared = float(np.median(dex)), int(ok.sum())
            t.endf_flag = abs(t.endf_median_dex) > decisions.threshold_dex
    return tables, window, _endf_curve(cr, endf, m_d, m_target, e_g_keV)


@dataclass(frozen=True)
class DatasetBuild:
    summary: dict
    points: pd.DataFrame
    qa_log: pd.DataFrame
    splits: pd.DataFrame
    endf_curves: pd.DataFrame


def build_dataset(settings: Settings, *, decisions: QaDecisions | None = None, catalog: ReactionCatalog | None = None, write: bool = True) -> DatasetBuild:
    _require(settings.ame2020_mass_table, "ame2020")
    _require(settings.endf_deuteron_dir, "endf_b8_deuterons")
    _require(settings.exfor_tables_dir, "exfortables")
    table = load_nuclide_table(str(settings.ame2020_mass_table))
    particles = default_particle_catalog()
    catalog = catalog or default_reaction_catalog()
    decisions = decisions or QaDecisions.load()
    min_e = float(catalog.training_window_policy["min_E_cm_keV"])

    point_rows, table_rows, curves, windows = [], [], [], {}
    all_tables: list[_Table] = []
    for cr in catalog.ml_supported():
        tables, window, curve = _process_reaction(cr, settings, table, particles, decisions, min_e)
        windows[cr.id] = window
        curves.append(curve)
        all_tables.extend(tables)
        lo, hi = window["min_E_cm_keV"], window["max_E_cm_keV"]
        for t in tables:
            et = t.table
            in_window = [p for p in t.points if lo <= p.E_cm_keV < hi]
            used = [p for p in in_window if not p.duplicate_of] if t.status == "included" else []
            with_unc = [p for p in used if math.isfinite(p.dsigma_b)]
            table_rows.append({
                "reaction_id": cr.id,
                "folder": t.folder,
                "file": et.path.name,
                "exfor_entry_id": et.entry_id,
                "exfor_entry": et.entry,
                "first_author": et.first_author,
                "year": et.year,
                "reference": et.reference,
                "facility": et.facility,
                "reaction_code": et.reaction_code.raw,
                "quantity": t.quantity or (et.reaction_code.sf8 or et.reaction_code.sf9 or et.reaction_code.sf6),
                "data_unit": et.data_unit,
                "energy_frame": et.energy_frame,
                "inverse_kinematics": t.projectile != cr.reaction.projectile.particle.code,
                "status": t.status,
                "rule": t.rule,
                "reason": t.reason,
                "decision": t.decision_note,
                "n_rows": len(et.rows),
                "n_missing": t.n_missing,
                "n_nonpositive": t.n_nonpositive,
                "n_duplicates": sum(1 for p in t.points if p.duplicate_of),
                "n_valid": len(t.points),
                "n_in_window": len(in_window),
                "n_training": len(used),
                "fraction_with_uncertainty": len(with_unc) / len(used) if used else None,
                "endf_median_log10_ratio": t.endf_median_dex,
                "endf_n_compared": t.endf_n_compared,
                "endf_flag": t.endf_flag,
                "overlaps_with": "; ".join(t.overlaps),
                "reviewed": t.reviewed,
                "review_needed": t.review_needed,
                "exfor_url": et.nds_url,
            })
            if t.status != "included":
                continue
            for p in t.points:
                if p.duplicate_of:
                    continue
                inside = lo <= p.E_cm_keV < hi
                note = "" if inside else ("below the training window (electron-screening region)" if p.E_cm_keV < lo else "above the lowest breakup threshold")
                point_rows.append({
                    "reaction_id": cr.id,
                    "notation": cr.reaction.notation(),
                    "exfor_entry": et.entry,
                    "exfor_entry_id": et.entry_id,
                    "first_author": et.first_author,
                    "year": et.year,
                    "reference": et.reference,
                    "quantity": t.quantity,
                    "energy_frame": et.energy_frame,
                    "projectile": t.projectile,
                    "target": t.target,
                    "E_reported_MeV": p.E_reported_MeV,
                    "dE_reported_MeV": p.dE_reported_MeV,
                    "E_cm_keV": p.E_cm_keV,
                    "dE_cm_keV": p.dE_cm_keV,
                    "sigma_b": p.sigma_b,
                    "dsigma_b": p.dsigma_b,
                    "S_keVb": p.S_keVb,
                    "dS_keVb": p.dS_keVb,
                    "log10_S_keVb": math.log10(p.S_keVb),
                    "has_uncertainty": math.isfinite(p.dsigma_b),
                    "in_training_window": inside,
                    "use_for_training": inside,
                    "note": note,
                    "source_file": f"{t.folder}/{et.path.name}",
                })

    points = pd.DataFrame(point_rows)
    qa_log = pd.DataFrame(table_rows)
    train = points[points["use_for_training"]]
    fold_of, seed, balance = _assign_folds(train, [cr.id for cr in catalog.ml_supported()])
    points["fold"] = [fold_of[e] if use else pd.NA for e, use in zip(points["exfor_entry"], points["use_for_training"], strict=True)]
    points["fold"] = points["fold"].astype("Int64")
    splits = (
        points[points["use_for_training"]]
        .groupby("exfor_entry")
        .agg(fold=("fold", "first"), reactions=("reaction_id", lambda s: ";".join(sorted(set(s)))), n_training_points=("reaction_id", "size"))
        .reset_index()
        .sort_values(["fold", "exfor_entry"])
    )
    summary = _summary(settings, catalog, windows, points, qa_log, splits, seed, all_tables)
    summary["splits"]["fold_size_max_min_ratio"] = round(balance, 3)
    summary["splits"]["seed_selection"] = f"most even fold sizes among seeds 0–{SEED_SEARCH - 1} that put every reaction in every fold"
    summary["splits"]["points_per_fold_and_reaction"] = {
        str(k): v for k, v in points[points["use_for_training"]].groupby(["fold", "reaction_id"]).size().unstack(fill_value=0).to_dict(orient="index").items()
    }

    endf_curves = pd.concat(curves, ignore_index=True)
    if write:
        out = settings.data_dir / "processed"
        out.mkdir(parents=True, exist_ok=True)
        points.to_csv(settings.processed_dataset, index=False, float_format="%.10g")
        qa_log.to_csv(out / "qa_log.csv", index=False, float_format="%.6g")
        endf_curves.to_csv(out / "endf_reference_curves.csv", index=False, float_format="%.10g")
        splits.to_csv(out / "splits.csv", index=False)
        (out / "dataset_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        log.info("Wrote %d points (%d for training) to %s", len(points), int(points["use_for_training"].sum()), settings.display_path(out))
    return DatasetBuild(summary, points, qa_log, splits, endf_curves)


def _summary(settings: Settings, catalog: ReactionCatalog, windows: dict, points: pd.DataFrame, qa_log: pd.DataFrame, splits: pd.DataFrame, seed: int, all_tables: list[_Table]) -> dict:
    manifest_file = settings.data_dir / "metadata" / "sources.json"
    sources = json.loads(manifest_file.read_text(encoding="utf-8"))["sources"] if manifest_file.is_file() else []
    per_reaction = {}
    for cr in catalog.ml_supported():
        q = qa_log[qa_log["reaction_id"] == cr.id]
        p = points[points["reaction_id"] == cr.id]
        tr = p[p["use_for_training"]]
        per_reaction[cr.id] = {
            "notation": cr.reaction.notation(),
            "training_window_keV": [windows[cr.id]["min_E_cm_keV"], windows[cr.id]["max_E_cm_keV"]],
            "window_upper_edge_channel": windows[cr.id]["limiting_channel"],
            "tables_total": len(q),
            "tables_included": int((q["status"] == "included").sum()),
            "tables_excluded_by_rule": {k: int(v) for k, v in Counter(q.loc[q["status"] == "excluded", "rule"]).items()},
            "points_valid": len(p),
            "training_points": len(tr),
            "training_entries": int(tr["exfor_entry"].nunique()),
            "training_E_cm_keV_range": [float(tr["E_cm_keV"].min()), float(tr["E_cm_keV"].max())] if len(tr) else None,
            "training_fraction_with_uncertainty": float(tr["has_uncertainty"].mean()) if len(tr) else None,
            "duplicates_removed": int(q["n_duplicates"].sum()),
        }
    # Counts computed the way the Stage 1 probe did, so docs/BLUEPRINT.md §3.2 can be checked:
    # experimental SIG/SFC tables, finite positive values, inside the window. No duplicate removal,
    # no curated decisions, and without the inverse-kinematics D–T folder added later.
    probe = {}
    for cr in catalog.ml_supported():
        lo, hi = windows[cr.id]["min_E_cm_keV"], windows[cr.id]["max_E_cm_keV"]
        ts = [t for t in all_tables if t.reaction_id == cr.id and t.folder != INVERSE_DT_FOLDER and t.quantity is not None]
        pts = [(t.table.entry, p) for t in ts for p in t.points if lo <= p.E_cm_keV < hi]
        probe[cr.id] = {"entries": len({e for e, _ in pts}), "points": len(pts)}
    flagged = qa_log[qa_log["endf_flag"] | (qa_log["overlaps_with"] != "")]
    return {
        "generated_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "pipeline_version": PIPELINE_VERSION,
        "sources": [{k: s.get(k) for k in ("id", "version", "sha256", "details", "retrieved_at_utc")} for s in sources],
        "units": {"E_cm": "keV", "sigma": "b", "S": "keV·b", "S_definition": "S = σ·E·exp(√(E_G/E)), E_G = 2μc²(παZ₁Z₂)²"},
        "training_window_policy": catalog.training_window_policy,
        "reactions": per_reaction,
        "totals": {
            "tables": len(qa_log),
            "tables_included": int((qa_log["status"] == "included").sum()),
            "points_valid": len(points),
            "training_points": int(points["use_for_training"].sum()),
            "training_entries": int(points.loc[points["use_for_training"], "exfor_entry"].nunique()),
        },
        "exclusions_by_reason": {k: int(v) for k, v in Counter(qa_log.loc[qa_log["status"] == "excluded", "reason"]).items()},
        "review": {
            "flag_threshold_dex": float(QaDecisions.load().threshold_dex),
            "cross_entry_overlap_rule": f"≥{OVERLAP_MIN_POINTS} points with |ΔE|/E ≤ {OVERLAP_E_REL} and |Δσ|/σ ≤ {OVERLAP_SIGMA_REL}",
            "flagged_tables": flagged["exfor_entry_id"].tolist(),
            "unreviewed_flagged_tables": qa_log.loc[qa_log["review_needed"], "exfor_entry_id"].tolist(),
        },
        "splits": {
            "method": f"StratifiedGroupKFold(n_splits={N_FOLDS}, shuffle=True), groups = EXFOR entry, stratified by reaction",
            "seed": seed,
            "entries_per_fold": {int(k): int(v) for k, v in splits.groupby("fold")["exfor_entry"].size().items()},
            "points_per_fold": {int(k): int(v) for k, v in splits.groupby("fold")["n_training_points"].sum().items()},
        },
        "stage1_probe_reproduction": probe,
    }
