"""Train, evaluate and save the S-factor model, then regenerate docs/MODEL_EVALUATION.md.

Usage (from the project root, after fetch_data.py and build_dataset.py):

    python scripts/train.py                 # all candidates M0–M6 (a few minutes)
    python scripts/train.py --candidates M0 M1 M6
    python scripts/train.py --report-only   # regenerate the report from models/evaluation/ without training
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.errors import DataUnavailableError  # noqa: E402
from backend.ml.report import write_report  # noqa: E402
from backend.ml.workflow import run_training  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.utils.logging_config import configure_logging  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidates", nargs="*", help="subset of candidate keys (default: all)")
    parser.add_argument("--no-report", action="store_true", help="do not rewrite docs/MODEL_EVALUATION.md")
    parser.add_argument("--report-only", action="store_true", help="only regenerate docs/MODEL_EVALUATION.md from the saved evaluation artifacts")
    args = parser.parse_args(argv)
    if args.report_only and (args.no_report or args.candidates is not None):
        parser.error("--report-only cannot be combined with --no-report or --candidates")
    settings = Settings.from_environment()
    configure_logging(settings.log_level)
    if args.report_only:
        if not (settings.models_dir / "evaluation" / "results.json").is_file():
            print("No evaluation results found; run python scripts/train.py first.", file=sys.stderr)
            return 2
        path = write_report(settings)
        print(f"Report written to {settings.display_path(path)}")
        return 0
    try:
        results = run_training(settings, candidate_keys=args.candidates)
    except DataUnavailableError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"{'model':4s} {'mean fold MAE (dex)':>20s} {'mean per-reaction R²':>21s}  name")
    for key, m in results["metrics"].items():
        r2 = sum(v["r2_log10_S"] for v in m["per_reaction"].values()) / len(m["per_reaction"])
        print(f"{key:4s} {m['mean_fold_mae_dex']:10.4f} ± {m['se_fold_mae_dex']:.4f}   {r2:21.3f}  {results['candidates'][key]['name']}")
    print(results["selection"]["rule_applied"])
    for rid, c in results["conformal"]["reactions"].items():
        cov = ", ".join(f"{lvl}: {v['cv_coverage']:.2f}" for lvl, v in c["levels"].items())
        print(f"  conformal {rid:5s} validated={c['validated']}  coverage {cov}")
    if not args.no_report:
        path = write_report(settings)
        print(f"Report written to {settings.display_path(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
