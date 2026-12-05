"""Build the quality-checked S-factor dataset and the ENDF reference curves into data/processed.

Usage (from the project root, after `python scripts/fetch_data.py`):

    python scripts/build_dataset.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.data_pipeline.build_dataset import build_dataset  # noqa: E402
from backend.errors import DataUnavailableError  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.utils.logging_config import configure_logging  # noqa: E402


def main() -> int:
    settings = Settings.from_environment()
    configure_logging(settings.log_level)
    try:
        summary = build_dataset(settings).summary
    except DataUnavailableError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"{'reaction':8s} {'window keV':>18s} {'tables':>12s} {'entries':>7s} {'train pts':>9s} {'w/ unc':>6s} {'dups':>5s}")
    for rid, r in summary["reactions"].items():
        w = r["training_window_keV"]
        print(
            f"{rid:8s} {w[0]:7.1f}-{w[1]:9.1f} {r['tables_included']:4d}/{r['tables_total']:<4d}   "
            f"{r['training_entries']:7d} {r['training_points']:9d} {r['training_fraction_with_uncertainty']:6.0%} {r['duplicates_removed']:5d}"
        )
    t = summary["totals"]
    print(f"total: {t['training_points']} training points from {t['training_entries']} EXFOR entries; split seed {summary['splits']['seed']}")
    unreviewed = summary["review"]["unreviewed_flagged_tables"]
    if unreviewed:
        print(
            f"WARNING: {len(unreviewed)} table(s) need a curated decision in backend/catalog/qa_decisions.json "
            f"(deviation from ENDF/B-VIII.0 above {summary['review']['flag_threshold_dex']} dex, or an unreviewed "
            f"cross-entry overlap; see data/processed/qa_log.csv): {', '.join(unreviewed)}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
