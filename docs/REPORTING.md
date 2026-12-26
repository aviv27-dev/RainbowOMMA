# Filing a bug or a feature request — `rainbowomma-report`

A shared Mac is full of things that say whose Mac it is: the user name, the agents' names, client and project names in
paths, a tailnet's addresses. A bug report written in a hurry carries them all. `rainbowomma-report` sits between the text
and GitHub: it scans the title and the body first, and sends nothing while anything is found.

## Use

```
gh auth login                                   # once
rainbowomma-report scan draft.md                # only the scan: every finding, nothing sent
rainbowomma-report feature --title "…" --body-file draft.md --dry-run
rainbowomma-report feature --title "…" --body-file draft.md
rainbowomma-report bug --title "…" --body-file bug.md
```

Exit codes: `0` sent (or a clean scan / dry run) · `2` refused — a finding, or the template's headings missing · `1` failure
(no `gh`, `gh` refused, an unreadable file). One JSON answer, always: `{"status": "sent" | "would-send" | "refused" | "clean" |
"findings" | "failed", …}`.

## What it checks

1. **The template.** The body must carry the issue template's bold headings, in order — `bug` follows
   `.github/ISSUE_TEMPLATE/bug_report.md`, `feature` follows `feature_request.md` (a test keeps the two lists equal). The
   template's label is set (`bug`, `enhancement`). `gh issue create --template` can't be combined with a body, so the helper
   checks the template itself and passes `--label`.
2. **The privacy scan**, on the title and every line of the body:
   - built in: e-mail addresses (GitHub and Anthropic noreply addresses are fine), home paths (`/Users/<name>`,
     `/home/<name>`; `/Users/you` is fine), private and Tailscale (CGNAT, 100.64/10) addresses, `*.ts.net` names, API keys and
     tokens (`sk-`, `ghp_`, `github_pat_`, `xox…`, `AKIA…`), phone numbers;
   - from this Mac: `$USER`, the computer's name, and every agent name and label in `browsers.json` (the placeholders
     `alpha`, `bravo`, `charlie`, `human` are fine);
   - yours: `$RAINBOW_HOME/report-deny.txt` — one regular expression per line, case-insensitive, `#` for comments; a line
     that isn't a valid expression is matched as plain text. Put client names, project names, case numbers, your domains
     there. This file is yours only: it never goes into the repository and nothing reads it but this helper.

A finding is reported as `body:12: home path` — where, and what kind — never the matched text, so the refusal itself can be
pasted anywhere. Fix the text and run it again; the body is sent exactly as written, never rewritten.

## What it does not do

- It does not redact. A redacted report reads like a puzzle; rewrite the line with the placeholders instead
  (`alpha` / `bravo` / `charlie` / `human`, `~/agents/alpha-profile`, `bank.example`).
- It does not attach logs. Copy only the lines that matter into the body (the scan reads them like the rest).
- It can't know every private word. The scan is a net, not a guarantee: read the body once before sending.

## Before publication

Use synthetic names and the minimum reproduction. Omit machine names, real paths, agent inventories,
session links, tokens, private URLs and raw diagnostics. Review the final rendered text including
automatically inserted attribution. Check images and their metadata separately. The scanner also flags
session links, local hostnames, authorization headers and browser endpoints. Issue submission sends the
same body that passed the scan.

### Optional local Git protection

For a standard clone with a trusted origin/main, review both scripts before copying them. Check
`git config --get core.hooksPath` and the existing hooks first. If a custom path or pre-push hook is
already in use, integrate with that setup instead of replacing it. For an empty default setup:

```sh
hooks="$(git rev-parse --git-common-dir)/hooks"
mkdir -p "$hooks"
cp -n bin/rainbowomma-report.py "$hooks/rainbowomma-report.py"
cp -n tools/privacy-pre-push.py "$hooks/pre-push"
chmod +x "$hooks/pre-push"
```

Use a GitHub noreply author address and a public display name. The installed snapshot excludes commits already on origin/main and, for updates, the previous remote tip.
For merges it checks the commit metadata and new content introduced by the resolution. It checks identities, commit
messages, paths and added lines in each outgoing commit. It stops for binary changes, unreviewed tags
or unreadable history. Review script changes and refresh both copies together. The scanner checks for a registry beside the script first, then at
`~/bin/browsers.json` when present. For a custom install, export `BROWSER_OWNER_REGISTRY` in the
environment that runs Git. A missing explicitly selected registry, malformed registry or unreadable
deny list stops publication. A clone with neither file still uses the built-in checks. Keep the deny list
outside Git. Each clone needs its own setup. API writes, web edits, comments and attachments do not
run local Git hooks. Scan these drafts separately. A clean result cannot establish anonymity.
