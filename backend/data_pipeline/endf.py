"""Minimal ENDF-6 reader for File 3 (MF3) cross sections, with the ENDF interpolation laws.

Format (ENDF-102 manual): fixed 80-column records. Columns 1–66 hold six 11-character fields,
67–70 MAT, 71–72 MF, 73–75 MT. An MF3 section is a HEAD record [ZA, AWR] followed by one TAB1
record [QM, QI, 0, LR, NR, NP], NR interpolation pairs (NBT, INT) and NP pairs (E [eV], σ [b]).

Interpolation laws INT: 1 histogram, 2 lin-lin, 3 linear in ln E, 4 ln σ linear in E,
5 log-log, 6 the charged-particle law σ = (A/E)·exp(−B/√(E−T)). INT = 6 is the Gamow form;
the ENDF/B-VIII.0 light-ion evaluations use it at low energies.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.errors import DataIntegrityError, DataUnavailableError

_EXPONENT = re.compile(r"(?<=[0-9.])([+-])(\d+)$")


def endf_float(field: str) -> float:
    """Parse an ENDF number such as '1.758930+7', '-2.2246+0', '1.0-10' or blank (= 0)."""
    text = field.strip()
    if not text:
        return 0.0
    if "e" not in text.lower():
        text = _EXPONENT.sub(r"E\1\2", text)
    try:
        return float(text)
    except ValueError:
        raise DataIntegrityError(f"Not an ENDF number: {field!r}") from None


def _fields(line: str) -> list[str]:
    return [line[11 * k : 11 * (k + 1)] for k in range(6)]


@dataclass(frozen=True)
class EndfCrossSection:
    mat: int
    mt: int
    za: float
    awr: float
    qm_eV: float
    qi_eV: float
    nbt: tuple[int, ...]
    interpolation: tuple[int, ...]
    energies_eV: np.ndarray
    sigma_b: np.ndarray

    @property
    def threshold_eV(self) -> float:
        return 0.0 if self.qi_eV >= 0 else float(self.energies_eV[0])

    def _law(self, upper_point_1based: int) -> int:
        region = int(np.searchsorted(np.asarray(self.nbt), upper_point_1based, side="left"))
        return self.interpolation[min(region, len(self.interpolation) - 1)]

    def __call__(self, energies_eV: np.ndarray | float) -> np.ndarray:
        """σ(E) in barns using the evaluation's own interpolation laws; NaN outside the tabulated range."""
        E = np.atleast_1d(np.asarray(energies_eV, dtype=float))
        x, y = self.energies_eV, self.sigma_b
        out = np.full(E.shape, np.nan)
        inside = (E >= x[0]) & (E <= x[-1])
        idx = np.clip(np.searchsorted(x, E, side="right") - 1, 0, len(x) - 2)
        for k in np.nonzero(inside)[0]:
            j = idx[k]
            out[k] = self._interpolate(E[k], x[j], x[j + 1], y[j], y[j + 1], self._law(j + 2))
        return out

    def _interpolate(self, e: float, x1: float, x2: float, y1: float, y2: float, law: int) -> float:
        if e == x1:
            return y1
        if e == x2:
            return y2
        positive = y1 > 0 and y2 > 0
        if law == 1:
            return y1
        if law == 3 and x1 > 0:
            return y1 + (y2 - y1) * math.log(e / x1) / math.log(x2 / x1)
        if law == 4 and positive:
            return y1 * math.exp(math.log(y2 / y1) * (e - x1) / (x2 - x1))
        if law == 5 and positive and x1 > 0:
            return y1 * math.exp(math.log(y2 / y1) * math.log(e / x1) / math.log(x2 / x1))
        if law == 6 and positive:
            t = self.threshold_eV
            s1, s2, s = (x1 - t) ** -0.5, (x2 - t) ** -0.5, (e - t) ** -0.5
            b = math.log((x2 * y2) / (x1 * y1)) / (s1 - s2)
            a = x1 * y1 * math.exp(b * s1)
            return a / e * math.exp(-b * s)
        # INT = 2, or a log law that is undefined at a zero point: fall back to lin-lin.
        return y1 + (y2 - y1) * (e - x1) / (x2 - x1)


@dataclass(frozen=True)
class EndfFile:
    path: Path
    mat: int
    description: list[str]  # identification records from MF1/MT451 (ZSYMAM, ALAB, EDATE, AUTH, reference, library)
    sections: dict[int, EndfCrossSection]

    def mf3(self, mt: int) -> EndfCrossSection:
        try:
            return self.sections[mt]
        except KeyError:
            raise DataIntegrityError(f"{self.path.name}: no MF3/MT{mt} section (available: {sorted(self.sections)})") from None


def parse_endf_file(path: Path) -> EndfFile:
    if not path.is_file():
        raise DataUnavailableError(f"ENDF file not found: {path}. Download it with: python scripts/fetch_data.py endf_b8_deuterons")
    records: dict[tuple[int, int], list[str]] = {}
    mat = None
    for line in path.read_text(encoding="ascii").splitlines():
        if len(line) < 75:
            continue
        try:
            line_mat, mf, mt = int(line[66:70]), int(line[70:72]), int(line[72:75])
        except ValueError:
            continue
        if mf == 0 or mt == 0 or line_mat <= 0:
            continue
        mat = mat or line_mat
        records.setdefault((mf, mt), []).append(line[:66].ljust(66))

    if mat is None:
        raise DataIntegrityError(f"{path.name}: no ENDF records found")
    description = [r.strip() for r in records.get((1, 451), [])[4:7]]

    sections: dict[int, EndfCrossSection] = {}
    for (mf, mt), lines in records.items():
        if mf != 3:
            continue
        head, tab = _fields(lines[0]), _fields(lines[1])
        za, awr = endf_float(head[0]), endf_float(head[1])
        qm, qi = endf_float(tab[0]), endf_float(tab[1])
        nr, npts = int(endf_float(tab[4])), int(endf_float(tab[5]))
        n_interp_lines = math.ceil(2 * nr / 6)
        ints = [int(endf_float(f)) for line in lines[2 : 2 + n_interp_lines] for f in _fields(line)][: 2 * nr]
        # A TAB1 table of NP points fills exactly ceil(2·NP/6) lines. Count lines, not fields:
        # blank fields read as 0 in ENDF, so the padding of the last line would hide a short table.
        data_lines = lines[2 + n_interp_lines :]
        if len(data_lines) != math.ceil(2 * npts / 6):
            raise DataIntegrityError(f"{path.name} MT{mt}: expected {npts} points on {math.ceil(2 * npts / 6)} lines, found {len(data_lines)} lines")
        fields = [f for line in data_lines for f in _fields(line)]
        if any(f.strip() for f in fields[2 * npts :]):
            raise DataIntegrityError(f"{path.name} MT{mt}: values after the declared {npts} points")
        values = [endf_float(f) for f in fields[: 2 * npts]]
        energies, sigma = np.array(values[0::2]), np.array(values[1::2])
        if np.any(np.diff(energies) < 0):
            raise DataIntegrityError(f"{path.name} MT{mt}: energies are not ascending")
        sections[mt] = EndfCrossSection(mat, mt, za, awr, qm, qi, tuple(ints[0::2]), tuple(ints[1::2]), energies, sigma)
    return EndfFile(path, mat, description, sections)
