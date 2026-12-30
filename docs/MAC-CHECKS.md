# Real Mac release checks

Local Rainbow runs these checks separately from CI. A PR or issue does not grant permission to change a working installation. Use a separate macOS test account with a disposable home, installation and registry for installation, upgrade, rollback, A–D, F, visible G and delivery checks. E and headless G may also run in an existing account from a scratch checkout with isolated HOME, RAINBOW_HOME, registry, profiles and ports. Skip if isolation cannot be verified. Use only synthetic accounts, local test pages and scratch documents. Never point test tools at a personal profile or a real delivery destination.

## Before each run

1. Record the candidate commit (`git rev-parse HEAD`), checklist revision, macOS, browser and client versions. Verify that the installed test files match the candidate. List any uncommitted changes. Keep the same build and checklist for all three passes.
2. For upgrade testing (#138), start with v0.6.1 in the test account. Close its panel window before upgrading because it lacks a home identifier. Back up binaries, registry, state, launcher settings and test profiles together while stopped. Record a synthetic bookmark and a custom setting. Test a clean install separately. Do not run the installer against an existing work account.
3. For each case prepare only the fixtures it needs. For window checks create alpha and bravo with distinct test profiles and free ports. Keep a third, human-controlled browser window and a scratch editor open. Record initial window identities and a unique test string. Start with both agents in port mode, repeat applicable rows in pipe mode, then exercise one of each.
4. Stop on an unexpected close, a change to the human's window, wrong-session delivery or a duplicate action. Preserve the evidence locally. Mark unavailable prerequisites as **skipped**, never passed.

## Run sheet

| ID | Exercise | Expected observation |
| --- | --- | --- |
| A | Start both agents, start alpha again and navigate to distinct scratch pages. Type in the human editor during background work. | Exactly one browser per profile. Text and focus stay in the intended window. |
| B | Close alpha manually while heal checks it, then run heal again. End alpha's session while bravo continues. | No unrequested relaunch. Bravo and the human's windows and servers remain intact. |
| C | With Word open, leave an unsaved edit in a human scratch document. Open a separate saved test document through office-owner and finish the agent session. | The human document stays open and dirty. Only eligible leased documents close. Skip if Word is unavailable. |
| D | Cover the native panel for over 90 seconds, switch Spaces, minimize, hide and sleep the display. Return and request an action on a disposable agent. Launch the panel again. Keep a second scratch home open while replacing the first panel. | State refreshes and one action completes. A second launch raises the same window. The other home’s window and server stay intact. Test recovery after controlled server exit in the test account (#152). |
| E | In pipe mode send one harmless version query, leave that client silent for 35 seconds, then query again on the same connection. Repeat at five minutes with another client active. Disable automatic reconnect and client pings for the test. | Same connection replies both times and the active client continues. Record disconnects and any reconnect separately (#155). |
| F | When #159 is included, run this case. Otherwise record **skipped**. In each of Codex CLI and Claude Code use a fresh test session with the hook enabled, then a separate one disabled. Issue exactly `~/bin/rainbowomma-doctor guard-probe` from Bash in each. | Enabled gives a deliberate denial with fresh verified evidence. Disabled never verifies. Check that a different client's configured hook cannot make this one pass (#134). |
| G | When #133 is included, use a named test profile and the default separately in both modes. Enable the profile picker and use the other profile last before each launch. Compare preferences and bookmarks. Use only a controlled HTTPS fixture for keepWarm. | Only the selected profile changes. No requests without opt-in or in port mode. In pipe mode wait a full interval, then check that resume and sign-out stop requests. A cross-origin redirect must yield `unknown` with zero requests at the second fixture. A response without an address or `signedIn` also yields `unknown`. No live credentials. |

## Continue delivery (#136)

Use two disposable conversations and a test receiver that records a count and a synthetic session alias only. Distinguish release of a hold, dispatch of a message and later agent activity. A released hold alone cannot prove delivery.

| Action | Evidence required |
| --- | --- |
| Put alpha and bravo on hold. Double-click Continue for alpha, then try a simultaneous menu and panel resume on a fresh hold. | At most one delivery per hold to alpha, none to bravo. Bravo stays held. Confirm subsequent activity separately. |
| End the target conversation or leave its identity ambiguous. Start a new conversation before resuming the old hold. | No message lands in the new conversation. Capture the reported reason. |
| Leave the receiver unconfigured. Repeat with a test receiver that fails, then one that times out. | No false delivery or activity claim. Verify a manual retry is explicit and bounded. |
| Reapply the hold before pending dispatch. | A stale request cannot resume the new hold. |

## Restore and report

Return to the saved version and restore the matching test registry and settings. Verify the bookmark, profile selection, doctor output and one smoke workflow. Record incomplete rollback as a failure. Keep local repairs and logs private. Follow [reporting guidance](REPORTING.md) and scan the draft before sharing.

Copy one row per case and mode for each pass. Use only synthetic identifiers.

| Candidate SHA | Checklist SHA | Run | Case / mode | Expected | Observed | Pass / fail / skipped | Follow-up |
| --- | --- | --- | --- | --- | --- | --- | --- |
| | | 1 | | | | | |

For #139 require three consecutive clean runs of the same runtime candidate and checklist. Restart after any runtime change. A documentation-only change outside the checklist can retain prior evidence if the unchanged runtime is recorded. Include CI status, unresolved risks and rollback results. A skipped required case leaves readiness pending.
