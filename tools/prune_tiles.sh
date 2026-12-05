#!/usr/bin/env bash
# List (default) or delete (--delete) the R2 archives of every build but the two newest
# (tools/upload_tiles.sh puts each build under v/<build id>/). Keys without a v/ prefix, from
# before per-build prefixes, count as the oldest build. wrangler cannot list a bucket, so the
# upload record data/build/r2-uploaded.txt is the only inventory: run this only after a
# successful deploy, from the checkout that uploaded.
#
# Usage: tools/prune_tiles.sh [--delete]
set -euo pipefail

ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
. tools/wrangler.sh
BUCKET=prop13-map-data
RECORD=data/build/r2-uploaded.txt
KEEP=2

case "${1:-}" in
  "") delete= ;;
  --delete) delete=1 ;;
  *) echo "usage: tools/prune_tiles.sh [--delete]" >&2; exit 1 ;;
esac
[ "$#" -le 1 ] || { echo "usage: tools/prune_tiles.sh [--delete]" >&2; exit 1; }
[ -f "$RECORD" ] || exit 0

# The build a key belongs to: its v/<id>/, or "-" for an unversioned key ("-" sorts before ids).
build_of() { case $1 in v/*) local b=${1#v/}; echo "${b%%/*}" ;; *) echo - ;; esac; }

keys=$(cut -d' ' -f1 "$RECORD")
builds=$(for key in $keys; do build_of "$key"; done | LC_ALL=C sort -u)
n=$(printf '%s\n' "$builds" | grep -c . || true)
[ "$n" -gt "$KEEP" ] || exit 0
old=$(printf '%s\n' "$builds" | head -n $((n - KEEP)))
stale=$(for key in $keys; do
  printf '%s\n' "$old" | grep -qxF -- "$(build_of "$key")" && echo "$key"
done || true)
[ -n "$stale" ] || exit 0
printf '%s\n' "$stale"
[ -n "$delete" ] || exit 0

deleted=$(mktemp)
trap 'rm -f "$deleted"' EXIT
status=0
for key in $stale; do
  if wrangler r2 object delete "$BUCKET/$key" --remote >/dev/null 2>&1; then
    echo "$key" >> "$deleted"
  else
    echo "prune_tiles: deleting $key failed; run again" >&2
    status=1
    break
  fi
done
# Drop exactly the deleted keys (whole first field, not a substring) from the record.
awk 'NR == FNR { gone[$1]; next } !($1 in gone)' "$deleted" "$RECORD" > "$RECORD.new"
mv "$RECORD.new" "$RECORD"
echo "prune_tiles: deleted $(wc -l < "$deleted" | tr -d ' ') of $(printf '%s\n' "$stale" | wc -l | tr -d ' ')" >&2
exit "$status"
