#!/usr/bin/env bash
# Deploy site/ (code and the generated site/data/) to Cloudflare as a static-assets Worker
# (wrangler.jsonc): https://prop13.typearson.dev
#
# Usage: tools/deploy.sh [--dry-run]
# Needs `npx wrangler login` once. Refuses to deploy when site/data/ is not one complete, full
# build matching DATA_VERSION at HEAD (tools/check_build.py), when any file is over Cloudflare's
# 25 MiB asset limit, or when there are more than 20,000 files.
set -euo pipefail

ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
MAX_FILE_BYTES=26214400   # 25 MiB
MAX_FILES=20000

die() { echo "deploy: $*" >&2; exit 1; }

want_version=$(git show HEAD:DATA_VERSION 2>/dev/null) || die "no DATA_VERSION at HEAD"
python3 -I tools/check_build.py site/data "$want_version" \
  || die "site/data is not one full build matching HEAD; nothing deployed"

big=$(find site -type f -size +"$MAX_FILE_BYTES"c)
[ -z "$big" ] || die "files over 25 MiB (Cloudflare asset limit):"$'\n'"$big"
files=$(find site -type f | wc -l | tr -d ' ')
[ "$files" -le "$MAX_FILES" ] || die "$files files; Cloudflare allows $MAX_FILES"

echo "deploy: $files files, $(du -sh site | cut -f1)" >&2
if [ "${1:-}" = "--dry-run" ]; then
  npx -y wrangler@4 deploy --dry-run
else
  npx -y wrangler@4 deploy
fi
