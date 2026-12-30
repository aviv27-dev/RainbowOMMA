# RainbowOMMA development plan

[Enterprise Readiness](docs/ENTERPRISE-READINESS.md) is a parallel track for scoped permissions, timed escalation and isolation tests with synthetic data.

[תוכנית העבודה בעברית](docs/ROADMAP.he.md) · [Session handoff](HANDOFF.md) · [Contribution rules](CONTRIBUTING.md)

The first goal is a full work session with two agents and a human on one Mac. The human can verify protection, take control and resume the correct conversation once. Personal windows and unsaved work stay intact.

This is a proposed six-week cycle starting from aa62be7. Dates and versions depend on evidence from a real Mac. Issue comments track current ownership and progress. Labels indicate proposed leads, with `verify:mac` for local Rainbow checks.

| Priority | Target | Lead | Issue |
| --- | --- | --- | --- |
| P0 | 0.7 · weeks 1–2 | Codex | [#134 Verify the Guard in the current agent session](https://github.com/aviv27-dev/RainbowOMMA/issues/134) |
| P0 | 0.7 · weeks 1–2 | Codex | [#135 Build an opt-in real Mac regression checklist](https://github.com/aviv27-dev/RainbowOMMA/issues/135) |
| P0 | 0.7 · weeks 1–2 | Codex | [#136 Verify Continue delivery across concurrent sessions](https://github.com/aviv27-dev/RainbowOMMA/issues/136) |
| P0 | 0.7 · weeks 1–2 | Claude Cloud | [#137 Validate Chrome profile selection and waiting behavior in PR #133](https://github.com/aviv27-dev/RainbowOMMA/issues/137) |
| P0 | 0.7 · weeks 1–2 | Local Rainbow | [#138 Rehearse installation, upgrade, rollback and local fault reporting](https://github.com/aviv27-dev/RainbowOMMA/issues/138) |
| P0 | 0.7 · weeks 1–2 | Codex | [#139 Prepare the 0.7.0 release decision](https://github.com/aviv27-dev/RainbowOMMA/issues/139) |
| P1 | Week 1 probe | Claude Cloud | [#140 Evaluate a control bar on macOS](https://github.com/aviv27-dev/RainbowOMMA/issues/140) |
| P1 | 0.8 · weeks 3–4 | Codex | [#141 Add guided agent setup with verification](https://github.com/aviv27-dev/RainbowOMMA/issues/141) |
| P1 | 0.8 · weeks 3–4 | Codex | [#142 Extend the panel with a human intervention queue](https://github.com/aviv27-dev/RainbowOMMA/issues/142) |
| P1 | 0.8 · weeks 3–4 | Claude Cloud | [#143 Add the optional per-window control bar if the probe succeeds](https://github.com/aviv27-dev/RainbowOMMA/issues/143) |
| P1 | After the #140 decision and #162 fix, design agreed, stage 1 only | Claude Cloud | [#163 Let an agent free itself with one computer-use action its person approved](https://github.com/aviv27-dev/RainbowOMMA/issues/163) |
| P1 | 0.9 · weeks 5–6 | Codex | [#144 Extract browser registry and lifecycle decisions incrementally](https://github.com/aviv27-dev/RainbowOMMA/issues/144) |
| P1 | 0.9 · weeks 5–6 | Codex | [#145 Publish an adapter verification matrix](https://github.com/aviv27-dev/RainbowOMMA/issues/145) |
| P1 | 0.9 · weeks 5–6 | Claude Cloud | [#146 Measure local resource use and wait times per agent](https://github.com/aviv27-dev/RainbowOMMA/issues/146) |
| P2 | 1.0 candidate | Codex | [#147 Design role-based permission previews](https://github.com/aviv27-dev/RainbowOMMA/issues/147) · [Offline example](docs/PERMISSION-PREVIEW.md) |
| P2 | 1.0 candidate | Codex | [#148 Evaluate fair queues for shared resources](https://github.com/aviv27-dev/RainbowOMMA/issues/148) |
| P2 | 1.1 candidate | Claude Cloud | [#149 Prototype a human-approved handoff between two agents](https://github.com/aviv27-dev/RainbowOMMA/issues/149) |
| P3 | Future | Codex | [#150 Assess demand for remote and multi-Mac management](https://github.com/aviv27-dev/RainbowOMMA/issues/150) |

## Sequence and release decisions

- Start Guard verification and the real Mac checklist in parallel. Review [PR 133](https://github.com/aviv27-dev/RainbowOMMA/pull/133) against the proposed release scope. Include the profile and wait checks if it ships. Continue delivery and rollback checks precede the release decision.
- Include the panel lifetime fix [#152](https://github.com/aviv27-dev/RainbowOMMA/pull/152) and idle pipe fix [#157](https://github.com/aviv27-dev/RainbowOMMA/pull/157) in candidate checks. PR 133 is optional pending Mac results.
- Proposed 0.7 gate: green CI, three consecutive clean runs of the same candidate SHA and checklist on a real Mac (restart after runtime changes, retain results across documentation-only edits), no duplicate resumes or interference with another session, a tested rollback and documented remaining risks. The control bar probe is independent.
- Build guided setup after hook verification. Build the intervention queue after resume semantics are tested. Ship a control bar only if the probe demonstrates reliable window identity. Show name, status and Continue. Pause currently affects everyone.
- Agree on the design of [#163](https://github.com/aviv27-dev/RainbowOMMA/issues/163) before any code. Start with one agent on synthetic stuck pages, after the #140 decision and the fix for [#162](https://github.com/aviv27-dev/RainbowOMMA/issues/162). If the control bar is a no-go, the question has its own window and the panel. Before going further, a Mac check shows that an ambiguous human input stops it safely, and that one approval triggers only one action on the rechecked control. Each later stage needs repeated success of the one before on a real Mac.
- After PR 133 settles, test path-based imports in the broker, panel, doctor and port-owner, installer coverage and Hermes packaging before extracting modules. Collect a week of local measurements before deciding if contention warrants queues.
- Reassess P2 and P3 after usage evidence. Keep remote access, new infrastructure and broad orchestration out of the initial cycle.
