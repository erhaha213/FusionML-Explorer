"""Parser for IAEA-NDS ``exfortables_py`` cross-section tables.

Each file holds one EXFOR data set (entry-subentry-pointer): a ``#`` header with EXFOR provenance,
then four columns ``x dx y dy``. The column header line gives the energy frame (``E_in_lab`` or
``E_in_cm``, always in MeV) and the data unit (``B``, ``B*EV``, ...). Missing values appear as
``NAN``.

The EXFOR reaction code (e.g. ``(1-H-2(D,N)2-HE-3,,SIG,,SFC)``) is split into its subfields:

- SF6 is the quantity (``SIG``, cross-section).
- SF8 is a modifier (``SFC`` astrophysical S-factor, ``AV`` average, ``MXW`` Maxwellian average, ...).
- SF9 is the data type (blank for experimental; ``EVAL``, ``DERIV``, ``CALC`` otherwise).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.errors import DataIntegrityError

_COLUMN_HEADER = re.compile(r"^#\s+E_in_(?P<frame>lab|cm)\(MeV\)\s+dE_in_(?P=frame)\(MeV\)\s+data\((?P<unit>[^)]+)\)\s+ddata\((?P=unit)\)\s*$")
_KEY_VALUE = re.compile(r"^#\s+(?P<key>[A-Za-z][A-Za-z -]*?):\s*(?P<value>.*?)\s*$")
_SECTIONS = {"Header", "Target", "Reaction", "Residual", "EXFOR BIB"}


@dataclass(frozen=True)
class ReactionCode:
    raw: str
    process: str  # e.g. "D,N"
    target: str  # e.g. "1-H-3"
    residual: str  # e.g. "2-HE-4"
    sf5: str
    sf6: str
    sf7: str
    sf8: str
    sf9: str

    @classmethod
    def parse(cls, text: str) -> ReactionCode:
        match = re.search(r"\((?P<target>[^()]+)\((?P<process>[^()]+)\)(?P<rest>[^()]*)\)", text)
        if not match:
            raise DataIntegrityError(f"Cannot parse EXFOR reaction code {text!r}")
        fields = match.group("rest").split(",")
        fields += [""] * (6 - len(fields))
        residual, sf5, sf6, sf7, sf8, sf9 = (f.strip() for f in fields[:6])
        return cls(match.group(0), match.group("process").strip(), match.group("target").strip(), residual, sf5, sf6, sf7, sf8, sf9)


@dataclass(frozen=True)
class ExforTable:
    path: Path
    entry_id: str  # "C0041-005-0" (entry-subentry-pointer)
    reaction_code: ReactionCode
    first_author: str
    institute: str
    reference: str
    year: int | None
    facility: str
    master_url: str
    nds_url: str
    date_created: str
    target_Z: int
    target_A: int
    energy_frame: str  # "lab" or "cm"
    data_unit: str  # "B", "B*EV", ...
    rows: list[tuple[float, float, float, float]] = field(repr=False)

    @property
    def entry(self) -> str:
        return self.entry_id.split("-")[0]

    @property
    def subentry(self) -> str:
        return "-".join(self.entry_id.split("-")[:2])


def _float(token: str) -> float:
    try:
        return float(token)
    except ValueError:
        raise DataIntegrityError(f"Not a number: {token!r}") from None


def parse_exfor_table(path: Path) -> ExforTable:
    lines = path.read_text(encoding="utf-8").splitlines()
    meta: dict[tuple[str, str], str] = {}
    section = ""
    frame = unit = None
    rows: list[tuple[float, float, float, float]] = []
    for line in lines:
        if not line.strip():
            continue
        if line.startswith("#"):
            column = _COLUMN_HEADER.match(line)
            if column:
                frame, unit = column.group("frame"), column.group("unit")
                continue
            kv = _KEY_VALUE.match(line)
            if kv:
                key, value = kv.group("key").strip(), kv.group("value")
                if key in _SECTIONS and not value:
                    section = key
                else:
                    meta[(section, key)] = value
            continue
        if frame is None:
            raise DataIntegrityError(f"{path.name}: data row before the column header")
        parts = line.split()
        if len(parts) != 4:
            raise DataIntegrityError(f"{path.name}: expected 4 columns, got {len(parts)}: {line!r}")
        rows.append(tuple(_float(p) for p in parts))  # type: ignore[arg-type]

    if frame is None or unit is None:
        raise DataIntegrityError(f"{path.name}: column header (E_in_lab/E_in_cm ... data(unit)) not found")

    def get(section_name: str, key: str) -> str:
        try:
            return meta[(section_name, key)]
        except KeyError:
            raise DataIntegrityError(f"{path.name}: header field {section_name}/{key} missing") from None

    entry_id = get("EXFOR BIB", "Entry id").split()[0]
    year_text = get("EXFOR BIB", "Year").strip()
    return ExforTable(
        path=path,
        entry_id=entry_id,
        reaction_code=ReactionCode.parse(get("EXFOR BIB", "Reaction code")),
        first_author=get("EXFOR BIB", "First author").strip(),
        institute=get("EXFOR BIB", "Institute").strip(),
        reference=get("EXFOR BIB", "Reference").strip(),
        year=int(year_text) if year_text.isdigit() else None,
        facility=get("EXFOR BIB", "Facility").strip(),
        master_url=get("EXFOR BIB", "Master file").strip(),
        nds_url=get("EXFOR BIB", "nds").strip(),
        date_created=get("Header", "Date created").strip(),
        target_Z=int(get("Target", "Z")),
        target_A=int(get("Target", "A")),
        energy_frame=frame,
        data_unit=unit,
        rows=rows,
    )


def is_finite_row(row: tuple[float, float, float, float]) -> bool:
    return math.isfinite(row[0]) and math.isfinite(row[2])
