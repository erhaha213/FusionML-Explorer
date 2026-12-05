"""Stage 7 API contract tests.

``fixture_client`` runs the app on the committed AME2020 excerpt only (A ≤ 12, no processed data,
no model). It exercises every endpoint and every refusal path. ``real_client`` uses the real data
and trained model and is skipped until they exist.
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.settings import PROJECT_ROOT, Settings
from tests.conftest import AME_FIXTURE

SCIENTIFIC_PATHS = {
    "/api/elements", "/api/particles", "/api/supported-reactions", "/api/nuclides", "/api/nuclides/{label}", "/api/config",
    "/api/visualization/config", "/api/physics/reaction", "/api/physics/q-value", "/api/physics/convert-energy", "/api/ml/predict",
    "/api/ml/model-info", "/api/ml/metrics", "/api/ml/plot-data", "/api/data/sources", "/api/data/available",
}  # fmt: skip


@pytest.fixture
def fixture_client(tmp_path: Path) -> TestClient:
    ame = tmp_path / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"
    ame.parent.mkdir(parents=True)
    shutil.copy(AME_FIXTURE, ame)
    (tmp_path / "models").mkdir()
    (tmp_path / "frontend").mkdir()
    settings = Settings(project_root=PROJECT_ROOT, data_dir=tmp_path / "data", models_dir=tmp_path / "models", frontend_dir=tmp_path / "frontend")
    return TestClient(create_app(settings))


@pytest.fixture(scope="module")
def real_client() -> TestClient:
    settings = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=PROJECT_ROOT / "frontend")
    if not (settings.model_file.is_file() and settings.processed_dataset.is_file() and settings.ame2020_mass_table.is_file()):
        pytest.skip("real data and trained model not present")
    return TestClient(create_app(settings))


def _error(response, status: int, error_type: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["type"] == error_type and body["error"]["message"]
    return body


# --- documentation ----------------------------------------------------------------------------


def test_openapi_documents_every_scientific_endpoint(fixture_client: TestClient) -> None:
    paths = set(fixture_client.get("/openapi.json").json()["paths"])
    assert SCIENTIFIC_PATHS <= paths


# --- catalog ----------------------------------------------------------------------------------


def test_elements_and_nuclides(fixture_client: TestClient) -> None:
    elements = {e["symbol"]: e for e in fixture_client.get("/api/elements").json()}
    assert elements["He"]["Z"] == 2 and elements["He"]["name"] == "Helium" and elements["He"]["isotopes_with_mass"] >= 1
    helium = fixture_client.get("/api/nuclides", params={"Z": 2}).json()
    assert {n["label"] for n in helium} >= {"He-3", "He-4"}
    measured = fixture_client.get("/api/nuclides", params={"Z": 2, "measured_only": True}).json()
    assert measured and not any(n["estimated"] for n in measured)
    _error(fixture_client.get("/api/nuclides", params={"Z": 200}), 422, "ValidationError")


def test_nuclide_detail_and_refusals(fixture_client: TestClient) -> None:
    he4 = fixture_client.get("/api/nuclides/He-4").json()
    assert he4["binding_energy_per_nucleon_MeV"] == pytest.approx(7.0739, abs=1e-3)
    assert he4["particle"] == "a" and he4["mass_source"] == "AME2020"
    assert fixture_client.get("/api/nuclides/Be-8").json()["unbound_to_emission_of"] == ["a"]
    assert fixture_client.get("/api/nuclides/n").json()["binding_energy_MeV"] is None
    _error(fixture_client.get("/api/nuclides/C-14"), 404, "NuclideNotFoundError")  # not in the A ≤ 12 excerpt
    _error(fixture_client.get("/api/nuclides/Xx-9"), 422, "UnsupportedCalculationError")


def test_particles(fixture_client: TestClient) -> None:
    parts = {p["code"]: p for p in fixture_client.get("/api/particles").json()}
    assert list(parts) == ["g", "n", "p", "d", "t", "h", "a"]
    assert parts["g"]["rest_mass_MeV"] == 0.0 and parts["d"]["rest_mass_MeV"] == pytest.approx(1875.6129, abs=1e-3)
    assert all(p["illustrative_only"] for p in parts.values())


def test_supported_reactions(fixture_client: TestClient) -> None:
    reactions = {r["id"]: r for r in fixture_client.get("/api/supported-reactions").json()}
    assert len(reactions) == 9
    assert {k for k, r in reactions.items() if r["ml_supported"]} == {"dt", "dd_n", "dd_p", "d3he"}
    assert reactions["dt"]["q_value_MeV"] == pytest.approx(17.5893, abs=2e-3)
    assert reactions["d3he"]["training_window_keV"][1] == pytest.approx(1460.8, abs=0.2)
    assert reactions["p11b"]["training_window_keV"] is None and reactions["p11b"]["unsupported_reason"]
    assert reactions["dt"]["data_available"] is None  # no processed dataset in this app


# --- physics ----------------------------------------------------------------------------------


def test_reaction_analysis_dt(fixture_client: TestClient) -> None:
    r = fixture_client.post("/api/physics/reaction", json={"target": "H-3", "projectile": "d", "products": ["n", "He-4"]}).json()
    assert r["notation"] == "³H(d,n)⁴He" and r["catalog_reaction_id"] == "dt"
    assert r["q_value"]["q_value_MeV"] == pytest.approx(17.5893, abs=2e-3) and r["conservation"]["conserved"]
    n = next(p for p in r["energy_sharing"]["products"] if p["symbol"] == "n")
    assert 14.0 < n["kinetic_energy_MeV"] < 14.1
    assert r["gamow_energy_keV"] == pytest.approx(34.3827**2, rel=1e-3)
    assert 0.3 < r["coulomb_barrier"]["barrier_low_MeV"] < r["coulomb_barrier"]["barrier_high_MeV"] < 0.5
    assert r["lowest_breakup"]["threshold_E_cm_MeV"] == pytest.approx(2.2246, abs=1e-3)
    assert any(c["notation"] == "³H(d,n)⁴He" for c in r["two_body_channels"])
    assert "does not describe or recommend" in r["illustrative_note"]


def test_reaction_without_products_lists_channels_only(fixture_client: TestClient) -> None:
    r = fixture_client.post("/api/physics/reaction", json={"target": "He-3", "projectile": "d"}).json()
    assert "q_value" not in r and r["two_body_channels"][0]["notation"] == "³He(d,p)⁴He"


def test_reaction_refusals(fixture_client: TestClient) -> None:
    body = _error(fixture_client.post("/api/physics/reaction", json={"target": "H-3", "projectile": "d", "products": ["p", "He-4"]}), 422, "ConservationError")
    assert "ΔZ = +1" in body["error"]["message"]
    _error(fixture_client.post("/api/physics/reaction", json={"target": "N-14", "projectile": "p"}), 404, "NuclideNotFoundError")
    _error(fixture_client.post("/api/physics/reaction", json={"target": "H-3", "projectile": "d; drop"}), 422, "ValidationError")
    _error(
        fixture_client.post("/api/physics/reaction", json={"target": "He-3", "projectile": "h", "products": ["Be-5", "n"], "allow_estimated": False}),
        422,
        "UnsupportedCalculationError",
    )


def test_photodisintegration_and_energy_sharing_refusal(fixture_client: TestClient) -> None:
    r = fixture_client.post("/api/physics/reaction", json={"target": "H-2", "projectile": "g", "products": ["n", "p"]}).json()
    assert r["q_value"]["q_value_MeV"] == pytest.approx(-2.2246, abs=1e-3)
    assert r["coulomb_barrier"] is None and r["gamow_energy_keV"] is None
    assert r["energy_sharing"]["available"] is False  # below threshold at E_cm = 0


def test_q_value_and_energy_conversion(fixture_client: TestClient) -> None:
    q = fixture_client.post("/api/physics/q-value", json={"target": "B-11", "projectile": "p", "products": ["a", "a", "a"]}).json()
    assert q["q_value_MeV"] == pytest.approx(8.682, abs=2e-3) and q["notation"] == "¹¹B(p,2α)⁴He"
    lab = fixture_client.post("/api/physics/convert-energy", json={"reaction_id": "dt", "energy_keV": 108, "frame": "lab"}).json()
    assert lab["E_cm_keV"] == pytest.approx(64.758, abs=1e-2)
    back = fixture_client.post("/api/physics/convert-energy", json={"reaction_id": "dt", "energy_keV": lab["E_cm_keV"], "frame": "cm"}).json()
    assert back["E_lab_keV"] == pytest.approx(108.0, rel=1e-9)
    _error(fixture_client.post("/api/physics/convert-energy", json={"reaction_id": "xx", "energy_keV": 1}), 404, "CatalogLookupError")
    _error(fixture_client.post("/api/physics/convert-energy", json={"reaction_id": "dt", "energy_keV": -1}), 422, "ValidationError")


# --- ML and data without a model or processed data ------------------------------------------


def test_ml_and_data_endpoints_refuse_without_artifacts(fixture_client: TestClient) -> None:
    _error(fixture_client.post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": 50}), 503, "ModelUnavailableError")
    _error(fixture_client.get("/api/ml/model-info"), 503, "ModelUnavailableError")
    _error(fixture_client.get("/api/ml/metrics"), 503, "DataUnavailableError")
    _error(fixture_client.get("/api/data/available"), 503, "DataUnavailableError")
    _error(fixture_client.get("/api/data/sources"), 503, "DataUnavailableError")
    _error(fixture_client.post("/api/ml/predict", json={"reaction_id": "nope", "energy_keV": 50}), 404, "CatalogLookupError")


def test_unsupported_reaction_is_answered_without_a_model(fixture_client: TestClient) -> None:
    r = fixture_client.post("/api/ml/predict", json={"reaction_id": "p11b", "energy_keV": 500}).json()
    assert r["status"] == "unsupported_reaction" and r["prediction"] is None and "channel definitions" in r["reasons"][0]


def test_plot_data_degrades_gracefully(fixture_client: TestClient) -> None:
    r = fixture_client.post("/api/ml/plot-data", json={"reaction_id": "dt"}).json()
    assert r["axes"]["x"]["scale"] == "log" and r["axes"]["y"]["unit"] == "keV·b"
    assert all(layer["available"] is False and layer["reason"] for layer in r["layers"].values())


# --- visualization ----------------------------------------------------------------------------


def test_visualization_config_roundtrip_and_validation(fixture_client: TestClient) -> None:
    default = fixture_client.get("/api/config").json()
    assert default["target"]["nuclide"] == "H-3" and default["beam"]["particle"] == "d"
    new = {**default, "target": {"nuclide": "He-3", "visual_radius": 2.0, "color": "#112233"}, "beam": {**default["beam"], "width": 4.0}}
    put = fixture_client.put("/api/config", json=new).json()
    assert put["scene"]["target"]["nucleons"] == {"protons": 2, "neutrons": 1, "proton_color": "#FF6B6B", "neutron_color": "#9AA5B1"}
    assert [r["id"] for r in put["scene"]["catalog_reactions"]] == ["d3he"] and put["scene"]["illustrative"] is True
    assert fixture_client.get("/api/config").json()["target"]["nuclide"] == "He-3"
    _error(fixture_client.put("/api/config", json={**new, "beam": {"particle": "muon"}}), 404, "CatalogLookupError")
    _error(fixture_client.put("/api/config", json={**new, "target": {"nuclide": "C-14"}}), 404, "NuclideNotFoundError")
    _error(fixture_client.put("/api/config", json={**new, "beam": {"color": "red"}}), 422, "ValidationError")
    _error(fixture_client.put("/api/config", json={**new, "beam": {"width": 50}}), 422, "ValidationError")
    assert fixture_client.get("/api/config").json()["target"]["nuclide"] == "He-3"  # refused updates change nothing


def test_scene_without_storing(fixture_client: TestClient) -> None:
    scene = fixture_client.post("/api/visualization/config", json={"target": {"nuclide": "H-3"}, "beam": {"particle": "d"}}).json()
    assert [r["id"] for r in scene["catalog_reactions"]] == ["dt"] and "not a physical simulation" in scene["notice"]
    assert fixture_client.get("/api/config").json()["target"]["nuclide"] == "H-3"


# --- real data and model ----------------------------------------------------------------------


def test_real_prediction_and_intervals(real_client: TestClient) -> None:
    r = real_client.post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": 64.8}).json()
    assert r["status"] == "ok" and r["prediction"]["sigma_b"] == pytest.approx(5.0, rel=0.2)
    lo, hi = r["uncertainty"]["intervals"]["0.90"]["sigma_b"]
    assert lo < r["prediction"]["sigma_b"] < hi
    lab = real_client.post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": r["E_lab_keV"], "frame": "lab"}).json()
    assert lab["prediction"]["S_keVb"] == pytest.approx(r["prediction"]["S_keVb"], rel=1e-9)
    assert real_client.post("/api/ml/predict", json={"reaction_id": "dt", "energy_keV": 5}).json()["status"] == "out_of_domain"


def test_real_plot_data_layers(real_client: TestClient) -> None:
    r = real_client.post("/api/ml/plot-data", json={"reaction_id": "dt", "quantity": "sigma"}).json()
    exp, endf, ml = r["layers"]["experimental"], r["layers"]["endf"], r["layers"]["ml"]
    assert exp["available"] and endf["available"] and ml["available"]
    assert exp["n_experiments"] >= 10 and all(s["exfor_url"].startswith("https://nds.iaea.org/EXFOR/") for s in exp["series"])
    assert max(endf["values"]) == pytest.approx(5.01, abs=0.02)
    band = ml["bands"]["0.90"]
    assert all(lo <= v <= hi for lo, v, hi in zip(band["lower"], ml["values"], band["upper"], strict=True))
    assert r["training_window_keV"][0] == 10.0
    assert all(math.isfinite(v) for v in ml["values"])


def test_real_model_info_metrics_and_data(real_client: TestClient) -> None:
    info = real_client.get("/api/ml/model-info").json()
    assert {s["reaction_id"] for s in info["supported_reactions"]} == {"dt", "dd_n", "dd_p", "d3he"} and info["limitations"]
    metrics = real_client.get("/api/ml/metrics").json()
    assert metrics["selected"] in metrics["candidates"] and set(metrics["candidates"]) == {f"M{i}" for i in range(7)}
    data = real_client.get("/api/data/available").json()
    assert data["totals"]["training_points"] == sum(r["training_points"] for r in data["reactions"].values())
    sources = real_client.get("/api/data/sources").json()
    assert {s["id"] for s in sources["sources"]} >= {"ame2020", "exfortables", "endf_b8_deuterons"}
