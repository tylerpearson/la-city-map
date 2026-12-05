# The one wrangler version tools/deploy.sh and tools/upload_tiles.sh run. Bump it on purpose,
# in its own commit, after reading the release notes.
WRANGLER_VERSION=4.171.0
# wrangler runs WRANGLER_BIN when set, else npx. A caller that runs many puts in parallel calls
# wrangler_resolve first, so each put starts node directly instead of running npx's package check.
wrangler() {
  if [ -n "${WRANGLER_BIN:-}" ]; then "$WRANGLER_BIN" "$@"; else npx -y "wrangler@$WRANGLER_VERSION" "$@"; fi
}
wrangler_resolve() {
  WRANGLER_BIN=$(npx -y -p "wrangler@$WRANGLER_VERSION" sh -c 'command -v wrangler' 2>/dev/null) || WRANGLER_BIN=
  [ -x "$WRANGLER_BIN" ] || WRANGLER_BIN=
}
