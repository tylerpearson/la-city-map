#!/usr/bin/env bash
# Upload the PMTiles archives in site/data/ to the R2 bucket the Worker serves them from
# (wrangler.jsonc: prop13-map-data). Each build's archives go to v/<build id>/<path under
# site/data> (the id is site/data/meta.json's build.id), so an upload never overwrites a key the
# live site reads; tools/prune_tiles.sh removes older builds. Only archives whose MD5 isn't in the
# record of successful uploads, data/build/r2-uploaded.txt ("key md5" lines), are sent. Each put
# adds its line the moment it succeeds, so a failed or interrupted run keeps every success; failed
# puts are retried, up to UPLOAD_ATTEMPTS rounds UPLOAD_RETRY_DELAY seconds apart, and the run
# fails only if some remain.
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
# Each put is its own node process: keep this low so the machine stays usable.
JOBS=${UPLOAD_JOBS:-2}
ATTEMPTS=${UPLOAD_ATTEMPTS:-3}
DELAY=${UPLOAD_RETRY_DELAY:-10}
mkdir -p data/build
[ "${1:-}" = "--all" ] && rm -f "$RECORD"
touch "$RECORD"

wanted=$(mktemp)
todo=$(mktemp)
trap 'rm -f "$wanted" "$todo"' EXIT
(cd site/data && find . -name '*.pmtiles' | sed 's|^\./||' | sort) | while read -r rel; do
  sum=$(md5 -q "site/data/$rel" 2>/dev/null || md5sum "site/data/$rel" | cut -d' ' -f1)
  echo "$prefix$rel $sum"
done > "$wanted"

# The wanted "key md5" lines the record doesn't hold yet.
pending() { grep -vxF -f "$RECORD" "$wanted" > "$todo" || true; wc -l < "$todo" | tr -d ' '; }

count=$(pending)
echo "upload_tiles: $count archive(s) to upload under $prefix" >&2
[ "$count" -eq 0 ] || wrangler_resolve

# One put; on success its line goes straight into the record (a short append is atomic, so the
# parallel puts can't interleave lines).
put() {
  local key=$1 sum=$2
  wrangler r2 object put "$BUCKET/$key" --file "site/data/${key#"$prefix"}" \
    --content-type application/octet-stream --remote >/dev/null 2>&1 \
    && echo "$key $sum" >> "$RECORD"
}
export -f put wrangler
export BUCKET WRANGLER_VERSION WRANGLER_BIN prefix RECORD

left=$count
for attempt in $(seq 1 "$ATTEMPTS"); do
  [ "$left" -eq 0 ] && break
  if [ "$attempt" -gt 1 ]; then
    echo "upload_tiles: $left failed; retrying in ${DELAY}s (attempt $attempt of $ATTEMPTS)" >&2
    sleep "$DELAY"
  fi
  nice -n 10 xargs -P "$JOBS" -L 1 bash -c 'put "$0" "$1"' < "$todo" || true
  left=$(pending)
done

# One line per key, the latest sum.
awk '{ last[$1] = $0 } END { for (k in last) print last[k] }' "$RECORD" | sort > "$RECORD.new"
mv "$RECORD.new" "$RECORD"
echo "upload_tiles: uploaded $((count - left)) of $count" >&2
[ "$left" -eq 0 ] || { echo "upload_tiles: $left upload(s) still failing; run again" >&2; exit 1; }
