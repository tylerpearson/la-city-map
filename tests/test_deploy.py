"""tools/deploy.sh: the deploy gate runs the tests, refuses a HEAD that is not on origin/main, and
runs the one pinned wrangler. Everything with side effects is stubbed in a throwaway repo."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests._path import ROOT

STUBS = {
    "tools/check_build.py": "import sys; sys.exit(0)\n",
    "tools/test.sh": '#!/bin/sh\nexit "${FAKE_TESTS_EXIT:-0}"\n',
    "tools/upload_tiles.sh": '#!/bin/sh\necho upload_tiles >> "$CALLS"\n',
}


def wrangler_version():
    m = re.search(r"^WRANGLER_VERSION=(\d+\.\d+\.\d+)$", (ROOT / "tools/wrangler.sh").read_text(), re.M)
    return m.group(1)


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
class DeployGate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.repo = base / "repo"
        self.calls = base / "calls.txt"
        bindir = base / "bin"
        bindir.mkdir()
        self.write(bindir / "npx", '#!/bin/sh\necho "npx $*" >> "$CALLS"\n', exe=True)
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "CALLS": str(self.calls), "PATH": f"{bindir}:{os.environ['PATH']}",
        }
        self.env.pop("FAKE_TESTS_EXIT", None)
        self.git(base, "init", "-q", "--bare", "origin.git")
        self.git(base, "init", "-q", "-b", "main", "repo")
        self.write(self.repo / "DATA_VERSION", "7\n")
        self.write(self.repo / "site/index.html", "<html></html>\n")
        for name in ("deploy.sh", "wrangler.sh"):
            self.write(self.repo / "tools" / name, (ROOT / "tools" / name).read_text())
        for rel, text in STUBS.items():
            self.write(self.repo / rel, text, exe=rel.endswith(".sh"))
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "init")
        self.git(self.repo, "remote", "add", "origin", str(base / "origin.git"))
        self.git(self.repo, "push", "-q", "origin", "main")

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def write(path, text, exe=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if exe:
            path.chmod(0o755)
        return path

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def deploy(self, *args, **env):
        return subprocess.run(["bash", "tools/deploy.sh", *args], cwd=self.repo, env={**self.env, **env},
                              capture_output=True, text=True)

    def commit_unpushed(self):
        self.write(self.repo / "site/x.html", "x\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "local only")

    def recorded(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_pushed_head_deploys(self):
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded(), ["upload_tiles", f"npx -y wrangler@{wrangler_version()} deploy"])

    def test_unpushed_head_refused(self):
        self.commit_unpushed()
        r = self.deploy()
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not on origin/main", r.stderr)
        self.assertEqual(self.recorded(), [])

    def test_allow_unpushed_overrides(self):
        self.commit_unpushed()
        r = self.deploy("--allow-unpushed")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded()[-1], f"npx -y wrangler@{wrangler_version()} deploy")

    def test_dry_run_skips_push_check(self):
        self.commit_unpushed()
        r = self.deploy("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded(), [f"npx -y wrangler@{wrangler_version()} deploy --dry-run"])

    def test_failing_tests_block_deploy(self):
        for args in ((), ("--dry-run",)):
            with self.subTest(args=args):
                r = self.deploy(*args, FAKE_TESTS_EXIT="1")
                self.assertEqual(r.returncode, 1)
                self.assertIn("tests failed", r.stderr)
                self.assertEqual(self.recorded(), [])

    def test_unknown_flag_refused(self):
        r = self.deploy("--bogus")
        self.assertEqual(r.returncode, 1)
        self.assertIn("usage:", r.stderr)

    def test_version_is_exact(self):
        self.assertRegex(wrangler_version(), r"^\d+\.\d+\.\d+$")
        for path in (ROOT / "tools").glob("*.sh"):
            if path.name != "wrangler.sh":
                self.assertNotIn("wrangler@", path.read_text(), path.name)


if __name__ == "__main__":
    unittest.main()
