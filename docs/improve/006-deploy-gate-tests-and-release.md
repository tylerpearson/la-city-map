# Plan 006: Deploy runs both test suites, refuses unpushed commits, pins wrangler

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. Do not edit `docs/improve/README.md`; the owner
> maintains the index.
>
> **Drift check (run first)**: `git diff --stat c3400e2..HEAD -- tools/deploy.sh tools/upload_tiles.sh wrangler.jsonc README.md docs/county-architecture.md tests/`
> On any change to an in-scope file, compare the "Current state" excerpts with the live code; on a mismatch, STOP.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW (each new check can only block a deploy; none changes what is deployed)
- **Depends on**: none (plans 001 and 003 are DONE and supply the suites and the build gate)
- **Category**: dx (release hygiene)
- **Planned at**: commit `c3400e2`, 2026-12-04
- **Findings**: 22 (deploy skips the tests), 10 (deploy publishes unpushed commits), 23 (wrangler floats on `@4`)

## Why this matters

`tools/deploy.sh` is the only gate before numbers appear on real addresses, and it runs from one
laptop with no CI. It checks the data and Cloudflare's limits but never runs the ~1 s of tests, so
a committed regression in `site/js` or the pipeline ships. It will also publish a commit that
exists only locally (a feature branch, unpushed work), so the live code can't be rebuilt or
reviewed from GitHub; the Worker has `wrangler rollback`, but the R2 tiles do not. And every
wrangler call resolves the floating range `wrangler@4` at deploy time, so a new 4.x release can
change `deploy` or `r2 object put` unreviewed, even midway through one parallel tile upload.
After this plan a deploy runs both suites, refuses a HEAD that is not on `origin/main` (with an
explicit override), and uses one exact wrangler version set in one file.

## Current state

Files:

- `tools/deploy.sh` — the deploy script; all three findings land here.
- `tools/upload_tiles.sh` — uploads changed `.pmtiles` to R2, called by `deploy.sh`; runs wrangler 8-way parallel.
- `wrangler.jsonc` — Worker config; its `$schema` points at a file that never exists.
- `README.md` — "Test" (lines 64-69) and "Deploy" (lines 79-94) sections.
- `docs/county-architecture.md` — "Hosting" (lines 340-350) and the end of "Build manifest" (line 383-384).
- `tests/` — Python stdlib `unittest` suite; `tests/js/*.test.mjs` — `node --test` suite.

`tools/deploy.sh` (whole file, 43 lines; key parts):

```bash
5  # Usage: tools/deploy.sh [--dry-run]
6  # Needs `npx wrangler login` once. Refuses to deploy when site/data/ is not one complete, full
7  # build matching DATA_VERSION at HEAD (tools/check_build.py), when any file is over Cloudflare's
8  # 25 MiB asset limit, when there are more than 20,000 files, or when site/ holds untracked
9  # files outside site/data/, or when the deployed code has uncommitted changes.
10 set -euo pipefail
12 ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
13 cd "$ROOT"
17 die() { echo "deploy: $*" >&2; exit 1; }
19 # The live code must be a commit: no uncommitted changes to what gets deployed.
20 dirty=$(git status --porcelain -- site worker wrangler.jsonc DATA_VERSION | grep -v ' site/data/' || true)
21 [ -z "$dirty" ] || die "uncommitted changes would be deployed:"$'\n'"$dirty"
23 want_version=$(git show HEAD:DATA_VERSION 2>/dev/null) || die "no DATA_VERSION at HEAD"
24 python3 -I tools/check_build.py site/data "$want_version" \
25   || die "site/data is not one full build matching HEAD; nothing deployed"
...
37 echo "deploy: $files files, $(du -sh site | cut -f1)" >&2
38 if [ "${1:-}" = "--dry-run" ]; then
39   npx -y wrangler@4 deploy --dry-run
40 else
41   tools/upload_tiles.sh
42   npx -y wrangler@4 deploy
43 fi
```

Lines 27-35 (untracked-file guard, 25 MiB and 20,000-file limits) stay as they are.

`tools/upload_tiles.sh:9-13,29-37`:

```bash
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
BUCKET=prop13-map-data
RECORD=data/build/r2-uploaded.txt
JOBS=8
...
put() {
  local key=$1 sum=$2
  npx -y wrangler@4 r2 object put "$BUCKET/$key" --file "site/data/$key" \
    --content-type application/octet-stream --remote >/dev/null 2>&1 \
    && echo "$key $sum"
}
export -f put
export BUCKET
uploaded=$(xargs -P "$JOBS" -L 1 bash -c 'put "$0" "$1"' < "$todo")
```

`put` runs in child `bash -c` processes, so anything it calls must be exported (`export -f` for
functions, `export` for variables).

`wrangler.jsonc:5-6`:

```jsonc
{
  "$schema": "node_modules/wrangler/config-schema.json",
```

The repo has no `package.json`, lockfile or `node_modules/`, so that path never resolves.

`README.md:64-69`:

````markdown
## Test

```bash
python3 -m unittest discover -s tests
node --test "tests/js/*.test.mjs"
```
````

`README.md:87-94`:

````markdown
tools/deploy.sh                   # checks the build and Cloudflare's limits, then wrangler deploy
```

It needs `npx wrangler login` once. `site/data/` is generated and not tracked; the deploy sends
the local build with the committed code. It refuses when `site/data/` is incomplete or is not
one full build stamped with the `DATA_VERSION` at `HEAD` (`tools/check_build.py`, "Build
manifest" in docs/county-architecture.md), when the site code has uncommitted changes, or when a
static file is over Cloudflare's 25 MiB limit.
````

`docs/county-architecture.md:348-350` and `:383-384`:

```markdown
- `site/data/` is git-ignored. `tools/deploy.sh` checks the build, uploads changed archives
  (`tools/upload_tiles.sh`, MD5 record in `data/build/r2-uploaded.txt`), then runs
  `wrangler deploy`.
...
A dirty build only warns. `deploy.sh` also refuses when `site/`, `worker/` or `wrangler.jsonc`
have uncommitted changes, so the live code is always a commit.
```

Facts verified at `c3400e2`:

- Branch `county` and `origin/main` are the deploy line; `origin` is `https://github.com/tylerpearson/prop13-map.git`.
- No `.github/` directory exists; nothing runs the suites on push.
- Both suites pass in about 1 s total.
- `meta.build.source` (written by `pipeline/stage.py`) is the commit that built the data, not the
  deployed code. Do **not** require it to equal HEAD: a site-only fix after a data build is
  normal, and data/code compatibility is already gated by `DATA_VERSION` via `check_build.py`.
- Test conventions: stdlib `unittest`, one module per subject, a docstring first line naming the
  file under test, `from tests._path import ROOT` for the repo root, temp dirs via
  `tempfile.TemporaryDirectory()` in `setUp`. Exemplar: `tests/test_check_build.py:1-40`.
- Constraints: the pipeline is Python stdlib only and the site has no npm dependencies. Do not add
  a `package.json`, lockfile or `node_modules/`; pin wrangler with a shell variable instead.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests` | `OK` |
| JS tests | `node --test "tests/js/*.test.mjs"` | `# fail 0` |
| Both (after step 1) | `tools/test.sh` | exit 0 |
| Current wrangler 4.x | `npx -y wrangler@4 --version` | prints a version such as `4.169.1` (read-only) |
| Shell syntax | `bash -n tools/deploy.sh tools/upload_tiles.sh tools/test.sh tools/wrangler.sh` | exit 0, no output |

Never run `tools/deploy.sh` without `--dry-run`, never run `tools/upload_tiles.sh`, and never run
a wrangler command that writes (`deploy`, `r2 object put`, `login`). The new test (step 5) covers
deploy.sh with fakes instead.

## Scope

**In scope** (the only files you should modify or create):

- `tools/test.sh` (create, executable)
- `tools/wrangler.sh` (create, sourced, not executable)
- `tools/deploy.sh`
- `tools/upload_tiles.sh`
- `wrangler.jsonc` (remove the `$schema` line only)
- `tests/test_deploy.py` (create)
- `README.md` ("Test" and "Deploy" sections only)
- `docs/county-architecture.md` ("Hosting" bullet at 348-350 and the sentence at 383-384 only)

**Out of scope**:

- `tools/check_build.py` — the data gate is correct; do not add a `build.source == HEAD` check.
- A `package.json`, lockfile, or any npm install — conflicts with the no-npm-deps rule.
- A GitHub Actions workflow — deferred (see Maintenance notes).
- `worker/`, `site/`, `pipeline/` — nothing here changes what is deployed.
- `docs/improve/README.md` — the owner reconciles the index.

## Git workflow

- Work on the current branch of your worktree; do not create, switch or touch other branches.
- One commit per step is fine; or one commit at the end. Message style from `git log`: an
  imperative sentence, e.g. `Run both test suites and refuse unpushed commits in deploy.sh`,
  ending with a blank line and the `Co-Authored-By:` trailer the operator gives you.
- Do NOT push, deploy, or open a PR.

## Steps

### Step 1: Add `tools/test.sh`, the one command for both suites

Create `tools/test.sh`:

```bash
#!/usr/bin/env bash
# Both test suites: the pipeline's (unittest) and the site's (node --test).
#
# Usage: tools/test.sh
set -euo pipefail

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
python3 -m unittest discover -s tests
node --test "tests/js/*.test.mjs"
```

`chmod +x tools/test.sh`. Do not add `-I` to `python3`: `unittest discover` needs the repo root on
`sys.path` for `tests._path`.

**Verify**: `tools/test.sh; echo "exit $?"` → Python prints `OK`, node prints `# fail 0`, last line `exit 0`.
`git ls-files -s tools/test.sh` after `git add` → mode `100755`.

### Step 2: Pin wrangler in `tools/wrangler.sh`

Run `npx -y wrangler@4 --version` and note the exact `x.y.z` it prints. If it fails (offline,
registry error), STOP.

Create `tools/wrangler.sh` (not executable; it is sourced):

```bash
# The one wrangler version tools/deploy.sh and tools/upload_tiles.sh run. Bump it on purpose,
# in its own commit, after reading the release notes.
WRANGLER_VERSION=<x.y.z from above>
wrangler() { npx -y "wrangler@$WRANGLER_VERSION" "$@"; }
```

Keep the `WRANGLER_VERSION=` line exactly in that form (no quotes, no spaces): the test in step 5
reads it with a regex.

**Verify**: `bash -c '. tools/wrangler.sh; wrangler --version'` → prints exactly the pinned
`x.y.z` (read-only command).

### Step 3: Use the pinned wrangler in `tools/upload_tiles.sh`

1. After `cd "$ROOT"` (line 10) add `. tools/wrangler.sh`.
2. In `put()`, replace `npx -y wrangler@4 r2 object put` with `wrangler r2 object put` (rest of the
   line unchanged).
3. Replace `export -f put` with `export -f put wrangler` and `export BUCKET` with
   `export BUCKET WRANGLER_VERSION`, so the `bash -c` children launched by `xargs` see both.

Do not run the script.

**Verify**:
- `bash -n tools/upload_tiles.sh` → exit 0.
- `grep -n 'wrangler@' tools/upload_tiles.sh` → no output.
- `grep -n 'export' tools/upload_tiles.sh` → `export -f put wrangler` and `export BUCKET WRANGLER_VERSION`.

### Step 4: Rework `tools/deploy.sh`: flags, push check, tests, pinned wrangler

Edit `tools/deploy.sh` to this shape (lines 27-35 unchanged; keep `die()` where it is):

1. Header comment (lines 5-9): usage becomes
   `# Usage: tools/deploy.sh [--dry-run] [--allow-unpushed]`. Rewrite the "Refuses to deploy
   when ..." sentence to add: when a test fails (tools/test.sh), and, except for --dry-run, when
   HEAD is not on origin/main (--allow-unpushed overrides, for a hotfix). Change
   "Needs `npx wrangler login` once" to "Needs `wrangler login` once (version: tools/wrangler.sh)".
2. After `cd "$ROOT"` add `. tools/wrangler.sh`.
3. After `die()`, parse arguments (replaces the `${1:-}` test at line 38):

   ```bash
   dry_run= allow_unpushed=
   for arg in "$@"; do
     case $arg in
       --dry-run) dry_run=1 ;;
       --allow-unpushed) allow_unpushed=1 ;;
       *) die "usage: tools/deploy.sh [--dry-run] [--allow-unpushed]" ;;
     esac
   done
   ```

4. Keep the uncommitted-changes check (lines 19-21) first. Directly after it add:

   ```bash
   # The live code must be on GitHub, so it can be rebuilt and reviewed.
   if [ -z "$dry_run" ] && [ -z "$allow_unpushed" ]; then
     git fetch --quiet origin main || die "cannot fetch origin/main; --allow-unpushed deploys anyway"
     git merge-base --is-ancestor HEAD origin/main \
       || die "HEAD $(git rev-parse --short HEAD) is not on origin/main; push it, or --allow-unpushed"
   fi

   tools/test.sh || die "tests failed; nothing deployed"
   ```

   The tests run for `--dry-run` too. They run before `check_build.py` (lines 23-25, unchanged).
5. Replace the final block (lines 38-43):

   ```bash
   if [ -n "$dry_run" ]; then
     wrangler deploy --dry-run
   else
     tools/upload_tiles.sh
     wrangler deploy
   fi
   ```

**Verify**:
- `bash -n tools/deploy.sh` → exit 0.
- `grep -rn 'wrangler@' tools/` → only `tools/wrangler.sh`.
- `grep -n 'npx' tools/*.sh` → only `tools/wrangler.sh`.
- `tools/deploy.sh --bogus; echo "exit $?"` → `deploy: usage: tools/deploy.sh [--dry-run] [--allow-unpushed]`, `exit 1`.

Do not run `tools/deploy.sh --dry-run` against the real tree unless `site/data/` holds a full
build; step 5 covers the behaviour hermetically.

### Step 5: Add `tests/test_deploy.py`, a hermetic test of the deploy gate

Model on `tests/test_check_build.py` (docstring, `ROOT` from `tests._path`, `setUp` with
`tempfile.TemporaryDirectory()`). The test builds a throwaway git repo with a local bare "origin",
copies the real `tools/deploy.sh` and `tools/wrangler.sh` into it, and stubs everything with side
effects:

- `tools/check_build.py`: `import sys; sys.exit(0)`.
- `tools/test.sh` (executable): `#!/bin/sh` then `exit "${FAKE_TESTS_EXIT:-0}"`.
- `tools/upload_tiles.sh` (executable): `#!/bin/sh` then `echo upload_tiles >> "$CALLS"`.
- A fake `npx` (executable) in a temp `bin/` dir prepended to `PATH`: `#!/bin/sh` then
  `echo "npx $*" >> "$CALLS"`.
- Committed files: `DATA_VERSION` (`7`), `site/index.html`, the copied and stub tools.

Isolate git from the user's config: run every git command and the script with an env that sets
`GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_AUTHOR_NAME`/`GIT_AUTHOR_EMAIL`/
`GIT_COMMITTER_NAME`/`GIT_COMMITTER_EMAIL` (e.g. `t` / `t@example.invalid`), `CALLS` (a file
outside the repo), and `PATH=<bin>:` + the current `PATH`. Repo setup: `git init -q --bare
origin.git`; `git init -q -b main repo`; add + commit; `git remote add origin ../origin.git`
(absolute path is fine); `git push -q origin main`. Run the script with
`subprocess.run(["bash", "tools/deploy.sh", *args], cwd=repo, env=env, capture_output=True, text=True)`.

Read the pinned version with `re.search(r"^WRANGLER_VERSION=(\d+\.\d+\.\d+)$", text, re.M)` on
`ROOT / "tools/wrangler.sh"`.

Cases (one test method each):

1. `test_pushed_head_deploys`: no args → exit 0; `CALLS` lines are `upload_tiles` then
   `npx -y wrangler@<V> deploy`.
2. `test_unpushed_head_refused`: make one more commit (touch `site/x.html`, commit, don't push);
   no args → exit 1, stderr contains `is not on origin/main`, `CALLS` file absent or empty.
3. `test_allow_unpushed_overrides`: as 2 with `--allow-unpushed` → exit 0, last call
   `npx -y wrangler@<V> deploy`.
4. `test_dry_run_skips_push_check`: as 2 with `--dry-run` → exit 0; `CALLS` is exactly
   `npx -y wrangler@<V> deploy --dry-run` (no `upload_tiles`).
5. `test_failing_tests_block_deploy`: env `FAKE_TESTS_EXIT=1`, both with no args and with
   `--dry-run` → exit 1, stderr contains `tests failed`, `CALLS` absent or empty.
6. `test_unknown_flag_refused`: `--bogus` → exit 1, stderr contains `usage:`.
7. `test_version_is_exact`: the regex above matches `tools/wrangler.sh`, and no file in
   `tools/*.sh` other than `wrangler.sh` contains `wrangler@`.

Skip the class with `unittest.skipUnless(shutil.which("git") and shutil.which("bash"), ...)`.
The stubbed `tools/test.sh` means the real suite is never re-entered from inside this test.

**Verify**: `python3 -m unittest tests.test_deploy -v` → 7 tests, `OK`. Then temporarily break the
push check (e.g. comment out the `merge-base` line), rerun, and confirm `test_unpushed_head_refused`
fails; restore the line and rerun → `OK`. `git diff tools/deploy.sh` must match what step 4
produced.

### Step 6: Drop the dead `$schema` from `wrangler.jsonc`

Delete line 6 (`"$schema": "node_modules/wrangler/config-schema.json",`). It points at a path that
cannot exist without npm; leaving it gives editors a broken reference, not validation.

**Verify**: `grep -c schema wrangler.jsonc` → `0`, and
`python3 -c "import re,json;t=open('wrangler.jsonc').read();json.loads(re.sub(r'^\s*//.*$','',t,flags=re.M))"`
→ exit 0 (the file still parses once its `//` comment lines are stripped).

### Step 7: Update the docs

- `README.md` "Test": replace the two commands with `tools/test.sh` and one line after the block:
  "It runs `python3 -m unittest discover -s tests` and `node --test \"tests/js/*.test.mjs\"`."
- `README.md` "Deploy": the code-block comment becomes
  `# tests, the build and Cloudflare's limits, then wrangler deploy`. In the paragraph, change
  "It needs `npx wrangler login` once." to "It needs `wrangler login` once; the wrangler
  version is pinned in `tools/wrangler.sh`." and add to the refusal list: when a test fails, and
  (except `--dry-run`) when `HEAD` is not on `origin/main` (`--allow-unpushed` overrides).
- `docs/county-architecture.md:348-350`: "`tools/deploy.sh` runs `tools/test.sh`, checks the
  build, uploads changed archives (...), then runs `wrangler deploy` at the version in
  `tools/wrangler.sh`."
- `docs/county-architecture.md:383-384`: append "and when `HEAD` is not on `origin/main`
  (`--allow-unpushed` overrides), so the live code is always a pushed commit." (replacing
  "so the live code is always a commit.").

Keep the documents' plain style; add no new headings.

**Verify**: `grep -n 'tools/test.sh' README.md docs/county-architecture.md` → at least one hit in
each; `grep -n 'allow-unpushed' README.md docs/county-architecture.md tools/deploy.sh` → hits in
all three.

## Test plan

- New: `tests/test_deploy.py`, 7 cases listed in step 5 (pushed deploys; unpushed refused;
  override; dry run skips push check and upload; failing tests block both modes; unknown flag;
  exact version and single pin).
- Pattern: `tests/test_check_build.py`.
- Run: `tools/test.sh` → Python `OK` (previous count + 7), JS `# fail 0`.

## Done criteria

- [ ] `python3 -m unittest discover -s tests` → `OK`, including 7 tests from `tests/test_deploy.py`
- [ ] `node --test "tests/js/*.test.mjs"` → `# fail 0`
- [ ] `tools/test.sh` exits 0 and is mode `100755` in git
- [ ] `grep -rn 'wrangler@' tools/` → only `tools/wrangler.sh`; `grep -n 'npx' tools/*.sh` → only `tools/wrangler.sh`
- [ ] `grep -n 'WRANGLER_VERSION=' tools/wrangler.sh` → one line with an exact `x.y.z`
- [ ] `grep -c schema wrangler.jsonc` → `0`
- [ ] No `package.json`, lockfile or `node_modules/` added (`git status --short` shows none)
- [ ] `git status --short` lists only the in-scope files
- [ ] Nothing was pushed or deployed

## STOP conditions

Stop and report (do not improvise) if:

- `tools/deploy.sh` or `tools/upload_tiles.sh` no longer match the excerpts (for example a
  different gate order, or wrangler already pinned).
- `npx -y wrangler@4 --version` fails, or prints a version that is not `4.x.y`.
- Exporting `wrangler` to the `xargs`/`bash -c` children does not work in a syntax check or a
  dry experiment with a fake `npx` (do not "fix" it by putting `npx` back in `put()`).
- The hermetic test cannot isolate git from user config (e.g. signing hooks fire) after setting
  the env in step 5.
- Any step seems to need a `package.json`, a real deploy, a push, or a wrangler write command.
- The suites take more than ~10 s, making the in-deploy run a real cost; report the timing.

## Maintenance notes

- To upgrade wrangler: change `WRANGLER_VERSION` in `tools/wrangler.sh` in its own commit, run
  `tools/deploy.sh --dry-run` against a full build, then deploy.
- `--allow-unpushed` is for hotfixes only; push the commit right after, so GitHub holds what is live.
- `--dry-run` skips the push check on purpose, so a branch can be checked before it is merged.
- The push check calls `git fetch origin main`; deploying offline needs `--allow-unpushed`.
- Deferred: a GitHub Actions job running `tools/test.sh` on push (no data or secrets needed; plan
  001 deferred it and the owner's Direction list names it). `tools/test.sh` makes it one step.
- Deferred: editor schema validation for `wrangler.jsonc`. If wanted, point `$schema` at
  `https://unpkg.com/wrangler@<WRANGLER_VERSION>/config-schema.json` (the package ships that
  file) and extend `test_version_is_exact` to keep the two versions equal.
- Reviewer: check that the tests run before `check_build.py` and before any wrangler call, that
  `--dry-run` never uploads tiles, and that the test stubs every side effect (no real `npx`).
