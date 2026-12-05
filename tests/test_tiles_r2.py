"""tools/upload_tiles.sh and tools/prune_tiles.sh: archives go to R2 under the build's id, and the
upload record drives pruning to the two newest builds. wrangler is a fake npx in a throwaway repo."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests._path import ROOT

BUCKET = "prop13-map-data"
BUILD = "20261204T182316Z"
A, B, C = "20261201T000000Z", "20261202T000000Z", "20261203T000000Z"
RECORD = "data/build/r2-uploaded.txt"


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
class TilesR2(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.repo = base / "repo"
        self.calls = base / "calls.txt"
        bindir = base / "bin"
        bindir.mkdir()
        # The fake wrangler fails a put whose arguments hold $FAIL_KEY, its first $FAIL_TIMES tries
        # (every try when unset).
        self.write(bindir / "npx", '#!/bin/sh\n'
                   'echo "npx $*" >> "$CALLS"\n'
                   'if [ -n "$FAIL_KEY" ]; then case "$*" in *"$FAIL_KEY"*)\n'
                   '  n=$(cat "$FAILS" 2>/dev/null || echo 0); echo $((n + 1)) > "$FAILS"\n'
                   '  [ "$n" -ge "${FAIL_TIMES:-99}" ] || exit 1 ;;\n'
                   'esac; fi\n', exe=True)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                    "CALLS": str(self.calls), "FAILS": str(base / "fails.txt"), "UPLOAD_RETRY_DELAY": "0",
                    "PATH": f"{bindir}:{os.environ['PATH']}"}
        subprocess.run(["git", "init", "-q", str(self.repo)], env=self.env, check=True, capture_output=True)
        for name in ("upload_tiles.sh", "prune_tiles.sh", "wrangler.sh"):
            self.write(self.repo / "tools" / name, (ROOT / "tools" / name).read_text(), exe=True)

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def write(path, text, exe=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if exe:
            path.chmod(0o755)

    def run_tool(self, name, *args, **env):
        return subprocess.run(["bash", f"tools/{name}", *args], cwd=self.repo, env={**self.env, **env},
                              capture_output=True, text=True)

    def recorded(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def calls_for(self, verb):
        return sorted(c for c in self.recorded() if f" r2 object {verb} " in c)

    def record(self):
        return (self.repo / RECORD).read_text().splitlines()

    def write_record(self, *keys):
        self.write(self.repo / RECORD, "".join(f"{k} d41d8cd98f00b204e9800998ecf8427e\n" for k in keys))

    def archives(self, meta):
        self.write(self.repo / "site/data/meta.json", json.dumps(meta))
        self.write(self.repo / "site/data/cells.pmtiles", "cells")
        self.write(self.repo / "site/data/parcels/1-2.pmtiles", "parcel")

    def test_upload_puts_under_the_build_prefix(self):
        self.archives({"build": {"id": BUILD}})
        r = self.run_tool("upload_tiles.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        puts = self.calls_for("put")
        self.assertEqual(len(puts), 2)
        self.assertIn(f"r2 object put {BUCKET}/v/{BUILD}/cells.pmtiles --file site/data/cells.pmtiles ", puts[0])
        self.assertIn(f"r2 object put {BUCKET}/v/{BUILD}/parcels/1-2.pmtiles --file site/data/parcels/1-2.pmtiles ",
                      puts[1])
        self.assertEqual([line.split()[0] for line in self.record()],
                         [f"v/{BUILD}/cells.pmtiles", f"v/{BUILD}/parcels/1-2.pmtiles"])
        self.calls.unlink()
        r = self.run_tool("upload_tiles.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded(), [])

    def test_a_failed_put_keeps_the_others_recorded(self):
        self.archives({"build": {"id": BUILD}})
        r = self.run_tool("upload_tiles.sh", FAIL_KEY="cells.pmtiles")
        self.assertEqual(r.returncode, 1)
        self.assertIn("uploaded 1 of 2", r.stderr)
        self.assertEqual(len([c for c in self.calls_for("put") if "cells.pmtiles" in c]), 3)  # three rounds
        self.assertEqual([line.split()[0] for line in self.record()], [f"v/{BUILD}/parcels/1-2.pmtiles"])
        # The next run sends only what is still missing.
        self.calls.unlink()
        r = self.run_tool("upload_tiles.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        puts = self.calls_for("put")
        self.assertEqual(len(puts), 1)
        self.assertIn(f"{BUCKET}/v/{BUILD}/cells.pmtiles ", puts[0])
        self.assertEqual([line.split()[0] for line in self.record()],
                         [f"v/{BUILD}/cells.pmtiles", f"v/{BUILD}/parcels/1-2.pmtiles"])

    def test_a_put_that_fails_once_is_retried(self):
        self.archives({"build": {"id": BUILD}})
        r = self.run_tool("upload_tiles.sh", FAIL_KEY="cells.pmtiles", FAIL_TIMES="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("uploaded 2 of 2", r.stderr)
        self.assertEqual(len([c for c in self.calls_for("put") if "cells.pmtiles" in c]), 2)
        self.assertEqual(len(self.record()), 2)

    def test_a_changed_archive_replaces_its_line(self):
        self.archives({"build": {"id": BUILD}})
        self.assertEqual(self.run_tool("upload_tiles.sh").returncode, 0)
        self.write(self.repo / "site/data/cells.pmtiles", "cells, rebuilt")
        self.calls.unlink()
        self.assertEqual(self.run_tool("upload_tiles.sh").returncode, 0)
        self.assertEqual(len(self.calls_for("put")), 1)
        self.assertEqual(sorted(line.split()[0] for line in self.record()),
                         [f"v/{BUILD}/cells.pmtiles", f"v/{BUILD}/parcels/1-2.pmtiles"])

    def test_upload_refuses_without_build_id(self):
        self.archives({"dataVersion": 7})
        r = self.run_tool("upload_tiles.sh")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no build id", r.stderr)
        self.assertEqual(self.recorded(), [])

    def test_prune_keeps_unversioned_and_one_build(self):
        self.write_record("cells.pmtiles", "parcels/1-2.pmtiles", f"v/{A}/cells.pmtiles")
        r = self.run_tool("prune_tiles.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")

    def test_prune_lists_unversioned_keys_once_two_builds_exist(self):
        self.write_record("cells.pmtiles", "parcels/1-2.pmtiles", f"v/{A}/cells.pmtiles",
                          f"v/{B}/cells.pmtiles", f"v/{B}/parcels/1-2.pmtiles")
        r = self.run_tool("prune_tiles.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["cells.pmtiles", "parcels/1-2.pmtiles"])
        self.assertEqual(self.recorded(), [])
        r = self.run_tool("prune_tiles.sh", "--delete")
        self.assertEqual(r.returncode, 0, r.stderr)
        # Same file names under a build prefix stay in the record.
        self.assertEqual([line.split()[0] for line in self.record()],
                         [f"v/{A}/cells.pmtiles", f"v/{B}/cells.pmtiles", f"v/{B}/parcels/1-2.pmtiles"])

    def test_prune_delete_removes_the_oldest_build(self):
        keys = [f"v/{b}/{rel}" for b in (A, B, C) for rel in ("cells.pmtiles", "parcels/1-2.pmtiles")]
        self.write_record(*keys)
        r = self.run_tool("prune_tiles.sh")
        self.assertEqual(r.stdout.splitlines(), keys[:2])
        self.assertEqual(self.recorded(), [])
        r = self.run_tool("prune_tiles.sh", "--delete")
        self.assertEqual(r.returncode, 0, r.stderr)
        deletes = self.calls_for("delete")
        self.assertEqual(len(deletes), 2)
        for key, call in zip(keys[:2], deletes):
            self.assertTrue(call.endswith(f"r2 object delete {BUCKET}/{key} --remote"), call)
        self.assertEqual([line.split()[0] for line in self.record()], keys[2:])

    def test_prune_unknown_flag_refused(self):
        r = self.run_tool("prune_tiles.sh", "--bogus")
        self.assertEqual(r.returncode, 1)
        self.assertIn("usage:", r.stderr)


if __name__ == "__main__":
    unittest.main()
