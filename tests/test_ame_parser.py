"""AME2020 parser: values, estimated flags and refusal of malformed or missing files."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.data_pipeline import ame as AME
from backend.data_pipeline.ame import parse_ame2020
from backend.errors import DataIntegrityError, DataUnavailableError
from tests.conftest import AME_FIXTURE, FULL_AME


def test_fixture_parses_all_rows() -> None:
    records = parse_ame2020(AME_FIXTURE)
    assert len(records) == 51
    assert all(r.A <= 12 for r in records)
    assert all(r.N + r.Z == r.A for r in records)


def test_neutron_row_matches_file() -> None:
    neutron = next(r for r in parse_ame2020(AME_FIXTURE) if (r.Z, r.A) == (0, 1))
    assert neutron.symbol == "n"
    assert neutron.atomic_mass_u == pytest.approx(1.00866491590, abs=1e-12)
    assert neutron.atomic_mass_unc_u == pytest.approx(0.47e-9, abs=1e-12)
    assert neutron.mass_excess_keV == pytest.approx(8071.31806, abs=1e-6)
    assert neutron.estimated is False


def test_estimated_rows_are_parsed_and_flagged() -> None:
    # Regression: rows with '#' values are shorter than measured rows and were once skipped.
    be5 = next(r for r in parse_ame2020(AME_FIXTURE) if (r.Z, r.A) == (4, 5))
    assert be5.estimated is True
    assert be5.atomic_mass_u == pytest.approx(5.039870, abs=1e-9)
    assert be5.atomic_mass_unc_u == pytest.approx(2150e-6, abs=1e-12)


def test_full_table_counts() -> None:
    if not FULL_AME.is_file():
        pytest.skip("full AME2020 table not fetched")
    records = parse_ame2020(FULL_AME)
    assert len(records) == 3558
    assert sum(r.estimated for r in records) == 1008
    assert max(r.Z for r in records) == 118


def test_missing_file_is_reported_as_unavailable(tmp_path: Path) -> None:
    with pytest.raises(DataUnavailableError, match="fetch_data.py ame2020"):
        parse_ame2020(tmp_path / "absent.txt")


def test_wrong_format_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "other.txt"
    bad.write_text(AME_FIXTURE.read_text(encoding="ascii").replace("a1,i3,i5", "a1,i4,i5"), encoding="ascii")
    with pytest.raises(DataIntegrityError, match="AME2020"):
        parse_ame2020(bad)


def test_duplicate_rows_are_refused(tmp_path: Path) -> None:
    lines = AME_FIXTURE.read_text(encoding="ascii").splitlines()
    dup = tmp_path / "dup.txt"
    dup.write_text("\n".join(lines + [lines[-1]]) + "\n", encoding="ascii")
    with pytest.raises(DataIntegrityError, match="twice"):
        parse_ame2020(dup)


# --- Stage 11: corrupt rows and blocks ---------------------------------------------------------


def _with_row(tmp_path: Path, edit) -> Path:
    """Copy the fixture, applying `edit` to the tritium row (Z=1, A=3)."""
    lines = AME_FIXTURE.read_text(encoding="ascii").splitlines()
    i = next(k for k, line in enumerate(lines) if line[AME._Z].strip() == "1" and line[AME._A].strip() == "3")
    lines[i] = edit(lines[i].ljust(AME._RECORD_WIDTH))
    path = tmp_path / "edited.txt"
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _put(line: str, field: slice, text: str) -> str:
    width = field.stop - field.start
    return line[: field.start] + text.rjust(width) + line[field.stop :]


def test_row_without_atomic_mass_is_refused(tmp_path: Path) -> None:
    path = _with_row(tmp_path, lambda line: _put(line, AME._ATOMIC_MASS_MICRO, "*"))
    with pytest.raises(DataIntegrityError, match="Z=1, A=3 has no atomic mass"):
        parse_ame2020(path)


def test_row_with_inconsistent_nucleon_numbers_is_refused(tmp_path: Path) -> None:
    path = _with_row(tmp_path, lambda line: _put(line, AME._N, "5"))
    with pytest.raises(DataIntegrityError, match=r"N\+Z != A"):
        parse_ame2020(path)


def test_file_without_data_rows_or_data_header_is_refused(tmp_path: Path) -> None:
    lines = AME_FIXTURE.read_text(encoding="ascii").splitlines()
    marker = next(k for k, line in enumerate(lines) if AME._UNITS_MARKER in line)
    header_only = tmp_path / "header_only.txt"
    header_only.write_text("\n".join(lines[: marker + 1]) + "\n", encoding="ascii")
    with pytest.raises(DataIntegrityError, match="no nuclide rows"):
        parse_ame2020(header_only)
    no_marker = tmp_path / "no_marker.txt"
    no_marker.write_text("\n".join(line for line in lines if AME._UNITS_MARKER not in line) + "\n", encoding="ascii")
    with pytest.raises(DataIntegrityError, match="data block header"):
        parse_ame2020(no_marker)
