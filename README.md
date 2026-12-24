# FusionML Explorer

An educational web application about nuclear fusion that combines three separate parts:

1. **An illustrative 3D visualization** of a nucleus and an incoming conceptual particle. It is not to scale and not a physical simulation.
2. **A physics calculator** for nuclear composition, Q-values and kinematics. It uses AME2020 atomic masses and CODATA 2022 constants.
3. **A machine-learning model** that predicts the astrophysical S-factor S(E), and from it the cross-section σ(E), for T(d,n)⁴He, D(d,n)³He, D(d,p)T and ³He(d,p)⁴He. It is trained on EXFOR experimental data and compared with the ENDF/B-VIII.0 evaluation.

This is an educational and computational project. It does not give guidance on fusion apparatus, beams, accelerators, plasmas or reactors.

## Objectives

- **Teach** the physics of light-ion fusion reactions, using a visual and interactive interface: nuclear composition, Q-values, the Coulomb barrier, cross-sections and the S-factor.
- **Keep three kinds of numbers apart:**
  - deterministic calculations from evaluated masses and constants;
  - measured data with their provenance;
  - machine-learning estimates with measured accuracy.
- **Show a complete, honest ML workflow:**
  - curated public data;
  - grouped cross-validation, so that no experiment is in both training and test data;
  - model selection by a rule fixed in advance;
  - calibrated prediction intervals;
  - a validity domain outside which the model refuses to answer.
- **Make everything reproducible:** checksummed downloads, a dataset rebuild that reproduces the committed files, and a generated evaluation report.

## Documentation

| Document | Contents |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | How to use the web interface and read its results; keyboard use; troubleshooting |
| [docs/SCIENTIFIC_METHOD.md](docs/SCIENTIFIC_METHOD.md) | Physics formulas, the ML method (including how the Gaussian process works), metrics, units, assumptions and limitations |
| [docs/DATASET_DOCUMENTATION.md](docs/DATASET_DOCUMENTATION.md) | Data sources, parsing, quality control, curated decisions, the processed files and their limitations |
| [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md) | Generated report: comparison of the candidate models, accuracy per reaction, interval validation, generalisation studies |
| [docs/REFERENCES.md](docs/REFERENCES.md) | Verified bibliography: papers, data sets and software |
| [docs/BLUEPRINT.md](docs/BLUEPRINT.md) | The scientific scope and evaluation plan, fixed before the model was trained |

## Project status

All twelve stages of the project brief are complete.

| Stage | Content | Status |
|---|---|---|
| 1–2 | Research, scientific scope, blueprint | ✅ Done |
| 3 | Project structure, environment, service API (`/api`, `/api/health`), tests | ✅ Done |
| 4 | AME2020 download and parser, nuclide/particle/reaction catalogs, physics calculations (Q-values, binding and separation energies, kinematics, Coulomb/Gamow, channels, breakup thresholds), tests | ✅ Done |
| 5 | Data pipeline: checksummed EXFOR/ENDF download, parsers, QA rules and curated decisions, 1,203 training points from 54 experiments, ENDF reference curves, grouped CV folds | ✅ Done |
| 6 | ML: 7 candidate models compared by nested grouped CV; selected a Gaussian process (MAE 0.037 dex ≈ ×1.09 on unseen experiments); validated conformal intervals; validity domain; generated evaluation report | ✅ Done |
| 7 | Scientific API: catalogs, physics, ML prediction, model card and metrics, graph data, data provenance, visualization config; uniform errors; contract tests | ✅ Done |
| 8 | Frontend: all panels (reaction selection, visual parameters, visualization with static SVG preview, graph-data tables with provenance, nuclear and reaction data, ML prediction with intervals and reference comparison, learning section, sources, about); responsive; loading, error and stale states | ✅ Done |
| 9 | Three.js visualization: nucleons in the correct numbers, conceptual beam and particle, reaction cycle with momentum-balanced (qualitative) products, play/pause/reset, every visual control, 3D/2D, labels, legend; SVG fallback without WebGL; reduced-motion aware | ✅ Done |
| 10 | Interactive Plotly graphs: measured (EXFOR, with error bars), evaluated (ENDF/B-VIII.0) and ML (with 68 %/90 % intervals) layers on log–log axes; shaded regions outside the training window; your prediction marked; hover provenance; click a point for details or to predict there; PNG export with legend. End-to-end browser test | ✅ Done |
| 11 | Full test suite and debugging: tests for every Part 13 area, lint and coverage (backend 96 %); hostile-input, corrupt-artifact, workflow, artifact-consistency, script and browser fault-injection tests; fixes listed under [Run the tests](#run-the-tests) | ✅ Done |
| 12 | Documentation: this README, user guide, scientific method (ML, units, assumptions and limitations), dataset documentation, references; tests that keep documentation links and key numbers consistent with the code and data | ✅ Done |

The health endpoint lists which data and model files are present.

## Architecture

```
  Public sources                          scripts/fetch_data.py
  AME2020 · EXFOR (IAEA-NDS) · ENDF/B-VIII.0  ───────────────────▶  data/raw/  (+ provenance in data/metadata/)
                                                                        │
                                          scripts/build_dataset.py      │  parse, quality-check, convert to E_cm / σ / S,
                                                                        ▼  apply curated decisions, assign grouped folds
                                                                   data/processed/
                                                                        │
                                          scripts/train.py              │  nested grouped CV, selection rule, final fit,
                                                                        ▼  conformal intervals, validity domain, report
                                       models/sfactor_model.joblib · models/model_card.json · models/evaluation/
                                                                        │
  backend/ (FastAPI)  ◀─────────────────────────────────────────────────┘
    physics/   AME2020 masses + CODATA 2022 constants → Q-values, kinematics, barriers, channels
    ml/        model loading, validity check, prediction with intervals
    api/       JSON endpoints under /api, uniform errors, data provenance
        │
        │  same origin: JSON over HTTP
        ▼
  frontend/ (static HTML, CSS, ES modules; served at /)
    panels · three.js scene (illustrative) · Plotly graphs (measured / evaluated / ML)
```

- **Offline pipeline** (the three scripts): runs once and writes files. Every step checks its inputs and names the command that produces anything missing.
- **Backend:** reads those files at start-up and never changes them. Physics answers are computed on request; ML answers come from the saved model.
- **Frontend:** has no build step and makes no request to any other site. Every number it shows comes from the API.

## Requirements

- Python 3.11 or newer (developed and tested with 3.13.7 on Windows 11)
- A current Edge, Chrome, Firefox or Safari for the web interface
- Optional, for the frontend unit tests and the browser tests: Node.js 18 or newer, and a Chromium-based browser
- Exact dependency versions are pinned in three files:
  - `requirements.txt`: runtime dependencies
  - `requirements-dev.txt`: adds the development tools: `pytest` and `httpx2` for the tests, `coverage`, and `ruff` for linting
  - `requirements-lock.txt`: the complete environment the tests passed in, including transitive packages

## Setup

From the `FusionML-Explorer` folder.

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

If PowerShell refuses to run `Activate.ps1`, skip activation and call the environment's Python directly, e.g. `.\.venv\Scripts\python.exe -m pytest`.

To run the application without the development tools, install `requirements.txt` instead.

## Download the data

```powershell
python scripts/fetch_data.py
```

This downloads every registered source into `data/raw/` and records provenance in `data/metadata/`:
- AME2020 masses: pinned SHA-256.
- The ENDF/B-VIII.0 deuteron sublibrary: pinned SHA-256.
- 154 EXFOR tables from IAEA-NDS `exfortables_py` at a pinned commit, each verified against its git blob id.

Anything that fails verification is rejected, not saved. `python scripts/fetch_data.py --list` shows the registry, and `python scripts/fetch_data.py ame2020` downloads a single source.

The test suite does not need this download; it uses a small committed excerpt (`tests/fixtures/`). Tests that need the complete AME2020 table are skipped until it has been downloaded.

## Build the dataset

```powershell
python scripts/build_dataset.py
```

This parses and quality-checks the EXFOR tables, converts them to E_cm / σ / S-factor, removes duplicates, applies the curated decisions in `backend/catalog/qa_decisions.json`, and assigns grouped cross-validation folds. The output goes to `data/processed/`. The command exits with an error if a table that needs review has no decision. Details: [docs/DATASET_DOCUMENTATION.md](docs/DATASET_DOCUMENTATION.md).

## Train and evaluate the model

```powershell
python scripts/train.py
```

This takes about 5 minutes. It:
1. Compares 7 candidate models by nested cross-validation, grouped by experiment.
2. Selects one with the rule fixed in the blueprint.
3. Fits it on all data and calibrates its conformal intervals.
4. Runs the extrapolation, chronological and leave-one-reaction-out studies.

It writes:
- `models/sfactor_model.joblib`: the model, not committed. It is a pickle, so only load files you produced yourself.
- `models/model_card.json`.
- `models/evaluation/*`.
- [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md), regenerated from those saved results.

To regenerate only the report from the saved results, without training:

```powershell
python scripts/train.py --report-only
```

How the model works, and what its metrics mean, is explained in [docs/SCIENTIFIC_METHOD.md §9](docs/SCIENTIFIC_METHOD.md#9-machine-learning-method).

## Run the backend

```powershell
python -m uvicorn backend.main:app --reload
```

`--reload` restarts the server when a Python file changes; leave it out for normal use. To use another port, add `--port 8001`.

| URL | What it is |
|---|---|
| http://127.0.0.1:8000/ | The web interface |
| http://127.0.0.1:8000/docs | Interactive API documentation (Swagger UI) |
| http://127.0.0.1:8000/api/health | Service status and which data/model files are present |

The backend starts even when data or the model are missing. The affected endpoints then answer 503, with the command that creates the missing file.

## Run the frontend

The backend serves the frontend, so there is nothing else to start. Open http://127.0.0.1:8000/ once the backend is running.

The frontend is plain HTML, CSS and ES modules in `frontend/`. There is no build step, and no package to install. Its two libraries, three.js and Plotly.js, are vendored in `frontend/vendor/`. Edit a file and reload the page: static files are served with `Cache-Control: no-cache`, so the browser always picks up the change.

How to use the interface is described in [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

**Serving the page from another origin** (optional): the page calls the API on its own origin. To call a backend on another origin instead:
- define `window.FUSIONML_API_BASE`, for example `"http://127.0.0.1:8000"`, in a script that runs before `scripts/main.js`;
- start the backend with `FUSIONML_CORS_ORIGINS` set to the page's origin.

The CORS setting is covered by the tests. Serving the page this way is not part of the end-to-end tests.

## Using the API

All endpoints are under `/api`; the full request and response schemas are in Swagger at `/docs`.

| Method and path | Purpose |
|---|---|
| `GET /health` | Service status and which data/model files are present |
| `GET /elements` | Elements with AME2020 masses |
| `GET /nuclides?Z=2` | Isotopes of an element, with mass, uncertainty and data quality (`measured_only=true` drops estimated masses) |
| `GET /nuclides/{label}` | One nuclide, with binding energy and particle instability (e.g. `Be-8`) |
| `GET /particles` | Conceptual particle catalog (γ, n, p, d, t, ³He, α) |
| `GET /supported-reactions` | The 9 curated reactions: Q-value, ML support or the reason there is none, training window, data counts |
| `POST /physics/reaction` | Conservation, Q-value, two-body energy split, Coulomb barrier range, Gamow energy, two-body channels, breakup threshold |
| `POST /physics/q-value` | Q-value only |
| `POST /physics/convert-energy` | Lab ↔ centre-of-mass energy for a catalog reaction |
| `POST /ml/predict` | S(E) and σ(E) with validated intervals. Returns `status` `ok`, `sparse_data`, `out_of_domain` or `unsupported_reaction`; there is no value outside the domain |
| `GET /ml/model-info` | Model card: type, version, training data, domain, uncertainty validation, limitations |
| `GET /ml/metrics` | Cross-validated comparison of all 7 candidates, and the generalisation studies |
| `POST /ml/plot-data` | Graph-ready layers: EXFOR points by experiment (with provenance), the ENDF/B-VIII.0 curve, and the ML curve with bands, kept separate and labelled |
| `GET /data/sources`, `GET /data/available` | Data provenance, and processed-data counts per reaction |
| `GET` / `PUT /config`, `POST /visualization/config` | Illustrative animation settings and the scene they produce (no physical meaning) |

### Examples

PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/ml/predict -ContentType 'application/json' -Body '{"reaction_id":"dt","energy_keV":64.8}'
```

curl (macOS / Linux):

```bash
curl -s -X POST http://127.0.0.1:8000/api/ml/predict -H "Content-Type: application/json" -d '{"reaction_id":"dt","energy_keV":64.8}'
```

Python, standard library only:

```python
import json
import urllib.request

def post(path, body):
    request = urllib.request.Request("http://127.0.0.1:8000/api" + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as response:
        return json.load(response)

result = post("/ml/predict", {"reaction_id": "dt", "energy_keV": 64.8})
print(result["status"], result["prediction"]["S_keVb"], result["uncertainty"]["intervals"]["0.90"]["S_keVb"])
q = post("/physics/q-value", {"target": "H-3", "projectile": "d", "products": ["n", "He-4"]})
print(q["q_value_MeV"], "MeV")
```

The prediction response, abridged. The values come from the model trained for version 0.1.0; a retrained model may differ in the last digits.

```json
{
  "reaction_id": "dt",
  "status": "ok",
  "reasons": [],
  "E_cm_keV": 64.8,
  "E_lab_keV": 108.07,
  "prediction": {"log10_S_keVb": 4.3673, "S_keVb": 23297.7, "S_MeVb": 23.298, "sigma_b": 5.0208},
  "uncertainty": {
    "available": true,
    "intervals": {
      "0.68": {"half_width_dex": 0.0564, "S_keVb": [20458.8, 26530.7], "sigma_b": [4.409, 5.718], "cv_coverage": 0.663},
      "0.90": {"half_width_dex": 0.1118, "S_keVb": [18011.4, 30135.6], "sigma_b": [3.882, 6.494], "cv_coverage": 0.890}
    }
  },
  "domain": {"training_window_keV": [10.0, 2224.57], "training_data_range_keV": [10.43, 2098.19], "sparse_gap_threshold_dex": 0.15},
  "model": {"candidate": "M6", "candidate_name": "Gaussian process in log E per reaction", "version": "1.0.0"},
  "disclaimer": "Machine-learning estimate learned from EXFOR experimental data. ..."
}
```

- **`frame`**: add `"frame": "lab"` to give the energy of the incident deuteron with the target at rest instead of E_cm.
- **Out-of-domain requests**: a request outside the validity domain, such as `"energy_keV": 5`, returns `status: "out_of_domain"`, a reason, and no prediction.

### Errors

Errors always have the form `{"error": {"type": ..., "message": ...}}`:

| Status | Meaning |
|---|---|
| 404 | Unknown nuclide, particle or reaction, or no such path (`NotFound`) |
| 405 | Wrong HTTP method for an existing endpoint (`MethodNotAllowed`; the `Allow` header lists the right one) |
| 422 | Invalid input, a reaction that doesn't conserve Z or A, or an unsupported calculation |
| 500 | A data file is present but damaged (`DataIntegrityError`, naming the file and the command that rebuilds it), or an unexpected error (`InternalError`; details only in the server log) |
| 503 | Required data or the trained model is missing or unreadable; nothing is fabricated |

## Publish on GitHub Pages

GitHub Pages serves only static files, so the published version runs the same Python backend in the visitor's browser, using [Pyodide](https://pyodide.org) (Python compiled to WebAssembly). No server is needed. After downloading the data and training the model:

```powershell
python scripts/build_site.py --commit
```

```powershell
git push origin gh-pages
```

The first command builds `site/` and commits it to the local `gh-pages` branch; the second publishes it. In the repository's **Settings → Pages**, the source must be the `gh-pages` branch, folder `/ (root)`.

Differences from the local app:

- The first visit downloads Python and its libraries from the jsDelivr CDN and can take up to a minute. The local app still makes no request to any other site.
- Pyodide has its own library versions, including scikit-learn 1.8.0, so the model card shows a version warning. For version 0.1.0, physics values, predictions and graph data matched the local app to better than 1 part in 10¹¹.
- There is no `/docs` page, and `/api` is reachable only from the page itself.

## Run the tests

```powershell
python -m pytest
```

This runs all 344 tests in 2–4 minutes, depending on the machine. Tests that need the downloaded data, the processed dataset or the trained model are skipped when those are missing, and say why. To skip the browser tests:

```powershell
python -m pytest -m "not e2e"
```

The frontend's DOM-free modules (API client, request tracking, formatting, scene geometry, graph construction) have their own unit tests, which need Node.js 18 or newer:

```powershell
node --test tests/frontend
```

The browser tests (`-m e2e`) drive a headless Edge or Chrome against a temporary server. They check:
- every panel, the 3D scene, the graph and its PNG export;
- changing reaction, and the refusal outside the validated domain;
- phone width, and that the console has no errors;
- a markup and accessibility audit;
- fast switching between reactions;
- failed ML requests (clear errors, the rest keeps working, recovery afterwards).

They need Node.js, a Chromium-based browser, the processed data and the trained model. Set `FUSIONML_BROWSER` to the browser executable if it is not found automatically.

```powershell
python -m pytest -m e2e
```

**Lint and coverage** (development tools from `requirements-dev.txt`):

```powershell
python -m ruff check backend scripts tests
```

```powershell
python -m coverage run -m pytest -m "not e2e"
```

```powershell
python -m coverage report
```

### What is tested

| Area (project brief, Part 13) | Main test files |
|---|---|
| API endpoints and response structure | `test_service_api.py`, `test_api_scientific.py` |
| Input validation, hostile input, error handling | `test_api_robustness.py`: about 100 malformed requests; none may return 500 or NaN; every error has the uniform shape |
| Element and particle selection | `test_api_scientific.py`, `test_physics_nuclides.py`, `test_catalogs.py` |
| Unsupported configurations and calculations (rejected, never fabricated) | `test_api_scientific.py`, `test_physics_calculations.py`, `test_api_robustness.py` |
| Physics functions and unit conversion | `test_physics_calculations.py`, `test_physics_constants.py` |
| Data processing | `test_ame_parser.py`, `test_exfor_and_endf.py` (every ENDF interpolation law, corrupt files), `test_fetch.py`, `test_dataset_pipeline.py` (a rebuild reproduces the committed files exactly) |
| Model loading and inference | `test_ml.py`, `test_ml_workflow.py` (the training workflow end to end), `test_artifact_consistency.py` (the model was trained on the committed dataset; the report is generated, not edited) |
| ML domain validation | `test_ml.py`, `test_ml_workflow.py`, `test_api_robustness.py` |
| Missing or damaged data | `test_api_scientific.py`, `test_api_robustness.py` (truncated model, damaged CSV and JSON), `test_scripts.py` (each script names the command that produces what is missing) |
| Frontend | `tests/frontend/*.test.mjs`, `test_frontend_static.py`, `test_e2e_browser.py` |
| Documentation | `test_docs.py`: every relative link and anchor resolves; key numbers in the documents match the model card and the dataset summary; the user guide's labels exist in the page |

### Problems found and fixed in Stage 11

- **ENDF parser:** a truncated table could pass the point-count check, because blank padding reads as zeros. The parser now checks the number of lines, which is exact.
- **Frontend mount:** the mount at `/` caught API mistakes. A wrong method on an endpoint gave 404 instead of 405, and `/api/nuclides/../..` returned the web page. `/api` paths are now always answered by the API.
- **Unknown paths and unexpected errors** now use the uniform error format, instead of `{"detail": ...}` or plain text.
- **Damaged artifacts:** a truncated model file or a damaged processed file gave an unexplained 500. Both now name the file and the command that rebuilds it.
- **Browser test:** on Windows it left headless browsers running, because the browser executable is a launcher that exits at once. The test now closes the browser through DevTools.

## Web interface

The backend serves the interface at `/`. It works offline. [docs/USER_GUIDE.md](docs/USER_GUIDE.md) describes every panel.

- **3D view:** uses three.js 0.170.0, vendored in `frontend/vendor/` with its MIT licence and recorded checksums (see `frontend/vendor/README.md`). If WebGL is unavailable, the panel shows a static SVG drawing instead.
- **Rotation:** drag the 3D view, or focus it and use the arrow keys.
- **Reduced motion:** users who prefer it never see motion start by itself.
- **Graphs:**
  - Plotly.js 2.35.2 (basic bundle), vendored the same way and loaded when the first graph is drawn.
  - Measured, evaluated and ML data keep their own styles and can be switched on and off.
  - The ML curve covers only its training energies; energies outside that window are shaded.
  - Hover shows each point's source. Clicking a measured point shows its details and EXFOR link; clicking the ML curve predicts at that energy.
  - The camera button saves a PNG with a legend.
- **Data:** every number on screen comes from the API. Data come with their units and sources, and missing data are shown as missing.
- **Stale results:** while a panel waits for newer data it is dimmed and marked "updating". An outdated response can never overwrite a newer one.
- **Layout:** three columns on wide screens, two on tablets, one on phones.
- **Accessibility:** all controls have labels, results are announced to screen readers, and animation stops under `prefers-reduced-motion`.

## Science, units and limitations

- **Physics:** Q-values come from AME2020 atomic masses, with CODATA 2022 constants. The kinematics are exact and relativistic. The Coulomb barrier is an educational touching-spheres estimate, given as a range.
- **Data:** EXFOR measurements of four reactions, after documented quality control. ENDF/B-VIII.0 curves are shown for comparison and are never used for training.
- **Model:** a Gaussian process per reaction for log₁₀ S(E), trained on 1,203 points from 54 experiments.
  - On experiments it never saw, its mean error is 0.037 dex (a typical factor of 1.09).
  - Its 68 % and 90 % intervals are grouped conformal intervals, validated on held-out experiments.
  - It answers only between 10 keV and each reaction's breakup threshold, inside the energies covered by training data.
- **Units:** energies in keV (centre of mass unless marked lab) or MeV, cross-sections in barns, S-factors in keV·b, masses in u, model errors in dex (decades of log₁₀).

These numbers describe this dataset and this evaluation. They are not a general accuracy guarantee.

The assumptions and limitations are listed in [docs/SCIENTIFIC_METHOD.md §11](docs/SCIENTIFIC_METHOD.md#11-assumptions-and-limitations). The units are listed in [§10](docs/SCIENTIFIC_METHOD.md#10-units).

## Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1` cannot be loaded (PowerShell execution policy) | Skip activation and call `.\.venv\Scripts\python.exe` directly |
| `ModuleNotFoundError` when starting the backend | Run the command from the `FusionML-Explorer` folder, with the virtual environment's Python |
| Port 8000 already in use | `python -m uvicorn backend.main:app --port 8001`, then open that port |
| The page says **Backend unreachable** | Start the backend, and open the page from the backend's address, not from the file system |
| `/api/health` or the header chip lists missing files; the API answers 503 | Run the command named in the message: `fetch_data.py`, `build_dataset.py` or `train.py` |
| 500 `DataIntegrityError` | A processed file or the model is damaged. Rerun the command named in the message |
| `fetch_data.py` reports a checksum or blob-id mismatch | The download changed or was corrupted; nothing was saved. Retry later. If the source itself has changed, the pinned checksum must be reviewed, not bypassed |
| Browser tests are skipped | Install Node.js, or set `FUSIONML_BROWSER` to a Chromium-based browser executable |

More symptoms seen in the web interface are covered in [docs/USER_GUIDE.md §12](docs/USER_GUIDE.md#12-troubleshooting).

## Configuration

Settings come from environment variables (see `backend/settings.py`):

| Variable | Default | Purpose |
|---|---|---|
| `FUSIONML_DATA_DIR` | `data/` | Location of `raw/`, `processed/` and `metadata/` |
| `FUSIONML_MODELS_DIR` | `models/` | Trained model files |
| `FUSIONML_FRONTEND_DIR` | `frontend/` | Static web interface served at `/` |
| `FUSIONML_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `FUSIONML_CORS_ORIGINS` | *(empty)* | Comma-separated origins allowed to call the API from a separate dev server. Not needed when the frontend is served by the backend |

## Project layout

```
backend/        FastAPI app (main.py, settings.py, errors.py) and packages:
                  physics/        constants, nuclides, reactions, calculations
                  data_pipeline/  source registry, verified downloader, AME2020/EXFOR/ENDF parsers, QA rules, dataset builder
                  catalog/        particles.json, reactions.json, qa_decisions.json
                  ml/             features, estimators, nested CV and selection, evaluation, conformal intervals,
                                  validity domain, model registry, inference, report generator
                  api/, visualization/, utils/
frontend/       Static web interface: panels, 3D scene, graphs; vendored libraries in frontend/vendor/
data/           raw/ (downloaded, not committed), processed/, metadata/
models/         model_card.json and evaluation/ (committed); sfactor_model.joblib (rebuilt by scripts/train.py)
scripts/        Command-line entry points: fetch_data.py, build_dataset.py, train.py
notebooks/      Empty; reserved for exploratory notebooks
research/       Stage 1 feasibility probes
tests/          pytest suite; tests/frontend (Node unit tests), tests/e2e (headless-browser driver)
docs/           User guide, scientific method, dataset documentation, model evaluation, references, blueprint
```

## Data and licences

The raw source data are downloaded by `scripts/fetch_data.py` and are not committed:
- AME2020 masses (IAEA Atomic Mass Data Center).
- EXFOR tables from IAEA-NDS `exfortables_py`, licensed CC BY-SA 4.0.
- ENDF/B-VIII.0 (NNDC).

The processed files in `data/processed/` are derived from CC BY-SA 4.0 data and carry the same licence, with attribution to the IAEA Nuclear Data Section and the original experiments (listed in `qa_log.csv`). See [docs/DATASET_DOCUMENTATION.md](docs/DATASET_DOCUMENTATION.md).

The interactive concept was inspired by the LearnMatSci *Fusion Reaction Visualizer*. No code, text or design was copied.
