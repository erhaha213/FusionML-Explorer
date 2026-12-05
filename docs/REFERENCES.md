# References

**Status:** complete for version 0.1.0 (3 December 2026). Started in Stage 1 (30 November 2026) and extended at each stage when a new source or library was used.

**How entries were verified:**
- Journal articles: the DOI was resolved through the Crossref REST API on 30 Nov 2026. Authors, title, journal, volume, issue and pages are taken from that metadata.
- Data sets: downloaded and inspected (sizes, file headers, commit hashes).
- Websites: opened in a browser.
- Software: version, licence and authors from the installed package metadata; release dates from the package registry. Nothing unverified is listed (see §G).

APA 7 rules: works with 21 or more authors list the first 19, then ". . .", then the final author.

**Data-type tags:**
- **[EXP]** experimental observations
- **[EVAL]** evaluated nuclear data
- **[MASS]** mass evaluation
- **[CONST]** physical constants
- **[THEORY]** theory or physics method
- **[ML]** machine learning or statistics
- **[SW]** software
- **[WEB]** conceptual reference

---

## A. Conceptual reference

**LearnMatSci. (n.d.).** *Fusion reaction visualizer* (Beta) [Interactive web tool]. Retrieved November 30, 2026, from https://www.learnmatsci.com/fusion-tool/index.html
- **[WEB]** Educational and interaction concept only: reaction selection, animation controls, Q-value panel. No code, text, branding or assets are reused. See `BLUEPRINT.md` §1.

---

## B. Data sets used by the application

**Wang, M., Huang, W., Kondev, F., Audi, G., & Naimi, S. (2021).** *AME2020 atomic mass table* (`mass_1.mas20.txt`) [Data set]. IAEA Atomic Mass Data Center. https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt
- **[MASS]** Atomic masses and uncertainties for the nuclide catalog, Q-values, reduced masses and breakup thresholds.
- Verified: downloaded 2026-11-30, 472,648 bytes; the file header names the AME2020 papers below.
- Values marked `#` are estimates from systematics, not measurements, and are flagged as such in the app.

**IAEA Nuclear Data Section. (2026).** *exfortables_py* (commit `f9c2d73f`) [Data set]. GitHub. https://github.com/IAEA-NDS/exfortables_py
- **[EXP]** EXFOR experimental cross-sections (`SIG`) and S-factors (`SFC`) for T(d,n)⁴He, D(d,n)³He, D(d,p)T and ³He(d,p)⁴He, including the inverse-kinematics folders `t/H-2/t-n` and `h/H-2/h-p`. These are the ML training and test data and the experimental points on the graphs.
- Each table keeps its EXFOR entry ID, first author, reference and year, which are cited for each point in the app.
- Licence: CC BY-SA 4.0.
- Verified: sparse clone 2026-11-30; table headers say "Date created: 2026-09-07".

**IAEA Nuclear Data Section. (2026).** *exfor_master* [Data set]. GitHub. https://github.com/IAEA-NDS/exfor_master
- **[EXP]** The original EXFOR entries (`.x4`), used on 2026-12-01 to check flagged data sets before each curated decision: C2236, O1661, C0295, A0409, A1042, A1076, A1152 and A1168. The evidence is quoted in `backend/catalog/qa_decisions.json`.
- The individual experiments in the dataset are cited through their EXFOR entries: first author, year, journal reference and EXFOR link appear for every table in `data/processed/qa_log.csv`.

**IAEA Nuclear Data Section. (2026).** *exfor_json* [Data set]. GitHub. https://github.com/IAEA-NDS/exfor_json
- **[EXP]** Entry-level EXFOR in JSON, used to check anomalous tables against the full entry. Licence: CC BY 4.0. Verified via the GitHub API on 2026-11-30.

**National Nuclear Data Center. (2018).** *ENDF/B-VIII.0 incident-deuteron sublibrary* [Data set]. Brookhaven National Laboratory. https://www.nndc.bnl.gov/endf-b8.0/zips/ENDF-B-VIII.0_deuterons.zip
- **[EVAL]** Evaluated σ(E) reference curves:
  - d+t: G. M. Hale & M. Drosg, EVAL-JAN95, MT50
  - d+d: G. M. Hale, EVAL-SEP01, MT50 and MT600
  - d+³He: G. M. Hale, EVAL-FEB01, MT600
- Used as reference curves only, never as training targets.
- Verified: downloaded 2026-11-30, 1,497,854 bytes; MF3 parsed; the Q-values match AME2020 to within about 1 keV.

---

## C. Nuclear data libraries, masses and constants

**Otuka, N., Dupont, E., Semkova, V., Pritychenko, B., Blokhin, A., Aikawa, M., Babykina, S., Bossant, M., Chen, G., Dunaeva, S., Forrest, R., Fukahori, T., Furutachi, N., Ganesan, S., Ge, Z., Gritzay, O., Herman, M., Hlavač, S., Katō, K., . . . Zhuang, Y. (2014).** Towards a more complete and accurate experimental nuclear reaction data library (EXFOR): International collaboration between Nuclear Reaction Data Centres (NRDC). *Nuclear Data Sheets, 120*, 272–276. https://doi.org/10.1016/j.nds.2014.07.065
- **[EXP]** Describes the EXFOR library itself. Cited as the primary reference for EXFOR.

**Zerkin, V., & Pritychenko, B. (2018).** The experimental nuclear reaction data (EXFOR): Extended computer database and Web retrieval system. *Nuclear Instruments and Methods in Physics Research Section A, 888*, 31–43. https://doi.org/10.1016/j.nima.2018.01.045
- **[EXP]** EXFOR database structure and retrieval system.

**Okumura, S., Schnabel, G., & Koning, A. (2024).** Developing a new web service for experimental nuclear reaction database (EXFOR) using RESTful API and JSON. *EPJ Web of Conferences, 292*, 12003. https://doi.org/10.1051/epjconf/202429212003
- **[EXP]** Describes the EXFOR→JSON→table pipeline behind `exfor_json` and `exfortables_py`.

**Brown, D., Chadwick, M., Capote, R., Kahler, A., Trkov, A., Herman, M., Sonzogni, A., Danon, Y., Carlson, A., Dunn, M., Smith, D., Hale, G., Arbanas, G., Arcilla, R., Bates, C., Beck, B., Becker, B., Brown, F., Casperson, R., . . . Zhu, Y. (2018).** ENDF/B-VIII.0: The 8th major release of the nuclear reaction data library with CIELO-project cross sections, new standards and thermal scattering data. *Nuclear Data Sheets, 148*, 1–142. https://doi.org/10.1016/j.nds.2018.02.001
- **[EVAL]** Library reference for the ENDF/B-VIII.0 curves.

**Nobre, G., Capote, R., Pigni, M., Trkov, A., Mattoon, C., Neudecker, D., Brown, D., Chadwick, M., Kahler, A., Kleedtke, N., Zerkle, M., Hawari, A., Chapman, C., Fleming, N., Wormald, J., Ramić, K., Danon, Y., Gibson, N., Brain, P., . . . Wright, R. (2026).** ENDF/B-VIII.1: Updated nuclear reaction data library for science and applications. *Nuclear Data Sheets, 210*, 1–224. https://doi.org/10.1016/j.nds.2026.04.001
- **[EVAL]** Newer library. A candidate upgrade once its light-ion files have been located and compared with VIII.0.

**Huang, W., Wang, M., Kondev, F., Audi, G., & Naimi, S. (2021).** The AME 2020 atomic mass evaluation (I). Evaluation of input data, and adjustment procedures. *Chinese Physics C, 45*(3), 030002. https://doi.org/10.1088/1674-1137/abddb0
- **[MASS]** Method reference for the AME2020 masses.

**Wang, M., Huang, W., Kondev, F., Audi, G., & Naimi, S. (2021).** The AME 2020 atomic mass evaluation (II). Tables, graphs and references. *Chinese Physics C, 45*(3), 030003. https://doi.org/10.1088/1674-1137/abddaf
- **[MASS]** Table reference for the AME2020 masses.

**Kondev, F., Wang, M., Huang, W., Naimi, S., & Audi, G. (2021).** The NUBASE2020 evaluation of nuclear physics properties. *Chinese Physics C, 45*(3), 030001. https://doi.org/10.1088/1674-1137/abddae
- **[MASS]** Optional source for half-lives and spins in the info panel.

**Lunney, D., Pearson, J. M., & Thibault, C. (2003).** Recent trends in the determination of nuclear masses. *Reviews of Modern Physics, 75*(3), 1021–1082. https://doi.org/10.1103/revmodphys.75.1021
- **[MASS]** Source to which the total electron-binding-energy fit B_e(Z) = 14.4381·Z^2.39 + 1.55468×10⁻⁶·Z^5.35 eV is attributed. It is used to convert atomic masses to nuclear masses (`backend/physics/constants.py`).
- The coefficients were cross-checked on 2026-11-30 in arXiv:1906.06282 and arXiv:1511.08273, which reproduce the same fit. The 2003 paper itself was not opened.
- Independent check: the resulting nuclear masses of n, p, d, t, ³He and α agree with CODATA 2022 particle masses to within 5 eV (`tests/test_physics_nuclides.py`).

**Mohr, P. J., Newell, D. B., Taylor, B. N., & Tiesinga, E. (2025).** CODATA recommended values of the fundamental physical constants: 2022. *Reviews of Modern Physics, 97*(2), 025002. https://doi.org/10.1103/revmodphys.97.025002
- **[CONST]** u→MeV, m_e c² and α.
- The values are read from `scipy.constants`; SciPy 1.16.2 returns the 2022 value, 931.49410372 MeV/u, checked 2026-11-30.

**National Institute of Standards and Technology. (n.d.).** *Fundamental physical constants: Complete listing, 2022 CODATA adjustment* [Data set]. Retrieved November 30, 2026, from https://physics.nist.gov/cuu/Constants/Table/allascii.txt
- **[CONST]** Reference table for the constants test (`tests/test_physics_constants.py`). Downloaded 2026-11-30; its header reads "2022 CODATA adjustment". The u→MeV, mₑ, α and ħc values agree with `scipy.constants`.

**IUPAC element names and symbols.**
- Used for the element names shown in the app (e.g. "Aluminium", "Caesium", "Sulfur").
- The IUPAC periodic-table page (https://iupac.org/what-we-do/periodic-table-of-elements/) refused scripted access (HTTP 403) on 2026-11-30. The symbols were therefore checked against the AME2020 file instead: all 119 match.
- Names are nomenclature, not measured data.

---

## D. Fusion cross-section physics

**Bosch, H., & Hale, G. (1992).** Improved formulas for fusion cross-sections and thermal reactivities. *Nuclear Fusion, 32*(4), 611–631. https://doi.org/10.1088/0029-5515/32/4/i07
- **[EVAL/THEORY]** S-factor parametrisation of the same four reactions; supports the choice of S(E) as the target.
- A possible second reference curve, **only** if its coefficients are transcribed from this paper and its 1993 corrigendum is checked.

**Angulo, C., Arnould, M., Rayet, M., Descouvemont, P., Baye, D., Leclercq-Willain, C., Coc, A., Barhoumi, S., Aguer, P., Rolfs, C., Kunz, R., Hammer, J., Mayer, A., Paradellis, T., Kossionides, S., Chronidou, C., Spyrou, K., Degl'Innocenti, S., Fiorentini, G., . . . Lamehi Rachti, M. (1999).** A compilation of charged-particle induced thermonuclear reaction rates. *Nuclear Physics A, 656*(1), 3–183. https://doi.org/10.1016/s0375-9474(99)00030-5
- **[EVAL/THEORY]** NACRE compilation. Standard S-factor formalism and Gamow factor.

**Adelberger, E. G., García, A., Robertson, R. G. H., Snover, K. A., Balantekin, A. B., Heeger, K., Ramsey-Musolf, M. J., Bemmerer, D., Junghans, A., Bertulani, C. A., Chen, J., Costantini, H., Prati, P., Couder, M., Uberseder, E., Wiescher, M., Cyburt, R., Davids, B., Freedman, S. J., . . . Typel, S. (2011).** Solar fusion cross sections. II. The pp chain and CNO cycles. *Reviews of Modern Physics, 83*(1), 195–245. https://doi.org/10.1103/revmodphys.83.195
- **[THEORY]** S-factor definition and electron-screening treatment; educational text.

**Assenbaum, H. J., Langanke, K., & Rolfs, C. (1987).** Effects of electron screening on low-energy fusion cross sections. *Zeitschrift für Physik A Atomic Nuclei, 327*(4), 461–468. https://doi.org/10.1007/bf01289572
- **[THEORY]** Justifies the low-energy training cutoff and the screening flag.

**de Souza, R. S., Boston, S. R., Coc, A., & Iliadis, C. (2019).** Thermonuclear fusion rates for tritium + deuterium using Bayesian methods. *Physical Review C, 99*(1), 014619. https://doi.org/10.1103/physrevc.99.014619
- **[THEORY/ML]** Bayesian R-matrix analysis of the T(d,n)⁴He S-factor data, including data-set normalisation factors. Related work for the per-experiment normalisation issue.

**de Souza, R. S., Iliadis, C., & Coc, A. (2019).** Astrophysical S-factors, thermonuclear rates, and electron screening potential for the ³He(d,p)⁴He big bang reaction via a hierarchical Bayesian model. *The Astrophysical Journal, 872*(1), 75. https://doi.org/10.3847/1538-4357/aafda9
- **[THEORY/ML]** Hierarchical Bayesian S-factor fit including electron screening. Related work for ³He(d,p)⁴He.

**Nevins, W., & Swain, R. (2000).** The thermonuclear fusion rate coefficient for p–¹¹B reactions. *Nuclear Fusion, 40*(4), 865–872. https://doi.org/10.1088/0029-5515/40/4/310
- **[THEORY]** Background for the p–¹¹B visualizer entry. p–¹¹B is not in the v1 ML scope.

---

## E. Machine learning for nuclear data, and statistical methods

**Boehnlein, A., Diefenthaler, M., Sato, N., Schram, M., Ziegler, V., Fanelli, C., Hjorth-Jensen, M., Horn, T., Kuchera, M. P., Lee, D., Nazarewicz, W., Ostroumov, P., Orginos, K., Poon, A., Wang, X., Scheinker, A., Smith, M. S., & Pang, L. (2022).** Colloquium: Machine learning in nuclear physics. *Reviews of Modern Physics, 94*(3), 031003. https://doi.org/10.1103/revmodphys.94.031003
- **[ML]** Review of ML across nuclear physics, including nuclear data.

**Vicente-Valdez, P., Bernstein, L., & Fratoni, M. (2021).** Nuclear data evaluation augmented by machine learning. *Annals of Nuclear Energy, 163*, 108596. https://doi.org/10.1016/j.anucene.2021.108596
- **[ML]** Closest precedent: supervised regression trained on EXFOR cross-sections, with tree and kNN models.

**Neudecker, D., Grosskopf, M., Herman, M., Haeck, W., Grechanuk, P., Vander Wiel, S., Rising, M., Kahler, A., Sly, N., & Talou, P. (2020).** Enhancing nuclear data validation analysis by using machine learning. *Nuclear Data Sheets, 167*, 36–60. https://doi.org/10.1016/j.nds.2020.07.002
- **[ML]** Random forest and SHAP for nuclear-data validation. Precedent for tree ensembles and feature-importance analysis.

**Li, Z., Gao, Z., Liu, L., Wang, Y., Zhu, L., & Li, Q. (2024).** Importance of physical information on the prediction of heavy-ion fusion cross sections with machine learning. *Physical Review C, 109*(2), 024604. https://doi.org/10.1103/physrevc.109.024604
- **[ML]** Shows that physics-informed inputs reduce error and evaluates on reaction systems left out of training. Supports the physics-informed target and the leave-one-reaction-out study.

**Rasmussen, C. E., & Williams, C. K. I. (2005).** *Gaussian processes for machine learning*. The MIT Press. https://doi.org/10.7551/mitpress/3206.001.0001
- **[ML]** Method reference for the selected model, M6: Gaussian-process regression with kernel hyperparameters chosen by maximising the marginal likelihood. Implemented with scikit-learn's `GaussianProcessRegressor`.
- Verified via Crossref on 2026-12-01. The Crossref record is dated 2005; the print edition is often cited as 2006.

**Lei, J., G'Sell, M., Rinaldo, A., Tibshirani, R. J., & Wasserman, L. (2018).** Distribution-free predictive inference for regression. *Journal of the American Statistical Association, 113*(523), 1094–1111. https://doi.org/10.1080/01621459.2017.1307116
- **[ML]** Conformal prediction intervals (§6.4 of the blueprint).

---

## F. Software

**Pedregosa, F., Varoquaux, G., Gramfort, A., Michel, V., Thirion, B., Grisel, O., Blondel, M., Prettenhofer, P., Weiss, R., Dubourg, V., Vanderplas, J., Passos, A., Cournapeau, D., Brucher, M., Perrot, M., & Duchesnay, É. (2011).** Scikit-learn: Machine learning in Python. *Journal of Machine Learning Research, 12*, 2825–2830. https://jmlr.org/papers/v12/pedregosa11a.html
- **[SW]** ML models and cross-validation; version 1.7.2. The author list and pages (12(85), 2825–2830) were confirmed on the JMLR page on 2026-11-30. JMLR assigns no DOI.

**Virtanen, P., Gommers, R., Oliphant, T. E., Haberland, M., Reddy, T., Cournapeau, D., Burovski, E., Peterson, P., Weckesser, W., Bright, J., van der Walt, S. J., Brett, M., Wilson, J., Millman, K. J., Mayorov, N., Nelson, A. R. J., Jones, E., Kern, R., Larson, E., . . . Vázquez-Baeza, Y. (2020).** SciPy 1.0: Fundamental algorithms for scientific computing in Python. *Nature Methods, 17*(3), 261–272. https://doi.org/10.1038/s41592-019-0686-2
- **[SW]** Constants (CODATA 2022) and numerical routines; version 1.16.2.

**Harris, C. R., Millman, K. J., van der Walt, S. J., Gommers, R., Virtanen, P., Cournapeau, D., Wieser, E., Taylor, J., Berg, S., Smith, N. J., Kern, R., Picus, M., Hoyer, S., van Kerkwijk, M. H., Brett, M., Haldane, A., del Río, J. F., Wiebe, M., Peterson, P., . . . Oliphant, T. E. (2020).** Array programming with NumPy. *Nature, 585*(7825), 357–362. https://doi.org/10.1038/s41586-020-2649-2
- **[SW]** Numerical arrays; version 2.3.3.

**three.js authors. (2024).** *three.js* (Version 0.170.0, r170) [Computer software]. https://github.com/mrdoob/three.js
- **[SW]** 3D visualization (Stage 9). Vendored from the npm package `three@0.170.0` (published 2024-10-31); MIT licence. The author is given as in the package's licence ("three.js authors"). The file's checksum is in `frontend/vendor/README.md` and is checked by the tests.

**Plotly, Inc. (2024).** *plotly.js* (Version 2.35.2, basic bundle) [Computer software]. https://github.com/plotly/plotly.js
- **[SW]** Interactive graphs (Stage 10). Vendored from the npm package `plotly.js-basic-dist-min@2.35.2` (published 2024-09-10); MIT licence, copyright holder as in the package's licence. The file's checksum is in `frontend/vendor/README.md` and is checked by the tests.

**McKinney, W. (2010).** Data structures for statistical computing in Python. In *Proceedings of the 9th Python in Science Conference* (pp. 56–61). https://doi.org/10.25080/Majora-92bf1922-00a
- **[SW]** pandas, used for tables throughout the data pipeline and the API; version 2.3.3 (released 2025-09-29), BSD 3-Clause licence. The DOI and the pages were confirmed through the Crossref REST API on 2026-12-03. The citation is the one the pandas project asks for.

**Ramírez, S. (2026).** *FastAPI* (Version 0.165.0) [Computer software]. https://github.com/fastapi/fastapi
- **[SW]** Web API framework. Released 2026-11-18; MIT licence. The author is given as in the package metadata.

**Christie, T. (2026).** *Uvicorn* (Version 0.55.0) [Computer software]. https://github.com/Kludex/uvicorn
- **[SW]** ASGI web server. Released 2026-11-28; BSD 3-Clause licence. The author is given as in the package metadata; FastAPI is built on Starlette (1.10.0) by the same author.

**Colvin, S., Jolibois, E., Ramezani, H., Garcia Badaracco, A., Dorsey, T., Montague, D., Matveenko, S., Trylesinski, M., Runkle, S., Hewitt, D., Hall, A., & Plot, V. (2026).** *Pydantic* (Version 2.14.4) [Computer software]. https://github.com/pydantic/pydantic
- **[SW]** Data validation for every API request and response. Released 2026-11-19; MIT licence. Authors as listed in the package metadata.

**Varoquaux, G. (2025).** *joblib* (Version 1.5.2) [Computer software]. https://github.com/joblib/joblib
- **[SW]** Saves and loads the trained model. Released 2025-08-27; BSD 3-Clause licence. The author is given as in the package metadata ("Joblib developers" in the project's own documentation).

**Krekel, H., Oliveira, B., Pfannschmidt, R., Bruynooghe, F., Laugher, B., Bruhin, F., & others. (2026).** *pytest* (Version 9.2.0) [Computer software]. https://github.com/pytest-dev/pytest
- **[SW]** Test framework (development only). Released 2026-10-27; MIT licence. Authors as listed in the package metadata.

Release dates come from the Python Package Index (pypi.org) and were read on 2026-12-03. The development tools coverage 7.18.0 and ruff 0.17.6 (`requirements-dev.txt`) check the code but do not affect any result, so they are listed there only.

---

## G. Cited by the reference website, not used here

The LearnMatSci page (§A) cites six further works: a plasma formulary, an introductory nuclear-physics textbook, the Lawson criterion paper, a book on inertial fusion, the ITER research plan, and a paper on non-equilibrium plasma fusion. They concern plasma and reactor performance, which this application deliberately does not cover, and no part of the application relies on them. They were therefore removed from this list in Stage 12 rather than verified. Every remaining entry has been checked as described at the top.

---

## H. Source limitations (summary)

- **EXFOR** compiles what authors published. Experiments disagree in normalisation, and some tables carry definition or unit problems (examples in `BLUEPRINT.md` §3.4). About half the points have no stated uncertainty.
- **`exfortables_py`** is under active development, and its directory names and formats may change. The repository is therefore pinned to a commit and checksummed.
- **ENDF/B-VIII.0** light-ion evaluations date from 1995–2001 and were fitted to many of the same experiments, so they are not independent of the EXFOR test data.
- **AME2020** values marked `#` are estimates from systematics, not measurements.
- **IAEA web services** (`nds.iaea.org`) refused scripted access on 2026-11-30. The data were taken from the IAEA-NDS GitHub mirrors instead, and provenance links still point to `nds.iaea.org`.
