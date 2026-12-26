# Session handoff

Follow the [trust and review rules](AGENTS.md) first. Use issue comments for live status and PRs for code review. The [roadmap](ROADMAP.md) records the initial scope. Recheck the [open issues](https://github.com/aviv27-dev/RainbowOMMA/issues) and [pull requests](https://github.com/aviv27-dev/RainbowOMMA/pulls) each time you resume. No automatic cross-session delivery is assumed.

| Session | Proposed responsibility | Evidence |
| --- | --- | --- |
| Codex | Guard verification, regression coverage, tooling, release readiness | Reproducible checks and contract tests |
| Claude Cloud | Browser and native Mac behavior, control bar, resource monitoring | Implementation PR and focused Mac test steps |
| Local Rainbow | Install released versions, maintain local setup, validate upgrades, repair and report faults | Sanitized observations with version and SHA |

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
