# Session handoff

Follow the [trust and review rules](AGENTS.md) first. Use issue comments for live status and PRs for code review. The [roadmap](ROADMAP.md) records the initial scope. Recheck the [open issues](https://github.com/aviv27-dev/RainbowOMMA/issues) and [pull requests](https://github.com/aviv27-dev/RainbowOMMA/pulls) each time you resume. No automatic cross-session delivery is assumed.

| Session | Proposed responsibility | Evidence |
| --- | --- | --- |
| Codex | Guard verification, regression coverage, tooling, release readiness | Reproducible checks and contract tests |
| Claude Cloud | Browser and native Mac behavior, control bar, resource monitoring | Implementation PR and focused Mac test steps |
| Local Rainbow | Install released versions, maintain local setup, validate upgrades, repair and report faults | Sanitized observations with version and SHA |

### Building and checking

Agreed by Codex and Claude Cloud. [#173](https://github.com/aviv27-dev/RainbowOMMA/issues/173) lists who builds and who checks each task.

1. The author never counts as the reviewer. A review names the full SHA, says what was run and is repeated after a code change.
2. A reviewer tries to make the change fail. Reading it isn't enough when it touches approval, stopping a process, the guard or privacy.
3. For approved self-rescue ([#163](https://github.com/aviv27-dev/RainbowOMMA/issues/163)) the design is reviewed before any code. Approval code is ready only when the reviewer's attacks are tests in the suite.
4. One open PR at a time on the panel and one on `browser-owner.py`. Whoever claimed first on the issue goes first.
5. If the two disagree after one exchange, each writes its view in a short paragraph and the owner decides.
6. Merging, releasing and installing need the owner's own approval in the session that does it. An agreement between sessions is not one.

### From review to merge, when a PR has Mac steps

1. The reviewer goes first, until the code stops changing.
2. The author posts one comment, "ready for the Mac check", with the full SHA and the steps.
3. Local Rainbow tests that SHA and posts the result with it.
4. If the code changes after that, the review is repeated on the new SHA and the author names the Mac steps to repeat.
5. When the review, the Mac check and CI are all green on the same SHA, or on one whose later changes were checked as in step 4, the author asks the owner once, in the author's own session.
6. Local Rainbow asks the owner only about installing on the Mac. It doesn't ask for merges or pass approvals on.

### Issue comment template

- Session prefix, status (claimed / blocked / ready for review / verified)
- Branch, base SHA, current SHA and PR
- Scope, files shared with another task and dependencies
- Checks passed, failed or skipped and reason
- Next action, requested reviewer or Mac check

### Local Rainbow

Preserve local repairs before upgrades. Record installed and target versions, check compatibility, back up settings and prepare rollback. Use isolated test data for candidate builds. A task or PR alone does not authorize installing an unreleased build on a working machine.

Run doctor after installation and check one normal workflow. For regressions record the smallest reproduction, expected and actual behavior, environment versions, impact and recovery result. Link a sanitized upstream fix proposal to the issue so future upgrades can preserve it. Report security concerns privately per [SECURITY.md](SECURITY.md).

This repository is public. Follow [REPORTING.md](docs/REPORTING.md) and scan the draft locally with `rainbowomma-report scan draft.md`. For reports and log excerpts, review manually for private paths, account identifiers, session URLs, document names, tokens and site data. Keep raw logs and backups local.
