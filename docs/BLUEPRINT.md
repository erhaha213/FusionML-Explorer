# FusionML Explorer: Stage 1–2 scientific and technical blueprint

**Status:** proposal for review. No application code has been written yet.
**Date:** 30 November 2026
**Scope of this document:** Stage 1 (research) and Stage 2 (scope proposal) of the project brief.

FusionML Explorer is an educational project. It does not give guidance on fusion apparatus, beams, accelerators, plasmas or reactors. The beam and particle controls only change the animation.

---

## 0. Summary

FusionML Explorer v1 will do three separate jobs, each kept in its own module:

1. **Visualization (illustrative):** an animated 3D view of a target nucleus and an incoming conceptual particle. Every visual control works, and the view is clearly labelled as not to scale and not a simulation.
2. **Physics calculator (deterministic):** nuclear composition, Q-values, conservation checks, energetically allowed two-body channels and lab↔centre-of-mass conversion. Masses come from AME2020 and constants from CODATA 2022.
3. **Machine learning (data-driven):** a supervised regression model trained on **experimental EXFOR data**. It predicts the **astrophysical S-factor S(E)**, and from it the **cross-section σ(E)**, for four light-ion fusion reactions. It is evaluated on held-out *experiments* and compared with the **ENDF/B-VIII.0** evaluation.

| Decision | Proposal |
|---|---|
| Prediction target | `log10 S(E_cm)`, S in keV·b. σ is recovered exactly from σ = S/E · exp(−√(E_G/E)) |
| v1 reactions | T(d,n)⁴He, D(d,n)³He, D(d,p)T, ³He(d,p)⁴He |
| Training data | EXFOR experimental cross-sections (`SIG`) and S-factors (`SFC`), from the IAEA-NDS `exfortables_py` repository at a pinned commit |
| Reference curves (not training data) | ENDF/B-VIII.0 incident-deuteron sublibrary (LANL R-matrix evaluations) |
| Masses | AME2020 (`mass_1.mas20.txt`) |
| Constants | CODATA 2022, via `scipy.constants` (SciPy 1.16.2 verified) |
| Validation | Nested, reaction-stratified GroupKFold, grouped by EXFOR entry (leave-experiments-out) |
| Uncertainty | Grouped conformal intervals, shown only if their coverage holds up on held-out experiments |
| Validity domain | Trained reaction, with E_cm inside the quality-checked training range. Anything else is refused |

---

## 1. Reference website review

The LearnMatSci *Fusion Reaction Visualizer* (marked "Beta") was reviewed on 30 Nov 2026 in a browser. Its rendered controls and text were inspected; its source code was not copied.

**What it offers**
- Six fixed reactions, chosen with buttons: D–T, D–D → ³He + n, D–D → T + p, D–³He, p–¹¹B and T–T.
- One 2D `<canvas>` animation with Play/Pause, Restart, a speed slider (0.5–3×) and a proton/neutron colour legend.
- Masses in u to 5 decimals, mass deficit, Q-value from E = Δmc², and the product energy split by momentum conservation (D–T: about 14.1 MeV neutron and 3.5 MeV alpha).
- A Coulomb-barrier formula, E_C = 1.44 Z₁Z₂/(R₁+R₂) MeV·fm.
- Explanatory sections on Q-value and mass deficit, the Coulomb barrier, why D–T is the baseline fuel, energy gain, energy partition, aneutronic fusion and approaches on Earth.
- Numbered citations, including Bosch & Hale (1992), Nevins & Swain (2000), the NRL Plasma Formulary and Krane (1988). The source of the mass values is not stated explicitly.
- No graphs, no measured data and no ML. It does not say explicitly that the animation is illustrative.

**What we adopt (as concepts only):** reaction-centred selection, animation transport controls, a Q-value and energy-partition panel, and educational sections with numbered citations.

**What we do differently:**
- A data-driven nuclide catalog, covering any nuclide in AME2020, with the mass source and uncertainty shown.
- Cross-section graphs that show experimental points, an evaluated curve and the ML prediction together.
- An explicit "illustrative" label on the animation.
- A Three.js 3D scene and an ML panel.
- Original code, layout and text.

**Not computed (outside the project guardrails):** plasma temperature, Maxwellian reactivity ⟨σv⟩, energy gain, Lawson/ignition criteria and any operating-condition figures. The educational text may *describe* these concepts with citations, but the app will not calculate them.

---

## 2. Data source assessment

All access tests ran on 30 Nov 2026 from this machine.

| Source | Content used | Version / snapshot | Access test | Licence / terms | Role in app |
|---|---|---|---|---|---|
| **AME2020** `mass_1.mas20.txt` (IAEA AMDC mirror) | Atomic mass excess, binding energy and atomic mass (µu) with uncertainties; `#` marks values from systematics | AME2020, file dated 3 Mar 2021 | ✅ Direct HTTP download (472,648 bytes) | Public; cite Huang et al. 2021 and Wang et al. 2021 | Nuclide catalog, Q-values, reduced masses |
| **EXFOR via `IAEA-NDS/exfortables_py`** (GitHub) | Per-experiment `(x, dx, y, dy)` tables, each with an EXFOR provenance header (entry/subentry, first author, reference, year, facility, link to the master file) | Commit `f9c2d73f` (11 Sep 2026); table headers say "Date created: 2026-09-07" | ✅ Sparse `git clone` | CC BY-SA 4.0 | ML training and test data, experimental points on graphs |
| **EXFOR via `IAEA-NDS/exfor_json`** (GitHub) | Entry-level JSON | Active repository | ✅ GitHub API | CC BY 4.0 | Checking anomalous tables against the full entry |
| IAEA web services (`nds.iaea.org/exfor`, Data Explorer and its REST API) | — | — | ❌ HTTP 403 / bot-check page for scripted and in-app browser requests | — | **Not used for automated retrieval.** Each table's `nds:` link is kept as a provenance link for people to follow |
| **ENDF/B-VIII.0 incident-deuteron sublibrary** (NNDC zip) | Evaluated σ(E) for d+t (MT50), d+d (MT50 n-branch, MT600 p-branch), d+³He (MT600) and d+⁶Li | d+t: Hale & Drosg, EVAL-JAN95; d+d: Hale, EVAL-SEP01; d+³He: Hale, EVAL-FEB01 | ✅ HTTP download (1,497,854 bytes); MF3 parsed successfully | U.S. DOE / NNDC public data | Evaluated reference curves. Never used as training targets |
| ENDF/B-VIII.1 | Newer library (Nobre et al., 2026) | — | ⚠️ Sublibrary download URL not found in this probe | — | Possible upgrade once its light-ion files are located and compared with VIII.0 |
| **CODATA 2022** | u→MeV (931.49410372 MeV), m_e c², α | CODATA 2022 | ✅ `scipy.constants` in SciPy 1.16.2 returns the 2022 values | NIST | All unit conversions |
| NUBASE2020 | Half-lives and spins (e.g. tritium) | — | Not downloaded yet | Public | Optional info-panel fields |
| Bosch & Hale (1992) parametrisation | Analytic σ(E) for the same four reactions | — | Paper verified (DOI). Coefficients not transcribed | — | Optional second reference curve, **only** if the coefficients are transcribed from the paper itself, the 1993 corrigendum is checked, and the curve is unit-tested against ENDF |

---

## 3. Feasibility probe (Stage 1 evidence)

Scripts: [`research/stage1/`](../research/stage1/). These are throwaway probes; the Stage 5 pipeline replaces them.

**Method**
1. Parse every integrated cross-section table (`xs/`) for each reaction.
2. Keep only measured quantities (`SIG`, `SFC`).
3. Convert lab energies to centre-of-mass energies with relativistic two-body kinematics.
4. Compute S(E) = σ·E·exp(√(E_G/E)), with E_G = 2μc²(παZ₁Z₂)².
5. Compare with ENDF/B-VIII.0, interpolated in log S versus log E.

### 3.1 Coverage and consistency

| Reaction | EXFOR tables | kept (SIG/SFC) | distinct EXFOR entries | points | E_cm range (keV) | points with stated uncertainty | span of log₁₀σ (decades) | span of log₁₀S | median \|log₁₀(exp/ENDF)\| | 90th percentile |
|---|---|---|---|---|---|---|---|---|---|---|
| T(d,n)⁴He | 25 | 17 | 14 | 272 | 4.5 – 9,584 | 57 % | 4.5 | 2.0 | 0.014 | 0.099 |
| D(d,n)³He | 40 | 29 | 23 | 326 | 2.4 – 6,095 | 41 % | 8.9 | 3.3\* | 0.027 | 0.363\* |
| D(d,p)T | 45 | 36 | 25 | 599 | 1.2 – 6,894 | 66 % | 9.9 | 1.3 | 0.029 | 0.155 |
| ³He(d,p)⁴He† | 36 | 32 | 21 | 587 | 3.0 – 23,862 | 52 % | 13.8 | 3.1\* | 0.033 | 0.116 |

\* Inflated by a single dataset that is about 10³ away from all other data (see §3.4).
† Combines d→³He and ³He→d (inverse-kinematics) measurements, both converted to the same centre-of-mass energy.

**What this shows**
1. **There is enough real data for a per-reaction model.** Each reaction has 14–25 independent experiments, about 1,800 points in total, which is enough for grouped cross-validation. It is *not* enough to learn across reactions: four reactions means four samples of "reaction identity".
2. **The data agree with the evaluation, so the signal is real.** The typical deviation from ENDF is 3–8 % (0.014–0.033 dex). That makes ENDF a meaningful reference curve.
3. **The S-factor is the right target.** Taking out the analytic Coulomb-tunnelling factor shrinks the dynamic range from 4.5–13.8 decades (σ) to about 1.3–2 decades (S, outliers excluded). An R² computed on log σ would be inflated by the known Gamow trend, so the target and the headline metrics are defined in S-space.

### 3.2 Data inside the proposed training windows (§4.4)

The windows run from 10 keV up to each reaction's breakup threshold. The counts below come from `feasibility.py --window`, **before** the QA exclusions in §3.4.

| Reaction | Window E_cm | distinct EXFOR entries | points | points with stated uncertainty | median \|log₁₀(exp/ENDF)\| | 90th percentile |
|---|---|---|---|---|---|---|
| T(d,n)⁴He | 10 keV – 2.225 MeV | 11 | 235 | 54 % | 0.014 | 0.100 |
| D(d,n)³He | 10 keV – 2.225 MeV | 16 | 252 | 49 % | 0.022 | 2.830\* |
| D(d,p)T | 10 keV – 2.225 MeV | 22 | 337 | 56 % | 0.019 | 0.062 |
| ³He(d,p)⁴He | 10 keV – 1.461 MeV | 19 | 471 | 53 % | 0.029 | 0.092 |

\* 32 of the 252 points come from the Lattuada 2016 table, which sits about 10³ above the consensus. This is why the QA step in §3.4 is a hard requirement and not optional.

That leaves about 1,300 points from 68 experiments, with at least 11 experiments per reaction. This is enough for 5-fold grouped CV with 2–4 held-out experiments per reaction per fold. It is small enough that the data favour simple, smooth models (M1/M6) over large ensembles.

### 3.3 Q-value check (AME2020 + CODATA 2022 vs ENDF/B-VIII.0)

| Reaction | Q from AME2020 (MeV) | ENDF/B-VIII.0 QI (MeV) |
|---|---|---|
| T(d,n)⁴He | 17.58930 | 17.5893 |
| D(d,n)³He | 3.26891 | 3.2691 |
| D(d,p)T | 4.03266 | 4.0329 |
| ³He(d,p)⁴He | 18.35305 | 18.354 |
| ¹¹B(p,α)⁸Be | 8.59009 | — |
| ⁶Li(p,³He)⁴He | 4.01972 | — |
| ⁷Li(p,α)⁴He | 17.34624 | — |

The four reactions with ENDF values agree to within about 1 keV. The small differences fit with the older mass tables used in the 1995–2001 evaluations. The physics tests will use a 2 keV tolerance.

### 3.4 Data-quality issues found (the Stage 5 pipeline must handle each one and log the decision)

| Issue | Concrete example | Planned handling |
|---|---|---|
| Mixed quantity types in the same folder | `EVAL`, `CALC`, `DERIV`, `AV`, `MXW` tables sit next to measurements | Keep `SIG`/`SFC` only. The others are never treated as experimental |
| One experiment given as both σ and S | Wang Tie-Shan 2007: E2095-002 (`SIG`) and E2095-003 (`SFC`) | One representation per EXFOR entry, preferring `SIG`, so points are not double-counted and cannot leak between splits |
| Lab vs CM energies | 186 tables in lab energy, 69 in CM energy | Read the frame from each table header and apply the relativistic conversion |
| Inverse kinematics | ²H(³He,p)⁴He | Same CM physics; convert using the correct projectile mass |
| Missing values | `NAN` rows in Bystritsky 2008, Kunz 1955 and McNeill 1951 tables | Drop and count them |
| Zero / non-detection values | Baker 1943: σ = 0 at 0.3 MeV | Excluded from the log target; kept in the raw data with a flag |
| Possible unit or definition mismatch | Lattuada et al. 2016 (laser-plasma D(d,n), *PRC* 93, 045808): S is about 10³× the consensus, consistent with a keV↔eV mix-up | Flag it, then check against EXFOR master entry C2236 and the paper. Exclude with a documented reason if unresolved. **Never silently rescale** |
| Electron-screening enhancement | Wang Tie-Shan 2007 D(d,p) at 11–14 keV (lab): about 1.8× above ENDF | Low-energy cutoff and screening flag (§4.4) |
| Possible indirect-method data | La Cognata et al. 2005 (³He(d,p), *PRC* 72, 065802; EXFOR O1661-005, `SFC`): about 0.15 dex below ENDF | Check in the EXFOR entry whether this is an indirect (e.g. Trojan-horse) bare-nucleus S-factor. If it is, label it *indirect* and keep it out of the training set of direct measurements |
| Missing uncertainties | 34–59 % of points have no stated `dy` | No imputation. Fit unweighted; report uncertainty-weighted metrics on the subset that has `dy` |
| Normalisation offsets between experiments | Expected in any compilation | Grouped splits, plus per-experiment residual analysis |

---

## 4. ML problem definition

### 4.1 Task
For a supported reaction *r* and a centre-of-mass energy *E* inside the validated domain, predict the S-factor that an **independent new experiment** would measure:

  f(r, E) ≈ log₁₀ S_r(E)  ⇒  σ̂_r(E) = 10^f / E · exp(−√(E_G,r / E))

### 4.2 Why the S-factor
- σ(E) at low energy is dominated by Coulomb-barrier tunnelling, which is known analytically (the Gamow factor). Dividing it out is an **exact, invertible change of variables**, not a fit. The model is therefore not asked to rediscover known physics.
- The remaining S(E) carries the nuclear information, such as the ⁵He resonance behind the D–T cross-section maximum. In ENDF/B-VIII.0 that maximum is 5.0 b at a deuteron lab energy of 108 keV, i.e. E_cm ≈ 65 keV. S(E) is slowly varying and spans only 1–2 decades.
- This is the standard representation in the literature: NACRE (Angulo et al., 1999), Solar Fusion II (Adelberger et al., 2011) and Bosch & Hale (1992) all parametrise S(E).

### 4.3 Features

| Feature | Definition | Justification |
|---|---|---|
| `log10(E_cm / keV)` | Centre-of-mass kinetic energy | Primary variable; the data span 3–4 decades |
| `two_pi_eta` | √(E_G/E), the Sommerfeld parameter | Coulomb-penetration scale; non-linear in E |
| `E_over_VC` | E_cm / V_C, with V_C = 1.44 MeV·fm · Z₁Z₂ / (r₀(A₁^⅓ + A₂^⅓)) and a documented r₀ convention | Below-barrier vs above-barrier regime |
| Reaction descriptors | Z₁Z₂, reduced mass μ (u), Q (MeV), compound-nucleus Z and A, ejectile type (n/p) | Lets one global model tell the reactions apart. **With only four reactions these act as identifiers; they do not support predictions for new reactions** |

Experiment year, facility and target material are **not** used as features, because the model would memorise experiment-specific biases. They are kept for diagnostics only.

### 4.4 Inclusion rules
- Quantity is `SIG` or `SFC`. Value is finite and > 0. One representation per experiment.
- **Lower energy cutoff (decision D2):** E_cm ≥ 10 keV for training. Laboratory targets are atoms, molecules or metal hosts, and their electrons screen the Coulomb barrier. This raises the measured σ by a factor of roughly exp(πη·U_e/E), which grows quickly as E falls (Assenbaum et al., 1987). Points below the cutoff stay on the graphs, labelled "screening-affected region; not used for training".
- **Upper energy cutoff (decision D3), set per reaction:** E_cm must be below the lowest multi-body (breakup) threshold, computed from AME2020 masses:
  - D+T: 2.225 MeV (→ n+p+t)
  - D+D: 2.225 MeV (→ n+p+d)
  - D+³He: **1.461 MeV** (→ p+p+t)

  Below these energies only the two-body fusion channels (and negligible radiative capture) are open. That keeps the definition of "the (d,n) or (d,p) cross-section" unambiguous: above a threshold, a measured "(d,p)" could include protons from the three-body channel. The windows still cover the whole fusion-relevant range, including the D–T and D–³He cross-section peaks. The thresholds are computed by the physics module, not hard-coded.

### 4.5 What the model is not
- Not a nuclear-data evaluation, and not expected to beat an R-matrix evaluation such as ENDF/B.
- Not valid for other reactions, or for energies outside its training range.
- Not used to compute reactivities, plasma conditions or anything apparatus-related.

---

## 5. Candidate models

All models are compared on identical grouped folds.

| ID | Model | Role |
|---|---|---|
| M0 | Per-reaction constant log S (training-fold mean) | Null baseline: "Gamow factor only" |
| M1 | Per-reaction polynomial in log E (degree 1–4 chosen by inner CV), Ridge-regularised | Classical S-factor fit |
| M2 | k-nearest neighbours on (reaction, log E) | Non-parametric baseline |
| M3 | Random Forest | Ensemble |
| M4 | Extra Trees | Ensemble |
| M5 | GradientBoosting / HistGradientBoosting | Boosting |
| M6 | Gaussian-process regression per reaction (RBF or Matérn kernel + WhiteKernel on log E) | Smooth interpolator with its own posterior uncertainty |
| (M7) | Multilayer perceptron | Only if M3–M6 clearly underfit. Not expected with 300–600 points per reaction |

**Selection rule (fixed before looking at outer-fold results):**
1. Pick the model with the lowest outer-fold MAE in log S.
2. If several are within one standard error of it, prefer the smoother curve (M1/M6 over tree ensembles). Tree ensembles give piecewise-constant S(E), which shows up as steps on the graphs.

**Reference, not a competitor:** the ENDF/B-VIII.0 curve. Its evaluations were fitted to many of these same experiments, so agreement between ENDF and our test data is **not** an independent benchmark. It is reported for context only.

---

## 6. Evaluation plan

### 6.1 Splits (preventing leakage)
- **Unit of independence:** the EXFOR entry, i.e. one experiment or publication. Subentries of the same entry share normalisation and detector systematics, so they always stay together.
- **Outer loop:** `StratifiedGroupKFold` (k = 5), grouped by entry and stratified by reaction, so every fold tests every reaction.
- **Inner loop:** `GroupKFold` on the outer-training part, for hyperparameters (nested CV). All reported metrics come from the outer folds only.
- Fixed seed. The fold assignment is saved to `data/processed/splits.csv`.
- The final model is refitted on all quality-checked data using the selected hyperparameters.

### 6.2 Generalisation studies (reported, not used for model selection)
- **Energy extrapolation:** for each reaction, hold out the lowest 15 % and the highest 15 % of the energy range. This measures how quickly the error grows outside the training range, which is the evidence for the domain refusal in §6.5.
- **Chronological:** train on entries up to 1990, test on later ones.
- **Leave-one-reaction-out:** expected to fail. Reported to show *why* the app refuses predictions for unseen reactions.

### 6.3 Metrics
At fixed E, a residual in log₁₀ S equals the residual in log₁₀ σ, so the metrics are computed in log S:
- MAE and RMSE in dex, plus the equivalent typical multiplicative error 10^MAE.
- R² on log₁₀ S (with a note on why R² on log₁₀ σ would be misleadingly high).
- Median absolute percentage error in σ.
- Uncertainty-normalised residuals z = (ŷ − y)/u on points that have stated uncertainties: mean z², and the fraction with |z| < 1 and |z| < 2.
- Breakdowns by reaction, by energy decade and by experiment. The per-entry median residual exposes normalisation offsets between experiments.
- The same metrics for ENDF/B-VIII.0 on the held-out points, with the caveat from §5.

### 6.4 Prediction uncertainty
- **Method:** grouped split-conformal intervals on log S, built from out-of-fold residuals (Lei et al., 2018). The exchangeability caveat for grouped data is documented.
- **Validation:** empirical coverage of the nominal 68 % and 90 % intervals is checked on the outer folds, per reaction.
- **When it is shown:** only if coverage is within ±5 percentage points of nominal. Otherwise the API returns `uncertainty: null` with the reason. The M6 posterior has to pass the same test before it can be used.

### 6.5 Validity domain (enforced in the backend, unit-tested)

| Condition | API status | Value returned? |
|---|---|---|
| Reaction not in the trained set | `unsupported_reaction` | No |
| E_cm outside [min, max] of the training data for that reaction | `out_of_domain` | No |
| E_cm below the screening cutoff | `out_of_domain`, with explanation | No |
| Inside the range but the nearest training energy is more than 0.15 dex away | `sparse_data` warning | Yes, flagged |
| Otherwise | `ok` | Yes, with interval if validated |

Energies can be supplied in CM or lab frame; lab energies require the projectile and target to be specified. The server does the conversion.

---

## 7. Physics module scope (Stage 4)

- **Nuclide catalog (from AME2020):** Z, N, A, symbol, element name, atomic mass ± uncertainty, a flag for `#` (systematics, not measured) values, source and URL. A missing mass makes the calculation refuse, with a clear message. No value is ever invented.
- **Particle catalog (conceptual):** γ, n, p, d, t, h (³He) and α. Each one links to its AME2020 nuclide (γ is massless) and carries a visual style and an `illustrative` flag.
- **Reaction catalog (curated JSON):** reactant pair, products, ENDF file and MT number, EXFOR folders, energy window and references, for the reactions that have data.
- **Calculations:**
  - Composition.
  - Q = (Σm_initial − Σm_final)c², from atomic masses. Total Z is conserved, so the electron masses cancel; electron-binding differences are below 0.1 keV for Z ≤ 5 and are neglected, as documented with Lunney et al. (2003). Mass uncertainties are propagated.
  - Binding energy per nucleon.
  - Conservation check (Z and A) for a user-proposed channel.
  - **Energetically allowed two-body channels:** for a target + projectile pair, enumerate the light ejectiles {γ, n, p, d, t, h, α} whose residual exists in AME2020, with Q > 0 or a threshold. These are labelled *energetically allowed*, not *observed*.
  - Product energy partition at negligible incident energy: non-relativistic momentum sharing, labelled as an approximation.
  - Coulomb-barrier estimate shown as a range (r₀ = 1.2–1.5 fm), labelled educational.
  - Gamow energy, Sommerfeld parameter, and lab↔CM conversion.
- **Tests:**
  - Q-values against ENDF QI (≤ 2 keV).
  - D–T energy partition (≈ 14.1 / 3.5 MeV).
  - Unit conversions.
  - Refusal when a mass is missing.
  - Rejection of channels that do not conserve charge.

---

## 8. Visualization and UI (Stages 8–9)

- **3D scene (Three.js):**
  - Pinned version, vendored into `frontend/vendor/` so the app also works offline.
  - Nucleons drawn as packed spheres (illustrative), with element and particle labels.
  - The projectile drawn as a glowing particle stream.
  - Controls: nucleus colour and size, beam colour and width, animation speed, brightness, play/pause/reset, and display mode (3D or flat).
  - The scene respects `prefers-reduced-motion`.
  - A permanent banner reads: *"Illustrative animation, not to scale, not a physical simulation."*
- **Graphs (Plotly.js):**
  - σ(E) / S(E) toggle on log–log axes.
  - EXFOR points coloured by experiment, with error bars and hover text (author, year, EXFOR entry link).
  - The ENDF curve, the ML curve with its validated band, and a shaded validity domain.
  - Built-in PNG download.
  - Plotly is preferred over Chart.js because it handles log axes, error bars and per-point hover metadata out of the box.
- **Panels:** A–H as specified in the brief. Results show loading, error and stale states; a result is greyed out as soon as its inputs change.
- **Serving:** FastAPI serves the frontend from the same origin. One command runs the whole app and no CORS setup is needed.
- **Accessibility:** WCAG AA contrast and keyboard-operable controls.

---

## 9. Architecture

This refines the suggested structure in the brief:

```
FusionML-Explorer/
├── backend/
│   ├── main.py                    # FastAPI app; mounts /api and the static frontend
│   ├── api/ (routes.py, schemas.py)
│   ├── catalog/ (reactions.json, particles.json)
│   ├── physics/ (constants.py, nuclear_properties.py, reaction_properties.py, calculations.py)
│   ├── data_pipeline/ (ame.py, exfor_tables.py, endf.py, qa.py, build_dataset.py)
│   ├── ml/ (feature_engineering.py, training.py, evaluation.py, inference.py, model_registry.py, domain.py)
│   ├── visualization/ (simulation_config.py)
│   └── utils/ (validation.py, logging_config.py)
├── frontend/ (index.html, styles/, scripts/, vendor/, assets/)
├── data/
│   ├── raw/ (ame2020/, exfortables_py/, endf-b-viii.0/)
│   ├── processed/ (dataset, QA log, splits)
│   └── metadata/sources.json      # URL, retrieval date, SHA-256, version/commit, licence
├── models/                        # joblib model + model_card.json (metrics, data hash, library versions)
├── scripts/ (fetch_data.py, build_dataset.py, train.py, evaluate.py)
├── research/stage1/               # this feasibility probe
├── notebooks/  tests/  docs/
├── requirements.txt  README.md  .gitignore
```

**Changes from the suggested structure:**
- `data_pipeline/` is separate from `ml/`.
- Catalogs are data files, not code.
- `scripts/` holds the command-line entry points.
- `ml/domain.py` isolates the validity rules.
- The frontend is served by the backend.

**Reuse of `Trial Fismod.py`:**
- Its `CoreSettings`, `BeamSettings` and `SimulationConfig` Pydantic models move into `backend/visualization/simulation_config.py`.
- Its hard-coded `ELEMENTS` dict is replaced by the AME2020 catalog.
- Its `PUT /config` currently returns HTTP 200 with an error body for unknown elements. It will return a proper 4xx error instead.

**API** (prefix `/api`; Swagger UI at `/docs`): `GET /health`, `GET /elements`, `GET /particles`, `GET /supported-reactions`, `GET|PUT /config`, `POST /visualization/config`, `POST /physics/reaction`, `POST /physics/q-value`, `POST /ml/predict`, `GET /ml/model-info`, `GET /ml/metrics`, `GET /data/sources`, `GET /data/available`, `POST /ml/plot-data`.
**Error codes:** 422 for validation failures, 404 for an unknown nuclide, 422 with an explanation for an unsupported reaction or domain, and 503 if no trained model is present.

**Environment:**
- Python 3.13.7.
- Already installed: FastAPI 0.165.0, Uvicorn 0.55.0, Pydantic 2.14.4, NumPy 2.3.3, pandas 2.3.3, scikit-learn 1.7.2, SciPy 1.16.2, joblib 1.5.2.
- Missing: `pytest` and `httpx` (needed by FastAPI's TestClient).
- Stage 3 sets up a project virtual environment with pinned versions.

---

## 10. Roadmap and acceptance criteria

| Stage | Deliverables | Done when |
|---|---|---|
| 3 Structure & environment | Folder tree, pinned `requirements.txt`, venv instructions, `.gitignore`, `git init` | `pytest` runs and `uvicorn backend.main:app` answers `/api/health` |
| 4 Catalog & physics | AME2020 parser, nuclide/particle/reaction catalogs, calculations | Q-value tests match ENDF within 2 keV; a missing mass is refused |
| 5 Data pipeline | `fetch_data.py` with checksums, EXFOR table and ENDF parsers, QA log, processed dataset and splits | The QA log lists every excluded table with a reason, and the counts reproduce §3.1–3.2 |
| 6 ML | Features, nested grouped CV of M0–M6, selection, conformal calibration, model card | `MODEL_EVALUATION.md` is generated from the saved results; domain refusals are tested |
| 7 API | Endpoints and schemas | Contract tests pass for every endpoint, including unsupported inputs |
| 8 Frontend | Layout, panels, API client, loading/error/stale states | Works at desktop and phone widths |
| 9 Visualization | Three.js scene and controls | Every control visibly changes the scene; reduced-motion is respected |
| 10 Integration | Graphs with EXFOR, ENDF and ML layers, provenance tooltips | End-to-end smoke test passes |
| 11 Testing | Full pytest suite | All tests pass |
| 12 Documentation | README plus the five docs | Setup instructions verified in a clean virtual environment |

---

## 11. Limitations and risks

- **Four reactions only.** Predictions for other reactions are refused by design.
- **Experiments disagree on normalisation,** which leaves irreducible scatter. The model learns a data consensus, not "the true σ".
- **The ENDF comparison is not independent** of the experimental data (§5).
- **The low-energy screening region is excluded from training,** so the app says nothing about bare-nucleus S-factors below 10 keV.
- **`exfortables_py` is under active development.** Its README warns that formats may change. Mitigation: pinned commit, SHA-256 checksums, and parser tests on fixture files.
- **IAEA web services refuse scripted access.** Mitigation: the IAEA's own GitHub mirrors; provenance links still point to `nds.iaea.org`.
- **Licence:** `exfortables_py` is CC BY-SA 4.0. Derived tables stored in the repository must carry attribution and the same licence.
- **The Bosch–Hale curve** is added only if its coefficients are transcribed from the primary source.
- **The visualization is qualitative,** and the UI says so on screen.

---

## 12. Decisions needed before Stage 3

| ID | Decision | Recommendation |
|---|---|---|
| D1 | Reaction scope for the ML model | **Core 4** (D–T, both D–D branches, D–³He). An extended scope would add ⁶Li(p,³He), ⁷Li(p,α), ⁶Li(d,α) and ¹¹B(p,α), which have 20–29 EXFOR tables each, but p–¹¹B mixes channel definitions (α₀, α₁, 3α) that are hard to reconcile. T–T and p–¹¹B stay in the visualizer and Q-value calculator either way |
| D2 | Low-energy training cutoff | **E_cm ≥ 10 keV.** Points below it are shown on graphs but flagged |
| D3 | High-energy training cutoff | **Below the lowest breakup threshold for each reaction**, computed from AME2020: 2.225 MeV for D–T and D–D, 1.461 MeV for D–³He |
| D4 | Project location | `D:\H(elp)TML\FusionML-Explorer\` (already created), with `git init` in Stage 3 |
