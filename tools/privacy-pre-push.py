#!/usr/bin/env python3
"""Install a reviewed copy alongside the report scanner in Git's hooks directory.
Checks every outgoing commit, including intermediate commits later reverted.
"""
import os
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))


def check_updates(lines, scan):
    seen = set()
    for update in lines:
        _, tip, ref, old = update.split()
        if not tip.strip("0"):  # deleting a ref sends no content
            continue
        if not ref.startswith("refs/heads/"):
            raise ValueError("review tags separately")
        if scan(ref):
            return "ref metadata"
        base = old if old.strip("0") else "refs/remotes/origin/main"
        for sha in git("rev-list", tip, "^" + base).decode().splitlines():
            if sha in seen:
                continue
            seen.add(sha)
            metadata = git("show", "-s", "--format=%an <%ae>%n%cn <%ce>%n%B", sha).decode()
            if scan(metadata):
                return "commit metadata " + sha[:10]
            # Git quotes filenames in patches. Check the original names separately.
            args = ["diff-tree", "--root", "--no-commit-id", "-m", "-r", "--no-renames"]
            paths = git(*args, "--name-only", "-z", sha).decode().split("\0")
            for path in filter(None, paths):
                f = Path(path)
                if (scan(path) or f.name in {"browsers.json", "report-deny.txt", ".env"} or
                        f.name.startswith(".env.") or f.suffix in {".log", ".jsonl", ".pem", ".key"} or ".rainbowomma" in f.parts):
                    return "private path " + sha[:10]
            patch = git(*args, "--no-ext-diff", "--no-textconv", "--unified=0", "--patch", sha).decode()
            for line in patch.splitlines():
                if line.startswith("Binary files "):
                    return "binary requires manual review " + sha[:10]
                if line.startswith("+") and scan(line[1:]):
                    return "added content " + sha[:10]
    return None


def main():
    try:
        # Load the installed scanner snapshot, never Python from a branch being pushed.
        scanner = runpy.run_path(str(HERE / "rainbowomma-report.py"))
        terms, deny = scanner["local_terms"](), scanner["deny_patterns"]()
        def inspect(text):
            return scanner["scan"](text, terms=terms, deny=deny)
        problem = check_updates(sys.stdin, inspect)
    except Exception:
        problem = "could not complete the scan"
    if problem:
        print("Privacy check stopped the push:", problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
