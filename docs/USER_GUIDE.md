# User guide

This guide explains how to use the FusionML Explorer web interface and how to read what it shows. Installation and the command-line steps are in the [README](../README.md). The physics and the model are explained in [SCIENTIFIC_METHOD.md](SCIENTIFIC_METHOD.md), and the model's measured accuracy is in [MODEL_EVALUATION.md](MODEL_EVALUATION.md).

FusionML Explorer is an educational tool. Its animation is illustrative. Its numbers come from published nuclear data, and its predictions come from a model whose accuracy has been measured. It contains no information about building or operating fusion apparatus, beams, accelerators, plasmas or reactors.

## Contents

1. [Starting the application](#1-starting-the-application)
2. [The screen at a glance](#2-the-screen-at-a-glance)
3. [Choosing a reaction](#3-choosing-a-reaction)
4. [Visual parameters and the visualization](#4-visual-parameters-and-the-visualization)
5. [The cross-section graph](#5-the-cross-section-graph)
6. [Nuclear and reaction data](#6-nuclear-and-reaction-data)
7. [ML prediction](#7-ml-prediction)
8. [Learn, Data sources and About](#8-learn-data-sources-and-about)
9. [Units and notation](#9-units-and-notation)
10. [Keyboard use and accessibility](#10-keyboard-use-and-accessibility)
11. [What the tool does not do](#11-what-the-tool-does-not-do)
12. [Troubleshooting](#12-troubleshooting)
13. [Using the API directly](#13-using-the-api-directly)

## 1. Starting the application

The backend serves the web interface, so only one program needs to run. From the `FusionML-Explorer` folder, with the virtual environment set up as described in the README:

```powershell
python scripts/fetch_data.py
```

```powershell
python scripts/build_dataset.py
```

```powershell
python scripts/train.py
```

```powershell
python -m uvicorn backend.main:app
```

Then open **http://127.0.0.1:8000/** in a current version of Edge, Chrome, Firefox or Safari.

The first three commands are needed only once:
- `fetch_data.py` downloads and verifies the source data. These files are not distributed with the project.
- `build_dataset.py` builds the processed dataset in `data/processed/`. The project already contains these files, and a rebuild reproduces them exactly, so you may skip this step.
- `train.py` trains the model, which takes about 5 minutes. The model file is not distributed with the project.

After that, only the last command is needed to start the application.

The chip at the right of the header shows the state of the backend:

| Chip | Meaning |
|---|---|
| **Data & model ready** | Everything the interface needs is present. |
| **Missing: …** | Some files are missing, for example `Missing: dataset, model`. The panels that need them say so, and the rest work normally. [Section 12](#12-troubleshooting) gives the command that creates each file. |
| **Backend unreachable** | The page could not reach the API. Check that uvicorn is running and that the address is right. |

## 2. The screen at a glance

On a wide screen the interface has three columns:

| Left | Centre | Right |
|---|---|---|
| **Reaction**: choose what to look at | **Visualization**: illustrative 3D or 2D animation | **Nuclear & reaction data**: calculated properties |
| **Visual parameters**: appearance only | **Cross-section data**: measured, evaluated and ML data on one graph | **ML prediction**: the model's prediction at an energy you choose |

Below the columns are **Learn the physics**, **Data sources** and **About**. The header links jump to these sections. **API docs** opens the interactive API documentation in a new tab.

On a tablet the layout uses two columns, and on a phone one.

When you change the reaction, panels that are waiting for new results are dimmed and marked "updating". A response that arrives late can never replace a newer one. Every panel can fail on its own: if one cannot load, it shows an explanation, and the others keep working.

## 3. Choosing a reaction

The **Reaction** panel has two tabs.

### Curated

**Curated** lists nine fusion reactions. Four of them have an ML model, as well as measured and evaluated data:

| Reaction | Also written |
|---|---|
| ³H(d,n)⁴He | D–T |
| ²H(d,n)³He | D–D, neutron branch |
| ²H(d,p)³H | D–D, proton branch |
| ³He(d,p)⁴He | D–³He |

The other five, such as T–T and p–¹¹B, show the physics calculations only. Their badge, **no ML model**, has a tooltip with the reason. For example, the available measurements are too few, or they mix incompatible channel definitions.

### Build your own

**Build your own** lets you combine any target and incident particle:

1. **Target element** and **Target isotope**. Masses come from AME2020. Isotopes marked **est.** have masses that AME2020 estimates from systematics instead of measuring.
2. **Incident particle (conceptual)**: γ, n, p, d, t, ³He or α.
3. **Final state**. The app lists every two-body final state that conserves charge and nucleon number and exists in the mass table. Exoergic channels show their Q-value. Endoergic channels also show their threshold energy in the centre-of-mass frame. "unbound product" marks a product that falls apart spontaneously.

If a custom reaction is the same as a curated one, for example a deuteron on ³H going to n + ⁴He, the graph and the ML prediction work for it too. Otherwise these two panels explain that curated data exist only for the curated reactions.

### The Selected box

The box under the tabs shows the reaction in A(a,b)B notation, its equation, and badges:
- **ML model available**, **no ML model** or **custom reaction**;
- **exoergic (Q > 0)** or **endoergic (Q < 0)**;
- **estimated masses**, when the Q-value uses AME2020 estimates. The tooltip names the nuclides.

## 4. Visual parameters and the visualization

Everything in **Visual parameters** is marked *visual only*. It changes how the scene looks and has no physical meaning.

| Control | Effect |
|---|---|
| Nucleus colour, Nucleus size | Tint and drawn size of the target nucleus |
| Beam colour, Beam width, Beam glow | Look of the conceptual incoming beam |
| Animation speed | Playback speed; 0 freezes the motion |
| Scene brightness | Overall brightness |
| Display mode | **3D** (perspective) or **2D** (flat projection without perspective) |
| Show labels | Nucleus labels and the proton/neutron legend |
| Show beam | Hides or shows the beam and the incoming particle |
| Reset visuals | Restores the default appearance for the current reaction |

The settings are sent to the backend ("Saved" appears when they are stored), and the backend builds the scene from them. It refuses invalid values. It keeps the settings in memory, so they survive a page reload but not a restart of the server.

### The Visualization panel

The panel shows the target nucleus with its real number of protons and neutrons. It also shows the conceptual incoming particle, and the two products leaving after the reaction.
- **Play**, **Pause** and **Reset** control the animation.
- In 3D you can drag the view to rotate it. You can also click the view and use the arrow keys.
- The summary under the scene lists what is drawn.

The animation is **not to scale and not a physical simulation**. The packing of the nucleons is only a pleasing arrangement, not nuclear structure. Sizes, colours and timing have no physical meaning. The products' directions and speeds are qualitative, except that the lighter product moves faster, as momentum conservation requires.

If the browser has no WebGL, or the graphics context is lost, the panel shows a static SVG drawing with a note that says why. If your system asks for reduced motion, the animation never starts by itself; **Play** still works.

## 5. The cross-section graph

The **Cross-section data** panel plots three kinds of data against the centre-of-mass energy E_cm. Both axes are logarithmic.

| Layer | Drawn as | What it is |
|---|---|---|
| **Measured (EXFOR)** | Filled markers with error bars | Points from published experiments in the EXFOR library, after the quality checks described in [DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md) |
| **Evaluated (ENDF/B-VIII.0)** | Dashed line | The evaluated library's curve, an R-matrix fit to many experiments |
| **ML prediction** | Solid line with two shaded bands | The model's prediction, with its 68 % and 90 % prediction intervals |
| **Points outside training window** | Open circles | Measured points the model was not trained on, shown for comparison |

How to use the graph:
- **Quantity**: choose **S-factor S(E)** or **Cross-section σ(E)**. The S-factor removes the steep Coulomb-barrier factor from σ (see [section 9](#9-units-and-notation)), so differences between experiments and the model are much easier to see.
- **Layers**: the check boxes show or hide each layer.
- **Shaded regions** mark energies where the model is not used:
  - **screening**: below 10 keV, where laboratory data are enhanced by electron screening;
  - **above breakup**: above the lowest threshold where three-body channels open.
- **★** marks your latest prediction from the ML prediction panel. Its bar shows the 90 % interval.
- **Hover** over a point to see its source.
- **Click a measured point** to see its experiment, its EXFOR data set (with a link), its energy and value with uncertainty, how it was reported, and whether it was used for training.
- **Click the ML curve** to predict at that energy. The energy is copied into the ML prediction panel in the centre-of-mass frame.
- **Toolbar** (top right of the graph): zoom, pan and reset the axes. The **camera icon** downloads a PNG of the current view with a legend, named for example `fusionml_dt_S-factor.png`.

Under the graph, a summary describes each layer: its energy range, the ENDF material and reaction numbers, and the band levels. A table lists every experiment with:
- a link to its EXFOR entry;
- whether it reported σ or S;
- its number of points, and how many of them lie inside the training window.

The table holds the same information as the graph, so you can read the data without the chart.

For curated reactions without a model, the summary says which layers are unavailable and why.

## 6. Nuclear and reaction data

This panel shows deterministic calculations. They come from AME2020 masses and CODATA 2022 constants, not from the ML model.

**Target nucleus**
- Element and isotope, Z, A, and the number of protons and neutrons.
- Atomic mass and mass excess, with their AME2020 uncertainties.
- Binding energy per nucleon.
- Whether the nucleus is unbound: for example, ⁸Be emits two α particles.
- Whether its mass is **measured** or **estimated**.

**Reaction**
- Notation, equation and products.
- The conservation check: ΔZ = 0 and ΔA = 0.
- The Q-value with its uncertainty, and the mass difference in u.

**Energy shared by the products** is calculated for reactants at rest (E_cm = 0). It shows how the energy released is split between two products, using exact relativistic two-body kinematics. The last column, **Non-rel.**, gives the non-relativistic estimate for comparison. For D–T the neutron carries about 80 % of the energy.

**Entrance channel**
- **Coulomb barrier**: a range from the touching-spheres estimate with r₀ = 1.2–1.5 fm. The radius parameter is a convention, so no single value is given.
- **Gamow energy E_G**: the energy scale of the tunnelling factor.
- **Lowest breakup**: the first channel with three or more bodies, and its threshold.

These are textbook quantities for understanding the reaction. They say nothing about how to produce it.

## 7. ML prediction

The **ML prediction** panel asks the model for S(E) and σ(E) at one energy.

1. Type an **Energy** in keV.
2. Choose the frame:
   - **centre of mass**: E_cm, the energy the model uses;
   - **lab (projectile)**: the kinetic energy of the incident deuteron with the target at rest. The app converts it to E_cm with exact kinematics and shows both.
3. Press **Predict** (or Enter).

The hint under the field gives the energy range in which the model is validated for the selected reaction.

### Status

Every answer has a status:

| Status | Badge | What you get |
|---|---|---|
| `ok` | inside validated domain | A prediction with intervals |
| `sparse_data` | sparse data: less reliable | A prediction with intervals, and a warning: the nearest training energy is more than 0.15 dex (a factor of 1.4) away, so the model is interpolating across a gap in the data |
| `out_of_domain` | outside validated domain | **No value.** The reason says which limit was crossed: below 10 keV, at or above the breakup threshold, or outside the energies covered by training data |
| `unsupported_reaction` | no model for this reaction | **No value.** The model was not trained on this reaction |

The model never extrapolates. It refuses a request rather than guess. For example:
- D–T at 5 keV is refused, because it is below the 10 keV cutoff.
- D–³He at 1,000 keV is refused, because the training data for D–³He end below that energy.

### Reading a prediction

- **S-factor** in keV·b, and **Cross-section σ** in barns. σ is computed from S with the Gamow factor, so the two are consistent.
- **E_cm** and **E_lab**: the energy in both frames.
- **Prediction intervals for a new measurement**: the 68 % and 90 % ranges for S and σ.
  - The **Width · coverage** column gives the half-width as a factor (for example ×1.10 means "within a factor of 1.10 either way"). It also gives the coverage measured in cross-validation (CV).
  - These are *conformal* intervals, validated on experiments the model never saw. They describe where a new, independent measurement is expected to fall, including the typical disagreement between experiments. They are **not** confidence intervals for the true value.
- **Reference comparison** puts the prediction beside:
  - the ENDF/B-VIII.0 value at the same energy, with the ratio ML/ENDF;
  - up to three measured points within ±3 % in energy.

  It uses the quantity selected on the graph.

**About the model** opens the model card:
- the model type, the selected candidate, the training data, and the accuracy on unseen experiments;
- for each reaction: the error, R², the energy range and whether its intervals passed validation;
- the model's limitations.

The full comparison of all candidate models is at `/api/ml/metrics` and in [MODEL_EVALUATION.md](MODEL_EVALUATION.md).

### What the model is

The model is a Gaussian process fitted separately for each reaction: it learns log₁₀ S as a smooth function of log₁₀ E_cm. It was trained on 1,203 measured points from 54 experiments. It was selected among seven candidates by cross-validation grouped by experiment, so its quoted accuracy comes from experiments it did not see during training.

It learns a consensus of experiments that do not always agree with each other. It is not an evaluation, and it does not replace ENDF/B or R-matrix analyses. [SCIENTIFIC_METHOD.md §9](SCIENTIFIC_METHOD.md#9-machine-learning-method) explains how it works.

## 8. Learn, Data sources and About

- **Learn the physics**: short explanations of fusion, isotopes, reaction notation, the Q-value, the cross-section and S-factor, the Coulomb barrier and tunnelling, and the three kinds of data. Each topic opens and closes, and cites its sources.
- **Data sources**: every source, with:
  - its version and data type;
  - an integrity check (SHA-256 or a git commit);
  - its licence and the date it was retrieved.

  It also gives the size of the processed dataset. The complete bibliography is [REFERENCES.md](REFERENCES.md).
- **About**: the purpose of the project, its credits and the data licences.

## 9. Units and notation

| Quantity | Unit | Note |
|---|---|---|
| Energies on the graph and in the ML panel | keV | centre of mass unless marked lab |
| Q-value, kinetic energies, barrier | MeV | |
| Atomic mass | u (unified atomic mass unit) | 1 u = 931.494 103 72 MeV/c² (CODATA 2022) |
| Cross-section σ | b (barn) | 1 b = 10⁻²⁸ m² |
| S-factor S(E) | keV·b | σ(E) = S(E)/E · exp(−√(E_G/E)) |
| Model errors and interval half-widths | dex (decades of log₁₀) | 0.037 dex is a factor of 10^0.037 ≈ 1.09 |

Notation: d = deuteron (²H), t = triton (³H), h = helion (³He), α = ⁴He nucleus, n = neutron, p = proton. A(a,b)B means target A, projectile a, light product b and heavy product B.

[SCIENTIFIC_METHOD.md §10](SCIENTIFIC_METHOD.md#10-units) gives all units and conversions.

## 10. Keyboard use and accessibility

- **Skip to content** is the first link on the page. Press Tab once to reach it.
- Every control can be reached with Tab and has an accessible name.
- **Reaction tabs**: Left and Right arrows switch between **Curated** and **Build your own**.
- **Curated reaction list**: arrow keys move through the reactions and select them.
- **3D view**: click or Tab into it, then use the arrow keys to rotate.
- **ML prediction**: Enter in the energy field runs the prediction.
- Results, statuses and errors are announced to screen readers as they appear.
- The graph has a text alternative: the data summary and the table of experiments under it.
- With reduced motion requested by the system, nothing moves until you press **Play**.

## 11. What the tool does not do

- It does not simulate a plasma, a beam or a reactor, and it calculates no apparatus or operating quantity.
- The animation shows no real sizes, speeds, trajectories or timescales.
- The Coulomb barrier is a classical estimate that depends on a radius convention.
- The ML model covers four reactions, from 10 keV up to the end of each reaction's training data. Below 10 keV, laboratory data include electron screening, which the model does not represent.
- Predictions are a statistical summary of past experiments. They inherit those experiments' normalisation disagreements. They are not evaluated nuclear data.

The complete list of assumptions is in [SCIENTIFIC_METHOD.md §11](SCIENTIFIC_METHOD.md#11-assumptions-and-limitations).

## 12. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Header chip says **Backend unreachable** | The backend is not running, or the page was opened from a file or another port. Start `python -m uvicorn backend.main:app` and open http://127.0.0.1:8000/. |
| `Missing: masses` | AME2020 masses not downloaded: `python scripts/fetch_data.py ame2020`. |
| `Missing: EXFOR` or `Missing: ENDF` | Source data not downloaded: `python scripts/fetch_data.py`. |
| `Missing: dataset` | Processed dataset not built: `python scripts/build_dataset.py`. |
| `Missing: model`, or the ML panel says the model is unavailable (HTTP 503) | Model not trained, or its file cannot be read: `python scripts/train.py`. |
| A panel reports a `DataIntegrityError` | A processed file is damaged. The message names the file and the command that rebuilds it. |
| ML panel says **outside validated domain** | Not an error: the energy is outside the range in which the model was validated. The hint under the energy field gives that range. |
| The visualization is a flat drawing with "Static drawing shown" | WebGL is unavailable or was lost. Enable hardware acceleration in the browser, or use another browser. Everything else works without WebGL. |
| The graph area shows an error, but the table below has data | The chart library could not draw. The table lists every point. Reload the page. |
| The page looks out of date after an update, or the graph never appears | The browser is using copies of the scripts cached by an earlier version. Use a hard reload (Ctrl+F5, or Cmd+Shift+R on a Mac) once. The current version marks its files to be revalidated, so after that a normal reload is enough. |
| PowerShell refuses to run `Activate.ps1` | Call the environment's Python directly, for example `.\.venv\Scripts\python.exe -m uvicorn backend.main:app`. |
| `address already in use` when starting the backend | Another program is using port 8000. Start on another port, for example `python -m uvicorn backend.main:app --port 8001`, and open that port. |

The backend writes details of unexpected errors to its console. The browser never sees them.

## 13. Using the API directly

Everything the interface shows comes from a JSON API under `/api`. You can explore and try every endpoint at **http://127.0.0.1:8000/docs**. The README lists the endpoints, gives an example, and describes the error format ([Using the API](../README.md#using-the-api)).
