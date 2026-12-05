#!/usr/bin/env bash
# Deploy to Cloudflare (wrangler.jsonc): https://prop13.typearson.dev. site/ is served as static
# assets, except the PMTiles archives, which tools/upload_tiles.sh first puts in R2 under the
# build's id for worker/index.js; `wrangler deploy` then switches the code and JSON to that build.
#
# Usage: tools/deploy.sh [--dry-run] [--allow-unpushed]
# Needs `wrangler login` once (version: tools/wrangler.sh). Refuses to deploy when a test fails
# (tools/test.sh), when site/data/ is not one complete, full build matching DATA_VERSION at HEAD
# (tools/check_build.py), when any file is over Cloudflare's 25 MiB asset limit, when there are
# more than 20,000 files, when site/ holds untracked files outside site/data/, when the deployed
# code has uncommitted changes, and, except for --dry-run, when HEAD is not on origin/main
# (--allow-unpushed overrides, for a hotfix).
# PROP13_ACCEPT=la,sf tools/deploy.sh deploys a region whose figures or validation fail the gate,
# after the owner has checked them.
set -euo pipefail

ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
. tools/wrangler.sh
MAX_FILE_BYTES=26214400   # 25 MiB
MAX_FILES=20000

die() { echo "deploy: $*" >&2; exit 1; }

dry_run= allow_unpushed=
for arg in "$@"; do
  case $arg in
    --dry-run) dry_run=1 ;;
    --allow-unpushed) allow_unpushed=1 ;;
    *) die "usage: tools/deploy.sh [--dry-run] [--allow-unpushed]" ;;
  esac
done

# The live code must be a commit: no uncommitted changes to what gets deployed.
dirty=$(git status --porcelain -- site worker wrangler.jsonc DATA_VERSION | grep -v ' site/data/' || true)
[ -z "$dirty" ] || die "uncommitted changes would be deployed:"$'\n'"$dirty"

# The live code must be on GitHub, so it can be rebuilt and reviewed.
if [ -z "$dry_run" ] && [ -z "$allow_unpushed" ]; then
  git fetch --quiet origin main || die "cannot fetch origin/main; --allow-unpushed deploys anyway"
  git merge-base --is-ancestor HEAD origin/main \
    || die "HEAD $(git rev-parse --short HEAD) is not on origin/main; push it, or --allow-unpushed"
fi

tools/test.sh || die "tests failed; nothing deployed"

want_version=$(git show HEAD:DATA_VERSION 2>/dev/null) || die "no DATA_VERSION at HEAD"
python3 -I tools/check_build.py site/data "$want_version" ${PROP13_ACCEPT:+--accept "$PROP13_ACCEPT"} \
  || die "site/data is not one full build matching HEAD; nothing deployed"

# Upload only what git tracks plus the generated data; site/.assetsignore drops dotfiles.
stray=$(git ls-files --others site | grep -v -e '^site/data/' -e '/\.' -e '^site/\.' || true)
[ -z "$stray" ] || die "untracked files under site/ would be published:"$'\n'"$stray"

# Static assets: everything but the archives (site/.assetsignore), which R2 holds.
big=$(find site -type f ! -name '*.pmtiles' ! -path '*/.*' -size +"$MAX_FILE_BYTES"c)
[ -z "$big" ] || die "files over 25 MiB (Cloudflare asset limit):"$'\n'"$big"
files=$(find site -type f ! -name '*.pmtiles' ! -path '*/.*' | wc -l | tr -d ' ')
[ "$files" -le "$MAX_FILES" ] || die "$files files; Cloudflare allows $MAX_FILES"

echo "deploy: $files files, $(du -sh site | cut -f1)" >&2
if [ -n "$dry_run" ]; then
  wrangler deploy --dry-run
else
  tools/upload_tiles.sh
  wrangler deploy
fi
