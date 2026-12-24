"""Stage 12: the documentation stays consistent with the code, the data and the trained model.

- Every relative link and anchor in README.md and docs/*.md resolves.
- Key numbers quoted in the documents match the model card, the dataset summary and the catalogs.
- The interface labels quoted in the user guide exist in the frontend.
- Documented endpoints, script options and the README's example response match the code.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.data_pipeline.sources import SOURCES
from backend.main import create_app
from backend.ml.domain import SPARSE_GAP_DEX
from backend.settings import PROJECT_ROOT, Settings
from tests.conftest import AME_FIXTURE

README = PROJECT_ROOT / "README.md"
DOCS = PROJECT_ROOT / "docs"
GUIDE = DOCS / "USER_GUIDE.md"
DOCUMENTS = [README, *sorted(DOCS.glob("*.md"))]
MODEL_CARD = PROJECT_ROOT / "models" / "model_card.json"
RESULTS = PROJECT_ROOT / "models" / "evaluation" / "results.json"
SUMMARY = PROJECT_ROOT / "data" / "processed" / "dataset_summary.json"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _prose(markdown: str) -> str:
    """Markdown without fenced code blocks and inline code, where link syntax is not a link."""
    without_fences = re.sub(r"^```.*?^```", "", markdown, flags=re.S | re.M)
    return re.sub(r"`[^`\n]*`", "", without_fences)


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation removed, spaces to hyphens."""
    text = re.sub(r"[*_`]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    headings = re.findall(r"^#{1,6} +(.+?) *$", re.sub(r"^```.*?^```", "", _text(path), flags=re.S | re.M), flags=re.M)
    return {_slug(h) for h in headings}


def _links(path: Path) -> list[str]:
    return re.findall(r"\[[^\]\n]+\]\(([^)\s]+)\)", _prose(_text(path)))


# --- links -------------------------------------------------------------------------------------


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda p: p.name)
def test_relative_links_and_anchors_resolve(document: Path) -> None:
    broken = []
    for target in _links(document):
        if re.match(r"^[a-z]+:", target):  # http:, https:, mailto:
            continue
        file_part, _, anchor = target.partition("#")
        resolved = (document.parent / file_part).resolve() if file_part else document
        if not resolved.exists():
            broken.append(f"{target}: no such file")
        elif anchor and resolved.suffix == ".md" and anchor not in _anchors(resolved):
            broken.append(f"{target}: no heading with anchor #{anchor}")
    assert not broken, f"{document.name}: " + "; ".join(broken)


def test_the_slug_function_follows_github() -> None:
    assert _slug("9. Machine-learning method") == "9-machine-learning-method"
    assert _slug("8. Learn, Data sources and About") == "8-learn-data-sources-and-about"
    assert _slug("Run the `tests`") == "run-the-tests"


def test_readme_lists_every_document() -> None:
    readme = _text(README)
    for document in DOCS.glob("*.md"):
        assert f"(docs/{document.name})" in readme, f"README does not link docs/{document.name}"


# --- numbers -----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def card() -> dict:
    if not MODEL_CARD.is_file():
        pytest.skip("model card missing")
    return json.loads(_text(MODEL_CARD))


def test_dataset_and_accuracy_numbers_match_the_model_card(card: dict) -> None:
    points = f"{card['dataset']['training_points']:,}"
    experiments = card["dataset"]["training_experiments"]
    mae = card["cv_metrics"]["mean_fold_mae_dex"]
    readme, guide = _text(README), _text(GUIDE)
    for name, text in (("README", readme), ("USER_GUIDE", guide)):
        assert f"{points} " in text and f"{experiments} experiments" in text, name
        assert f"{mae:.3f} dex" in text, name
        assert f"{10**mae:.2f}" in text, name  # "×1.09" / "factor of 1.09"
    assert f"**{points}**" in _text(DOCS / "DATASET_DOCUMENTATION.md")


def test_dataset_summary_agrees_with_the_model_card(card: dict) -> None:
    if not SUMMARY.is_file():
        pytest.skip("processed dataset missing")
    totals = json.loads(_text(SUMMARY))["totals"]
    assert totals["training_points"] == card["dataset"]["training_points"]
    assert totals["training_entries"] == card["dataset"]["training_experiments"]


def test_counts_of_candidates_and_reactions_match() -> None:
    reactions = json.loads(_text(PROJECT_ROOT / "backend" / "catalog" / "reactions.json"))["reactions"]
    readme, guide = _text(README), _text(GUIDE)
    assert len(reactions) == 9 and "The 9 curated reactions" in readme and "nine fusion reactions" in guide
    assert sum(r["ml_supported"] for r in reactions) == 4
    if RESULTS.is_file():
        candidates = json.loads(_text(RESULTS))["candidates"]
        assert len(candidates) == 7 and "7 candidate models" in readme and "seven candidates" in guide


def test_domain_statements_in_the_guide_hold(card: dict) -> None:
    guide = _text(GUIDE)
    assert f"more than {SPARSE_GAP_DEX} dex" in guide
    domains = card["domains"]
    assert set(domains) == {"dt", "dd_n", "dd_p", "d3he"}
    assert all(d["window_min_keV"] == 10.0 for d in domains.values()) and "below the 10 keV cutoff" in guide
    # "D–T at 5 keV is refused": below the cutoff.
    assert 5 < domains["dt"]["window_min_keV"]
    # "D–³He at 1,000 keV is refused, because the training data for D–³He end below that energy."
    assert domains["d3he"]["train_max_keV"] < 1000 < domains["d3he"]["window_max_keV"]


# --- the interface the guide describes ---------------------------------------------------------

GUIDE_LABELS = [
    # header, reaction panel, visual parameters
    "Data & model ready", "Backend unreachable", "Skip to content", "API docs",
    "Curated", "Build your own", "Target element", "Target isotope", "Incident particle (conceptual)", "est.",
    "ML model available", "no ML model", "custom reaction", "exoergic (Q > 0)", "endoergic (Q < 0)", "estimated masses", "unbound product",
    "Visual parameters", "visual only", "Nucleus colour", "Nucleus size", "Beam colour", "Beam width", "Beam glow",
    "Animation speed", "Scene brightness", "Display mode", "Show labels", "Show beam", "Reset visuals", "Saved",
    # visualization and graph
    "Play", "Pause", "Reset", "not to scale", "Static drawing shown",
    "Cross-section data", "S-factor S(E)", "Cross-section σ(E)", "Measured (EXFOR)", "Evaluated (ENDF/B-VIII.0)", "ML prediction",
    "Points outside training window", "screening", "above breakup",
    # nuclear data and ML panels
    "Nuclear & reaction data", "Target nucleus", "Energy shared by the products", "Non-rel.", "Entrance channel",
    "Coulomb barrier", "Gamow energy E_G", "Lowest breakup",
    "centre of mass", "lab (projectile)", "Predict", "inside validated domain", "sparse data: less reliable",
    "outside validated domain", "no model for this reaction", "Prediction intervals for a new measurement",
    "Width · coverage", "Reference comparison", "About the model",
    "Learn the physics", "Data sources", "About",
]


def test_labels_quoted_in_the_guide_exist_in_the_interface() -> None:
    frontend = PROJECT_ROOT / "frontend"
    ui = html.unescape(_text(frontend / "index.html")) + "".join(_text(p) for p in (frontend / "scripts").glob("*.js"))
    guide = _text(GUIDE)
    assert not [label for label in GUIDE_LABELS if label not in guide], "listed label not used in the guide"
    missing = [label for label in GUIDE_LABELS if label not in ui]
    assert not missing, f"the guide quotes labels the interface does not have: {missing}"


def test_guide_energy_split_example_holds(tmp_path: Path) -> None:
    """The guide says that in D–T the neutron carries about 80 % of the energy released."""
    ame = tmp_path / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"
    ame.parent.mkdir(parents=True)
    shutil.copy(AME_FIXTURE, ame)
    (tmp_path / "models").mkdir()
    settings = Settings(project_root=PROJECT_ROOT, data_dir=tmp_path / "data", models_dir=tmp_path / "models", frontend_dir=tmp_path)
    body = TestClient(create_app(settings)).post("/api/physics/reaction", json={"target": "H-3", "projectile": "d", "products": ["n", "He-4"]}).json()
    neutron = next(p for p in body["energy_sharing"]["products"] if p["symbol"] == "n")
    assert round(neutron["fraction"], 2) == 0.80
    assert "neutron carries about 80 %" in _text(GUIDE)


# --- endpoints, scripts and the example response ------------------------------------------------


def test_documented_endpoints_exist(isolated_settings: Settings) -> None:
    section = _text(README).split("## Using the API", 1)[1].split("### Examples", 1)[0]
    documented = re.findall(r"`(GET|POST|PUT) (/[^`\s?]*)", section)
    assert len(documented) >= 15
    schema = create_app(isolated_settings).openapi()["paths"]  # the same route list Swagger shows at /docs
    routes = {(method.upper(), path) for path, operations in schema.items() for method in operations}
    missing = [f"{m} /api{p}" for m, p in documented if (m, f"/api{p}") not in routes]
    assert not missing, missing


def test_documented_script_commands_and_options_exist() -> None:
    commands = set()
    for document in DOCUMENTS:
        commands |= set(re.findall(r"python scripts/(\w+)\.py((?: [\w-]+)*)", _text(document)))
    assert {c for c, _ in commands} == {"fetch_data", "build_dataset", "train", "build_site"}
    for script, args in commands:
        source = _text(PROJECT_ROOT / "scripts" / f"{script}.py")
        for arg in args.split():
            if arg.startswith("--"):
                assert f'"{arg}"' in source, f"scripts/{script}.py has no option {arg}"
            elif script == "fetch_data":
                assert arg in SOURCES, f"fetch_data.py has no source {arg}"


def _agrees(documented, actual, where: str = "") -> None:
    if isinstance(documented, dict):
        for key, value in documented.items():
            assert key in actual, f"{where}.{key} missing"
            _agrees(value, actual[key], f"{where}.{key}")
    elif isinstance(documented, list):
        assert len(documented) == len(actual), where
        for i, (d, a) in enumerate(zip(documented, actual, strict=True)):
            _agrees(d, a, f"{where}[{i}]")
    elif isinstance(documented, str) and documented.endswith("..."):
        assert actual.startswith(documented[:-3].rstrip()), where
    elif isinstance(documented, float):
        assert actual == pytest.approx(documented, rel=1e-3), where
    else:
        assert actual == documented, where


def test_readme_example_response_matches_the_model() -> None:
    real = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=PROJECT_ROOT / "frontend")
    if not (real.model_file.is_file() and real.ame2020_mass_table.is_file()):
        pytest.skip("trained model or AME2020 table missing")
    example = json.loads(re.search(r"```json\n(.*?)```", _text(README), flags=re.S).group(1))
    actual = TestClient(create_app(real)).post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": 64.8}).json()
    _agrees(example, actual)
