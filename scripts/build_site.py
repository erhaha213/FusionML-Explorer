"""Build the static version of the app for GitHub Pages, where the backend runs in the browser.

Usage (from the project root):

    python scripts/build_site.py            # write site/
    python scripts/build_site.py --commit   # also commit it to the local gh-pages branch

Publish with ``git push origin gh-pages``. Needs the downloaded data and the trained model.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "web")]

import bridge  # noqa: E402

from backend.main import create_app  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.utils.system_status import component_statuses  # noqa: E402

SITE = ROOT / "site"
# Everything the backend reads while serving (the raw ENDF zip and training outputs are not needed).
BUNDLE_PATTERNS = (
    "backend/**/*.py", "backend/catalog/*.json", "data/metadata/*.json", "data/processed/*.csv", "data/processed/*.json",
    "data/raw/ame2020/mass_1.mas20.txt", "data/raw/exfortables_py/**/*", "data/raw/endf-b-viii.0/deuterons/*",
    "models/sfactor_model.joblib", "models/evaluation/results.json", "frontend/index.html",
)  # fmt: skip


def bundle_bytes() -> bytes:
    """The backend, its data and the model as a zip that is identical for identical inputs."""
    files = {p.relative_to(ROOT).as_posix(): p for pattern in BUNDLE_PATTERNS for p in ROOT.glob(pattern) if p.is_file()}
    files["bridge.py"] = ROOT / "web" / "bridge.py"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(zipfile.ZipInfo(name), files[name].read_bytes(), zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"{path}: expected exactly one {old!r}; update scripts/build_site.py")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def build(site: Path = SITE) -> None:
    settings = Settings.from_environment()
    missing = [c.name for c in component_statuses(settings) if not c.available]
    if missing:
        raise SystemExit(f"Missing: {', '.join(missing)}. Run scripts/fetch_data.py, scripts/build_dataset.py and scripts/train.py first.")
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(ROOT / "frontend", site, ignore=shutil.ignore_patterns(".gitkeep"))
    (site / ".nojekyll").touch()  # serve the files as they are

    bundle = bundle_bytes()
    name = f"backend-{hashlib.sha256(bundle).hexdigest()[:12]}.zip"  # a new name per version defeats stale caches
    (site / name).write_bytes(bundle)
    for script in ("backend-worker.js", "pages-backend.js"):
        shutil.copy(ROOT / "web" / script, site / script)
    replace_once(site / "backend-worker.js", "__BUNDLE__", name)

    module = '<script type="module" src="scripts/main.js"></script>'
    replace_once(site / "index.html", module, f'<script src="pages-backend.js"></script>\n  {module}')
    # Two links open server URLs directly: the API docs have no static equivalent, the metrics do.
    replace_once(site / "index.html", '<a href="/docs" target="_blank" rel="noopener">API docs</a>', "")
    replace_once(site / "scripts" / "panels.js", 'href: "/api/ml/metrics"', 'href: "ml-metrics.json"')
    replace_once(site / "scripts" / "panels.js", 'text: "/api/ml/metrics"', 'text: "ml-metrics.json"')
    status, metrics = asyncio.run(bridge.call(create_app(settings), "GET", "/api/ml/metrics"))
    if status != 200:
        raise SystemExit(f"/api/ml/metrics answered {status}: {metrics}")
    (site / "ml-metrics.json").write_text(json.dumps(json.loads(metrics), indent=1, ensure_ascii=False), encoding="utf-8")


def git(*args: str, cwd: Path = ROOT, check: bool = True, **env: str) -> str:
    command = ["git", "--git-dir", str(ROOT / ".git"), *args]
    return subprocess.run(command, cwd=cwd, env={**os.environ, **env}, check=check, capture_output=True, text=True).stdout.strip()


def commit(site: Path = SITE) -> str:
    """Commit the site to the local gh-pages branch without touching the working tree or index."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git("--work-tree", str(site), "-c", "core.autocrlf=false", "add", "--all", "--force", ".", cwd=site, **env)
        tree = git("write-tree", **env)
    parent = git("rev-parse", "--verify", "--quiet", "refs/heads/gh-pages", check=False)
    source = git("rev-parse", "--short", "HEAD")
    sha = git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"Publish site built from {source}")
    git("update-ref", "refs/heads/gh-pages", sha)
    return sha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--commit", action="store_true", help="commit the built site to the local gh-pages branch")
    args = parser.parse_args(argv)
    build()
    print(f"Built {SITE} ({sum(p.stat().st_size for p in SITE.rglob('*') if p.is_file()) / 1e6:.1f} MB)")
    if args.commit:
        print(f"gh-pages is now {commit()[:10]}. Publish with: git push origin gh-pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
