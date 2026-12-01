"""Download one county's raw data (its adapter's fetch targets) under data/raw/.

Usage: python3 -I pipeline/fetch.py --county ID [--only TARGET] [--workers N]

With no --only, the adapter fetches its default set (LA: the roll and shapes). Each county's
targets are listed by --help and in docs/county-architecture.md.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import counties  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--county", required=True, choices=counties.REGISTRY)
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    county = counties.get(args.county)
    if args.only is not None and args.only not in county.fetch_targets:
        ap.error(f"--only for {args.county} is one of {', '.join(county.fetch_targets)}")
    county.fetch(args.only, args.workers)


if __name__ == "__main__":
    main()
