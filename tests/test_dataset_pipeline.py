"""Stage 5 data pipeline: QA rules, duplicate handling, curated decisions, splits, and an
integration check on the real data (skipped until the data have been fetched)."""

from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.data_pipeline import build_dataset as B
from backend.data_pipeline.exfor_tables import parse_exfor_table
from backend.data_pipeline.qa import DECISIONS_FILE, QaDecisions, classify_table
from backend.data_pipeline.sources import SOURCES
from backend.physics.calculations import gamow_energy_mev, nuclear_mass_mev
from backend.physics.nuclear_properties import NuclideTable
from backend.physics.reaction_properties import ParticleCatalog, ReactionCatalog, resolve_species
from backend.settings import PROJECT_ROOT, Settings

EXFOR = Path(__file__).parent / "fixtures" / "exfor"
GALONSKY = EXFOR / "H-3_d-n_He-4_A.Galonsky-C0041-005-0-1956.txt"
BROWN_SIG = EXFOR / "H-3_d-n_He-4_R.E.Brown-C0295-002-1-1987.txt"
BROWN_SFC = EXFOR / "H-3_d-n_He-4_R.E.Brown-C0295-002-2-1987.txt"
DT = ("D,N", (1, 3))


# --- table rules ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "accepted", "rule"),
    [
        ("H-3_d-n_He-4_A.Galonsky-C0041-005-0-1956.txt", True, None),
        ("H-3_d-n_He-4_R.E.Brown-C0295-002-2-1987.txt", True, None),
        ("H-3_d-n_He-4_H.Liskien-A1007-016-0-1973.txt", False, "T2"),
    ],
)
def test_classify_dt_tables(file: str, accepted: bool, rule: str | None) -> None:
    verdict = classify_table(parse_exfor_table(EXFOR / file), *DT)
    assert verdict.accepted is accepted and verdict.rule == rule


def test_classify_rejects_differential_data_unit_mismatch_and_wrong_reaction() -> None:
    gruebler = parse_exfor_table(EXFOR / "H-2_d-p_H-3_W.Gruebler-A1178-003-0-1972.txt")
    assert classify_table(gruebler, "D,P", (1, 2)).rule == "T3"
    galonsky = parse_exfor_table(GALONSKY)
    assert classify_table(dataclasses.replace(galonsky, data_unit="MB"), *DT).rule == "T4"
    assert classify_table(galonsky, "D,P", (1, 3)).rule == "T5"  # filed under the wrong reaction


# --- point conversion, duplicates and overlaps ----------------------------------------------


def _dt_table(path: Path, light_table: NuclideTable, particles: ParticleCatalog) -> B._Table:
    et = parse_exfor_table(path)
    verdict = classify_table(et, *DT)
    t = B._Table("dt", "d/H-3/d-n/xs", et, "d", "H-3", verdict.quantity)
    d, tri = resolve_species("d", particles), resolve_species("t", particles)
    B._convert(t, nuclear_mass_mev(d, light_table), nuclear_mass_mev(tri, light_table), gamow_energy_mev(d, tri, light_table) * 1000)
    return t


def test_sigma_and_sfactor_representations_agree(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    sig, sfc = _dt_table(BROWN_SIG, light_table, particles), _dt_table(BROWN_SFC, light_table, particles)
    assert len(sig.points) == len(sfc.points) == 8
    for a, b in zip(sig.points, sfc.points, strict=True):
        assert a.E_cm_keV == pytest.approx(b.E_cm_keV, rel=1e-9)
        # The author's S-factors and our conversion of the cross-sections agree to about 1 %
        # (the authors' rounding and slightly different Gamow constants).
        assert a.S_keVb == pytest.approx(b.S_keVb, rel=0.015)


def test_representation_duplicates_are_removed_keeping_sigma(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    sig, sfc = _dt_table(BROWN_SIG, light_table, particles), _dt_table(BROWN_SFC, light_table, particles)
    B._deduplicate([sig, sfc])
    assert all(p.duplicate_of is None for p in sig.points)
    assert all("C0295-002-1" in p.duplicate_of for p in sfc.points)


def test_missing_and_nonpositive_values_are_dropped(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    baker = parse_exfor_table(EXFOR / "H-2_he3-p_He-4_C.P.Baker-C2718-002-0-1943.txt")
    t = B._Table("d3he", "h/H-2/h-p/xs", baker, "h", "H-2", "SIG")
    h, d = resolve_species("h", particles), resolve_species("d", particles)
    B._convert(t, nuclear_mass_mev(h, light_table), nuclear_mass_mev(d, light_table), gamow_energy_mev(d, h, light_table) * 1000)
    assert t.n_nonpositive == 1 and len(t.points) == len(baker.rows) - 1
    # Inverse kinematics: a ³He beam on deuterium gives E_cm = T·m_d/(m_d + m_h), well below T.
    assert t.points[0].E_cm_keV < 0.45 * t.points[0].E_reported_MeV * 1000


def test_cross_entry_overlap_is_flagged_not_removed(light_table: NuclideTable, particles: ParticleCatalog) -> None:
    a = _dt_table(GALONSKY, light_table, particles)
    copy = _dt_table(GALONSKY, light_table, particles)
    copy.table = dataclasses.replace(copy.table, entry_id="X9999-001-0")  # same numbers under another entry
    other = _dt_table(BROWN_SIG, light_table, particles)
    pairs = B._cross_entry_overlaps([a, copy, other])
    assert pairs == [("C0041-005-0", "X9999-001-0", len(a.points))]
    B._deduplicate([a, copy])
    assert all(p.duplicate_of is None for p in copy.points)  # different entries: never auto-removed


# --- curated decisions ----------------------------------------------------------------------


def test_curated_decisions_are_complete_and_well_formed() -> None:
    decisions = QaDecisions.load()
    assert decisions.threshold_dex == 0.3
    assert {d.exfor for d in decisions.decisions if d.action == "exclude"} == {"C2236", "C2236-003", "O1661", "C0025", "A1076-008"}
    for d in decisions.decisions:
        assert d.reason and d.evidence and d.decided
    assert decisions.for_table("C2236-003-0")[0].exfor == "C2236"
    assert decisions.for_table("C22360-001-0") == []  # prefix match respects the id boundary
    assert decisions.overlap_reviewed("A1168-002-0", "C0024-003-1") and decisions.overlap_reviewed("C0024-003-1", "A1168-002-0")
    assert not decisions.overlap_reviewed("A1168-002-0", "C0109-005-1")


def test_decision_without_evidence_is_rejected(tmp_path: Path) -> None:
    raw = json.loads(DECISIONS_FILE.read_text(encoding="utf-8"))
    raw["decisions"].append({"exfor": "Z0000", "action": "exclude", "reason": "because", "evidence": " ", "decided": "2026-12-01"})
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence"):
        QaDecisions.load(path)


def test_registry_covers_every_catalog_exfor_folder(reactions: ReactionCatalog) -> None:
    folders = {t["path"] for r in reactions.ml_supported() for t in r.exfor_tables}
    assert folders <= set(SOURCES["exfortables"].paths)


# --- splits ---------------------------------------------------------------------------------


def test_grouped_folds_keep_entries_together_and_cover_every_reaction() -> None:
    rng = np.random.default_rng(0)
    rows = []
    for i in range(40):
        reaction = ["dt", "dd_n", "dd_p", "d3he"][i % 4]
        rows += [{"exfor_entry": f"E{i:03d}", "reaction_id": reaction}] * int(rng.integers(2, 30))
    train = pd.DataFrame(rows)
    fold_of, seed, ratio = B._assign_folds(train, ["dt", "dd_n", "dd_p", "d3he"])
    assert set(fold_of) == set(train["exfor_entry"]) and set(fold_of.values()) == set(range(B.N_FOLDS))
    per_fold = train.assign(fold=train["exfor_entry"].map(fold_of)).groupby("fold")["reaction_id"].agg(set)
    assert all(s == {"dt", "dd_n", "dd_p", "d3he"} for s in per_fold)
    assert ratio >= 1.0
    assert B._assign_folds(train, ["dt", "dd_n", "dd_p", "d3he"]) == (fold_of, seed, ratio)  # deterministic


# --- integration on the real data -----------------------------------------------------------


@pytest.fixture(scope="module")
def real_build(tmp_path_factory) -> B.DatasetBuild:
    data = PROJECT_ROOT / "data"
    needed = [data / "raw" / "ame2020" / "mass_1.mas20.txt", data / "raw" / "exfortables_py", data / "raw" / "endf-b-viii.0" / "deuterons"]
    if not all(p.exists() for p in needed):
        pytest.skip("source data not fetched (python scripts/fetch_data.py)")
    tmp = tmp_path_factory.mktemp("build")
    settings = Settings(project_root=PROJECT_ROOT, data_dir=data, models_dir=tmp, frontend_dir=tmp)
    return B.build_dataset(settings, write=False)


def test_build_reproduces_the_stage1_probe(real_build: B.DatasetBuild) -> None:
    # docs/BLUEPRINT.md §3.2: entries/points in the training windows before QA
    assert real_build.summary["stage1_probe_reproduction"] == {
        "dt": {"entries": 11, "points": 235},
        "dd_n": {"entries": 16, "points": 252},
        "dd_p": {"entries": 22, "points": 337},
        "d3he": {"entries": 19, "points": 471},
    }


def test_build_has_no_unreviewed_flags_and_applies_decisions(real_build: B.DatasetBuild) -> None:
    assert real_build.summary["review"]["unreviewed_flagged_tables"] == []
    q = real_build.qa_log
    curated = q[q["rule"] == "T6"]["exfor_entry"].unique()
    assert set(curated) == {"C2236", "O1661", "C0025", "A1076"}
    assert (q.loc[q["exfor_entry_id"] == "A1042-003-0", "status"] == "included").all()  # 'keep' decision honoured


def test_training_data_respect_the_rules(real_build: B.DatasetBuild) -> None:
    p, s = real_build.points, real_build.summary
    train = p[p["use_for_training"]]
    assert set(train["quantity"]) == {"SIG", "SFC"}
    assert np.isfinite(train["log10_S_keVb"]).all() and (train["sigma_b"] > 0).all()
    for rid, info in s["reactions"].items():
        lo, hi = info["training_window_keV"]
        sub = train[train["reaction_id"] == rid]
        assert sub["E_cm_keV"].between(lo, hi, inclusive="left").all()
        assert info["training_entries"] >= 10
    assert not train["exfor_entry"].isin(["C2236", "O1661", "C0025"]).any()
    assert not (train["exfor_entry_id"] == "C0295-002-2").any()  # representation duplicate removed


def test_folds_are_grouped_and_complete(real_build: B.DatasetBuild) -> None:
    train = real_build.points[real_build.points["use_for_training"]]
    assert (train.groupby("exfor_entry")["fold"].nunique() == 1).all()  # no experiment spans two folds
    per_fold = train.groupby("fold")["reaction_id"].agg(set)
    assert len(per_fold) == B.N_FOLDS and all(s == {"dt", "dd_n", "dd_p", "d3he"} for s in per_fold)
    assert real_build.summary["splits"]["fold_size_max_min_ratio"] < 1.5


def test_endf_reference_curves(real_build: B.DatasetBuild) -> None:
    c = real_build.endf_curves
    assert set(c["reaction_id"]) == {"dt", "dd_n", "dd_p", "d3he"}
    dt = c[(c["reaction_id"] == "dt") & (c["point_type"] == "interpolated")]
    peak = dt.loc[dt["sigma_b"].idxmax()]
    assert peak["sigma_b"] == pytest.approx(5.01, abs=0.02) and 60 < peak["E_cm_keV"] < 70
    assert (c["library"] == "ENDF/B-VIII.0").all()


# --- Stage 11: the committed processed data are exactly what the pipeline produces ------------


@pytest.mark.parametrize(
    ("attribute", "file", "float_format"),
    [("points", "sfactor_dataset.csv", "%.10g"), ("qa_log", "qa_log.csv", "%.6g"), ("endf_curves", "endf_reference_curves.csv", "%.10g"), ("splits", "splits.csv", None)],
)
def test_rebuild_reproduces_the_committed_files(real_build: B.DatasetBuild, attribute: str, file: str, float_format: str | None) -> None:
    committed = pd.read_csv(PROJECT_ROOT / "data" / "processed" / file)
    rebuilt = pd.read_csv(io.StringIO(getattr(real_build, attribute).to_csv(index=False, float_format=float_format)))
    pd.testing.assert_frame_equal(rebuilt, committed, check_exact=True)


def test_rebuild_reproduces_the_committed_summary(real_build: B.DatasetBuild) -> None:
    committed = json.loads((PROJECT_ROOT / "data" / "processed" / "dataset_summary.json").read_text(encoding="utf-8"))
    rebuilt = json.loads(json.dumps(real_build.summary, ensure_ascii=False))
    for summary in (committed, rebuilt):
        summary.pop("generated_at_utc")
    assert rebuilt == committed
