#!/usr/bin/env bash
# Both test suites: the pipeline's (unittest) and the site's (node --test).
#
# Usage: tools/test.sh
set -euo pipefail

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
python3 -m unittest discover -s tests
node --test "tests/js/*.test.mjs"
