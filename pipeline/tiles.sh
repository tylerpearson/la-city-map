#!/usr/bin/env bash
# Tile the built parcels into one PMTiles file the map streams by viewport.
# Usage: pipeline/tiles.sh
# Limits are off so no parcel drops out at low zoom. That's fine at neighborhood scale;
# a county-wide build will need aggregated low-zoom layers instead.
set -euo pipefail
cd "$(dirname "$0")/.."

tippecanoe \
  --output=site/data/parcels.pmtiles --force \
  --layer=parcels \
  --minimum-zoom=11 --maximum-zoom=16 \
  --quiet \
  --no-feature-limit --no-tile-size-limit \
  --no-tiny-polygon-reduction \
  --hilbert \
  data/build/parcels.geojson

ls -lh site/data/parcels.pmtiles
