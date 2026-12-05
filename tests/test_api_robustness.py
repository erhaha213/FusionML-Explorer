"""Stage 11: hostile and malformed input never crashes the API or produces a fabricated number.

Each request below is wrong in some way: wrong types, NaN or infinity, out-of-range values,
unknown codes, oversized or odd strings, a broken body. The API must answer it with:
- a uniform 4xx error ``{"error": {"type", "message"}}``, or
- a 200 whose JSON is strictly valid (no NaN or Infinity), for input that is valid but unusual.

It must never return a 500. The app runs on the real data and model when they exist, so the ML
code paths are exercised. Otherwise (for example in a fresh clone, which has no trained model) it
runs on the committed AME2020 excerpt only, and a valid ML request must get the uniform 503.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.settings import PROJECT_ROOT, Settings
from tests.conftest import AME_FIXTURE


REAL = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=PROJECT_ROOT / "frontend")
HAS_MODEL = REAL.model_file.is_file() and REAL.processed_dataset.is_file() and REAL.ame2020_mass_table.is_file()


@pytest.fixture(scope="module")
def api(tmp_path_factory) -> TestClient:
    if HAS_MODEL:
        return TestClient(create_app(REAL), raise_server_exceptions=False)
    root = tmp_path_factory.mktemp("app")
    ame = root / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"
    ame.parent.mkdir(parents=True)
    shutil.copy(AME_FIXTURE, ame)
    for d in ("models", "frontend"):
        (root / d).mkdir()
    settings = Settings(project_root=PROJECT_ROOT, data_dir=root / "data", models_dir=root / "models", frontend_dir=root / "frontend")
    return TestClient(create_app(settings), raise_server_exceptions=False)


def _strict_json(text: str):
    def refuse(token: str):
        raise ValueError(f"non-standard JSON constant {token}")

    return json.loads(text, parse_constant=refuse)


def _check(response) -> None:
    assert response.status_code != 500, response.text
    # Without the trained model, a request that passes validation is answered 503 (model unavailable).
    allowed = (200, 404, 422) if HAS_MODEL else (200, 404, 422, 503)
    assert response.status_code in allowed, (response.status_code, response.text)
    body = _strict_json(response.text)
    if response.status_code != 200:
        assert set(body) == {"error"}, body
        assert isinstance(body["error"]["type"], str) and body["error"]["message"], body
    if response.status_code == 503:
        assert body["error"]["type"] in ("ModelUnavailableError", "DataUnavailableError"), body


BAD_NUMBERS = [0, -1, -1e-300, 1e5 + 1, 1e308, "abc", "", None, True, [], {}, "1e5"]
ODD_STRINGS = ["", "x" * 17, "dt; DROP TABLE", "../../etc/passwd", "ＤＴ", "dt\u0000", "<script>", "αβγ", " dt "]

POST_CASES: list[tuple[str, dict]] = (
    [("/api/ml/predict", {"reaction_id": "dt", "energy_keV": v}) for v in BAD_NUMBERS]
    + [("/api/ml/predict", {"reaction_id": r, "energy_keV": 50}) for r in ODD_STRINGS]
    + [("/api/ml/predict", {"reaction_id": "dt", "energy_keV": 50, "frame": f}) for f in ["LAB", "", None, 1]]
    + [("/api/ml/predict", {"reaction_id": "tt", "energy_keV": 50}), ("/api/ml/predict", {"reaction_id": "dt", "energy_keV": 1e5, "frame": "lab"})]
    + [("/api/ml/predict", body) for body in [{}, {"energy_keV": 50}, {"reaction_id": "dt"}, {"reaction_id": "dt", "energy_keV": 50, "extra": 1}]]
    + [("/api/ml/plot-data", {"reaction_id": "dt", "n_points": n}) for n in [9, 1001, "many", 10.5]]
    + [("/api/ml/plot-data", {"reaction_id": r}) for r in ["p11b", "unknown", "", "x" * 17]]
    + [("/api/ml/plot-data", {"reaction_id": "dt", "quantity": q}) for q in ["s", "SIGMA", None]]
    + [("/api/physics/reaction", {"target": t, "projectile": p}) for t, p in [("He-999", "d"), ("Og-294", "n"), ("H-3", "zz"), ("", "d"), ("He4", "d"), ("4He", "α"), ("n", "n")]]
    + [("/api/physics/reaction", {"target": "H-3", "projectile": "d", "products": pr}) for pr in [[], ["n"] * 7, ["n", "He-4", "He-4"], ["x"]]]
    + [("/api/physics/reaction", {"target": "H-3", "projectile": "d", "e_cm_keV": e}) for e in [-1, 1e5 + 1, "abc"]]
    + [("/api/physics/q-value", {"target": "H-3", "projectile": "d", "products": pr}) for pr in [["n", "He-4"], ["n"], [], ["Og-294"]]]
    + [("/api/physics/convert-energy", {"reaction_id": r, "energy_keV": e, "frame": "lab"}) for r, e in [("dt", 0), ("dt", -5), ("nope", 50), ("p11b", 1e5)]]
    + [("/api/visualization/config", body) for body in [{}, {"target": {"nuclide": "He-999"}}, {"beam": {"particle": "zz"}}, {"brightness": 9}, {"display_mode": "4d"}, {"target": 5}]]
)


@pytest.mark.parametrize(("path", "body"), POST_CASES)
def test_hostile_post_bodies_are_answered_cleanly(api: TestClient, path: str, body: dict) -> None:
    _check(api.post(path, json=body))


@pytest.mark.parametrize(
    "raw",
    [
        '{"reaction_id": "dt", "energy_keV": NaN}',
        '{"reaction_id": "dt", "energy_keV": Infinity}',
        '{"reaction_id": "dt", "energy_keV": -Infinity}',
        '{"reaction_id": "dt", "energy_keV": 50',  # truncated
        "not json at all",
        "",
        "[]",
        '"dt"',
    ],
)
def test_broken_or_non_standard_json_is_refused(api: TestClient, raw: str) -> None:
    r = api.post("/api/ml/predict", content=raw, headers={"Content-Type": "application/json"})
    _check(r)
    assert r.status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/api/nuclides?Z=-1", "/api/nuclides?Z=119", "/api/nuclides?Z=abc", "/api/nuclides", "/api/nuclides?Z=1&measured_only=maybe",
        "/api/nuclides/He-999", "/api/nuclides/%00", "/api/nuclides/" + "x" * 13, "/api/nuclides/Og-294", "/api/nuclides/..%2F..",
        "/api/nuclides/4He", "/api/nuclides/n", "/api/nuclides/H-1",
        "/api/no-such-endpoint",
    ],
)
def test_hostile_get_requests_are_answered_cleanly(api: TestClient, path: str) -> None:
    _check(api.get(path))


def test_wrong_method_gets_405_with_the_allowed_methods(api: TestClient) -> None:
    r = api.get("/api/ml/predict")
    assert r.status_code == 405 and r.headers["allow"] == "POST"
    assert r.json()["error"]["type"] == "MethodNotAllowed"


@pytest.mark.parametrize("path", ["/api/no-such-endpoint", "/api/nuclides/..%2F..", "/api/../api/nope"])
def test_unknown_api_paths_get_the_uniform_404_never_the_page(api: TestClient, path: str) -> None:
    r = api.get(path)
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert r.json()["error"]["type"] == "NotFound"


def test_unexpected_exceptions_get_the_uniform_500_without_internals(tmp_path: Path) -> None:
    settings = Settings(project_root=PROJECT_ROOT, data_dir=tmp_path, models_dir=tmp_path, frontend_dir=tmp_path)
    app = create_app(settings)

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail")

    r = TestClient(app, raise_server_exceptions=False).get("/api/boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"type": "InternalError", "message": "Unexpected server error; the details are in the server log."}}


def test_put_config_rejects_bad_configuration_and_keeps_the_previous_one(api: TestClient) -> None:
    before = api.get("/api/config").json()
    _check(api.put("/api/config", json={"target": {"nuclide": "He-999"}}))
    assert api.get("/api/config").json() == before


# --- corrupt artifacts ------------------------------------------------------------------------


@pytest.fixture
def corrupt_client(tmp_path: Path) -> TestClient:
    """App whose model is truncated and whose processed files are damaged in different ways."""
    model = PROJECT_ROOT / "models" / "sfactor_model.joblib"
    if not model.is_file():
        pytest.skip("trained model missing")
    ame = tmp_path / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"
    ame.parent.mkdir(parents=True)
    shutil.copy(AME_FIXTURE, ame)
    processed = tmp_path / "data" / "processed"
    processed.mkdir()
    (processed / "sfactor_dataset.csv").write_text("reaction_id,E_cm_keV\ndt,50\n", encoding="utf-8")  # columns missing
    (processed / "endf_reference_curves.csv").write_bytes(b"\xff\xfe\x00garbage\x00")  # not text
    (processed / "dataset_summary.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "models").mkdir()
    data = model.read_bytes()
    (tmp_path / "models" / "sfactor_model.joblib").write_bytes(data[: len(data) // 2])
    (tmp_path / "frontend").mkdir()
    settings = Settings(project_root=PROJECT_ROOT, data_dir=tmp_path / "data", models_dir=tmp_path / "models", frontend_dir=tmp_path / "frontend")
    return TestClient(create_app(settings), raise_server_exceptions=False)


def test_truncated_model_is_reported_as_unavailable_with_the_fix(corrupt_client: TestClient) -> None:
    for r in (corrupt_client.post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": 50}), corrupt_client.get("/api/ml/model-info")):
        assert r.status_code == 503, r.text
        error = r.json()["error"]
        assert error["type"] == "ModelUnavailableError" and "cannot be read" in error["message"] and "scripts/train.py" in error["message"]


def test_damaged_processed_files_are_named_with_the_fix(corrupt_client: TestClient) -> None:
    r = corrupt_client.post("/api/ml/plot-data", json={"reaction_id": "dt", "include_ml": False})
    assert r.status_code == 500, r.text
    error = r.json()["error"]
    assert error["type"] == "DataIntegrityError" and "sfactor_dataset.csv lacks the columns" in error["message"] and "build_dataset.py" in error["message"]
    r = corrupt_client.post("/api/ml/plot-data", json={"reaction_id": "dt", "include_ml": False, "include_experimental": False})
    assert r.status_code == 500 and "endf_reference_curves.csv is not a readable CSV" in r.json()["error"]["message"]
    r = corrupt_client.get("/api/data/available")
    assert r.status_code == 500 and "dataset_summary.json is not valid JSON" in r.json()["error"]["message"]
