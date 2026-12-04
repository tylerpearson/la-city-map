# The one wrangler version tools/deploy.sh and tools/upload_tiles.sh run. Bump it on purpose,
# in its own commit, after reading the release notes.
WRANGLER_VERSION=4.171.0
wrangler() { npx -y "wrangler@$WRANGLER_VERSION" "$@"; }
