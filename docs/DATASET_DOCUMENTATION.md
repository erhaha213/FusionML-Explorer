# Dataset documentation

**Status:** complete for FusionML Explorer 0.1.0. The dataset was built on 2026-12-01 with pipeline version 1.0. Rebuilding it with `python scripts/build_dataset.py` reproduces the committed files exactly, and a test checks this.

Related documents: the physics behind the conversions is in [SCIENTIFIC_METHOD.md](SCIENTIFIC_METHOD.md), and the model trained on this dataset is evaluated in [MODEL_EVALUATION.md](MODEL_EVALUATION.md). The sources are cited in [REFERENCES.md](REFERENCES.md).

Code: `backend/data_pipeline/`. Curated decisions: `backend/catalog/qa_decisions.json`. Tests: `tests/test_dataset_pipeline.py`, `tests/test_exfor_and_endf.py`, `tests/test_fetch.py`.

## 1. What the dataset is

The dataset contains **experimental** measurements of four light-ion fusion reactions, taken from the EXFOR library. Each point is converted to a common representation: centre-of-mass energy E_cm (keV), cross-section σ (b) and astrophysical S-factor S (keV·b). Every point keeps its EXFOR provenance.

ENDF/B-VIII.0 evaluated curves are provided alongside, for display and comparison only. They are **never** mixed into the training data.

| Reaction | Short name | Training window (E_cm) | Window upper edge set by |
|---|---|---|---|
| ³H(d,n)⁴He | D–T | 10 – 2224.6 keV | ³H(d,np)³H breakup |
| ²H(d,n)³He | D–D (n branch) | 10 – 2224.6 keV | ²H(d,np)²H breakup |
| ²H(d,p)³H | D–D (p branch) | 10 – 2224.6 keV | ²H(d,np)²H breakup |
| ³He(d,p)⁴He | D–³He | 10 – 1460.8 keV | ³He(d,2p)³H breakup |

The window rationale (electron screening below 10 keV; multi-body channels above the breakup threshold) is in `docs/BLUEPRINT.md` §4.4. The thresholds come from AME2020 masses (`docs/SCIENTIFIC_METHOD.md` §7).

## 2. Sources and integrity

| Source | Version | Integrity check | Licence |
|---|---|---|---|
| AME2020 `mass_1.mas20.txt` | file dated 3 Mar 2021 | pinned SHA-256 `e8599c6d…3307` | public; cite AME2020 papers |
| ENDF/B-VIII.0 deuteron sublibrary (NNDC zip) | Last-Modified 15 Mar 2024 | pinned SHA-256 `4750f3de…a236`; extracted files recorded with SHA-256 | U.S. DOE / NNDC public data |
| EXFOR tables, IAEA-NDS `exfortables_py` | commit `f9c2d73f` (tables dated 2026-09-07) | each of 154 files checked against its git blob SHA-1 at the pinned commit | CC BY-SA 4.0 |

`data/metadata/sources.json` records the URLs, versions and retrieval times. `data/metadata/exfortables_files.json` lists every EXFOR file with its blob id and SHA-256.

The six EXFOR folders used are:
- `d/H-3/d-n/xs` and `t/H-2/t-n/xs`: D–T, the second being inverse kinematics (triton beam on deuterium).
- `d/H-2/d-n/xs` and `d/H-2/d-p/xs`: the two D–D branches.
- `d/He-3/d-p/xs` and `h/H-2/h-p/xs`: D–³He, the second being inverse kinematics (³He beam on deuterium).

Inverse-kinematics measurements describe the same centre-of-mass reaction. They are converted with the correct projectile mass and contribute 46 D–T and 134 D–³He training points.

The IAEA web services refused scripted access, so the IAEA's GitHub mirrors are used instead. Each point still links to its `nds.iaea.org/EXFOR/<entry>` page.

## 3. Reproduce

```powershell
python scripts/fetch_data.py      # download and verify all sources
python scripts/build_dataset.py   # build data/processed (about 30 s); exits non-zero if any flagged table lacks a decision
```

## 4. Conversions and units

- **Energy frame:** read from each table's column header (`E_in_lab` or `E_in_cm`, both in MeV).
  - Lab energies are converted with exact relativistic two-body kinematics, using nuclear masses and the table's own projectile and target.
  - Energy uncertainties are converted with the same Jacobian, dE_cm = dT·m₂/√((m₁+m₂)² + 2m₂T).
- **Cross-section tables** (`SIG`, unit b): S = σ·E·exp(√(E_G/E)), with E_G = 2μc²(παZ₁Z₂)² computed from AME2020 masses and CODATA 2022 constants.
- **S-factor tables** (`SFC`, unit b·eV): S [keV·b] = value/1000, and σ = (S/E)·exp(−√(E_G/E)).
  - Where an experiment gives both, the author's S-factors and our conversion of their cross-sections agree to about 1 % (test on Brown 1987). The difference comes from rounding and the authors' Gamow constants.
- **Uncertainties:**
  - The stated uncertainty of σ or S is carried over as a relative uncertainty, so dσ/σ = dS/S.
  - Missing uncertainties stay missing (`has_uncertainty = False`). Nothing is imputed.
  - Energy uncertainties are reported separately (`dE_cm_keV`) and are not folded into σ.
- **Target:** the ML target is `log10_S_keVb`. At fixed energy a residual in log₁₀S equals the residual in log₁₀σ.

## 5. Quality-control rules

**Table-level rules** (a failing table is excluded as a whole):

| Rule | Condition | Tables excluded |
|---|---|---|
| T1 | EXFOR SF6 ≠ SIG (not an integrated cross-section) | 0 |
| T2 | EXFOR SF9 data type set (EVAL, DERIV, …): not experimental | 26 |
| T3 | SF8 modifier other than blank or SFC (AV, SFC/AV, MXW, D4PI): averaged or differential quantity | 7 |
| T4 | Unit does not match the quantity (b for SIG, b·eV for SFC) | 0 |
| T5 | Target or process does not match the catalog reaction (mis-filed table) | 0 |
| T6 | Curated decision (section 6) | 6 |

**Point-level rules** (the table stays in):

| Rule | Condition | Effect |
|---|---|---|
| P1 | `NAN` or non-positive energy | Dropped (33 rows) |
| P2 | σ or S ≤ 0 (non-detection or upper limit) | Dropped (1 row) |
| P3a | Within one EXFOR entry, an S-factor point that repeats a σ point (energy within 0.1 %, value within 5 %) | Removed; σ kept |
| P3b | Within one EXFOR entry, an identical (E, σ) pair in two tables | Removed; first kept |
| Window | E_cm outside the training window | Kept in the file for display, `use_for_training = False` |

**Review flags.** Two checks flag tables but never remove anything on their own. Every flagged table must have a curated decision, or `build_dataset.py` exits with an error.

1. **Deviation from ENDF/B-VIII.0:** the table's median |log₁₀(σ_exp/σ_ENDF)| inside the window is above 0.3 dex (a factor of 2).
   - Excluding data *because* they disagree with an evaluation, and then judging the model against that same evaluation, would be circular. Disagreement alone is therefore never a reason to exclude.
   - Over the 91 included tables that can be compared, the median deviation is 0.019 dex and the 90th percentile is 0.073 dex.
2. **Cross-entry overlap:** at least 2 points within 1 % in energy and 0.5 % in σ shared with a table from a *different* EXFOR entry.
   - This catches one measurement compiled twice, which would put copies of the same data into different cross-validation folds.
   - It also catches coincidences between coarsely rounded values, which is why a human decision is required rather than automatic removal.

## 6. Curated decisions

Each decision carries its evidence (EXFOR master-entry fields, matching values) in `backend/catalog/qa_decisions.json`. Data are never rescaled or edited, only kept or excluded.

| EXFOR | Decision | Summary |
|---|---|---|
| C2236 (Lattuada 2016) | exclude | Laser-induced plasma: S inferred from plasma yields at effective energies, a different measurement definition. |
| C2236-003 | exclude | Additionally, a unit error in the compilation: values about 10³ × all other D(d,n) data (keV·b labelled MeV·b). |
| O1661 (La Cognata 2005) | exclude | Indirect Trojan-horse method (`ANALYSIS (TROJA)`), not a direct cross-section. |
| C0025 (Moffatt 1952) | exclude | All 7 points reappear identically in Davenport et al. 1953 (A1152, same Oxford group): a double compilation. |
| A1076-008 (Ying 1973, Table 3) | exclude | 4 of 9 values equal Wenzel & Whaling 1952 to 3 significant figures: not independent. |
| A1042-003 (Jarvis 1953) | keep | 0.31 dex below ENDF, but no compilation error, and the same experiment's D–T data agree with ENDF. |
| A1172-003 ↔ S0025-004 | keep | 2 coincidental near-matches out of 42/44 points near the flat D–T maximum. |
| A1168-002 ↔ C0024-003, S0025-002 | keep | Coincidences of 2-significant-figure values at round energies; independent laboratories. |
| C0109-005 ↔ S0025-002 | keep | Two precise measurements agreeing within 0.3 %. |
| A1320-002 ↔ A0627-002 | keep | 2 coincidental near-matches; laboratories 42 years apart. |
| A0411-004 ↔ A1291-002 | keep | Possible shared data (same group), but both points lie below the 10 keV window and cannot affect training. |

## 7. Result

| Reaction | EXFOR tables (included / total) | Excluded by rule | Training entries | Training points | E_cm range of training data (keV) | With stated uncertainty | Duplicates removed |
|---|---|---|---|---|---|---|---|
| ³H(d,n)⁴He | 24 / 33 | T2 8, T3 1 | 15 | 273 | 10.4 – 2098.2 | 58 % | 25 |
| ²H(d,n)³He | 28 / 40 | T2 9, T3 2, T6 1 | 15 | 208 | 10.1 – 1999.5 | 44 % | 13 |
| ²H(d,p)³H | 34 / 45 | T2 7, T3 2, T6 2 | 20 | 312 | 10.0 – 1519.7 | 59 % | 21 |
| ³He(d,p)⁴He | 29 / 36 | T2 2, T3 2, T6 3 | 17 | 410 | 10.1 – 863.2 | 50 % | 1 |
| **Total** | **115 / 154** | | **54** distinct entries | **1,203** | | | |

The total of 54 entries is smaller than the sum of the rows because one publication can cover several reactions.

A further 479 accepted points lie outside the windows: 428 below 10 keV and 51 above the breakup thresholds. They are in the file for display only.

**Check against the Stage 1 probe.** Counted the way the probe counted (experimental tables, finite positive values, inside the window, before duplicate removal and decisions, without the later inverse-kinematics D–T folder), the pipeline reproduces `docs/BLUEPRINT.md` §3.2 exactly: 11/235, 16/252, 22/337 and 19/471 entries/points. This is tested.

## 8. Cross-validation splits

- **Unit of independence:** the EXFOR entry (publication). All its subentries and reactions stay in one fold, so shared normalisation cannot leak between training and test.
- **Method:** `StratifiedGroupKFold(n_splits=5, shuffle=True)`, grouped by entry and stratified by reaction.
- **Seed:** among seeds 0–199, those that put every reaction in every fold are kept, and the one with the most even fold sizes is used. That is seed 54, with fold sizes 253 / 264 / 223 / 203 / 260 points and a max/min ratio of 1.30. The choice uses only group sizes and reaction labels, never S-factor values.
- **Caveat:** individual reaction–fold cells can be small (e.g. 7 D–D(n) points in fold 1), because a few experiments contribute 50–90 points each. Per-reaction metrics in [MODEL_EVALUATION.md](MODEL_EVALUATION.md) should be read with this in mind.

## 9. Output files (`data/processed/`)

| File | Content |
|---|---|
| `sfactor_dataset.csv` | One row per accepted point. Columns: reaction, EXFOR entry/subentry, first author, year, reference, quantity, energy frame, projectile/target, reported energy, `E_cm_keV`, `dE_cm_keV`, `sigma_b`, `dsigma_b`, `S_keVb`, `dS_keVb`, `log10_S_keVb`, `has_uncertainty`, `in_training_window`, `use_for_training`, `note`, `source_file`, `fold` |
| `qa_log.csv` | One row per EXFOR table: status, rule, reason, decision, point counts, ENDF diagnostic, overlap partners, review state, EXFOR link. This is also the list of experiments with their references |
| `endf_reference_curves.csv` | ENDF/B-VIII.0 σ and S on the tabulated energies and on a 300-point log grid in E_cm, interpolated with the evaluation's own interpolation laws |
| `splits.csv` | EXFOR entry → fold, with its reactions and number of training points |
| `dataset_summary.json` | Source versions, units, per-reaction counts, exclusions, review state, split details, Stage 1 reproduction counts |

## 10. Limitations

- **Normalisation scatter between experiments** is the dominant systematic effect. For example, Bonner et al. (1950) lies about 0.12 dex above ENDF across its whole range. The grouped splits measure how well the model generalises to an unseen experiment; they cannot remove such offsets.
- **Missing uncertainties:** about half the training points have no stated uncertainty. Some experiments give their uncertainty only in the EXFOR free text (e.g. Krauss 1987, "6.4 %"), which the tables do not carry. Those are not parsed.
- **Energy uncertainties** and finite target thickness are not propagated into σ. Several experiments report effective energies.
- **Undetected compilation errors** smaller than the 0.3 dex flag threshold may remain.
- **ENDF/B-VIII.0** (1995–2001 R-matrix evaluations) was fitted to many of these experiments, so it is a reference, not an independent test.
- **Electron screening** is avoided by the 10 keV cutoff, not modelled. Points just above 10 keV may still carry a small screening enhancement, which grows as the energy decreases. Its size depends on the target material and is not estimated here.
- **Licence:** `sfactor_dataset.csv` and `qa_log.csv` are derived from CC BY-SA 4.0 data and are distributed under the same licence, with attribution to the IAEA Nuclear Data Section and the original experiments (listed in `qa_log.csv`).
