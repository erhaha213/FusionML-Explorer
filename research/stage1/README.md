# Stage 1 feasibility probes

These are throwaway scripts used to produce the numbers in `docs/BLUEPRINT.md` §3. The Stage 5 data pipeline (`backend/data_pipeline/`) replaces them. They are kept so that the blueprint's numbers can be reproduced.

| Script | Purpose |
|---|---|
| `scan_coverage.py` | Counts EXFOR tables, points, energy ranges, quantity codes (SIG, SFC, EVAL, ...) and units for each reaction folder |
| `endf_mf3.py` | Minimal ENDF-6 MF3 (cross-section) reader; prints the MT sections, Q-values and energy ranges |
| `feasibility.py` | Converts EXFOR data to E_cm and S(E) and compares them with ENDF/B-VIII.0. `--window` applies the proposed 10 keV to breakup-threshold training windows |

## Inputs (downloaded on 2026-11-30, not committed)

1. AME2020: `https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt`
2. EXFOR tables: IAEA-NDS `exfortables_py`, commit `f9c2d73f`, fetched with a sparse checkout:
   ```
   git clone --depth 1 --filter=blob:none --sparse https://github.com/IAEA-NDS/exfortables_py.git
   git sparse-checkout set d/H-3/d-n d/H-2/d-n d/H-2/d-p d/He-3 h/H-2
   ```
3. ENDF/B-VIII.0 deuteron sublibrary: `https://www.nndc.bnl.gov/endf-b8.0/zips/ENDF-B-VIII.0_deuterons.zip`

## Run

```
python scan_coverage.py <exfortables_py dir>
python endf_mf3.py <ENDF-B-VIII.0_deuterons>/d-001_H_003.endf
python feasibility.py <mass_1.mas20.txt> <exfortables_py dir> <ENDF-B-VIII.0_deuterons dir> [--window]
```

## Known shortcuts (fixed properly in Stage 5)

- Nuclear masses ignore electron binding energies (below 0.1 keV for Z ≤ 2).
- No QA exclusions are applied. That is why the Lattuada 2016 table still shows up as an outlier.
- The SIG/SFC duplicates from the same EXFOR entry are not yet merged.
