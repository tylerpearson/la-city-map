#!/usr/bin/env bash
# Tile every region's stage output (data/build/<id>/, the regions of the merged manifest
# data/build/build.json written by pipeline/build.py --merge) into one set of archives:
#   site/data/cells.pmtiles             z6-12 grid cells, layer "cells" (each cell carries its
#                                       own zoom range: 2 km z6-7, 1 km z8, 500 m z9, 250 m z10, 125 m z11, 62.5 m z12)
#   site/data/parcels/<x>-<y>.pmtiles   z13-15 parcels, one archive per z11 region, layer "parcels"
#   site/data/parcels/index.json        which regional archives exist
# Each tippecanoe run reads every region's file into one layer. Nothing is dropped at any zoom.
# Needs tippecanoe and pmtiles on the path.
# Usage: pipeline/tiles.sh
set -euo pipefail
cd "$(dirname "$0")/.."

BUILD=data/build
OUT=site/data
TMP="$PWD/$BUILD/tiles-tmp"  # absolute: tippecanoe requires it
MAX_ARCHIVE_BYTES=300000000  # under the 300 MiB limit of `wrangler r2 object put` (tools/upload_tiles.sh)

# Region ids from the merged manifest, in its order.
REGIONS=$(python3 -I -c 'import json,sys; info=json.load(open(sys.argv[1])); print(" ".join(info["regions"]))' "$BUILD/build.json")
CELLS=() PARCELS=()
for id in $REGIONS; do
  CELLS+=("$BUILD/$id/cells.ndjson")
  PARCELS+=("$BUILD/$id/parcels.ndjson")
done
echo "regions: $REGIONS" >&2

rm -rf "$TMP"
mkdir -p "$TMP/regions" "$OUT/parcels"
trap 'rm -rf "$TMP"' EXIT

# Keep every feature at every zoom; spill to the temp dir so cleanup covers it.
TIPPECANOE_OPTS=(--temporary-directory="$TMP" --drop-rate=1 --no-feature-limit --no-tile-size-limit --no-tiny-polygon-reduction)

echo "cells.pmtiles" >&2
tippecanoe --output="$OUT/cells.pmtiles" --force --quiet --read-parallel \
  --layer=cells --minimum-zoom=6 --maximum-zoom=12 "${TIPPECANOE_OPTS[@]}" \
  "${CELLS[@]}"

echo "parcels: tiling" >&2
tippecanoe --output="$TMP/parcels.mbtiles" --force --quiet --read-parallel \
  --layer=parcels --minimum-zoom=13 --maximum-zoom=15 "${TIPPECANOE_OPTS[@]}" --hilbert \
  "${PARCELS[@]}"

echo "parcels: splitting by z11 region" >&2
python3 -I pipeline/split_tiles.py "$TMP/parcels.mbtiles" "$TMP/regions"
rm "$TMP/parcels.mbtiles"

rm -f "$OUT"/parcels/*.pmtiles "$OUT/parcels/index.json"
for src in "$TMP"/regions/*.mbtiles; do
  dest="$OUT/parcels/$(basename "$src" .mbtiles).pmtiles"
  pmtiles convert --quiet --tmpdir="$TMP" "$src" "$dest"
  rm "$src"
  size=$(stat -f %z "$dest" 2>/dev/null || stat -c %s "$dest")
  if (( size >= MAX_ARCHIVE_BYTES )); then
    echo "error: $dest is $size bytes (limit $MAX_ARCHIVE_BYTES)" >&2
    exit 1
  fi
done
mv "$TMP/regions/index.json" "$OUT/parcels/index.json"

ls -lh "$OUT/cells.pmtiles" "$OUT"/parcels/ >&2
