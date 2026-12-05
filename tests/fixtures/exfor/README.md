# EXFOR table fixtures

Unmodified copies of eight tables from the IAEA Nuclear Data Section's `exfortables_py` repository:
- Repository: https://github.com/IAEA-NDS/exfortables_py
- Commit: `f9c2d73f780b576cf1276b8e4018fddd1430fee8`
- Licence: CC BY-SA 4.0. Data from the EXFOR library (Otuka et al., 2014).

Each file was chosen to exercise one parser or QA rule:

| File | Exercises |
|---|---|
| `H-3_d-n_He-4_A.Galonsky-C0041-005-0-1956.txt` | plain σ table, lab energies |
| `H-2_d-n_He-3_A.Krauss-A0409-003-0-1987.txt` | S-factor table (SFC, b·eV), CM energies |
| `H-3_d-n_He-4_H.Liskien-A1007-016-0-1973.txt` | evaluated data (SF9 = EVAL) → rule T2 |
| `H-2_d-p_H-3_W.Gruebler-A1178-003-0-1972.txt` | differential quantity (D4PI, b/sr) → rule T3 |
| `H-2_d-n_He-3_V.M.Bystritsky-A0726-002-1-2008.txt` | `NAN` values → rule P1 |
| `H-2_he3-p_He-4_C.P.Baker-C2718-002-0-1943.txt` | zero value → rule P2; inverse kinematics |
| `H-3_d-n_He-4_R.E.Brown-C0295-002-1-1987.txt` and `-002-2-` | the same measurement as σ and as S → duplicate rule P3 |

The provenance of each data set is in its own header (EXFOR entry, first author, reference).
