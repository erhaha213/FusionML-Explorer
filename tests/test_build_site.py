"""The static (GitHub Pages) build: the in-process bridge matches the HTTP API, and the built site is complete."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.settings import PROJECT_ROOT, Settings
from backend.utils.system_status import component_statuses

sys.path[:0] = [str(PROJECT_ROOT / "scripts"), str(PROJECT_ROOT / "web")]
import bridge  # noqa: E402
import build_site  # noqa: E402

needs_artifacts = pytest.mark.skipif(
    any(not c.available for c in component_statuses(Settings.from_environment())), reason="downloaded data or trained model missing"
)


@pytest.mark.parametrize(
    ("method", "target", "body"),
    [
        ("GET", "/api/config", None),
        ("GET", "/api/nuclides?Z=2&measured_only=true", None),
        ("POST", "/api/ml/predict", {"reaction_id": "dt", "energy_keV": 64.8}),
        ("POST", "/api/ml/predict", {"reaction_id": "nope", "energy_keV": 64.8}),
        ("POST", "/api/ml/predict", {}),
    ],
)
@needs_artifacts
def test_bridge_answers_like_the_http_server(method: str, target: str, body: dict | None) -> None:
    app = create_app(Settings.from_environment())
    status, text = asyncio.run(bridge.call(app, method, target, None if body is None else json.dumps(body)))
    expected = TestClient(app).request(method, target, json=body)
    assert (status, json.loads(text)) == (expected.status_code, expected.json())


@needs_artifacts
def test_built_site_is_complete_and_uses_no_server_paths(tmp_path) -> None:
    site = tmp_path / "site"
    build_site.build(site)
    html = (site / "index.html").read_text(encoding="utf-8")
    assert html.index("pages-backend.js") < html.index("scripts/main.js")
    for f in [site / "index.html", *site.glob("scripts/*.js")]:
        assert 'href="/' not in f.read_text(encoding="utf-8") and 'href: "/' not in f.read_text(encoding="utf-8"), f.name
    assert json.loads((site / "ml-metrics.json").read_text(encoding="utf-8"))["selected"]
    (bundle,) = site.glob("backend-*.zip")
    assert f'"{bundle.name}"' in (site / "backend-worker.js").read_text(encoding="utf-8")
    names = zipfile.ZipFile(io.BytesIO(bundle.read_bytes())).namelist()
    assert {"bridge.py", "backend/main.py", "models/sfactor_model.joblib", "data/raw/ame2020/mass_1.mas20.txt"} <= set(names)
