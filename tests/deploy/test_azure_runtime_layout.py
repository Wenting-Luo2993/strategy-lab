"""Source-cleanliness regressions using only disposable Git/runtime fixtures."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


DEPLOY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
RUNTIME_PATHS = ("data", "logs", "state", "runtime", "secrets")


class AzureRuntimeLayoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.excludes = self.root / "empty-excludes"
        self.excludes.touch()
        self.hooks = self.root / "empty-hooks"
        self.hooks.mkdir()
        self.repo = self.root / "source"
        self.deploy = self.repo / "deploy" / "ibkr-docker"
        self.deploy.mkdir(parents=True)
        shutil.copyfile(DEPLOY / ".gitignore", self.deploy / ".gitignore")
        shutil.copytree(DEPLOY / "examples", self.deploy / "examples")
        self.examples = {
            path.name: path.read_bytes()
            for path in (self.deploy / "examples").iterdir()
        }
        self.assertEqual(
            set(self.examples), {"ib-gateway.env.example", "trading-bot.env.example"}
        )
        self.source = self.deploy / "source.py"
        self.source.write_bytes(b"# Synthetic tracked deployment source.\n")
        self.git("init", "--quiet")
        self.git("add", ".")
        self.git(
            "-c", "user.name=Layout Regression",
            "-c", "user.email=layout@example.invalid",
            "-c", "commit.gpgsign=false",
            "commit", "--quiet", "-m", "Synthetic clean source layout",
        )
        self.assert_clean()

    def git(self, *args, check=True):
        # Never inherit a caller's real repository/index or global ignore rules.
        environment = {
            key: value for key, value in os.environ.items()
            if not key.upper().startswith("GIT_")
        }
        return subprocess.run(
            ["git", "-c", "core.autocrlf=false", "-c", f"core.excludesFile={self.excludes}",
             "-c", f"core.hooksPath={self.hooks}", *args],
            cwd=self.repo, env=environment, capture_output=True, text=True,
            check=check, timeout=30,
        )

    def assert_clean(self):
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all").stdout, "")
        self.assertEqual(self.git("diff", "--quiet", "HEAD", "--", check=False).returncode, 0)
        self.assertEqual(self.git("diff", "--cached", "--quiet", check=False).returncode, 0)
        for name, content in self.examples.items():
            path = self.deploy / "examples" / name
            self.assertEqual(path.read_bytes(), content)
            self.assertEqual(
                self.git("ls-files", "--error-unmatch", path.relative_to(self.repo).as_posix())
                .returncode, 0,
            )

    def test_runtime_directories_and_files_keep_source_clean(self):
        for name in RUNTIME_PATHS:
            directory = self.deploy / name
            directory.mkdir()
            (directory / "synthetic-runtime").write_bytes(b"synthetic\n")
        (self.deploy / "deploys.log").write_bytes(b"synthetic deployment record\n")
        self.assert_clean()

    def test_runtime_symlinks_and_credential_promotion_keep_examples_and_source_clean(self):
        persistent = self.root / "persistent"
        for name in ("data", "logs", "state", "runtime"):
            (persistent / name).mkdir(parents=True)
        generations = persistent / "runtime" / "credentials"
        for generation in ("initial", "replacement"):
            directory = generations / generation
            directory.mkdir(parents=True)
            for filename in ("ib-gateway.env", "trading-bot.env", "tws_password"):
                (directory / filename).write_bytes(generation.encode("ascii"))
        try:
            (self.deploy / "data").symlink_to(persistent / "data", target_is_directory=True)
        except OSError as exc:
            if os.name == "nt" and exc.winerror == 1314:
                self.skipTest("Windows symlink privilege unavailable; run on native Linux")
            raise
        for name in ("logs", "state", "runtime"):
            (self.deploy / name).symlink_to(persistent / name, target_is_directory=True)
        secrets = self.deploy / "secrets"
        secrets.symlink_to(generations / "initial", target_is_directory=True)
        history = persistent / "deploys.log"
        history.write_bytes(b"synthetic deployment record\n")
        (self.deploy / "deploys.log").symlink_to(history)
        self.assert_clean()

        # Match hydration's single pointer promotion without calling any host APIs.
        next_link = self.deploy / ".secrets-next"
        next_link.symlink_to(generations / "replacement", target_is_directory=True)
        os.replace(next_link, secrets)
        self.assertEqual(secrets.resolve(), generations / "replacement")
        self.assertEqual((secrets / "trading-bot.env").read_bytes(), b"replacement")
        self.assertFalse(next_link.exists())
        self.assert_clean()

    def test_tracked_source_and_example_edits_still_fail_dirty_checks(self):
        example = self.deploy / "examples" / "trading-bot.env.example"
        for path in (self.source, example):
            path.write_bytes(path.read_bytes() + b"# Synthetic source edit.\n")
        expected = {
            path.relative_to(self.repo).as_posix() for path in (self.source, example)
        }
        self.assertEqual(
            set(self.git("diff", "--name-only", "HEAD", "--").stdout.splitlines()), expected
        )
        self.assertEqual(self.git("diff", "--quiet", "HEAD", "--", check=False).returncode, 1)
        self.git("add", ".")
        self.assertEqual(self.git("diff", "--cached", "--quiet", check=False).returncode, 1)

    def test_ignores_do_not_hide_unrelated_source_paths(self):
        for relative in ("data-source.py", "secrets.example", "nested/data/source.py"):
            path = self.deploy / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"# Synthetic untracked source.\n")
        self.assertEqual(
            set(self.git("ls-files", "--others", "--exclude-standard").stdout.splitlines()),
            {
                "deploy/ibkr-docker/data-source.py",
                "deploy/ibkr-docker/secrets.example",
                "deploy/ibkr-docker/nested/data/source.py",
            },
        )


if __name__ == "__main__":
    unittest.main()
