"""End-to-end smoke test in a real (headless) browser.

Starts the app on a free port, drives headless Edge or Chrome through tests/e2e/browser_smoke.mjs
(Node.js), and checks that every part works together:
- catalogs, physics panel, ML prediction and its refusal outside the domain;
- the WebGL scene reaching the products phase;
- the graph with all three layers and the prediction star, fitting its panel;
- the PNG export (with legend);
- the S ↔ σ switch, changing reaction, phone width, and no console errors;
- a markup and accessibility audit (duplicate ids, unnamed controls, dangling ARIA references);
- rapid switching between reactions (only the last selection may win);
- failed ML requests (clear errors, physics still works, recovery afterwards).

Skipped when Node.js, a Chromium browser, the processed data or the trained model is missing.
Set FUSIONML_BROWSER to choose the browser executable.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from backend.settings import PROJECT_ROOT

pytestmark = pytest.mark.e2e

CANDIDATE_BROWSERS = [
    os.environ.get("FUSIONML_BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
    shutil.which("microsoft-edge") or "",
]


def _browser() -> str | None:
    return next((b for b in CANDIDATE_BROWSERS if b and Path(b).is_file()), None)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def report(tmp_path_factory) -> dict:
    node, browser = shutil.which("node"), _browser()
    if not node or not browser:
        pytest.skip("Node.js or a Chromium-based browser is not available")
    if not (PROJECT_ROOT / "models" / "sfactor_model.joblib").is_file() or not (PROJECT_ROOT / "data" / "processed" / "sfactor_dataset.csv").is_file():
        pytest.skip("processed data or trained model missing")
    port = _free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=PROJECT_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        out_dir = tmp_path_factory.mktemp("e2e")
        result = subprocess.run(
            [node, str(PROJECT_ROOT / "tests" / "e2e" / "browser_smoke.mjs"), browser, f"http://127.0.0.1:{port}/", str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            check=False,  # the report, not the exit code, says what failed
        )
        lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
        assert lines, f"no report from the browser script: {result.stdout[-500:]} {result.stderr[-500:]}"
        data = json.loads(lines[-1])
        data["_screenshots"] = str(out_dir)
        return data
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_page_loads_without_errors(report: dict) -> None:
    assert "error" not in report, report.get("error")
    assert report["loaded"], report
    assert report["consoleErrors"] == []
    assert report["status"] == "Data & model ready"
    assert report["presets"] == 9 and report["notation"] == "³H(d,n)⁴He" and report["scienceHasQ"]


def test_visualization_runs(report: dict) -> None:
    assert report["viz"] == "webgl"
    assert report["reachedProducts"]


def test_graph_shows_all_layers_and_the_prediction(report: dict) -> None:
    names = report["traces"]
    assert any(n.startswith("Measured (EXFOR)") for n in names)
    assert any(n.startswith("ENDF/B-VIII.0") for n in names)
    assert "ML prediction" in names
    assert any("interval" in n for n in names)
    assert report["predictionShown"] and report["starOnGraph"]
    assert report["sigmaAxis"]
    assert report["chartFits"]["svg"] == report["chartFits"]["container"]
    assert report["shading"] == {"count": 2, "insidePlot": True, "edgesMatch": True}


def test_png_export_has_its_own_legend(report: dict) -> None:
    assert report["exportButton"] and report["exportPng"]


def test_switching_reaction_and_domain_refusal(report: dict) -> None:
    assert report["d3he"]
    assert report["refused"]


def test_phone_width_has_no_horizontal_scroll(report: dict) -> None:
    assert report["mobile"]["scrollWidth"] <= report["mobile"]["width"]


def test_markup_and_accessibility_audit(report: dict) -> None:
    audit = report["audit"]
    assert audit == {"duplicateIds": [], "unnamedControls": [], "imagesWithoutAlt": 0, "danglingReferences": [], "lang": "en"}


def test_rapid_switching_ends_on_the_last_selection(report: dict) -> None:
    assert report["rapid"] == {"settled": True, "notation": "²H(d,p)³H", "graph": True, "vizTarget": "²H", "prediction": True}


def test_failed_ml_requests_are_reported_and_the_app_recovers(report: dict) -> None:
    assert report["injectedFailures"] >= 2  # plot data and prediction
    assert report["fault"] == {"mlError": True, "graphError": True, "physicsStillWorks": True, "noStaleLeft": True}
    assert report["recovered"]
