"""Stage 11: the command-line scripts fail cleanly when their inputs are missing.

Each script runs as a subprocess with FUSIONML_DATA_DIR and FUSIONML_MODELS_DIR pointing to empty
folders. It must exit with a non-zero code and say which command produces the missing input. It
must not print a traceback or write anything. No network access is needed: fetch_data.py is only
asked for an unknown source.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.settings import PROJECT_ROOT
from tests.conftest import AME_FIXTURE


def _run(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "FUSIONML_DATA_DIR": str(tmp_path / "data"), "FUSIONML_MODELS_DIR": str(tmp_path / "models"), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, *args], cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


@pytest.mark.parametrize(
    ("script", "args", "code", "hint"),
    [
        ("build_dataset.py", [], 2, "fetch_data.py"),
        ("train.py", [], 2, "fetch_data.py ame2020"),
        ("train.py", ["--report-only"], 2, "train.py"),
        ("fetch_data.py", ["no_such_source"], 2, "no_such_source"),
    ],
)
def test_scripts_explain_missing_inputs(tmp_path: Path, script: str, args: list[str], code: int, hint: str) -> None:
    result = _run(tmp_path, str(PROJECT_ROOT / "scripts" / script), *args)
    output = result.stdout + result.stderr
    assert result.returncode == code, output
    assert hint in output, output
    assert "Traceback" not in output
    assert not (tmp_path / "models").exists() and not (tmp_path / "data" / "processed").exists()


def test_train_asks_for_the_dataset_once_the_sources_exist(tmp_path: Path) -> None:
    ame = tmp_path / "data" / "raw" / "ame2020" / "mass_1.mas20.txt"
    ame.parent.mkdir(parents=True)
    ame.write_bytes(AME_FIXTURE.read_bytes())
    result = _run(tmp_path, str(PROJECT_ROOT / "scripts" / "train.py"))
    assert result.returncode == 2 and "build_dataset.py" in result.stderr, result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_scripts_print_help() -> None:
    for script in ("fetch_data.py", "train.py"):
        result = subprocess.run([sys.executable, str(PROJECT_ROOT / "scripts" / script), "--help"], cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60, check=False)
        assert result.returncode == 0 and "usage" in result.stdout.lower(), script
