"""Stage 8: the backend serves the frontend, every referenced asset and module resolves, and the
page loads nothing from external hosts (it must work offline)."""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.settings import PROJECT_ROOT, Settings

FRONTEND = PROJECT_ROOT / "frontend"
THREE_SHA256 = "08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7"
PLOTLY_SHA256 = "138c2e81014b979dc00867a93da55b7605a17495ee78dd7afb433b7f021dfcfa"
PLOTLY_PATH = "vendor/plotly/plotly-basic.min.js"
PANEL_IDS = ["panel-reaction", "panel-controls", "panel-visualization", "panel-graph", "panel-science", "panel-ml", "learn", "sources", "about"]


@pytest.fixture(scope="module")
def client() -> TestClient:
    settings = Settings(project_root=PROJECT_ROOT, data_dir=PROJECT_ROOT / "data", models_dir=PROJECT_ROOT / "models", frontend_dir=FRONTEND)
    return TestClient(create_app(settings))


def test_index_is_served_with_every_panel(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    for panel in PANEL_IDS:
        assert f'id="{panel}"' in r.text, panel
    assert "Illustrative animation" in r.text and "Nothing here describes or recommends real fusion apparatus" in r.text


def test_assets_and_module_graph_resolve(client: TestClient) -> None:
    html = client.get("/").text
    refs = re.findall(r'(?:src|href)="((?:scripts|styles)/[^"]+)"', html)
    assert "scripts/main.js" in refs and "styles/main.css" in refs and "styles/visualization.css" in refs
    import_map = json.loads(re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1))["imports"]
    seen, queue = set(), [r for r in refs if r.endswith(".js")]
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        r = client.get(f"/{path}")
        assert r.status_code == 200, path
        assert "javascript" in r.headers["content-type"], path
        if path.startswith("vendor/"):
            continue
        # Static and dynamic relative imports, plus bare specifiers resolved through the import map.
        for imported in re.findall(r'(?:from\s+|import\()"\./([^"]+)"', r.text):
            queue.append(f"scripts/{imported}")
        for bare in re.findall(r'from\s+"([a-z][\w-]*)"', r.text):
            assert bare in import_map, f"{path}: bare import {bare!r} has no import-map entry"
            queue.append(import_map[bare].removeprefix("./"))
    assert {
        "scripts/main.js", "scripts/api.js", "scripts/controls.js", "scripts/panels.js", "scripts/dom.js", "scripts/state.js",
        "scripts/format.js", "scripts/visualization.js", "scripts/nucleus.js", "scripts/beam.js", "scripts/scene-math.js",
        "scripts/charts.js", "vendor/three/three.module.min.js",
    } <= seen  # fmt: skip
    assert client.get("/styles/main.css").headers["content-type"].startswith("text/css")


def test_vendored_three_matches_its_recorded_checksum() -> None:
    data = (FRONTEND / "vendor" / "three" / "three.module.min.js").read_bytes()
    assert hashlib.sha256(data).hexdigest() == THREE_SHA256
    assert THREE_SHA256 in (FRONTEND / "vendor" / "README.md").read_text(encoding="utf-8")
    assert (FRONTEND / "vendor" / "three" / "LICENSE").read_text(encoding="utf-8").startswith("The MIT License")


def test_vendored_plotly_is_served_and_matches_its_recorded_checksum(client: TestClient) -> None:
    # charts.js loads Plotly with a classic <script> tag on first use, so check that path too.
    assert f'script.src = "{PLOTLY_PATH}"' in (FRONTEND / "scripts" / "charts.js").read_text(encoding="utf-8")
    r = client.get(f"/{PLOTLY_PATH}")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert hashlib.sha256(r.content).hexdigest() == PLOTLY_SHA256
    assert PLOTLY_SHA256 in (FRONTEND / "vendor" / "README.md").read_text(encoding="utf-8")
    assert (FRONTEND / "vendor" / "plotly" / "LICENSE").read_text(encoding="utf-8").startswith("The MIT License")


def test_static_files_must_be_revalidated(client: TestClient) -> None:
    # Browsers must not reuse cached modules after an update (Cache-Control: no-cache, ETag revalidation).
    first = client.get("/scripts/main.js")
    assert first.headers["cache-control"] == "no-cache"
    again = client.get("/scripts/main.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_page_loads_nothing_from_external_hosts() -> None:
    for f in [FRONTEND / "index.html", *FRONTEND.glob("scripts/*.js"), *FRONTEND.glob("styles/*.css")]:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r'(?:src|href)\s*=\s*"https?://', text), f.name
        assert not re.search(r"@import\s+url\(\s*['\"]?https?://", text), f.name
        assert "innerHTML" not in text, f"{f.name}: use textContent (dom.js), never innerHTML"


def test_api_routes_still_take_precedence(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200
    assert client.get("/docs").status_code == 200
