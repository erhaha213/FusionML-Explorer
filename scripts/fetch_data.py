"""Download the pinned external data sets into data/raw and record their provenance.

Usage (from the project root):

    python scripts/fetch_data.py            # fetch every registered source
    python scripts/fetch_data.py ame2020    # fetch selected sources
    python scripts/fetch_data.py --list     # show the registry
    python scripts/fetch_data.py --force    # re-download even if a verified copy exists
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.data_pipeline.fetch import fetch_source  # noqa: E402
from backend.data_pipeline.sources import SOURCES, get_source  # noqa: E402
from backend.errors import DataIntegrityError, DataUnavailableError  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.utils.logging_config import configure_logging  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sources", nargs="*", help=f"source ids (default: all). Known: {', '.join(SOURCES)}")
    parser.add_argument("--force", action="store_true", help="download again even if a verified copy exists")
    parser.add_argument("--list", action="store_true", help="list registered sources and exit")
    args = parser.parse_args(argv)

    settings = Settings.from_environment()
    configure_logging(settings.log_level)

    if args.list:
        for s in SOURCES.values():
            print(f"{s.id:18s} {s.kind:12s} {s.version:55s} {s.url}")
        return 0

    try:
        selected = [get_source(i) for i in args.sources] if args.sources else list(SOURCES.values())
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 2

    failures = 0
    for source in selected:
        try:
            record = fetch_source(source, settings, force=args.force)
            check = f"sha256 {record.sha256[:12]}..." if record.sha256 else f"{record.details.get('file_count', 0)} files at commit {str(record.details.get('commit', ''))[:8]}"
            print(f"{record.id}: {record.action} -> {record.path} ({check})")
        except (DataIntegrityError, DataUnavailableError, OSError) as exc:
            failures += 1
            print(f"{source.id}: FAILED: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
