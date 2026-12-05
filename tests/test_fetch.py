"""Downloader: checksum enforcement and provenance manifest. Uses a fake opener, so there is no network access."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import replace

import pytest

from backend.data_pipeline.fetch import destination_path, fetch_source, manifest_path
from backend.data_pipeline.sources import SOURCES, get_source
from backend.errors import DataIntegrityError
from backend.settings import Settings

PAYLOAD = b"pretend AME table\n"


def _source():
    return replace(SOURCES["ame2020"], sha256=hashlib.sha256(PAYLOAD).hexdigest(), size_bytes=len(PAYLOAD))


def _opener(payload: bytes, calls: list[str]):
    def open_(url: str):
        calls.append(url)
        return io.BytesIO(payload)

    return open_


def test_registry_pins_a_sha256() -> None:
    source = get_source("ame2020")
    assert len(source.sha256) == 64 and int(source.sha256, 16) >= 0
    with pytest.raises(KeyError, match="Known sources"):
        get_source("nope")


def test_download_writes_file_and_manifest(isolated_settings: Settings) -> None:
    calls: list[str] = []
    record = fetch_source(_source(), isolated_settings, opener=_opener(PAYLOAD, calls))
    assert record.action == "downloaded" and calls == [SOURCES["ame2020"].url]
    assert destination_path(_source(), isolated_settings).read_bytes() == PAYLOAD
    manifest = json.loads(manifest_path(isolated_settings).read_text(encoding="utf-8"))
    assert manifest["sources"][0]["sha256"] == _source().sha256


def test_checksum_mismatch_is_rejected_and_nothing_is_saved(isolated_settings: Settings) -> None:
    with pytest.raises(DataIntegrityError, match="not saved"):
        fetch_source(_source(), isolated_settings, opener=_opener(b"tampered\n", []))
    target = destination_path(_source(), isolated_settings)
    assert not target.exists()
    assert list(target.parent.glob("*.part")) == []


def test_verified_existing_file_is_not_downloaded_again(isolated_settings: Settings) -> None:
    fetch_source(_source(), isolated_settings, opener=_opener(PAYLOAD, []))
    calls: list[str] = []
    record = fetch_source(_source(), isolated_settings, opener=_opener(PAYLOAD, calls))
    assert record.action == "verified-existing" and calls == []


def test_corrupted_existing_file_is_reported(isolated_settings: Settings) -> None:
    target = destination_path(_source(), isolated_settings)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"edited by hand\n")
    with pytest.raises(DataIntegrityError, match="--force"):
        fetch_source(_source(), isolated_settings, opener=_opener(PAYLOAD, []))


# --- zip archives ---------------------------------------------------------------------------


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _zip_source(payload: bytes, extract: tuple[str, ...]):
    return replace(
        SOURCES["endf_b8_deuterons"], sha256=hashlib.sha256(payload).hexdigest(), size_bytes=len(payload), extract=extract, extract_to="endf/test"
    )


def test_zip_source_extracts_only_listed_members(isolated_settings: Settings) -> None:
    payload = _zip_bytes({"lib/a.endf": b"AAA", "lib/b.endf": b"BBB", "lib/readme.txt": b"r"})
    record = fetch_source(_zip_source(payload, ("lib/a.endf",)), isolated_settings, opener=_opener(payload, []))
    out = isolated_settings.data_dir / "raw" / "endf" / "test"
    assert (out / "a.endf").read_bytes() == b"AAA"
    assert not (out / "b.endf").exists()
    assert record.details["extracted"][0]["sha256"] == hashlib.sha256(b"AAA").hexdigest()


def test_zip_source_missing_member_is_an_integrity_error(isolated_settings: Settings) -> None:
    payload = _zip_bytes({"lib/a.endf": b"AAA"})
    with pytest.raises(DataIntegrityError, match="no member"):
        fetch_source(_zip_source(payload, ("lib/missing.endf",)), isolated_settings, opener=_opener(payload, []))


# --- GitHub directories at a pinned commit --------------------------------------------------


def _github_source():
    return replace(SOURCES["exfortables"], paths=("d/H-3/d-n/xs",), commit="c" * 40)


def _github_opener(files: dict[str, bytes], calls: list[str], tamper: str | None = None, listing_path_override: str | None = None):
    from backend.data_pipeline.fetch import git_blob_sha1

    def open_(url: str):
        calls.append(url)
        if url.startswith("https://api.github.com/"):
            listing = [
                {"type": "file", "path": listing_path_override or path, "name": path.rsplit("/", 1)[-1], "sha": git_blob_sha1(data)}
                for path, data in files.items()
            ]
            return io.BytesIO(json.dumps(listing).encode())
        path = url.split("/" + "c" * 40 + "/", 1)[1].replace("%20", " ")
        data = files[path]
        return io.BytesIO(b"tampered" if path == tamper else data)

    return open_


FILES = {"d/H-3/d-n/xs/A Author-C0001-002-0-1950.txt": b"table one\n", "d/H-3/d-n/xs/B-C0002-002-0-1960.txt": b"table two\n"}


def test_github_dirs_download_verify_and_manifest(isolated_settings: Settings) -> None:
    calls: list[str] = []
    record = fetch_source(_github_source(), isolated_settings, opener=_github_opener(FILES, calls))
    root = isolated_settings.data_dir / "raw" / "exfortables_py"
    assert (root / "d/H-3/d-n/xs/A Author-C0001-002-0-1950.txt").read_bytes() == b"table one\n"
    assert record.action == "downloaded" and record.details["file_count"] == 2
    assert any("%20" in c for c in calls)  # file names with spaces are URL-encoded
    files_manifest = json.loads((isolated_settings.data_dir / "metadata" / "exfortables_files.json").read_text(encoding="utf-8"))
    assert files_manifest["commit"] == "c" * 40 and len(files_manifest["files"]) == 2


def test_github_dirs_second_run_downloads_nothing(isolated_settings: Settings) -> None:
    fetch_source(_github_source(), isolated_settings, opener=_github_opener(FILES, []))
    calls: list[str] = []
    record = fetch_source(_github_source(), isolated_settings, opener=_github_opener(FILES, calls))
    assert record.action == "verified-existing"
    assert all(c.startswith("https://api.github.com/") for c in calls)


def test_github_dirs_reject_tampered_content_and_odd_paths(isolated_settings: Settings) -> None:
    with pytest.raises(DataIntegrityError, match="git blob"):
        fetch_source(_github_source(), isolated_settings, opener=_github_opener(FILES, [], tamper="d/H-3/d-n/xs/B-C0002-002-0-1960.txt"))
    with pytest.raises(DataIntegrityError, match="unexpected path"):
        fetch_source(_github_source(), isolated_settings, opener=_github_opener(FILES, [], listing_path_override="d/H-3/d-n/xs/../../../evil.txt"))
