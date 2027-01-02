<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/header-dark.png">
    <img alt="RainbowOMMA" src="docs/brand/header-light.png" width="520">
  </picture>
</p>

<h1 align="center">One Mac, Many Agents</h1>
<p align="center"><b>RainbowOMMA</b> · <b>OMMA</b> = <b>O</b>ne <b>M</b>ac, <b>M</b>any <b>A</b>gents</p>

<p align="center">
  <a href="https://github.com/aviv27-dev/RainbowOMMA/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/aviv27-dev/RainbowOMMA/actions/workflows/tests.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"></a>
  <a href="https://github.com/aviv27-dev/RainbowOMMA/releases"><img alt="release" src="https://img.shields.io/github/v/release/aviv27-dev/RainbowOMMA"></a>
</p>

**Let a human and a whole team of AI agents share one Mac without stepping on each other.**

Your agents drive Chrome, open Word documents and fill in web portals, and you're still on the same Mac doing
your own work. RainbowOMMA keeps that arrangement civil: each agent gets **its own browser in its own color**,
one owner decides who may open or close it, and nothing an agent does can kill your browser or close a document
you're typing in.

![One Mac, three agents: Alpha, Bravo and Charlie each work in their own Chrome, in their own color with their name across the frame, and each moves its own colored cursor](docs/images/rainbow-desktop.png)

<sub>Real screenshots from one Mac (its Chrome happens to run in a right-to-left language). Agent names are placeholders, personal details were removed, the cursors were drawn from Cua Driver's own cursor theme, and terminal output is trimmed where marked `…`.</sub>

---

## Why

Put two or three agents on one machine and the same accidents keep happening:

- **Keystrokes land in the wrong window.** macOS sees every Chrome as one app, so typing meant for your browser can end up in an agent's.
- **Agents kill each other's browsers.** Each one writes its own "keep my browser alive" or "clean up" script. A `pkill -f chrome` in one agent logs another agent out mid-task, and sometimes kills the shell that was about to relaunch it.
- **Documents close under you.** An agent that "closes the active document" in Word can close the one *you* were editing, without saving.
- **You can't tell whose window is whose.** Four identical Chrome windows, and only one of them is yours.

## What it does

RainbowOMMA has one rule: **one owner per resource; everyone else asks it.**

| Resource | Owner | What it guarantees |
|---|---|---|
| Each agent's Chrome (its own profile and DevTools/CDP port) | `browser-owner` | One lock per agent. Starting twice never opens a second Chrome. Agents can't close each other's browser. |
| Documents agents open in Word / Excel / Acrobat / Preview | `office-owner` | Per-document leases. A document is closed only if *that agent* opened it and it's saved. Word → PDF through the real Word, without touching your documents. An app is quit only if `office-owner` launched it itself. |
| Your own Chrome | **you** | Nothing here ever touches it. |

## Quick start

```bash
git clone https://github.com/aviv27-dev/RainbowOMMA.git && cd RainbowOMMA
./install.sh --with-heal --adapter claude-code  # tools into ~/bin, the color-keeping job, your agent's adapter filled in
# moving from a pre-release install? --migrate-from <its old state folder> --dry-run first, then without --dry-run
# --agent-chrome beta (or dev, canary, cft): the agents' browsers run as a Chrome of their own, apart from yours
# or with Homebrew (the repository is its own tap):
#   brew tap aviv27-dev/rainbowomma https://github.com/aviv27-dev/RainbowOMMA && brew install rainbowomma
#   rainbowomma-install --with-heal --adapter claude-code       # the same installer, again after every brew upgrade
$EDITOR ~/bin/browsers.json                    # one row per agent: port, profile, color, label
~/bin/rainbowomma-doctor                       # what's in place, what's missing, and how to fix it
~/bin/rainbowomma-report scan draft.md         # before filing an issue: nothing private in it (docs/REPORTING.md)

~/bin/browser-owner start alpha --by alpha     # paints Alpha's browser and opens it in the background
~/bin/browser-owner list                       # who's up, blocked, hung, or closed by the human
~/bin/browser-owner stop alpha --by human      # only the human closes an agent's browser
install/make-desktop-apps.sh                   # optional: colored open/close icons on the desktop
```

An upgrade first saves the version it replaces, with your edits to the tools, in `~/.rainbowomma/versions` (the last five).
`./install.sh --rollback` goes back to it; add `--dry-run` to see what would change. It never touches `browsers.json`, the
Chrome profiles, keys or state, and prints the name that undoes it.

`./uninstall.sh` takes out what `install.sh` put in (`--purge` also the registry and the state folder). It never touches
the agents' Chrome profiles.

The first time an agent's window opens, macOS asks once whether Terminal (or your agent) may control **System Events**.
Allow it: that is how RainbowOMMA hands the focus back to you. If you don't, everything else still works.

A row in `browsers.json`:

```json
"alpha": { "label": "Alpha", "port": 9222, "profile": "~/agents/alpha-profile", "color": "#FB8C00" }
```

Then tell each agent, in its prompt, skill or rules, to open its browser **only** through
`browser-owner start <name> --by <name>`, and to stop when the answer is `refused`, `closed-by-person`, `blocked`
or `profile-busy`. [Works with your agent](#works-with-your-agent) has ready-made guardrails for 17 agent frameworks, so an
agent can't go around this with its own `pkill`.

Documents work the same way. Tell agents to open Word, Excel and Acrobat documents only through `office-owner`:

```bash
~/bin/office-owner open  --agent alpha --app word ~/Reports/draft.docx
~/bin/office-owner close --agent alpha ~/Reports/draft.docx    # only if Alpha opened it and it's saved
~/bin/office-owner pdf   --agent alpha ~/Reports/draft.docx    # Word → PDF through the real Word
~/bin/office-owner apps                                        # which Office apps run, and who launched them
```

`pdf` converts a uniquely named copy in one fixed work folder (`~/.rainbowomma/word-convert`, or set `OFFICE_WORD_DIR`).
Word's sandbox asks permission once per folder, so **the first conversion on a new Mac shows a Word permission prompt**.
Allow it once and later conversions run without asking.

![office-owner: a lease on a demo document, which apps are running and who launched them, and Word to PDF](docs/images/office-owner.png)

---

## Features

### 🎨 A color for every agent
Each agent's browser wears a **real Chrome theme**: the whole frame is painted in the agent's color, with its name
written across it. One look at the screen tells you whose window is in front, and your own browser can be marked
"HUMAN · free to use".

![Three agent browsers side by side, each with its own color, its own page and its own colored cursor](docs/images/three-agents.png)

### 🧑 The human comes first
- Only the human closes an agent's browser for good. After you close it, restarts by the agent, or by any keep-alive script it runs, are `refused` until you reopen it.
- If you quit an agent's Chrome with ⌘Q, the tool remembers that and doesn't relaunch it behind your back (`closed-by-person`).
- A new agent window that takes focus hands it straight back to whatever you were using.
- An app you launched is never quit. `office-owner` quits only the apps it launched itself, after 10 idle minutes with no documents open. An app that isn't running is never launched just to check on it.

![The human closes Bravo's browser; Bravo and its keep-alive script are refused; only the human reopens it](docs/images/owner-refusal.png)

### 🔌 A port range for every agent
The pain reported most often when several agents share one machine isn't the browser: it's two dev servers fighting
over port 3000, and an agent that frees "its" port by killing whatever holds it. `port-owner` gives every agent its own
range (by default 100 ports from 41000 up, set per agent with `"ports"`), leases a free one on request, and keeps the
usual ports (3000, 5173, 8000, 8080…) for the human. The guardrail refuses `kill-port`, `fuser -k` and
`lsof … | xargs kill`, and, for an agent started with `RAINBOW_AGENT=<name>`, any `--port`, `PORT=` or `docker -p` outside
its own range.

```bash
eval "$(~/bin/port-owner env alpha --name web) npm run dev"   # PORT=41000 npm run dev
~/bin/port-owner who 3000                                       # {"owner": "human", "why": "reserved", "listening": …}
```

### 🧾 Every process has an owner
Start an agent with `~/bin/as-agent alpha claude` (or set `RAINBOW_AGENT=alpha` in its settings) and every process it
starts is marked as its own (`as-agent` registers its root; the guardrail registers the framework above it — no
reading of other processes' environments, which macOS 27 hides). `proc-owner whose <pid>` says whose a process is: an
agent's (by that mark, a marked ancestor, or its Chrome), or not provably any agent's — then it's yours. An agent stops
only what is provably its own: `proc-owner kill <pid> --by alpha`, and the guardrail refuses a plain `kill` of
anything else. When the session ends, `proc-owner reap` stops
the servers it left behind and gives its ports back, but never its browser and never another session's servers.

### 🧾 Receipts, and the human at the keyboard comes first
Every acting command of every owner, and every refusal by the guardrail, leaves one line in
`~/.rainbowomma/logs/receipts.jsonl`: when, what, for which agent, asked by whom, and the answer. `~/bin/receipts
--agent alpha` reads them back. A click or keystroke an agent sends while you're typing would land in your window, so it
waits: the guardrail refuses GUI commands (`osascript … keystroke`, `cliclick`, MCP computer-use actions) until you've
paused for 5 seconds, and the cursor proxy simply holds the action until then. The guardrail also refuses `rm -r` of your
home folder, the whole disk or a system folder.

### 🚦 A stop button, and your agents in the menu bar
`install.sh --with-menubar` adds a [SwiftBar](https://swiftbar.app) item: one dot per agent in its color (filled while its
browser is up). An agent waiting for you comes first, with why and its own **Continue**; then the browsers, each with
"open / bring to front" and "close"; then your controls and the panel. **Pause all agents** (⌘⌥⌃P, or
`~/bin/rainbowomma-pause on`) is the stop button: the guardrail refuses every command and tool call, and the cursor proxy
answers computer-use actions with an error, until you resume. Nothing is killed. The latest receipts are in the menu
too.

### 🖐 One screen, one driver — and you can take it back
The keyboard, the mouse and the window in front are one resource. An agent that drives the foreground (AppleScript
keystrokes, `cliclick`, a foreground computer-use tool) holds a short lease on the screen with every action, so two
agents never type into each other's windows. Cua, which drives apps in the background, doesn't need it.
`screen-owner takeover` (or "Take over the screen" in the menu bar) stops every agent's clicks and keystrokes,
background ones too, until you hand it back.

### ✋ Nothing irreversible without you
Sending through Messages or Mail is refused until you approve it. The agent asks with `rainbowomma-approve ask` (or the
MCP tool `ask_human_approval`): a dialog shows you exactly what will be sent, and "Allow once" lets that exact command
run once within 5 minutes. While the dialog is up, no agent may click, so it can't approve itself.

### 📱 A simulator and a clipboard of its own
`sim-owner lease alpha` gives Alpha its own iOS Simulator (created once as `rainbowomma-alpha`, booted) and its UDID;
the guardrail refuses an agent's `simctl … booted`, another agent's simulator and a shared one in `xcodebuild
-destination`. The system clipboard is yours: a named agent's `pbcopy`, `pbpaste` and AppleScript clipboard are refused,
and `rainbowomma-clip copy|paste alpha` keeps a clipboard of its own.

### 🚫 Apps an agent never drives
By default no agent drives a terminal, System Settings, Keychain Access, Passwords or Activity Monitor, through
AppleScript, `open -a` or a computer-use tool aimed at them. Change the list with `"deniedApps"` at the top of
`browsers.json`, or per agent with `"apps": {"Notes": "deny", "Terminal": "allow"}`.

### 📈 Receipts in your observability stack
`receipts --export-otlp http://localhost:4318` sends every receipt not sent yet to an OpenTelemetry collector (OTLP/HTTP
JSON logs, tagged `gen_ai.agent.name`), so Langfuse, Honeycomb or Grafana show what each agent did on your Mac.

### 🧹 Tabs that keep a core busy get cleaned up
A tab an agent left open can burn a CPU core for days — a live page, an ad loop — and nobody notices.
`browser-owner tabs` measures every tab of every agent's own browser through its CDP port (the renderer's main-thread
time over a few seconds). A tab that stays hot (≥ 10% of a core) for 30 minutes and is stale (open for 6 hours, or on
the same page for 2) is reloaded; if it stays hot for another 30 minutes, it is closed — never the last tab, never one
an agent is attached to, never the human's Chrome or a browser in `tabSweep.exclude` / `managedBy`. Nothing is killed:
reload and close go through CDP. It is a **dry run** until `browsers.json` says `"tabSweep": {"mode": "apply"}`: it
reports what it would do, in its answer and in the log. `install.sh --with-tab-sweep` runs it every 15 minutes, with one
summary a day and a notification for every tab it closes.

**Tabs that must stay.** Some sessions die with their tab, and a person has to enter them again (a smart card and its
PIN, say). List them in your own `browsers.json`, never in the code:
`"keepTabs": [{"match": "*.portal.example", "keep": 1, "why": "smart-card session"}]` at the top level (every agent) or in
an agent's row (that agent only). `match` is a host pattern, or a pattern on the whole address when it has `://`; `keep`
is how many of its tabs stay (the most recently used first). Nothing closes or reloads those: not a finished job, not
the tidy pass, not the sweep.

### 🔐 No open DevTools port (optional: `"cdp": "pipe"`)
In this mode the broker also keeps the tab the agent works in shown — a small extension it loads selects that tab
from inside Chrome, so the window is never raised for it — and, while you are at the Mac, it holds back the agent's
own "bring to front" commands and opens its new tabs in the background, whatever browser tool the agent uses.

Chrome's DevTools port answers any program on the Mac that connects to it. Give an agent `"cdp": "pipe"` in
`browsers.json` and its Chrome starts with `--remote-debugging-pipe` behind `cdp-broker`, the only one holding the pipe:
RainbowOMMA's tools reach it through a socket only you can open (`$RAINBOW_HOME/cdp/<agent>/`), and its MCP server
through the usual port — but only at a WebSocket path with the agent's own token, which `browser-owner mcp-config
<agent>` puts in the entry (`--wsEndpoint`). `/json/*` on that port answers nobody. It keeps out other users, other
programs and web pages; an agent running as you could still read the token file, which the guardrail refuses.

Moving an agent to pipe mode: add `"cdp": "pipe"` to its row, stop its browser (`browser-owner stop <agent> --by human`),
then point its tools at the broker — `browser-owner mcp-config <agent>` for an MCP server, `install.sh --adapter
hermes` for Hermes (its `browser-cdp.<agent>.yaml` then holds the `ws://` address with the token) — and restart them.
`rainbowomma-doctor` names a Hermes still pointing at the plain port.

### 💤 An agent's browser is off unless it's working
By default an agent's Chrome closes when its session ends (`browser-owner finish <agent>`, run by the session-end hook),
and its next start opens a fresh window: last session's abandoned tabs never come back, so the tab in front is always
the one the agent is working in. Its sign-ins stay — they live in its profile, not in its tabs. A browser nobody works
in still stops after `idleMinutes` (default 60), for agents whose framework has no session-end hook.
An agent that must keep a warm session to one site (a portal you signed in to with a smart card, say) gets
`"stayUp": "https://portal.example/home"` in its row: its browser never closes, and at the end of every session every
other tab closes and that tab comes to the front (opened again if it was closed). Never while the agent holds a sign-in
lock; never a `managedBy` browser.

### 🔖 Your bookmarks in every agent's browser (optional)
`"bookmarks": "all"` at the top of `browsers.json`: every time an agent's browser starts, it gets your own Chrome's
bookmarks — the bookmarks bar, shown, and the rest — without signing in to anything there. One-way: what you delete is
gone from theirs at their next start; what an agent bookmarked itself is kept in a folder of its own. Never the other
way. Default `"none"`: their bookmarks are left alone.

### 🧺 A job's tabs close when it ends — after asking
Every job opens a few tabs, and pages open more. `browser-owner job-start alpha` when a job begins; `job-end alpha`
when it's done lists the tabs the job opened (title, site) and asks: `job-keep alpha <id> …` keeps what the agent still
needs (and the tabs those opened), `job-close alpha` closes the rest — or the scheduled tab job does, a minute later,
if nobody answers. Never the browser's last tab, never a tab another client drives, never one that was there before.
MCP tools: `job_start`, `job_end`, `keep_tabs`, `close_job_tabs`. Several tasks at once: add `--task ID` to each.
`browser-owner my-tabs alpha` (`my_tabs`) shows the agent every tab it has, one by one, and which task it belongs to.

### 👀 When nobody's at the Mac, the working agent is in front
`browser-owner presence` answers one question for every tool: is the human here? Yes while a remote-desktop session into
the Mac is open — a headless Mac reached over RustDesk or Screen Sharing: looking without touching is still being there —
or else with input in the last minute and a screen that isn't locked; when it can't tell, it says yes (focus is never
taken on a guess). Set it in `browsers.json`: `"presence": {"idleSeconds": 60, "remote": ["rustdesk --cm", "/screensharingd"]}`
— `remote` are pieces of a command line that exist only while someone is connected; list your own tool's.
When nobody is there, the agent that just started its browser or opened a page comes to the front with that tab, so
whoever connects later sees the last one that acted. When someone is, no agent window ever comes forward by itself:
tabs open in the background and their focus is given back. A window a person minimized stays down for 30 minutes,
even when nobody is there; an agent that needs it sooner asks in its chat, then `browser-owner front`. `front` shows
the tab the agent works in, not the first one.

### 🧱 When one shared Mac isn't enough
[docs/ISOLATION.md](docs/ISOLATION.md): when to give an agent its own macOS user, a VM (Lume, Tart) or a container, a
virtual display of its own, and how to keep its credentials apart (1Password, Keychain).

### 🌐 Sign-ins open in the agent's browser, not yours
An agent that opens an address with `open https://…` or `open -a "Google Chrome" …` lands in **your** Chrome, with your
cookies. The guardrail refuses that and names the way: `browser-owner open alpha <url>` opens it as a new tab in the
agent's own browser (started first if it is down; a site in `authSites` is taken for that agent). For frameworks that
open sign-in pages themselves (Python's `webbrowser.open`, OAuth and device-code flows), set
`BROWSER=~/bin/rainbowomma-browser` in the agent's environment: it opens them in the agent's browser and never falls
back to yours. MCP tool: `open_in_my_browser`. `"guardOpen": "report"` in `browsers.json` only records instead of
refusing, for a gentle rollout.

### 🔑 One agent at a time signs in (optional)
Two agents signing in to the same account at once log each other out, and a one-time code typed into the wrong
window is lost. List the sites in `browsers.json` (`"authSites": ["accounts.example.com"]`) and an agent takes one before
it signs in: `auth-owner lease alpha accounts.example.com` (refused while another agent holds it, `--wait` to queue),
`auth-owner code alpha accounts.example.com` asks you for the code in a dialog and hands it to that agent only, and
`auth-owner release …` gives it back (10 minutes at most). The guardrail keeps the other agents' browser tools off the
site meanwhile. MCP tools: `take_login`, `ask_login_code`, `release_login`. Without `authSites` nothing changes.

### 🔒 Sensitive sites need you there
List them as `"sensitiveSites": ["bank.example", "*.agency.example"]` at the top of `browsers.json`. An agent's browser tool
(Chrome DevTools MCP, Playwright MCP, any `navigate`/`open` tool) may go there only while you're at the Mac: you used the
keyboard or mouse in the last 2 minutes (`RAINBOW_HUMAN_PRESENT_S`). Otherwise it's refused and the agent is told to ask
you.

### 🔧 One MCP server for all of it
`~/bin/rainbowomma-mcp --agent alpha` gives any MCP agent the same owners as tools: `lease_port`, `who_port`,
`whose_process`, `stop_process`, `my_processes`, `browser_status`, `start_my_browser`, `recover_my_browser`.

### 🪟 A Chrome of its own
Give an agent `"chrome": "canary"` (or `beta`, `dev`, `cft` for Chrome for Testing, or a path to any Chrome `.app`) in
`browsers.json`, and its browser runs as a separate app, with its own Dock icon and its own menu. Your ⌘Q in your Chrome
can't reach it, and an update to your Chrome never changes the agent's browser under it.

### ⬆ Agent browsers on the latest Chrome
Chrome updates its app on disk by itself, once for every browser that runs from it (agents on the same channel share
it; Chrome for Testing has no updater: reinstall it). A browser that's already open keeps the old version until it
restarts, and agent browsers stay open for a long time. `browser-owner status` shows the running and the installed
version (`updatePending`), and `rainbowomma-doctor status` names a browser that is behind.

- **One button:** "Update all browsers" in `rainbow-panel` (and in the menu bar while one is behind) restarts every agent
  browser that is behind, now: `browser-owner update all --by human`. An agent restarts its own with
  `browser-owner update <agent> --by <agent>`. Each one comes back with its tabs, as `restoreTabs` says.
- **At a set time, off by default:** `"browserUpdate": {"day": "sun", "time": "04:00"}` (`"day": "daily"` or a weekday)
  at the top of `browsers.json`. From that time until midnight, the heal job (`install.sh --with-heal`) restarts each
  browser that is behind, at its first quiet moment: no client attached to any tab, no tab change for 10 minutes, nobody
  signing in. It never restarts one the human closed, or a `managedBy` one.

### 🛑 If in doubt, do nothing
A port that answers but isn't the agent's own browser is reported as `blocked`, not "up". A profile open somewhere
else is `profile-busy`. If the process table changes during a check, nothing is killed. Before recovering a hung
browser, the tool probes it three times over 30 seconds or more, so a Mac deep in swap doesn't lose a logged-in session.

### 🤖 Made for agents to call
Every command prints **one JSON answer** with stable status words, so an agent can branch on the result instead of
guessing. A refusal or a failure also says what to do next (`next`: a command, or "ask the human").
Exit codes: `browser-owner` `0` ok · `2` refused (don't retry) · `1` failed or blocked (the `status` word says
why); `port-owner` and `proc-owner` `0` ok · `2` refused · `1` failed; `office-owner` `0` done · `3` left open · `1` failure.
`<tool> --help` shows the same four things for every tool — what it is for, its commands with an example each, its exit
codes, and where to read more — and never acts.

| Command | What it does |
|---|---|
| `browser-owner list` · `status <agent>` | who is up, `blocked`, `profile-busy`, `hung`, `down`, or closed by the human |
| `browser-owner start <agent> --by <who>` | paints and opens the agent's browser in the background; `already-up` if it runs |
| `browser-owner stop <agent> --by human [--allow-reopen]` | only the human closes it; it stays closed unless `--allow-reopen` |
| `browser-owner recover <agent> --by <who>` | restarts a hung browser after three probes; never one the human closed |
| `browser-owner idle-stop <agent> --by <who>` | closes an idle browser — every agent has `idleMinutes` (default 60; `0` keeps it up); never by another agent, never sooner than `idleMinutes` after it opened. The heal job does it by itself after `idleMinutes` with no command from the agent and no change in its tabs, and says once when swap is nearly full, with each browser's memory |
| `browser-owner front <agent>` | brings the agent's browser to the front for you, un-minimizing it through its own CDP port (`restored` says how many windows) |
| `browser-owner tabs [<agent>] [--apply]` | the agents' tabs and how much CPU each burns; a stale tab hot for long is reloaded, then closed — a dry run unless `--apply` or `tabSweep.mode` is `apply`. `install.sh --with-tab-sweep` runs it every 15 minutes |
| `browser-owner heal` | puts back the colors Chrome Sync took: now for a closed browser, on its next start for an open one (with one notification); notes a Chrome update. `install.sh --with-heal` runs it every 30 minutes |
| `browser-owner mcp-config <agent> [--tool devtools\|playwright] [--format json\|claude]` | a Chrome DevTools MCP or Playwright MCP entry that drives the agent's own browser (its CDP port), never yours |
| `browser-owner names` · `human-theme` · `human-paint` | the agents it may stop (for scripts) · builds the "HUMAN · free to use" theme for your own Chrome · paints your own Chrome in the `human.json` color (only while it is closed) |
| `port-owner lease <agent> [--name N] [--prefer P]` · `env` · `who <port>` · `release` · `list` | a free port from the agent's own range, held for it · as `PORT=…` for `eval` · whose a port is and who listens on it · give it back · ranges and leases |
| `proc-owner whose <pid>` · `kill <pid> --by <who> [--force]` · `list <agent>` · `reap <agent> [--session ID] [--dry-run]` · `register <agent>` | whose a process is · stop only your own · an agent's processes and their ports · after a session: its orphaned servers stop, its idle leases go back · mark the calling shell as the agent's root (`as-agent` does it) |
| `auth-owner lease <agent> <site> [--wait S]` · `code <agent> <site>` · `release` · `who <site>` · `list` | (optional, `authSites`) one agent at a time signs in to a site · the human's one-time code to that agent only |
| `screen-owner take <agent> [--minutes M] [--wait S]` · `release` · `takeover` · `handback` · `who` | the screen lease: an agent holds it to drive the foreground; the human takes it over and hands it back |
| `rainbowomma-approve ask --agent A --why … -- <command>` · `list` | the human allows one exact irreversible command (Messages, Mail) once |
| `sim-owner lease <agent> [--device "iPhone 16"]` · `who <udid>` · `release` · `list` | an iOS Simulator of the agent's own, and its UDID |
| `rainbowomma-clip copy\|paste\|clear <agent> [--name N]` | a clipboard of the agent's own (stdin → file only its user can read → stdout) |
| `rainbowomma-pause on\|off\|toggle\|status` | the stop button for all agents (also in the menu bar, ⌘⌥⌃P) |
| `receipts [--agent A] [--tool T] [--since ISO] [-n N]` · `--export-otlp [URL]` | what the owners did and refused, oldest first |
| `as-agent <agent> <command…>` · `rainbowomma-mcp --agent <agent>` | run any agent as that agent (`RAINBOW_AGENT` + a session id; reaps on exit) · the owners as MCP tools |
| `office-owner open\|close\|renew --agent <a> <file>` | leases a document, and closes it only if that agent opened it and it's saved |
| `office-owner xlsx --agent <a> <book.xlsx> [--out other.xlsx] [--pdf sheet.pdf] [--force]` | the real Excel recalculates every formula (a workbook a script wrote has no computed values) on its own copy; never under a workbook someone has open |
| `office-owner pdf --agent <a> <file.docx> [--force] [--clean \| --with-markup]` · `apps` · `list` · `sweep` | Word → PDF (never over an existing PDF without `--force`; `--clean` accepts all tracked changes and deletes comments on the temp copy first and fails if any remain, `--with-markup` prints them shown; the source is never changed) · which apps run and who launched them · the leases · drop stale leases and quit idle apps it launched |

### 🖱️ A cursor in the same color
When an agent drives the Mac through [Cua Driver](https://github.com/trycua/cua) computer use, its on-screen cursor
wears the agent's color too, so you can see which agent is clicking. Build and install one cursor theme per agent, then
connect your agent as shown in [Works with your agent](#works-with-your-agent).

![The Cua cursor in each agent's color, with its session badge](docs/images/cua-cursors.png)

```bash
python3 tools/cursor-themes/build_cursor_themes.py --registry ~/bin/browsers.json --install
cua-driver cursor-theme list            # com.rainbowomma.cursor.<agent> …
```

### 🌍 Left-to-right and right-to-left
Every message a person sees comes from one catalog: the `why` in each answer, notifications, desktop icon names and the
text on the frame. It ships with English (left-to-right) and Hebrew (right-to-left) and follows your Mac's preferred
language, or `RAINBOW_LANG`. The frame follows the reading direction: in a left-to-right Chrome the tabs grow from the
left, so the agent's name runs along the right part of the frame; in a right-to-left Chrome it sits on the left.
Status words and exit codes never change with the language, because agents parse them.

### 🖥️ One-click desktop controls
`install/make-desktop-apps.sh` puts colored open/close icons on the desktop for every agent in your `browsers.json`,
one pair for your own Chrome, and a "close all agents" button. Closing an agent's browser asks for confirmation first.
If you installed the tools somewhere other than `~/bin`, pass `--bin <folder>`. A new agent? `ONLY=<agent>` builds just its
two icons and leaves the others where they are.

Every Chrome shares one Dock icon, so `install/make-dock-tray.sh` adds the agents' browsers to the Dock as one group,
right after Chrome: a circle in each agent's color with its name. A click opens that agent's browser, or brings it to the
front if it's already open, even when it's minimized. Your own Chrome closes the group, in your color
(`~/.rainbowomma/human.json`: `{"label": …, "color": …}`). `--remove` takes the group out again; the rest of your Dock is
never touched.
Each running agent browser still shows in the Dock as "Google Chrome". Why it can't simply be renamed, and the options
that would need measuring, are in [docs/DOCK.md](docs/DOCK.md).

`bin/rainbow-panel.sh` opens one Mac window for all of it, with a sidebar:

- **Overview:** every browser, those waiting for your permission first, with what each did last and two buttons:
  Continue, Show or Open, and Close.
- **Interventions** shows the oldest waits first with a reason category and next step. After Continue it separates
  release, notification status and observed browser activity for 15 minutes. Filter recent events by agent.
  The read-only view shows up to 50 events from the last 128 KiB of each current receipt and browser log.
  It omits free text and addresses. Return to Overview to continue or retry.
- **Compare settings:** a row per agent, a column per setting, and a mark on whatever isn't the default. Click a value
  to change it there. Show only the differences, change a setting for several agents, or copy it from one to others: you
  see old → new for each first, it is saved for all of them or none, and Undo puts it back.
- **Each agent**, **Settings for all** and **Health check:** every setting in `browsers.json`, its default and when it
  takes effect.

A change is saved at once, through browser-owner's own validation under a file lock: a bad value is refused and the file
stays as it was, byte for byte; fields it doesn't know are kept. An agent's name, color, ports, profile, launcher and
connection never change for several agents at once. The window switches between English and Hebrew, and light and dark,
on its own. It is a native window on a local server bound to 127.0.0.1 with a key per launch, so no web page can drive
it; it ends when you close the window. `rainbow-panel.py --demo` shows it with made-up agents and changes nothing;
`node tools/capture-panel-demo.js` takes its screenshots.

![Colored desktop icons for opening and closing each agent's browser, the human's Chrome, and all agents](docs/images/desktop-icons.png)

---

## Works with your agent

RainbowOMMA works with any agent that can run a shell command. Two optional plug-ins go into the agent framework:

- a **guardrail**, so the agent can't go around the owner with its own `pkill`, `killall`, AppleScript `quit` or a
  Chrome started on a debug port. Every adapter points to one shared hook, `~/bin/rainbowomma-guard`, which reads each
  framework's hook payload, plus the framework's own deny list where it has one;
- the **colored cursor**, for agents that do computer use through Cua Driver over MCP: register
  `~/bin/cua-color-proxy --agent <name>` wherever the agent would run `cua-driver mcp`. The proxy passes everything
  through unchanged and gives every session the agent starts its color before the first click.

| Ready-made plug-ins | Agents |
|---|---|
| Guardrail + colored cursor | Claude Code · Codex CLI · Gemini CLI · OpenCode · Kilo Code · Qwen Code · Factory Droid · Goose · Zed · GitHub Copilot (CLI and VS Code) · Cursor · Cline · Continue |
| Guardrail + colored cursor via patch | Hermes Agent |
| Drafts, not yet verified on the real agent | Windsurf / Devin Desktop · Amp · OpenClaw |
| Colored cursor only | Warp (its denylist only asks) |

**[docs/AGENTS.md](docs/AGENTS.md)** has the table in full and the exact files and steps for each agent. For example, Claude Code:

```bash
# guardrail: merge adapters/claude-code/settings.json into ~/.claude/settings.json (fill in your home folder)
sed "s|/Users/you|$HOME|g" adapters/claude-code/settings.json
# colored cursor
claude mcp add-json --scope user cua-computer-use "{\"command\":\"$HOME/bin/cua-color-proxy\",\"args\":[\"--agent\",\"alpha\"]}"
```

Notes on the colored cursor:
- Tested with Cua Driver **0.21.0**, the version Hermes pins. Don't `cua-driver update` past the version your agent framework pins: a mismatched driver breaks computer use.
- With reduced motion on, `cua-driver serve` measured 0.0% CPU after sessions with the cursor shown.
- Claude's built-in computer use has no cursor color to set, so Claude Code gets a colored cursor only when it works through Cua Driver.
- The first action of a new session may take a moment longer: the proxy gives the session its color first.
- *Known limitation:* `cua-color-proxy` is tested against a fake driver; it hasn't run against a real Cua Driver yet.

Pattern rules only see the command text an agent runs. The owner's own checks are the real protection.

## Requirements

macOS · Google Chrome · Python 3.9+ (standard library only) · `osascript` (built in). No dependencies to install.

Optional: Microsoft Word for `office-owner pdf`, and Cua Driver for the colored agent cursor.

## Configuration

| Variable | Default | What it sets |
|---|---|---|
| `RAINBOW_LANG` | your Mac's language | `en` or `he` for every message a person sees |
| `RAINBOW_HOME` | `~/.rainbowomma` | where logs, state and themes live (`install.sh --with-sweep` hands it to the sweep job) |
| `OFFICE_WORD_DIR` | `$RAINBOW_HOME/word-convert` | the one folder Word converts in |
| `BROWSER_OWNER_REGISTRY` | `browsers.json` next to the tools | the agent registry |
| `RAINBOW_AGENT` | (unset) | set in an agent's environment (`as-agent` does it): every process it starts is that agent's; the guardrail holds it to its own ports and processes |
| `RAINBOW_HUMAN_IDLE_S` · `RAINBOW_HUMAN_WAIT_S` | `5` · `30` | how long you must have paused before an agent's click or keystroke goes ahead · the longest the cursor proxy holds one |
| `RAINBOW_HUMAN_PRESENT_S` · `RAINBOW_PAUSE_WAIT_S` | `120` · `60` | how recently you must have used the Mac for an agent to open a sensitive site · how long the cursor proxy holds an action while all agents are paused |
| `RAINBOW_SESSION` | (set by `as-agent`) | one session's id: `proc-owner reap --session` stops only that session's leftovers |

## Tests

```bash
python3 tests/test_rainbowomma.py
```

The tests use a fake process table, a fake `osascript` and a fake Chrome. They never touch a real browser or app.
Building cursor themes needs a real `cua-driver`, so it's not part of the tests.

## Design

[`docs/DESIGN.md`](docs/DESIGN.md) covers the principles, every status word, and the Chrome behavior the tools rely
on, which was measured rather than guessed: how ⌘Q is told apart from a reboot, why `open -g` isn't enough to keep
focus, and how a theme is installed through the DevTools pipe on Chrome 137+.

## Roadmap

[Development priorities, issue owners and release checks](ROADMAP.md) · [עברית](docs/ROADMAP.he.md)

## Contributing and security

Bug reports and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). `rainbowomma-report` files an issue only after a
privacy scan of what you wrote ([docs/REPORTING.md](docs/REPORTING.md)). Every behavior change comes with a
test that uses fakes only. To report a security problem privately, see [SECURITY.md](SECURITY.md).

## License

RainbowOMMA is released under the [Apache License 2.0](LICENSE).

`tools/cursor-themes/cua.default.lottie` is Cua Driver's default cursor theme, © Cua AI, Inc., under the MIT License.
See [`third_party/NOTICE-cua.md`](third_party/NOTICE-cua.md).
