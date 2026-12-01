"""Build the site's data: one stage per county (stage.py), then the merge (merge.py).

Usage:
  python3 -I pipeline/build.py --county ID [--limit-bbox=W,S,E,N] [--store PATH]
  python3 -I pipeline/build.py --merge [--regions la,sf]
  python3 -I pipeline/build.py                      every config.REGIONS stage, then the merge

--county writes data/build/<id>/. --merge combines the stages into site/data/ and data/build/build.json;
it refuses a missing stage, a stage from another DATA_VERSION and stages that overlap. --regions
merges only some regions (in config.REGIONS order), for a build before every county has a stage.

--limit-bbox keeps only parcels whose roll center falls inside the box, for quick dev runs
(write it with "=", since the box starts with a minus sign: --limit-bbox=-118.24,34.05,-118.18,34.09).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import counties  # noqa: E402
import merge  # noqa: E402
import stage  # noqa: E402


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--county", choices=counties.REGISTRY)
    mode.add_argument("--merge", action="store_true")
    ap.add_argument("--limit-bbox", metavar="W,S,E,N",
                    type=lambda s: tuple(float(v) for v in s.split(",")))
    ap.add_argument("--store", type=Path)
    ap.add_argument("--regions", type=lambda s: tuple(s.split(",")))
    args = ap.parse_args(argv)
    if args.limit_bbox and len(args.limit_bbox) != 4:
        ap.error("--limit-bbox takes four numbers: W,S,E,N")
    if (args.limit_bbox or args.store) and not args.county:
        ap.error("--limit-bbox and --store go with --county")
    if args.regions is not None:
        if not args.merge:
            ap.error("--regions goes with --merge")
        if not args.regions or [r for r in config.REGIONS if r in args.regions] != list(args.regions):
            ap.error(f"--regions must be ids from {','.join(config.REGIONS)}, in that order")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.county:
        stage.run_stage(counties.get(args.county), args.limit_bbox, args.store)
    elif args.merge:
        merge.merge(args.regions or config.REGIONS)
    else:
        for rid in config.REGIONS:
            stage.run_stage(counties.get(rid))
        merge.merge(config.REGIONS)


if __name__ == "__main__":
    main()
