"""Nuclides and the AME2020-backed nuclide table.

Masses are AME2020 *atomic* masses (neutral atom). Nuclear masses subtract Z electron masses and
add back the total electron binding energy (see :func:`constants.electron_binding_energy_mev`).
No mass is ever invented: a nuclide that is missing from AME2020 raises
:class:`NuclideNotFoundError`. AME2020 values marked ``#`` (estimated from systematics, not
measured) are kept, but always carry ``estimated=True`` so that results built on them can say so.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from backend.data_pipeline.ame import AmeRecord, parse_ame2020
from backend.data_pipeline.sources import SOURCES
from backend.errors import NuclideNotFoundError, UnsupportedCalculationError
from backend.physics.constants import ELECTRON_MASS_MEV, U_TO_MEV, electron_binding_energy_mev

MASS_SOURCE = "AME2020"
MASS_SOURCE_URL = SOURCES["ame2020"].url

# IUPAC element symbols and names, indexed by Z (index 0 is the free neutron, as in AME2020).
# These are nomenclature, not measured data. tests/test_physics_nuclides.py checks every symbol
# against the AME2020 file.
ELEMENT_SYMBOLS: tuple[str, ...] = (
    "n", "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn",
    "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr",
    "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
)  # fmt: skip

ELEMENT_NAMES: tuple[str, ...] = (
    "neutron", "Hydrogen", "Helium", "Lithium", "Beryllium", "Boron", "Carbon", "Nitrogen", "Oxygen",
    "Fluorine", "Neon", "Sodium", "Magnesium", "Aluminium", "Silicon", "Phosphorus", "Sulfur", "Chlorine",
    "Argon", "Potassium", "Calcium", "Scandium", "Titanium", "Vanadium", "Chromium", "Manganese", "Iron",
    "Cobalt", "Nickel", "Copper", "Zinc", "Gallium", "Germanium", "Arsenic", "Selenium", "Bromine", "Krypton",
    "Rubidium", "Strontium", "Yttrium", "Zirconium", "Niobium", "Molybdenum", "Technetium", "Ruthenium",
    "Rhodium", "Palladium", "Silver", "Cadmium", "Indium", "Tin", "Antimony", "Tellurium", "Iodine", "Xenon",
    "Caesium", "Barium", "Lanthanum", "Cerium", "Praseodymium", "Neodymium", "Promethium", "Samarium",
    "Europium", "Gadolinium", "Terbium", "Dysprosium", "Holmium", "Erbium", "Thulium", "Ytterbium",
    "Lutetium", "Hafnium", "Tantalum", "Tungsten", "Rhenium", "Osmium", "Iridium", "Platinum", "Gold",
    "Mercury", "Thallium", "Lead", "Bismuth", "Polonium", "Astatine", "Radon", "Francium", "Radium",
    "Actinium", "Thorium", "Protactinium", "Uranium", "Neptunium", "Plutonium", "Americium", "Curium",
    "Berkelium", "Californium", "Einsteinium", "Fermium", "Mendelevium", "Nobelium", "Lawrencium",
    "Rutherfordium", "Dubnium", "Seaborgium", "Bohrium", "Hassium", "Meitnerium", "Darmstadtium",
    "Roentgenium", "Copernicium", "Nihonium", "Flerovium", "Moscovium", "Livermorium", "Tennessine",
    "Oganesson",
)  # fmt: skip

# Case-insensitive lookup of element symbols. Index 0 ("n", the neutron) is excluded so that
# it cannot collide with nitrogen ("N").
_SYMBOL_TO_Z = {s.lower(): z for z, s in enumerate(ELEMENT_SYMBOLS) if z > 0}
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_LABEL_PATTERNS = (
    re.compile(r"^(?P<sym>[A-Za-z]{1,2})-?(?P<A>\d{1,3})$"),  # He-4, He4, he4
    re.compile(r"^(?P<A>\d{1,3})-?(?P<sym>[A-Za-z]{1,2})$"),  # 4He, 4-He
)


def superscript(number: int) -> str:
    return str(number).translate(_SUPERSCRIPT)


def parse_nuclide_label(label: str) -> tuple[int, int]:
    """Parse 'He-4', 'He4', '4He' or 'n' into (Z, A). Raises ValueError for anything else."""
    text = label.strip()
    if text.lower() in {"n", "n-1", "1n"}:
        return 0, 1
    for pattern in _LABEL_PATTERNS:
        match = pattern.match(text)
        if match:
            if match.group("sym") == "n":
                break  # lowercase "n" is the neutron: "n-2", "2n" etc. are not nuclides ("N-14" is nitrogen)
            symbol = match.group("sym").lower()
            if symbol not in _SYMBOL_TO_Z:
                raise ValueError(f"Unknown element symbol {match.group('sym')!r} in {label!r}")
            Z, A = _SYMBOL_TO_Z[symbol], int(match.group("A"))
            if A < Z or A < 1:
                raise ValueError(f"{label!r}: mass number A={A} is smaller than the atomic number Z={Z}")
            return Z, A
    raise ValueError(f"Cannot parse nuclide label {label!r}; use forms like 'He-4', '4He' or 'n'")


@dataclass(frozen=True)
class Nuclide:
    Z: int
    A: int
    symbol: str
    atomic_mass_u: float
    atomic_mass_unc_u: float
    mass_excess_keV: float
    mass_excess_unc_keV: float
    ame_binding_energy_per_nucleon_keV: float | None
    estimated: bool
    ame_origin: str = ""

    @property
    def N(self) -> int:
        return self.A - self.Z

    @property
    def element_name(self) -> str:
        return ELEMENT_NAMES[self.Z] if self.Z < len(ELEMENT_NAMES) else self.symbol

    @property
    def label(self) -> str:
        return "n" if self.Z == 0 and self.A == 1 else f"{self.symbol}-{self.A}"

    @property
    def notation(self) -> str:
        """Isotope notation with a superscript mass number, e.g. '⁴He'. The free neutron is 'n'."""
        return "n" if self.Z == 0 and self.A == 1 else f"{superscript(self.A)}{self.symbol}"

    @property
    def atomic_mass_mev(self) -> float:
        return self.atomic_mass_u * U_TO_MEV

    @property
    def atomic_mass_unc_mev(self) -> float:
        return self.atomic_mass_unc_u * U_TO_MEV

    @property
    def nuclear_mass_mev(self) -> float:
        """Bare-nucleus rest energy: atomic mass − Z·mₑ + B_e(Z)."""
        return self.atomic_mass_mev - self.Z * ELECTRON_MASS_MEV + electron_binding_energy_mev(self.Z)

    @property
    def data_quality(self) -> str:
        return "estimated from systematics (AME2020 '#')" if self.estimated else "experimental (AME2020)"

    def composition(self) -> dict[str, int]:
        return {"protons": self.Z, "neutrons": self.N, "nucleons": self.A}

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "notation": self.notation,
            "element_name": self.element_name,
            "symbol": self.symbol,
            "Z": self.Z,
            "A": self.A,
            "N": self.N,
            "composition": self.composition(),
            "atomic_mass_u": self.atomic_mass_u,
            "atomic_mass_uncertainty_u": self.atomic_mass_unc_u,
            "mass_excess_keV": self.mass_excess_keV,
            "mass_excess_uncertainty_keV": self.mass_excess_unc_keV,
            "estimated": self.estimated,
            "data_quality": self.data_quality,
            "mass_source": MASS_SOURCE,
            "reference_url": MASS_SOURCE_URL,
        }

    @classmethod
    def from_record(cls, record: AmeRecord) -> Nuclide:
        return cls(
            Z=record.Z,
            A=record.A,
            symbol=record.symbol,
            atomic_mass_u=record.atomic_mass_u,
            atomic_mass_unc_u=record.atomic_mass_unc_u,
            mass_excess_keV=record.mass_excess_keV,
            mass_excess_unc_keV=record.mass_excess_unc_keV,
            ame_binding_energy_per_nucleon_keV=record.binding_energy_per_nucleon_keV,
            estimated=record.estimated,
            ame_origin=record.origin,
        )


class NuclideTable:
    """Read-only lookup of AME2020 nuclides by (Z, A) or by label."""

    def __init__(self, nuclides: Iterable[Nuclide]):
        self._by_key: dict[tuple[int, int], Nuclide] = {(n.Z, n.A): n for n in nuclides}
        if not self._by_key:
            raise UnsupportedCalculationError("A nuclide table needs at least one nuclide")

    @classmethod
    def from_file(cls, path: Path) -> NuclideTable:
        return cls(Nuclide.from_record(r) for r in parse_ame2020(path))

    def __len__(self) -> int:
        return len(self._by_key)

    def __iter__(self) -> Iterator[Nuclide]:
        return iter(sorted(self._by_key.values(), key=lambda n: (n.Z, n.A)))

    def has(self, Z: int, A: int) -> bool:
        return (Z, A) in self._by_key

    def get(self, Z: int, A: int) -> Nuclide:
        try:
            return self._by_key[(Z, A)]
        except KeyError:
            symbol = ELEMENT_SYMBOLS[Z] if 0 <= Z < len(ELEMENT_SYMBOLS) else f"Z={Z}"
            raise NuclideNotFoundError(
                f"No AME2020 mass for {symbol}-{A} (Z={Z}, A={A}). It is not in the mass evaluation, "
                "so no calculation that needs its mass can be made."
            ) from None

    def lookup(self, label: str) -> Nuclide:
        Z, A = parse_nuclide_label(label)
        return self.get(Z, A)

    def isotopes(self, Z: int) -> list[Nuclide]:
        return [n for n in self if n.Z == Z]

    def elements(self) -> list[dict]:
        """One entry per element present in the table, with how many isotopes have masses."""
        counts: dict[int, int] = {}
        for n in self._by_key.values():
            counts[n.Z] = counts.get(n.Z, 0) + 1
        return [
            {"Z": z, "symbol": ELEMENT_SYMBOLS[z], "name": ELEMENT_NAMES[z], "isotopes_with_mass": counts[z]}
            for z in sorted(counts)
        ]


@lru_cache(maxsize=4)
def load_nuclide_table(path: str) -> NuclideTable:
    """Parse and cache the AME2020 table at ``path`` (a string so it can be cached)."""
    return NuclideTable.from_file(Path(path))
