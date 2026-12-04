#!/usr/bin/env bash
# Upload the PMTiles archives in site/data/ to the R2 bucket the Worker serves them from
# (wrangler.jsonc: prop13-map-data). Each build's archives go to v/<build id>/<path under
# site/data> (the id is site/data/meta.json's build.id), so an upload never overwrites a key the
# live site reads; tools/prune_tiles.sh removes older builds. Only archives whose MD5 changed since
# the last successful upload are sent; the record is data/build/r2-uploaded.txt ("key md5" lines).
#
# Usage: tools/upload_tiles.sh [--all]
set -euo pipefail

ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
build=$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["build"]["id"])' site/data/meta.json 2>/dev/null) || build=
[[ $build =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { echo "upload_tiles: site/data/meta.json has no build id" >&2; exit 1; }
prefix="v/$build/"
. tools/wrangler.sh
BUCKET=prop13-map-data
RECORD=data/build/r2-uploaded.txt
JOBS=8
mkdir -p data/build
[ "${1:-}" = "--all" ] && rm -f "$RECORD"
touch "$RECORD"

todo=$(mktemp)
trap 'rm -f "$todo"' EXIT
(cd site/data && find . -name '*.pmtiles' | sed 's|^\./||' | sort) | while read -r rel; do
  sum=$(md5 -q "site/data/$rel" 2>/dev/null || md5sum "site/data/$rel" | cut -d' ' -f1)
  grep -qxF "$prefix$rel $sum" "$RECORD" || echo "$prefix$rel $sum" >> "$todo"
done

count=$(wc -l < "$todo" | tr -d ' ')
echo "upload_tiles: $count archive(s) to upload under $prefix" >&2
[ "$count" -eq 0 ] && exit 0

put() {
  local key=$1 sum=$2
  wrangler r2 object put "$BUCKET/$key" --file "site/data/${key#"$prefix"}" \
    --content-type application/octet-stream --remote >/dev/null 2>&1 \
    && echo "$key $sum"
}
export -f put wrangler
export BUCKET WRANGLER_VERSION prefix
uploaded=$(xargs -P "$JOBS" -L 1 bash -c 'put "$0" "$1"' < "$todo")

# Keep one line per key: drop the old sums of what was just uploaded, then add the new ones.
if [ -n "$uploaded" ]; then
  keys=$(printf '%s\n' "$uploaded" | cut -d' ' -f1)
  { grep -vF -f <(printf '%s \n' $keys) "$RECORD" || true; printf '%s\n' "$uploaded"; } | sort > "$RECORD.new"
  mv "$RECORD.new" "$RECORD"
fi
done_count=$(printf '%s' "$uploaded" | grep -c . || true)
echo "upload_tiles: uploaded $done_count of $count" >&2
[ "$done_count" -eq "$count" ] || { echo "upload_tiles: some uploads failed; run again" >&2; exit 1; }
