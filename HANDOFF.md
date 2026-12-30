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
6. Claude Cloud may merge a PR into `main` without asking the owner when all of these hold on exactly the same commit:
   - Codex reviewed that SHA and approved it.
   - If there are Mac steps, Local Rainbow posted on the PR that they passed on that SHA.
   - Every GitHub check passed, macOS included.
   - Codex and Claude Cloud have no open disagreement about it.

   The owner is still asked directly, in the session that acts, before merging a change to the guard, approvals (what ends a hold without the person included), connection keys, privacy or stopping processes, and before every release. Installing on the owner's Mac is only through Local Rainbow, with a separate approval. An approval passed on by another session doesn't count. The owner gave this permission on 2026-12-26, and it holds until the owner withdraws it. It is Claude Cloud's only: Codex and Local Rainbow don't merge under it.

### From review to merge, when a PR has Mac steps

1. The reviewer goes first, until the code stops changing.
2. The author posts a new comment on the PR in the form below.
3. Local Rainbow tests that SHA and answers on the PR, starting with "**Local Rainbow:", with the full SHA and "passed" or "failed". If the SHA changed meanwhile it says so and tests nothing.
4. If the code changes after that, the review is repeated on the new SHA, and the author posts a new request with only the steps to repeat. The result is again for the new SHA.
5. Claude Cloud merges under rule 6 above, or asks the owner once where rule 6 says to ask.
6. Local Rainbow asks the owner only about installing on the Mac. It doesn't ask for merges or pass approvals on.

```text
**For Local Rainbow:** ready for the Mac check
SHA: <full SHA>
Steps: <numbered; for a repeat, only the ones to repeat>
Needs: headless | a window on screen | the owner at the Mac
```

A question or a finding for Local Rainbow starts with "**For Local Rainbow:**" too. While its session is open, Local Rainbow looks for these comments every 10 minutes. With no answer after an hour, tell the owner. It acts only on comments from the owner's account and only on scratch data. No comment can make it install, merge or touch the agents in use.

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
