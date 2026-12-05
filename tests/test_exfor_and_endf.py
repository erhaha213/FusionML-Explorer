"""EXFOR table parser and ENDF-6 MF3 reader, including the ENDF interpolation laws."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from backend.data_pipeline.endf import endf_float, parse_endf_file
from backend.data_pipeline.exfor_tables import ReactionCode, parse_exfor_table
from backend.errors import DataIntegrityError, DataUnavailableError
from backend.settings import PROJECT_ROOT

EXFOR = Path(__file__).parent / "fixtures" / "exfor"
ENDF_DIR = PROJECT_ROOT / "data" / "raw" / "endf-b-viii.0" / "deuterons"


# --- EXFOR tables ---------------------------------------------------------------------------


def test_parse_sigma_table() -> None:
    t = parse_exfor_table(EXFOR / "H-3_d-n_He-4_A.Galonsky-C0041-005-0-1956.txt")
    assert (t.entry_id, t.entry, t.subentry) == ("C0041-005-0", "C0041", "C0041-005")
    assert t.first_author == "A.Galonsky" and t.year == 1956 and t.reference == "(J,PR,104,421,1956)"
    assert (t.target_Z, t.target_A) == (1, 3)
    assert (t.energy_frame, t.data_unit) == ("lab", "B")
    assert t.reaction_code.process == "D,N" and t.reaction_code.sf6 == "SIG" and t.reaction_code.sf8 == ""
    assert t.rows[0] == (1.53, 0.0, 0.17, 0.0) and len(t.rows) == 6
    assert t.nds_url == "https://nds.iaea.org/EXFOR/C0041"


def test_parse_sfactor_table_in_cm() -> None:
    t = parse_exfor_table(EXFOR / "H-2_d-n_He-3_A.Krauss-A0409-003-0-1987.txt")
    assert (t.energy_frame, t.data_unit, t.reaction_code.sf8) == ("cm", "B*EV", "SFC")


def test_nan_rows_are_kept_for_the_qa_step() -> None:
    t = parse_exfor_table(EXFOR / "H-2_d-n_He-3_V.M.Bystritsky-A0726-002-1-2008.txt")
    assert any(math.isnan(r[2]) for r in t.rows)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("(1-H-3(D,N)2-HE-4,,SIG)", ("D,N", "2-HE-4", "SIG", "", "")),
        ("(1-H-2(D,N)2-HE-3,,SIG,,SFC)", ("D,N", "2-HE-3", "SIG", "SFC", "")),
        ("(1-H-3(D,N)2-HE-4,,SIG,,,EVAL)", ("D,N", "2-HE-4", "SIG", "", "EVAL")),
        ("(2-HE-3(D,P)2-HE-4,,SIG) Trojan Horse Meeth.", ("D,P", "2-HE-4", "SIG", "", "")),
    ],
)
def test_reaction_code_subfields(code: str, expected: tuple) -> None:
    rc = ReactionCode.parse(code)
    assert (rc.process, rc.residual, rc.sf6, rc.sf8, rc.sf9) == expected


def test_malformed_table_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.txt"
    bad.write_text("# Header:\n        1.0 0.0 1.0 0.0\n", encoding="utf-8")
    with pytest.raises(DataIntegrityError):
        parse_exfor_table(bad)


# --- ENDF -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "value"), [("1.758930+7", 1.75893e7), ("-2.224600+0", -2.2246), (" 1.0-10", 1e-10), ("", 0.0), (" 2.5000E+03", 2500.0)])
def test_endf_float(text: str, value: float) -> None:
    assert endf_float(text) == pytest.approx(value)


def _line(fields: list, mt: int, mf: int = 3) -> str:
    cells = "".join(f"{f:11d}" if isinstance(f, int) else f"{f:11.4E}" for f in fields).ljust(66)
    return f"{cells}{125:4d}{mf:2d}{mt:3d}{1:5d}"


def _synthetic_endf(path: Path) -> tuple:
    # Region 1 (points 1–2): Gamow form σ = (A/E)·exp(−B/√E), INT = 6.
    # Region 2 (points 2–4): power law σ ∝ E^−0.5, INT = 5.
    A, B = 1.0e7, 300.0
    gamow = lambda e: A / e * math.exp(-B / math.sqrt(e))  # noqa: E731
    e = [1000.0, 4000.0, 16000.0, 64000.0]
    s2 = gamow(e[1])
    s = [gamow(e[0]), s2, s2 * (e[2] / e[1]) ** -0.5, s2 * (e[3] / e[1]) ** -0.5]
    lines = [
        _line([1003.0, 2.99, 0, 0, 0, 0], 50),
        _line([17.6e6, 17.6e6, 0, 0, 2, 4], 50),
        _line([2, 6, 4, 5], 50),
        _line([e[0], s[0], e[1], s[1], e[2], s[2]], 50),
        _line([e[3], s[3]], 50),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return gamow, s2


def test_endf_interpolation_laws_are_exact_for_their_functional_forms(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.endf"
    gamow, s2 = _synthetic_endf(path)
    xs = parse_endf_file(path).mf3(50)
    assert xs.nbt == (2, 4) and xs.interpolation == (6, 5)
    assert xs(2000.0)[0] == pytest.approx(gamow(2000.0), rel=1e-4)  # INT 6 reproduces the Gamow form (inputs rounded to 5 digits)
    assert xs(8000.0)[0] == pytest.approx(s2 * 2.0**-0.5, rel=1e-4)  # INT 5 reproduces a power law
    assert math.isnan(xs(10.0)[0]) and math.isnan(xs(1e6)[0])  # no extrapolation


def test_missing_endf_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(DataUnavailableError, match="fetch_data.py"):
        parse_endf_file(tmp_path / "absent.endf")


def test_real_endf_dt_evaluation() -> None:
    path = ENDF_DIR / "d-001_H_003.endf"
    if not path.is_file():
        pytest.skip("ENDF/B-VIII.0 deuteron files not fetched")
    f = parse_endf_file(path)
    assert "EVAL-JAN95" in f.description[0]
    xs = f.mf3(50)
    assert xs.qi_eV == pytest.approx(17.5893e6)
    assert np.allclose(xs(xs.energies_eV), xs.sigma_b)  # reproduces every tabulated node
    grid = np.geomspace(xs.energies_eV[0], xs.energies_eV[-1], 4000)
    values = xs(grid)
    k = int(np.nanargmax(values))
    assert values[k] == pytest.approx(5.01, abs=0.01) and 100e3 < grid[k] < 116e3  # D–T maximum near 108 keV (lab)
    with pytest.raises(DataIntegrityError):
        f.mf3(600)


# --- Stage 11: every interpolation law, and corrupt inputs -------------------------------------


def _two_point_endf(path: Path, law: int, y1: float, y2: float, x1: float = 1000.0, x2: float = 4000.0) -> None:
    lines = [
        _line([1003.0, 2.99, 0, 0, 0, 0], 50),
        _line([17.6e6, 17.6e6, 0, 0, 1, 2], 50),
        _line([2, law], 50),
        _line([x1, y1, x2, y2], 50),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


@pytest.mark.parametrize(
    ("law", "y2", "expected"),
    [
        (1, 4.0, 1.0),  # histogram: y = y1 on [x1, x2)
        (2, 4.0, 2.0),  # linear-linear: 1 + 3·(1000/3000)
        (3, 3.0, 2.0),  # y linear in ln x: 1 + 2·ln 2 / ln 4
        (4, 8.0, 2.0),  # ln y linear in x: 8^(1000/3000)
    ],
)
def test_endf_interpolation_laws_1_to_4(tmp_path: Path, law: int, y2: float, expected: float) -> None:
    path = tmp_path / f"int{law}.endf"
    _two_point_endf(path, law, 1.0, y2)
    xs = parse_endf_file(path).mf3(50)
    assert xs.interpolation == (law,)
    assert xs(2000.0)[0] == pytest.approx(expected, rel=1e-9)
    assert xs(1000.0)[0] == 1.0 and xs(4000.0)[0] == y2  # tabulated points are returned exactly


def _endf_with_points(path: Path, npts: int, data_rows: list[list[float]]) -> None:
    lines = [_line([1003.0, 2.99, 0, 0, 0, 0], 50), _line([0.0, 0.0, 0, 0, 1, npts], 50), _line([npts, 2], 50)]
    path.write_text("\n".join(lines + [_line(row, 50) for row in data_rows]) + "\n", encoding="ascii")


def test_endf_truncated_table_is_refused(tmp_path: Path) -> None:
    # 4 points need 2 lines; the second is missing. Blank padding must not stand in for data.
    path = tmp_path / "short.endf"
    _endf_with_points(path, 4, [[1.0, 1.0, 2.0, 2.0, 3.0, 3.0]])
    with pytest.raises(DataIntegrityError, match="expected 4 points on 2 lines, found 1"):
        parse_endf_file(path)


def test_endf_values_beyond_the_declared_points_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "long.endf"
    _endf_with_points(path, 2, [[1.0, 1.0, 2.0, 2.0, 3.0, 3.0]])
    with pytest.raises(DataIntegrityError, match="after the declared 2 points"):
        parse_endf_file(path)


def test_endf_descending_energies_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "descending.endf"
    _two_point_endf(path, 2, 1.0, 2.0, x1=4000.0, x2=1000.0)
    with pytest.raises(DataIntegrityError, match="not ascending"):
        parse_endf_file(path)


def test_endf_file_without_records_or_section_is_refused(tmp_path: Path) -> None:
    empty = tmp_path / "empty.endf"
    empty.write_text("not an ENDF file\n", encoding="ascii")
    with pytest.raises(DataIntegrityError, match="no ENDF records"):
        parse_endf_file(empty)
    path = tmp_path / "mt50.endf"
    _two_point_endf(path, 2, 1.0, 2.0)
    with pytest.raises(DataIntegrityError, match="no MF3/MT600"):
        parse_endf_file(path).mf3(600)


def test_endf_bad_number_is_refused() -> None:
    with pytest.raises(DataIntegrityError, match="Not an ENDF number"):
        endf_float(" 1.2.3+4")


EXFOR_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "exfor" / "H-3_d-n_He-4_H.Liskien-A1007-016-0-1973.txt"


def _mutated_exfor(tmp_path: Path, transform) -> Path:
    path = tmp_path / EXFOR_FIXTURE.name
    lines = EXFOR_FIXTURE.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(transform(lines)) + "\n", encoding="utf-8")
    return path


def _first_data_row(lines: list[str]) -> int:
    return next(i for i, line in enumerate(lines) if line.strip() and not line.startswith("#"))


def test_exfor_fixture_parses_before_mutation(tmp_path: Path) -> None:
    assert parse_exfor_table(_mutated_exfor(tmp_path, lambda lines: lines)).rows


@pytest.mark.parametrize(
    ("transform", "message"),
    [
        (lambda ls: [*ls[: _first_data_row(ls)], " ".join(ls[_first_data_row(ls)].split()[:3]), *ls[_first_data_row(ls) + 1 :]], "expected 4 columns"),
        (lambda ls: [line for line in ls if "First author" not in line], "First author missing"),
        (lambda ls: [line.replace("(1-H-3(D,N)2-HE-4,,SIG,,,EVAL)", "garbled") if "Reaction code" in line else line for line in ls], "Cannot parse EXFOR reaction code"),
        (lambda ls: [line for line in ls if not ("E_in" in line and "data" in line)], "data row before the column header"),
        (lambda ls: [line for line in ls if line.startswith("#") and not ("E_in" in line and "data" in line)], "column header"),
    ],
    ids=["three-columns", "missing-author", "bad-reaction-code", "no-column-header", "header-only"],
)
def test_corrupt_exfor_tables_are_refused(tmp_path: Path, transform, message: str) -> None:
    with pytest.raises(DataIntegrityError, match=message):
        parse_exfor_table(_mutated_exfor(tmp_path, transform))


def test_exfor_bad_number_is_refused(tmp_path: Path) -> None:
    def garble(lines: list[str]) -> list[str]:
        i = _first_data_row(lines)
        return [*lines[:i], "1.0 abc 1.0 0.1", *lines[i + 1 :]]

    with pytest.raises(DataIntegrityError):
        parse_exfor_table(_mutated_exfor(tmp_path, garble))
