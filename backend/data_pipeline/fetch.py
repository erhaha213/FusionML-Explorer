"""Download registered data sources, verify their integrity and record provenance.

Provenance is written to ``data/metadata/sources.json``: one record per source with URL, retrieval
time (UTC), version, licence and checksum. Sources made of many files also get a per-file manifest
in ``data/metadata/<id>_files.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from backend.data_pipeline.sources import DataSource
from backend.errors import DataIntegrityError, DataUnavailableError
from backend.settings import Settings
from backend.utils.logging_config import get_logger

log = get_logger("fetch")

USER_AGENT = "FusionML-Explorer-data-fetch/0.1"
_CHUNK = 1 << 16

Opener = Callable[[str], BinaryIO]


def _default_opener(url: str) -> BinaryIO:
    headers = {"User-Agent": USER_AGENT}
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=60)  # noqa: S310 - URLs come from the fixed registry


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_blob_sha1(data: bytes) -> str:
    """The object id git assigns to a file: SHA-1 of b'blob <size>\\0' + content."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()


@dataclass(frozen=True)
class FetchRecord:
    id: str
    title: str
    url: str
    path: str
    sha256: str | None
    size_bytes: int
    version: str
    data_type: str
    license: str
    citation: str
    retrieved_at_utc: str
    action: str  # "downloaded", "verified-existing" or "updated"
    details: dict = field(default_factory=dict)


def destination_path(source: DataSource, settings: Settings) -> Path:
    return settings.data_dir / "raw" / source.destination


def manifest_path(settings: Settings) -> Path:
    return settings.data_dir / "metadata" / "sources.json"


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _write_manifest(settings: Settings, record: FetchRecord) -> None:
    path = manifest_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict] = {}
    if path.is_file():
        entries = {e["id"]: e for e in json.loads(path.read_text(encoding="utf-8")).get("sources", [])}
    previous = entries.get(record.id)
    entry = asdict(record)
    unchanged = previous and previous.get("sha256") == record.sha256 and previous.get("details", {}).get("commit") == record.details.get("commit")
    if record.action == "verified-existing" and unchanged:
        entry["retrieved_at_utc"] = previous["retrieved_at_utc"]  # re-verifying is not re-retrieving
    entries[record.id] = entry
    payload = {"generated_by": "scripts/fetch_data.py", "sources": [entries[k] for k in sorted(entries)]}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _record(source: DataSource, settings: Settings, path: Path, action: str, size: int, details: dict | None = None) -> FetchRecord:
    return FetchRecord(
        id=source.id,
        title=source.title,
        url=source.url,
        path=settings.display_path(path),
        sha256=source.sha256,
        size_bytes=size,
        version=source.version,
        data_type=source.data_type,
        license=source.license,
        citation=source.citation,
        retrieved_at_utc=_now(),
        action=action,
        details=details or {},
    )


# ---------------------------------------------------------------------------------------------
# Single files and zip archives (pinned SHA-256)
# ---------------------------------------------------------------------------------------------


def _download_verified(url: str, expected_sha256: str, target: Path, opener: Opener) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".download-", suffix=".part", dir=target.parent)
    tmp = Path(tmp_name)
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out, opener(url) as response:
            for chunk in iter(lambda: response.read(_CHUNK), b""):
                digest.update(chunk)
                out.write(chunk)
        actual = digest.hexdigest()
        if actual != expected_sha256:
            raise DataIntegrityError(
                f"Downloaded {url} but its SHA-256 is {actual}, not the pinned {expected_sha256}. "
                "The upstream file may have changed; it was not saved. Review the new version before updating the registry."
            )
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _ensure_pinned_file(source: DataSource, settings: Settings, force: bool, opener: Opener) -> str:
    """Make sure the pinned file is present. Returns 'downloaded' or 'verified-existing'."""
    assert source.sha256, f"{source.id}: a pinned SHA-256 is required"
    target = destination_path(source, settings)
    if target.is_file() and not force:
        actual = sha256_of(target)
        if actual != source.sha256:
            raise DataIntegrityError(
                f"{settings.display_path(target)} exists but its SHA-256 is {actual}, not the pinned "
                f"{source.sha256}. Delete it or rerun with --force to download the pinned version again."
            )
        return "verified-existing"
    _download_verified(source.url, source.sha256, target, opener)
    return "downloaded"


def _extract_members(source: DataSource, settings: Settings) -> list[dict]:
    archive = destination_path(source, settings)
    out_dir = settings.data_dir / "raw" / (source.extract_to or "")
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted = []
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        for member in source.extract:
            if member not in names:
                raise DataIntegrityError(f"{source.id}: archive has no member {member!r}")
            name = PurePosixPath(member).name  # flatten: never trust archive directory structure
            data = zf.read(member)
            (out_dir / name).write_bytes(data)
            extracted.append({"member": member, "path": settings.display_path(out_dir / name), "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)})
    return extracted


# ---------------------------------------------------------------------------------------------
# GitHub directories at a pinned commit (git blob SHA-1 per file)
# ---------------------------------------------------------------------------------------------


def _read_json(url: str, opener: Opener):
    try:
        with opener(url) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        hint = " (GitHub API rate limit? Wait an hour and retry.)" if exc.code in (403, 429) else ""
        raise DataUnavailableError(f"GitHub API request failed with HTTP {exc.code}: {url}{hint}") from None


def _fetch_github_dirs(source: DataSource, settings: Settings, force: bool, opener: Opener) -> tuple[str, list[dict]]:
    assert source.repo and source.commit and source.paths
    root = destination_path(source, settings)
    files: list[dict] = []
    downloaded = 0
    for directory in source.paths:
        listing_url = f"https://api.github.com/repos/{source.repo}/contents/{urllib.parse.quote(directory)}?ref={source.commit}"
        listing = _read_json(listing_url, opener)
        if not isinstance(listing, list):
            raise DataUnavailableError(f"{source.id}: {directory!r} is not a directory at commit {source.commit[:8]}")
        for item in sorted((i for i in listing if i.get("type") == "file"), key=lambda i: i["path"]):
            rel = PurePosixPath(item["path"])
            if rel.is_absolute() or ".." in rel.parts or not str(rel).startswith(directory + "/"):
                raise DataIntegrityError(f"{source.id}: refusing unexpected path {item['path']!r}")
            target = root.joinpath(*rel.parts)
            if target.is_file() and not force and git_blob_sha1(target.read_bytes()) == item["sha"]:
                data = target.read_bytes()
            else:
                raw_url = f"https://raw.githubusercontent.com/{source.repo}/{source.commit}/{urllib.parse.quote(item['path'])}"
                with opener(raw_url) as response:
                    data = response.read()
                if git_blob_sha1(data) != item["sha"]:
                    raise DataIntegrityError(f"{source.id}: {item['path']} does not match its git blob id at commit {source.commit[:8]}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                downloaded += 1
            files.append({"path": str(rel), "git_blob_sha1": item["sha"], "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)})
    action = "verified-existing" if downloaded == 0 else ("downloaded" if downloaded == len(files) else "updated")
    return action, files


# ---------------------------------------------------------------------------------------------


def fetch_source(source: DataSource, settings: Settings, *, force: bool = False, opener: Opener | None = None) -> FetchRecord:
    """Ensure ``source`` is present under ``data/raw`` and verified; record provenance."""
    opener = opener or _default_opener
    if source.kind == "file":
        action = _ensure_pinned_file(source, settings, force, opener)
        target = destination_path(source, settings)
        record = _record(source, settings, target, action, target.stat().st_size)
    elif source.kind == "zip":
        action = _ensure_pinned_file(source, settings, force, opener)
        target = destination_path(source, settings)
        extracted = _extract_members(source, settings)
        record = _record(source, settings, target, action, target.stat().st_size, {"extracted": extracted})
    elif source.kind == "github_dirs":
        action, files = _fetch_github_dirs(source, settings, force, opener)
        files_manifest = settings.data_dir / "metadata" / f"{source.id}_files.json"
        files_manifest.parent.mkdir(parents=True, exist_ok=True)
        files_manifest.write_text(json.dumps({"repo": source.repo, "commit": source.commit, "files": files}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        details = {"repo": source.repo, "commit": source.commit, "paths": list(source.paths), "file_count": len(files), "files_manifest": settings.display_path(files_manifest)}
        record = _record(source, settings, destination_path(source, settings), action, sum(f["size_bytes"] for f in files), details)
    else:
        raise ValueError(f"{source.id}: unknown source kind {source.kind!r}")
    _write_manifest(settings, record)
    log.info("%s: %s (%s)", source.id, record.action, record.path)
    return record
