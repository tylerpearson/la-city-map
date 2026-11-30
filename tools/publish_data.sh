#!/usr/bin/env bash
# Publish the generated site/data/ to the orphan branch `site-data` as a single
# commit and force-push it. The Pages workflow checks that branch out into
# site/data/ at deploy time; main never tracks the data.
#
# Usage: tools/publish_data.sh [remote]      (remote defaults to origin)
#
# The commit is built with a throwaway index under data/build/, so nothing in
# the working tree, the current branch or the real index is touched, and the
# data is not copied (disk is tight).
set -euo pipefail

ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
DATA="$ROOT/site/data"
REMOTE=${1:-origin}
BRANCH=site-data
REQUIRED=(meta.json cells.pmtiles parcels/index.json search/index.json tracts.geojson)
MAX_FILE_MB=100    # GitHub rejects larger files
MAX_SITE_MB=1024   # GitHub Pages limit for a published site

die() { echo "publish_data: $*" >&2; exit 1; }

# ---------- check site/data ----------

[ -d "$DATA" ] || die "no $DATA; run the pipeline first"
for f in "${REQUIRED[@]}"; do
  [ -s "$DATA/$f" ] || die "missing site/data/$f; run the pipeline first"
done

# Every archive and shard the indexes name must exist.
python3 -I - "$DATA" <<'PY' || die "site/data is incomplete"
import json, sys
from pathlib import Path
data = Path(sys.argv[1])
want = [f"parcels/{a}.pmtiles" for a in json.loads((data / "parcels/index.json").read_text())["archives"]]
want += [f"search/{s}.json" for s in json.loads((data / "search/index.json").read_text())["shards"]]
missing = [w for w in want if not (data / w).is_file()]
for w in missing[:20]:
    print(f"missing site/data/{w}", file=sys.stderr)
sys.exit(1 if missing else 0)
PY

# Every file must come from one full county build that matches the code at HEAD
# (the build manifest, docs/county-architecture.md).
want_version=$(git show HEAD:DATA_VERSION 2>/dev/null) || die "no DATA_VERSION at HEAD"
python3 -I - "$DATA" "$want_version" <<'PY' || die "site/data is not one full build matching HEAD; nothing published"
import json, sys
from pathlib import Path
data, want = Path(sys.argv[1]), int(sys.argv[2])
errors = []
meta_path = data / "meta.json"
build = json.loads(meta_path.read_text()).get("build")
if not build:
    errors.append("meta.json has no build manifest; rerun pipeline/build.py")
else:
    bid = build["id"]
    if build.get("bbox") is not None:
        errors.append(f"meta.json was built with --limit-bbox {build['bbox']}; run a full build")
    if build.get("dataVersion") != want:
        errors.append(f"dataVersion {build.get('dataVersion')} in meta.json but DATA_VERSION at HEAD is {want}")
    parcels = json.loads((data / "parcels/index.json").read_text()).get("build")
    if parcels != bid:
        errors.append(f"parcels/index.json is from build {parcels}, meta.json from build {bid}; rerun pipeline/tiles.sh")
    fairness = data / "fairness.json"
    got = json.loads(fairness.read_text()).get("build") if fairness.is_file() else "none (file missing)"
    if got != bid:
        errors.append(f"fairness.json is from build {got}, meta.json from build {bid}; rerun pipeline/fairness.py")
    built = meta_path.stat().st_mtime
    for name, fix in (("cells.pmtiles", "pipeline/tiles.sh"), ("tracts.geojson", "census.py and fairness.py")):
        if (data / name).stat().st_mtime <= built:
            errors.append(f"{name} is older than meta.json; rerun {fix}")
    if build.get("dirty"):
        print(f"publish_data: warning: build {bid} was made with uncommitted pipeline changes on {build.get('source')}",
              file=sys.stderr)
for e in errors:
    print(e, file=sys.stderr)
sys.exit(1 if errors else 0)
PY
build_json=$(python3 -I -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))["build"]))' "$DATA/meta.json")
read -r build_id build_version < <(python3 -I -c 'import json, sys; b = json.loads(sys.argv[1]); print(b["id"], b["dataVersion"])' "$build_json")

big=$(find "$DATA" -type f -size +"$MAX_FILE_MB"M)
[ -z "$big" ] || die "files over ${MAX_FILE_MB} MB (GitHub limit):"$'\n'"$big"
site_mb=$(du -sm "$ROOT/site" | cut -f1)
[ "$site_mb" -le "$MAX_SITE_MB" ] || die "site/ is ${site_mb} MB; GitHub Pages allows ${MAX_SITE_MB} MB"

# ---------- build the commit ----------

mkdir -p "$ROOT/data/build"
INDEX=$(mktemp "$ROOT/data/build/publish-index.XXXXXX")
trap 'rm -f "$INDEX"' EXIT
rm -f "$INDEX"   # git wants to create the index itself

# git, with site/data/ as the work tree (so the repo's own ignore rules don't apply)
data_git() { git -C "$DATA" --work-tree="$DATA" "$@"; }
export GIT_INDEX_FILE="$INDEX"
data_git add -A .
for f in "${REQUIRED[@]}"; do
  data_git ls-files --error-unmatch "$f" >/dev/null 2>&1 || die "site/data/$f was not staged (ignored?)"
done
tree=$(git write-tree)
unset GIT_INDEX_FILE

source_rev=$(git rev-parse --short HEAD)
commit=$(git commit-tree "$tree" -m "Site data build $build_id (dataVersion $build_version) from $source_rev" -m "$build_json")
files=$(git ls-tree -r --name-only "$tree" | wc -l | tr -d ' ')

# ---------- publish ----------

git update-ref "refs/heads/$BRANCH" "$commit"
git push --force "$REMOTE" "$commit:refs/heads/$BRANCH"
echo "publish_data: $files files (${site_mb} MB site) -> $REMOTE $BRANCH @ $(git rev-parse --short "$commit")"
echo "publish_data: deploy it with: gh workflow run pages.yml"
