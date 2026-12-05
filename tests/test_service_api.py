"""Stage 3 tests: application start-up, health reporting, root behaviour and settings validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend.main import create_app
from backend.settings import Settings

EXPECTED_COMPONENTS = {
    "ame2020_mass_table",
    "exfor_tables",
    "endf_deuteron_sublibrary",
    "processed_dataset",
    "trained_model",
    "frontend",
}


def test_health_is_up_but_not_ready_without_artifacts(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["ready"] is False
    assert {c["name"] for c in body["components"]} == EXPECTED_COMPONENTS
    assert all(c["available"] is False for c in body["components"])
    assert set(body["missing"]) == EXPECTED_COMPONENTS


def test_health_detects_artifacts_that_exist(isolated_settings: Settings) -> None:
    s = isolated_settings
    s.ame2020_mass_table.parent.mkdir(parents=True)
    s.ame2020_mass_table.write_text("placeholder content: presence check only\n")
    s.exfor_tables_dir.mkdir(parents=True)  # an empty directory does not count as available
    body = TestClient(create_app(s)).get("/api/health").json()
    available = {c["name"]: c["available"] for c in body["components"]}
    assert available["ame2020_mass_table"] is True
    assert available["exfor_tables"] is False
    assert "ame2020_mass_table" not in body["missing"]
    assert body["ready"] is False


def test_health_reports_library_versions(client: TestClient) -> None:
    libraries = client.get("/api/health").json()["libraries"]
    for name in ("fastapi", "numpy", "scipy", "scikit-learn", "pandas"):
        assert libraries[name] != "not installed"


def test_component_paths_inside_project_are_relative(monkeypatch: pytest.MonkeyPatch) -> None:
    # The fixtures live outside the project, so check the relativising on the default settings.
    monkeypatch.delenv("FUSIONML_DATA_DIR", raising=False)
    default = Settings.from_environment()
    assert default.display_path(default.ame2020_mass_table) == "data/raw/ame2020/mass_1.mas20.txt"


def test_root_returns_service_info_without_frontend(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["frontend_available"] is False
    assert body["docs_url"] == "/docs"
    assert client.get("/api").json() == body


def test_root_serves_frontend_when_index_exists(isolated_settings: Settings) -> None:
    isolated_settings.frontend_index.write_text("<!doctype html><title>test page</title>", encoding="utf-8")
    test_client = TestClient(create_app(isolated_settings))
    response = test_client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "test page" in response.text
    # The API keeps precedence over the static mount.
    assert test_client.get("/api/health").status_code == 200
    assert test_client.get("/api").json()["frontend_available"] is True


def test_openapi_documents_service_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/health" in paths
    assert "/api" in paths
    assert client.get("/docs").status_code == 200


def test_unknown_route_returns_404(client: TestClient) -> None:
    assert client.get("/api/does-not-exist").status_code == 404


def test_cors_is_off_by_default_and_configurable(isolated_settings: Settings) -> None:
    preflight = {"Origin": "http://127.0.0.1:5500", "Access-Control-Request-Method": "GET"}
    closed = TestClient(create_app(isolated_settings)).options("/api/health", headers=preflight)
    assert "access-control-allow-origin" not in closed.headers

    opened_settings = Settings(
        project_root=isolated_settings.project_root,
        data_dir=isolated_settings.data_dir,
        models_dir=isolated_settings.models_dir,
        frontend_dir=isolated_settings.frontend_dir,
        cors_origins=("http://127.0.0.1:5500",),
    )
    opened = TestClient(create_app(opened_settings)).options("/api/health", headers=preflight)
    assert opened.headers["access-control-allow-origin"] == "http://127.0.0.1:5500"


def test_invalid_log_level_is_rejected(isolated_settings: Settings) -> None:
    with pytest.raises(ValueError, match="log_level"):
        Settings(
            project_root=isolated_settings.project_root,
            data_dir=isolated_settings.data_dir,
            models_dir=isolated_settings.models_dir,
            frontend_dir=isolated_settings.frontend_dir,
            log_level="VERBOSE",
        )


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("FUSIONML_DATA_DIR", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("FUSIONML_LOG_LEVEL", "debug")
    monkeypatch.setenv("FUSIONML_CORS_ORIGINS", "http://a.test, http://b.test ,")
    s = Settings.from_environment()
    assert s.data_dir == tmp_path / "elsewhere"
    assert s.log_level == "DEBUG"
    assert s.cors_origins == ("http://a.test", "http://b.test")
