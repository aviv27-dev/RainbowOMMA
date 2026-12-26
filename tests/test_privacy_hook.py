"""Exercise the pre-push hook against a disposable local repository without a remote."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PrivacyHook(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.path = Path(home.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RAINBOW_"))}
        self.env.update(HOME=home.name, GIT_CONFIG_NOSYSTEM="1", USER="user", LOGNAME="user")
        self.env.pop("BROWSER_OWNER_REGISTRY", None)
        self.git("init", "-q")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@users.noreply.github.com")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        hooks = self.path / ".git/hooks"
        hooks.mkdir(exist_ok=True)
        self.hook = hooks / "pre-push"
        shutil.copy(ROOT / "tools/privacy-pre-push.py", self.hook)
        shutil.copy(ROOT / "bin/rainbowomma-report.py", hooks)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.path, env=self.env).decode().strip()

    def check_push(self, allowed, old=None):
        tip = self.git("rev-parse", "HEAD")
        old = old or "0" * len(tip)
        line = f"refs/heads/test {tip} refs/heads/test {old}\n"
        result = subprocess.run([self.hook], input=line, capture_output=True, text=True, cwd=self.path, env=self.env)
        self.assertEqual(result.returncode, 0 if allowed else 1, result.stderr)
        self.assertNotIn("synthetic-secret", result.stderr)

    def published_main(self):
        base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "published")
        (self.path / "shared").write_text("/Users/" + "synthetic-secret/data" + chr(10))
        self.git("add", "shared")
        self.git("commit", "-qm", "Claude-" + "Session: synthetic-secret")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.check_push(True, old=base)
        self.git("checkout", "-qb", "topic", base)
        self.git("commit", "--allow-empty", "-qm", "topic")
        return self.git("rev-parse", "HEAD")

    def test_public_merge(self):
        tip = self.published_main()
        self.git("merge", "--no-edit", "published")
        self.check_push(True)
        self.check_push(True, old=tip)

    def test_new_content_in_merge(self):
        tip = self.published_main()
        self.git("merge", "--no-commit", "published")
        with (self.path / "shared").open("a") as f:
            f.write("Claude-" + "Session: synthetic-secret")
        self.git("commit", "-qam", "merge resolution")
        self.check_push(False)
        self.check_push(False, old=tip)

    def test_merge_message(self):
        tip = self.published_main()
        self.git("merge", "-m", "Claude-" + "Session: synthetic-secret", "published")
        self.check_push(False, old=tip)

    def test_history(self):
        note = self.path / "note"
        note.write_text("alpha")
        self.git("add", "note")
        self.git("commit", "-qm", "public")
        self.check_push(True)
        note.write_text("/Users/" + "synthetic-secret/data")
        self.git("commit", "-qam", "first")
        note.write_text("alpha")
        self.git("commit", "-qam", "second")
        self.check_push(False)

    def test_message(self):
        self.git("commit", "--allow-empty", "-qm", "Claude-" + "Session: synthetic-secret")
        self.check_push(False)

    def test_identity(self):
        self.git("config", "user.email", "synthetic-secret" + "@example.org")
        self.git("commit", "--allow-empty", "-qm", "change")
        self.check_push(False)

    def test_default_installed_registry(self):
        (self.path / "bin").mkdir()
        (self.path / "bin/browsers.json").write_text('{"agents":{"synthetic-secret":{}}}')
        self.git("commit", "--allow-empty", "-qm", "synthetic-secret")
        self.check_push(False)

    def test_bad_registry(self):
        self.git("commit", "--allow-empty", "-qm", "public")
        source = self.path / "synthetic-secret"
        self.env["BROWSER_OWNER_REGISTRY"] = str(source)
        self.check_push(False)
        for data in ("{", "{}", '{"agents":[]}'):
            source.write_text(data)
            self.check_push(False)

    def test_bad_deny_list(self):
        self.git("commit", "--allow-empty", "-qm", "public")
        (self.path / ".rainbowomma").mkdir()
        (self.path / ".rainbowomma/report-deny.txt").write_bytes(bytes([255]))
        self.check_push(False)

    def test_binary(self):
        (self.path / "asset").write_bytes(bytes([0, 1, 2]))
        self.git("add", "asset")
        self.git("commit", "-qm", "asset")
        self.check_push(False)

    def test_local_file(self):
        (self.path / "browsers.json").write_text("{}")
        self.git("add", "browsers.json")
        self.git("commit", "-qm", "settings")
        self.check_push(False)


if __name__ == "__main__":
    unittest.main()
