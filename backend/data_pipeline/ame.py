"""Parser for the AME2020 atomic mass table (``mass_1.mas20.txt``).

The file is fixed-width. Its header states the Fortran format::

    a1,i3,i5,i5,i5,1x,a3,a4,1x,f14.6,f12.6,f13.5,1x,f10.5,1x,a2,f13.5,f11.5,1x,i3,1x,f13.6,f12.6
    cc NZ  N  Z  A    el  o     mass  unc binding unc      B  beta  unc    atomic_mass   unc

Conventions in the file:

- ``#`` in place of the decimal point marks an *estimated* (non-experimental) value.
- ``*`` marks a quantity that cannot be calculated.

The parser refuses files whose header does not state this exact format, so that a changed
layout cannot be misread silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.errors import DataIntegrityError, DataUnavailableError

EXPECTED_FORMAT = (
    "a1,i3,i5,i5,i5,1x,a3,a4,1x,f14.6,f12.6,f13.5,1x,f10.5,1x,a2,f13.5,f11.5,1x,i3,1x,f13.6,f12.6"
)
_UNITS_MARKER = "(micro-u)"  # last header line before the data block

# Column slices derived from EXPECTED_FORMAT (0-based, end-exclusive).
_N, _Z, _A = slice(4, 9), slice(9, 14), slice(14, 19)
_EL, _ORIGIN = slice(20, 23), slice(23, 27)
_MASS_EXCESS, _MASS_EXCESS_UNC = slice(28, 42), slice(42, 54)
_BINDING_PER_A, _BINDING_PER_A_UNC = slice(54, 67), slice(68, 78)
_ATOMIC_MASS_INT, _ATOMIC_MASS_MICRO, _ATOMIC_MASS_UNC = slice(106, 109), slice(110, 123), slice(123, 135)


@dataclass(frozen=True)
class AmeRecord:
    """One row of AME2020. Masses are *atomic* masses (neutral atom, including electrons)."""

    Z: int
    N: int
    A: int
    symbol: str
    origin: str  # AME origin/comment flag, e.g. "x", "-a"
    atomic_mass_u: float
    atomic_mass_unc_u: float
    mass_excess_keV: float
    mass_excess_unc_keV: float
    binding_energy_per_nucleon_keV: float | None  # None where AME gives no value
    binding_energy_per_nucleon_unc_keV: float | None
    estimated: bool  # True if AME marks the mass as estimated from systematics ('#')


def _number(field: str) -> tuple[float | None, bool]:
    """Parse an AME numeric field. Returns (value, estimated_flag); value is None for '*' or blank."""
    text = field.strip()
    if not text or text == "*":
        return None, False
    estimated = "#" in text
    return float(text.replace("#", ".")), estimated


_RECORD_WIDTH = 135  # sum of the field widths in EXPECTED_FORMAT


def _parse_line(line: str) -> AmeRecord | None:
    if len(line) < _ATOMIC_MASS_MICRO.start:
        return None
    # Rows with estimated ('#') values are written without fractional digits, so they end before
    # column 135. Pad them so that the fixed-width slices stay valid.
    line = line.ljust(_RECORD_WIDTH)
    try:
        N, Z, A = int(line[_N]), int(line[_Z]), int(line[_A])
    except ValueError:
        return None  # header or separator line
    mass_micro, est_mass = _number(line[_ATOMIC_MASS_MICRO])
    mass_unc_micro, est_mass_unc = _number(line[_ATOMIC_MASS_UNC])
    excess, est_excess = _number(line[_MASS_EXCESS])
    excess_unc, _ = _number(line[_MASS_EXCESS_UNC])
    bea, _ = _number(line[_BINDING_PER_A])
    bea_unc, _ = _number(line[_BINDING_PER_A_UNC])
    if mass_micro is None or mass_unc_micro is None or excess is None or excess_unc is None:
        raise DataIntegrityError(f"AME2020 row for Z={Z}, A={A} has no atomic mass: {line.rstrip()!r}")
    if N + Z != A:
        raise DataIntegrityError(f"AME2020 row has N+Z != A (N={N}, Z={Z}, A={A})")
    return AmeRecord(
        Z=Z,
        N=N,
        A=A,
        symbol=line[_EL].strip(),
        origin=line[_ORIGIN].strip(),
        atomic_mass_u=int(line[_ATOMIC_MASS_INT]) + mass_micro * 1e-6,
        atomic_mass_unc_u=mass_unc_micro * 1e-6,
        mass_excess_keV=excess,
        mass_excess_unc_keV=excess_unc,
        binding_energy_per_nucleon_keV=bea,
        binding_energy_per_nucleon_unc_keV=bea_unc,
        estimated=est_mass or est_mass_unc or est_excess,
    )


def parse_ame2020(path: Path) -> list[AmeRecord]:
    """Parse ``mass_1.mas20.txt``. Raises if the file is missing, has another format, or is empty."""
    if not path.is_file():
        raise DataUnavailableError(
            f"AME2020 mass table not found at {path}. Download it with: python scripts/fetch_data.py ame2020"
        )
    lines = path.read_text(encoding="ascii").splitlines()
    header = "\n".join(lines[:60])
    if EXPECTED_FORMAT not in header.replace(" ", "") or "Ame2020" not in header:
        raise DataIntegrityError(f"{path} does not look like an AME2020 mass_1.mas20 file (format line not found)")
    try:
        start = next(i for i, line in enumerate(lines) if _UNITS_MARKER in line) + 1
    except StopIteration:
        raise DataIntegrityError(f"{path}: data block header '{_UNITS_MARKER}' not found") from None

    records: list[AmeRecord] = []
    seen: set[tuple[int, int]] = set()
    for line in lines[start:]:
        record = _parse_line(line)
        if record is None:
            continue
        key = (record.Z, record.A)
        if key in seen:
            raise DataIntegrityError(f"AME2020 lists Z={record.Z}, A={record.A} twice")
        seen.add(key)
        records.append(record)
    if not records:
        raise DataIntegrityError(f"{path}: no nuclide rows parsed")
    return records
