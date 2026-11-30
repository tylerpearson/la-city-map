#!/usr/bin/env bash
# Renders the link-preview image site/og.jpg (1200x630) from the live map.
#
#   tools/og.sh [lng lat zoom] [site-url]
#
# Opens the site, hides the controls, sets the title over the map and moves it to the view
# (tools/og.js), screenshots at 2x and scales to 1200x630 JPEG with sips. Needs gstack
# browse (~/.claude/skills/gstack) and macOS sips. Uses its own headless browser with WebGL on,
# so it doesn't disturb another browse session.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
LNG="${1:--118.3445}"; LAT="${2:-33.9985}"; ZOOM="${3:-16.2}"   # View Park, around tour stop 2
URL="${4:-https://prop13.typearson.dev}"
OUT="${OG_OUT:-$root/site/og.jpg}"

B="$HOME/.claude/skills/gstack/browse/dist/browse"
[ -x "$B" ] || { echo "gstack browse not found at $B" >&2; exit 1; }
command -v sips >/dev/null || { echo "sips (macOS) is required" >&2; exit 1; }

tmp="$(mktemp -d)"
export BROWSE_STATE_FILE="$tmp/state/browse.json" GSTACK_DISABLE_GPU=off  # headless WebGL
mkdir -p "$tmp/state"
trap '"$B" stop >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT

"$B" viewport 1200x630 --scale 2 >/dev/null
"$B" goto "$URL/" >/dev/null
sleep 6  # the page builds its map
"$B" js "($(cat "$root/tools/og.js"))({ center: [$LNG, $LAT], zoom: $ZOOM })" >/dev/null
"$B" screenshot --viewport "$tmp/og.png" >/dev/null
sips -s format jpeg -s formatOptions 82 -z 630 1200 "$tmp/og.png" --out "$OUT" >/dev/null
sips -g pixelWidth -g pixelHeight "$OUT" | tail -2
ls -l "$OUT" | awk '{print $5, "bytes"}'
