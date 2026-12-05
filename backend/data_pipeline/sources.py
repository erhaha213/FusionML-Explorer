"""Registry of external data sources with pinned versions and integrity checks.

Each entry says where data come from, where they are stored under ``data/raw/``, and how their
integrity is verified. A download that fails verification is rejected instead of silently
replacing the pinned version.

Kinds of source:

- ``file``: a single file with a pinned SHA-256.
- ``zip``: an archive with a pinned SHA-256; only the listed members are extracted.
- ``github_dirs``: files from given directories of a GitHub repository at a pinned commit. Each
  file is verified against the git blob SHA-1 that GitHub reports for that commit.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DataSource:
    id: str
    title: str
    url: str
    destination: str  # relative to <data_dir>/raw
    version: str
    data_type: str  # "mass evaluation", "experimental", "evaluated"
    license: str
    citation: str  # short form; full APA entries are in docs/REFERENCES.md
    retrieved_note: str
    kind: str = "file"
    sha256: str | None = None
    size_bytes: int | None = None
    extract: tuple[str, ...] = ()  # zip: archive members to extract
    extract_to: str | None = None  # zip: directory (relative to data/raw) for the extracted members
    repo: str | None = None  # github_dirs: "owner/name"
    commit: str | None = None  # github_dirs: full commit hash
    paths: tuple[str, ...] = ()  # github_dirs: repository directories to fetch


EXFORTABLES_COMMIT = "f9c2d73f780b576cf1276b8e4018fddd1430fee8"

SOURCES: dict[str, DataSource] = {
    "ame2020": DataSource(
        id="ame2020",
        title="AME2020 atomic mass table (mass_1.mas20.txt)",
        url="https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt",
        destination="ame2020/mass_1.mas20.txt",
        kind="file",
        sha256="e8599c6d7f724fac91934e59f1b9de8fb8f63e820f4b39456b790665ed2a3307",
        size_bytes=472_648,
        version="AME2020 (file dated 3 Mar 2021)",
        data_type="mass evaluation",
        license="Public; cite Huang et al. (2021) and Wang et al. (2021)",
        citation="Wang, Huang, Kondev, Audi & Naimi (2021), Chinese Physics C 45, 030003",
        retrieved_note="Checksum pinned from the copy downloaded on 2026-11-30.",
    ),
    "endf_b8_deuterons": DataSource(
        id="endf_b8_deuterons",
        title="ENDF/B-VIII.0 incident-deuteron sublibrary",
        url="https://www.nndc.bnl.gov/endf-b8.0/zips/ENDF-B-VIII.0_deuterons.zip",
        destination="endf-b-viii.0/ENDF-B-VIII.0_deuterons.zip",
        kind="zip",
        sha256="4750f3de663c6c5faa671486b4fce6a9915a84396da5233ab636a702f2c8a236",
        size_bytes=1_497_854,
        extract=(
            "ENDF-B-VIII.0_deuterons/d-001_H_002.endf",
            "ENDF-B-VIII.0_deuterons/d-001_H_003.endf",
            "ENDF-B-VIII.0_deuterons/d-002_He_003.endf",
        ),
        extract_to="endf-b-viii.0/deuterons",
        version="ENDF/B-VIII.0 (NNDC zip, Last-Modified 15 Mar 2024)",
        data_type="evaluated",
        license="U.S. DOE / NNDC public nuclear data",
        citation="Brown et al. (2018), Nuclear Data Sheets 148, 1",
        retrieved_note="Checksum pinned from the copy downloaded on 2026-11-30.",
    ),
    "exfortables": DataSource(
        id="exfortables",
        title="EXFOR experimental cross-section tables (IAEA-NDS exfortables_py)",
        url="https://github.com/IAEA-NDS/exfortables_py",
        destination="exfortables_py",
        kind="github_dirs",
        repo="IAEA-NDS/exfortables_py",
        commit=EXFORTABLES_COMMIT,
        paths=(
            "d/H-3/d-n/xs",  # ³H(d,n)⁴He
            "t/H-2/t-n/xs",  # ²H(t,n)⁴He: the same reaction in inverse kinematics
            "d/H-2/d-n/xs",  # ²H(d,n)³He
            "d/H-2/d-p/xs",  # ²H(d,p)³H
            "d/He-3/d-p/xs",  # ³He(d,p)⁴He
            "h/H-2/h-p/xs",  # ²H(³He,p)⁴He: inverse kinematics
        ),
        version=f"exfortables_py commit {EXFORTABLES_COMMIT[:8]} (tables dated 2026-09-07)",
        data_type="experimental",
        license="CC BY-SA 4.0 (IAEA Nuclear Data Section)",
        citation="IAEA-NDS exfortables_py; EXFOR: Otuka et al. (2014), Nuclear Data Sheets 120, 272",
        retrieved_note="Each file verified against the git blob SHA-1 at the pinned commit.",
    ),
}


def get_source(source_id: str) -> DataSource:
    try:
        return SOURCES[source_id]
    except KeyError:
        known = ", ".join(sorted(SOURCES))
        raise KeyError(f"Unknown data source {source_id!r}. Known sources: {known}") from None
