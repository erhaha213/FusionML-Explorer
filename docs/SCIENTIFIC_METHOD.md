# Scientific method

**Contents:**
- Sections 1–8: the physics calculator.
- Section 9: the machine-learning method. Its numerical results are in [MODEL_EVALUATION.md](MODEL_EVALUATION.md), which is generated from the saved evaluation.
- Section 10: units. Section 11: assumptions and limitations of the whole application.
- The data pipeline is described in [DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md); how to use the app, in [USER_GUIDE.md](USER_GUIDE.md).

Code: `backend/physics/` and `backend/ml/`. Tests: `tests/test_physics_*.py`, `tests/test_ame_parser.py`, `tests/test_catalogs.py`, `tests/test_ml*.py`.

The calculator is educational. It does not compute plasma conditions, reactivities ⟨σv⟩, energy gain, ignition criteria or any apparatus setting.

---

## 1. Input data and constants

| Quantity | Source | Notes |
|---|---|---|
| Atomic masses and uncertainties | AME2020, `mass_1.mas20.txt` (Wang et al., 2021) | Downloaded by `scripts/fetch_data.py` and verified against a pinned SHA-256. 3,558 nuclides, 1,008 of them marked `#` (estimated from systematics) |
| u → MeV, mₑ, α, ħc | CODATA 2022 (Mohr et al., 2025) via `scipy.constants` | Values checked against NIST's CODATA 2022 table |
| Element symbols and names | IUPAC nomenclature | All 119 symbols (n, then Z = 1–118) match the symbols printed in AME2020 |

**Unit conventions:**
- Masses are in u; energies are in MeV, with 1 u = 931.49410372 MeV.
- AME2020's own keV columns use the CODATA 2018 conversion (931494.10242 keV/u, inferred from the neutron and ¹H rows). The difference from CODATA 2022 is 1.3 × 10⁻³ keV per u of mass excess, negligible here.
- We always start from the atomic mass in u, which is the quantity the evaluation actually adjusts.

**Estimated masses:** an AME2020 value marked `#` is never treated as measured.
- Every result built on one carries `uses_estimated_masses = true` and names the nuclides involved.
- Calculations accept `allow_estimated=False` to refuse such inputs instead.
- A nuclide absent from AME2020 (e.g. the dineutron) raises `NuclideNotFoundError`. No mass is ever substituted.

## 2. Atomic and nuclear masses

AME2020 tabulates **atomic** masses (neutral atoms). The bare-nucleus mass is

  M_nuc = M_atom − Z·mₑ + B_e(Z)/c²,

where B_e(Z) = 14.4381·Z^2.39 + 1.55468×10⁻⁶·Z^5.35 eV is the total electron binding energy. This fit is attributed to Lunney, Pearson & Thibault (2003); its coefficients were cross-checked in later literature. It is approximate (about 15 eV for H, against the exact 13.6 eV), which is negligible next to nuclear masses.

**Validation:** nuclear masses for n, p, d, t, ³He and α agree with CODATA 2022's independently adjusted particle masses to within 5 eV.

## 3. Q-values

  Q = (Σ M_initial − Σ M_final)·c², using AME2020 **atomic** masses.

- Charge is conserved, so the electron rest masses cancel. The small difference in electron binding energies between the two sides is reported separately (`electron_binding_difference_MeV`, e.g. −47 eV for D–T) and not added. This is the usual convention for reaction energies from atomic masses.
- Photons count as massless.
- Before any mass is looked up, the reaction must conserve Z and A; otherwise it is rejected with `ConservationError`.
- **Uncertainty:** mass uncertainties are combined in quadrature, together with the u→MeV uncertainty. AME2020 correlations are not in the mass table and are not included. For light nuclei the result is below 1 eV either way.

**Validation against ENDF/B-VIII.0 (MF3 QI):**

| Reaction | This work (MeV) | ENDF/B-VIII.0 (MeV) |
|---|---|---|
| ³H(d,n)⁴He | 17.589300 | 17.5893 |
| ²H(d,n)³He | 3.268909 | 3.2691 |
| ²H(d,p)³H | 4.032664 | 4.0329 |
| ³He(d,p)⁴He | 18.353055 | 18.354 |

The tests require agreement within 2 keV; the actual agreement is within about 1 keV. The residual difference fits with the older mass tables used in the 1995–2001 evaluations.

## 4. Binding and separation energies

- **Binding energy:** B = [Z·M(¹H) + N·M(n) − M(A,Z)]·c², from atomic masses.
  - This is the convention behind AME2020's own B/A column. We confirmed it empirically: across all 2,548 measured (non-`#`) nuclides with A ≥ 2, our B/A reproduces AME's to within 0.00016 keV per nucleon. Adding an electron-binding correction would instead create differences of up to 4.5 keV per nucleon for superheavy elements.
- **Separation energy** for emitting particle x: S_x = [M(A−a, Z−z) + M(x) − M(A,Z)]·c².
  - S_x < 0 means the nucleus is unbound to emitting x. Channels report such products, for example ⁵He (unbound to n) and ⁸Be (unbound to α, S_α ≈ −92 keV).

## 5. Kinematics

**Lab ↔ centre of mass** (target at rest, nuclear masses m₁ projectile and m₂ target; exact relativistic):

  E_cm = √((m₁ + m₂)² + 2·m₂·T_lab) − m₁ − m₂,  T_lab = [(E_cm + m₁ + m₂)² − (m₁ + m₂)²] / (2·m₂).

Example: a 108 keV deuteron on tritium gives E_cm = 64.76 keV. This is the energy at which ENDF/B-VIII.0 has its D–T cross-section maximum.

**Energy sharing between two products** (centre-of-mass frame, products in their ground states). With W = m₁ + m₂ + E_cm, product 3 receives

  T₃ = (W² + m₃² − m₄²)/(2W) − m₃,

which at E_cm = 0 reduces to T₃ = Q(Q + 2m₄)/(2W). The non-relativistic estimate T₃ ≈ Q·m₄/(m₃ + m₄) is reported alongside.

For D–T at rest:
- Exact: neutron 14.028 MeV, α 3.561 MeV.
- Non-relativistic: 14.048 and 3.541 MeV.

The familiar "14.1 / 3.5 MeV" is a rounded version of these. The calculation is refused for final states with more than two products, where there is no unique split, and below threshold.

## 6. Coulomb barrier and Gamow factor (educational)

**Coulomb barrier** (touching uniform spheres):

  V_C = (e²/4πε₀)·Z₁Z₂ / [r₀(A₁^⅓ + A₂^⅓)],  e²/4πε₀ = αħc = 1.439965 MeV·fm.

- The radius parameter r₀ is a convention, so the app shows a **range** for r₀ = 1.2–1.5 fm. For D–T that is 0.36–0.44 MeV.
- The barrier is zero for a neutron and undefined for a photon.
- The UI states that fusion at lower energies proceeds by quantum tunnelling.

**Gamow energy and Sommerfeld parameter:**

  E_G = 2μc²(παZ₁Z₂)²,  η = αZ₁Z₂·√(μc²/2E),  2πη = √(E_G/E).

These define the astrophysical S-factor used by the ML model: σ(E) = S(E)/E · exp(−√(E_G/E)).

**Check:** √E_G for D–T is 34.3826 √keV and for D–D 31.3969 √keV, matching the constants B_G used by Bosch & Hale (1992) to within 2 × 10⁻³.

## 7. Reaction channels and breakup thresholds

- **Two-body channels:** for a target + projectile pair, the calculator lists every final state "light ejectile (γ, n, p, d, t, ³He, α) + residual" that conserves Z and A and for which both products have AME2020 masses.
  - Each comes with its Q-value, CM and lab thresholds, and flags for unbound products.
  - The elastic channel is omitted.
  - These are *energetically allowed* channels, not measured ones.
- **Three-body channels:** two light particles (n, p, d, t, ³He, α) plus any residual with a mass.
  - The lowest-threshold three-body channel sets the upper edge of each ML training window (blueprint §4.4). Above it, a measured "(d,n)" or "(d,p)" cross-section could include multi-body events.

| Reaction | Lowest breakup channel | Threshold E_cm | ML training window |
|---|---|---|---|
| ³H(d,n)⁴He | ³H(d,np)³H | 2224.6 keV | 10 – 2224.6 keV |
| ²H(d,n)³He, ²H(d,p)³H | ²H(d,np)²H | 2224.6 keV | 10 – 2224.6 keV |
| ³He(d,p)⁴He | ³He(d,2p)³H | 1460.8 keV | 10 – 1460.8 keV |
| ¹¹B(p,2α)⁴He | the three-α final state itself, Q = +8.682 MeV | 0 (open at all energies) | none; the window calculation refuses it |

The D–T and D–D thresholds equal the deuteron binding energy (2.224566 MeV), as they should. The p–¹¹B result is part of why that reaction is outside the v1 ML scope.

## 8. Reaction notation and catalogs

- **Notation:** strings such as `³H(d,n)⁴He`, `³H(t,2n)⁴He` and `¹¹B(p,2α)⁴He` are generated from target, projectile and products. The residual is the heaviest product; the remaining ejectiles are grouped with their multiplicity. Notation therefore cannot disagree with the physics.
- **Particle catalog** (`backend/catalog/particles.json`): γ, n, p, d, t, ³He and α. Each links to its AME2020 nuclide; visual hints are defaults for the illustrative animation.
- **Reaction catalog** (`backend/catalog/reactions.json`): nine reactions.
  - Four are `ml_supported`: D–T, both D–D branches and D–³He. These name their ENDF/B-VIII.0 MF3/MT reference and their EXFOR table folders.
  - The other five carry a written `unsupported_reason`.
  - The catalog is validated for conservation when it is loaded.

## 9. Machine-learning method

Code: `backend/ml/`. Tests: `tests/test_ml.py`, `tests/test_ml_workflow.py`, `tests/test_artifact_consistency.py`. Results: [MODEL_EVALUATION.md](MODEL_EVALUATION.md).

**Why a model at all.** Each measurement covers a limited energy range, experiments disagree in normalisation by several per cent, and about half of the points have no stated uncertainty. The model is a data-driven *consensus curve* through these measurements, with an honest estimate of how far a new measurement is likely to fall from it. It is a regression problem in one variable per reaction (energy). The questions that matter are therefore:
- what to learn (section 9.1);
- how to evaluate it without leaking information between experiments (9.4);
- how to state its uncertainty (9.7);
- where it may be used at all (9.8).

The choice of algorithm matters less.

### 9.1 Task and target

For a supported reaction r and a centre-of-mass energy E inside the validity domain, the model predicts what an **independent new experiment** would measure:

  y = log₁₀ S_r(E), with S in keV·b,  and  σ̂_r(E) = 10^ŷ / E · exp(−√(E_G,r / E)).

Dividing out the Gamow factor is exact and invertible (section 6). The model therefore learns only the slowly varying nuclear part, not the known Coulomb penetration.

### 9.2 Features

| Feature | Definition | Used by |
|---|---|---|
| `log10_E_keV` | log₁₀ E_cm | all models |
| `two_pi_eta` | √(E_G/E) | global models |
| `log10_E_over_VC` | log₁₀(E/V_C), with V_C the touching-spheres barrier at r₀ = 1.2 fm | global models |
| `Z1Z2`, `reduced_mass_u`, `q_value_MeV`, `compound_Z`, `compound_A`, `ejectile_is_neutron` | reaction descriptors from AME2020 | global models |

- With four reactions the descriptors act as identifiers. Section 7.3 of the evaluation tests this explicitly.
- Experiment year, laboratory and target material are not features, so that experiment-specific biases cannot be memorised.

### 9.3 Candidate models

| Key | Model | Form |
|---|---|---|
| M0 | constant S per reaction | baseline: "Gamow factor only" |
| M1 | polynomial in log E per reaction, ridge-regularised | classical S-factor fit; degree 1–6 tuned (the blueprint proposed 1–4; widened so that the inner grid search, not a prior choice, limits the degree) |
| M2 | k-nearest neighbours in log E per reaction | non-parametric |
| M3 | random forest, all reactions | ensemble |
| M4 | extra trees, all reactions | ensemble |
| M5 | histogram gradient boosting, all reactions | boosting |
| M6 | Gaussian process in log E per reaction (constant × RBF + white noise; hyperparameters by marginal likelihood) | smooth Bayesian interpolator |

#### How the selected model (M6, Gaussian process) works

For one reaction, write x = log₁₀ E and let y be the standardised target (log₁₀ S minus its mean, divided by its standard deviation σ_y; `normalize_y=True`). The Gaussian process puts a prior on the unknown function f(x): any finite set of values f(x₁), …, f(xₙ) is jointly Gaussian with zero mean and covariance

  k(x, x′) = c² · exp(−(x − x′)² / 2ℓ²) + σ_n² · δ(x, x′).

- **c²** (signal variance) sets how far f may wander from the mean.
- **ℓ** (length scale, in units of log₁₀ E) sets how far apart two energies can be and still have strongly correlated S-factors. Large ℓ means a slowly varying curve; small ℓ allows structure such as a resonance peak.
- **σ_n²** (white noise) is the part of the data that a smooth curve cannot explain: scatter within and between experiments.

Given the training points (X, y), the prediction at a new energy x* is the posterior mean

  ŷ(x*) = k*ᵀ (K + σ_n² I)⁻¹ y,

where K is the kernel matrix of the training energies (signal part) and k* holds the covariances between x* and each training energy. The prediction is a weighted average of the measurements, with weights set by the kernel. It is smooth by construction.

The three hyperparameters θ = (c², ℓ, σ_n²) are not grid-searched. They are fitted by maximising the log marginal likelihood

  log p(y | X, θ) = −½ yᵀ (K_θ + σ_n² I)⁻¹ y − ½ log |K_θ + σ_n² I| − (n/2) log 2π.

The first term rewards fitting the data and the second penalises complexity. The optimiser starts from the initial values and from 3 random restarts, within bounds ℓ ∈ [0.03, 5] and σ_n² ∈ [10⁻⁶, 1] (standardised units), with a fixed random seed (Rasmussen & Williams, 2005, ch. 2 and 5). The fitted values for each reaction, and the scatter they imply in dex (σ_n · σ_y), are listed in [MODEL_EVALUATION.md](MODEL_EVALUATION.md) §4.

**Why the GP's own error bars are not shown.** A Gaussian process also gives a predictive variance. That variance assumes independent noise on every point. Here the noise is not independent: all points from one experiment share its normalisation offset, so they are strongly correlated. The GP variance would therefore be too narrow, and it is not used. The intervals come from the grouped conformal method in section 9.7, which is calibrated on whole held-out experiments.

**Why not a physics model.** R-matrix fits describe these reactions with physical parameters, and they are what evaluations such as ENDF/B-VIII.0 use. The GP makes no physical assumption beyond smoothness in log E. That makes it a useful comparison with the evaluation, not a replacement for it (section 11).

Implementation:
- `PerReactionRegressor` fits one copy of a base estimator per reaction.
- `GlobalRegressor` fits one estimator on all reactions and refuses reactions it was not trained on.
- Both are scikit-learn compatible, so cloning, grid search and persistence work normally.

### 9.4 Protocol (no leakage)

1. **Outer loop:** the 5 grouped folds from Stage 5. One EXFOR entry is never split, and each fold contains every reaction.
2. **Inner loop:** grid search over `StratifiedGroupKFold(4)` on the outer-training part only, scoring MAE in log₁₀ S.
3. **Metrics:** every reported metric is computed from outer-fold predictions.
4. **Leakage test:** `tests/test_ml.py` changes every target in one outer fold and checks that that fold's predictions do not change.

### 9.5 Selection rule (fixed in the blueprint before results)

1. Take the lowest mean outer-fold MAE.
2. If a smooth model (M1 or M6) lies within one standard error of that best result, take the best smooth model instead. Tree ensembles produce piecewise-constant S(E).

### 9.6 Final model

The selected model's hyperparameters are chosen by grid search over the 5 outer folds on all training data, and the model is refitted on all of it.

It is saved with joblib (`models/sfactor_model.joblib`, not committed) together with:
- reaction descriptors;
- validity domains;
- conformal half-widths and their validation flags;
- versions and dataset checksum.

`models/model_card.json` holds the same information without the estimator. joblib files are pickles: only load files made by `scripts/train.py`.

### 9.7 Uncertainty: grouped conformal prediction intervals

- **Half-widths:** per reaction, the split-conformal quantile q of |residual| in log₁₀ S at 68 % and 90 %, computed from the out-of-fold residuals (Lei et al., 2018).
- **Validation:** coverage is cross-validated. For each outer fold, q is computed from the *other* folds' residuals, i.e. from different experiments, and the fraction of that fold's points inside ŷ ± q is counted.
- **When shown:** only if coverage is within ±5 percentage points of nominal at both levels. Otherwise no interval is shown.
- **Meaning:** the range where a new independent measurement is expected to fall, including the scatter between experiments. It is not a confidence interval for the true S.
- **Assumption:** the experiments are exchangeable as groups.

### 9.8 Validity domain

| Status | Condition | Value returned? |
|---|---|---|
| `unsupported_reaction` | not one of the four trained reactions | no |
| `out_of_domain` | below 10 keV, at or above the breakup threshold, or outside the energy range covered by training data | no |
| `sparse_data` | nearest training energy more than 0.15 dex away | yes, flagged |
| `ok` | otherwise | yes |

Energies can be given in the CM frame, or in the lab frame for the catalog projectile (deuteron) on a target at rest. Lab energies are converted with exact kinematics.

The lower limit of 10 keV keeps out the region where electron screening in the target enhances the measured cross-section (blueprint §4.4). The upper limit is the lowest breakup threshold (section 7). The training-data range is narrower than the window for some reactions (e.g. ³He(d,p)⁴He has data only up to 863 keV), and the narrower range applies: the model never extrapolates in energy.

### 9.9 Metrics

All metrics use residuals r = ŷ − y in log₁₀ S ("dex"), computed from outer-fold predictions only.

| Metric | Definition | How to read it |
|---|---|---|
| MAE | mean \|r\| | 0.037 dex means a typical factor 10^0.037 ≈ 1.09, i.e. about 9 % |
| RMSE | √(mean r²) | weights large misses more than MAE |
| R² | 1 − Σr² / Σ(y − ȳ)², within one reaction | share of the variation of log₁₀ S explained; pooled R² over reactions is not used (it mostly reflects the different S magnitudes of the reactions) |
| Typical factor | 10^MAE | multiplicative error |
| z | r / (stated experimental uncertainty in dex), where one is given | \|z\| < 1 for 68 % of points would mean the model agrees with each experiment within its stated uncertainty |

**Why log space.** S and σ are positive and their errors are multiplicative. A 5 % normalisation error is the same 0.021 dex at every energy, while in linear units it would be dominated by the largest values. At fixed energy a residual in log₁₀ S equals the residual in log₁₀ σ, because the Gamow factor is known exactly.

**Why experimental uncertainties are not fit weights.** About half of the points have none. Weighting only the others would let a few experiments with very small stated uncertainties dominate, and section 4 of the evaluation shows that the scatter between experiments is much larger than those uncertainties. The uncertainties are used only in the z diagnostics.

## 10. Units

| Quantity | Unit in the API and data | Notes |
|---|---|---|
| Atomic and nuclear masses | u (unified atomic mass unit); MeV/c² where stated | 1 u = 931.49410372 MeV (CODATA 2022) |
| Q-values, binding and separation energies, kinetic energies of products | MeV | |
| Reaction and projectile energies | keV | `E_cm_keV`: centre of mass; `E_lab_keV`: projectile kinetic energy, target at rest |
| Cross-section σ | b (barn, 10⁻²⁴ cm²) | |
| S-factor | keV·b; also given in MeV·b | 1 MeV·b = 1000 keV·b |
| Model residuals and interval half-widths | dex (decades of log₁₀ S) | factor 10^dex |
| Coulomb barrier | MeV | shown as a range over r₀ = 1.2–1.5 fm |
| Gamow energy E_G | keV | |
| Visualization settings | none (relative, illustrative) | not physical quantities |

Every API field carries its unit in its name (`_MeV`, `_keV`, `_b`, `_keVb`, `_u`, `_dex`).

## 11. Assumptions and limitations

**Physics calculator**
- Masses are AME2020 values; estimated (`#`) masses are flagged and can be refused. No mass is ever invented.
- Q-values use atomic masses; the electron-binding difference is reported, not added (section 3).
- Kinematics assume a target at rest and products in their ground states. Excited final states, angular distributions and three-body energy sharing are not computed.
- The Coulomb barrier and the Gamow energy are educational estimates (touching spheres, point charges). They do not give reaction rates.

**Data**
- The training data are what EXFOR holds for four reactions after quality control. Experiments disagree in normalisation, and some have no stated uncertainty ([DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md) §10).
- Curated decisions (excluded or kept tables) are documented with their evidence. They are judgements, made before the model was trained.

**Machine-learning model**
- Four reactions only, 10 keV to the breakup threshold, and only inside the energies covered by training data. Everything else is refused, not answered.
- It is a smooth consensus of experiments, not a nuclear-data evaluation. It does not replace ENDF/B or R-matrix analyses, and it has no physics of resonances beyond smoothness.
- Electron screening below 10 keV, target-material effects and plasma conditions are outside the model.
- Intervals are validated for a *new measurement* resembling the held-out experiments. They have one width per reaction and level; they do not widen where data are sparse, which is why sparse regions are flagged separately (section 9.8).
- The evaluation is cross-validation on the available experiments. There is no independent test set from future experiments, so the stated accuracy is an estimate for experiments like the existing ones.

**Visualization**
- The animation is illustrative: not to scale, no physical trajectories, timings or rates. Its controls have no physical meaning, and nothing in it describes or recommends real apparatus.
