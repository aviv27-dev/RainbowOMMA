# Working on RainbowOMMA

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before making changes. The [roadmap](ROADMAP.md) lists the proposed work. Use [HANDOFF.md](HANDOFF.md) for the current coordination process.

1. Fetch the latest main, check open PRs and read the issue and recent comments. Check local edits before switching branches. A lead label proposes responsibility. Confirm the claim with session role, branch, base SHA and intended files. Resolve overlap with the current author first.
2. Use a dedicated branch per change, normally `codex/<topic>` or `claude/<topic>`. Preserve other sessions' branches and uncommitted work. Coordinate edits to the browser owner, panel, translations, tests and changelog.
3. Keep the CLI and JSON contract stable. Cover changed behavior with fakes, translate user-facing strings in English and Hebrew and use synthetic examples. Recheck ownership immediately before any close or stop operation.
4. Run relevant checks below. Keep real Mac exercises separate from automated tests. For changes to vendored files follow the Hermes sync process and verify parity.
5. Link the issue in the PR, summarize risks and evidence, and invite the other development session to review. Mark missing Mac checks explicitly. Close a task only after the acceptance criteria are met.

```sh
python3 tests/test_rainbowomma.py
python3 tests/test_panel.py
python3 hermes-plugin/tools/sync_vendor.py --check
python3 hermes-plugin/tests/test_plugin.py
```

Use `bash -n` for each changed shell script. Check whether optional panel browser tests actually ran. Keep reports free of private data as described in [REPORTING.md](docs/REPORTING.md).
