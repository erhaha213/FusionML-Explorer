# Test fixtures

`ame2020_A_le_12.txt` is an excerpt of the AME2020 atomic mass table, `mass_1.mas20.txt`:
- Source file SHA-256: `e8599c6d7f724fac91934e59f1b9de8fb8f63e820f4b39456b790665ed2a3307`
- Source URL: https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt
- Contents: the original header lines, followed by the unmodified rows for every nuclide with A ≤ 12 (51 rows, including the estimated `#` rows).
- Purpose: lets the physics tests run without downloading the full table.

Data: Wang, M., Huang, W., Kondev, F., Audi, G., & Naimi, S. (2021). The AME 2020 atomic mass evaluation (II). *Chinese Physics C, 45*(3), 030003.

Tests that need the full table use `data/raw/ame2020/mass_1.mas20.txt` and are skipped if that file has not been fetched (`python scripts/fetch_data.py ame2020`).
