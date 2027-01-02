# Changelog

All notable changes to RainbowOMMA. Versions follow [Semantic Versioning](https://semver.org/); JSON status words and
exit codes are an API and change only in a major version.
A release that asks something of you (a job to reinstall, a setting to add) lists it under `### Action needed`; an
upgrade prints those in full.

## [Unreleased]

### Added
- The panel, rebuilt as a Mac window with a sidebar. **Overview:** every browser, those waiting for you first, with the
  last activity or the reason, and what became of the last Continue. **Compare settings:** agents by settings in one
  table, edited in place; only the differences; one change for several agents, or a setting copied from one to others,
  with a preview, all or none, and Undo. **Each agent and all of them:** every `browsers.json` setting with its default
  and when it takes effect, saved at once; "Reset to defaults" lists what will change. Read-only fields (profile, ports,
  the launcher) are shown, not edited. English and Hebrew, light and dark, chosen in the window. `--demo` shows made-up
  agents and refuses every change.
- The menu bar: agents waiting for you come first, each with its own Continue; then the browsers; then your controls
  and "Open the panel…".
- **Continue wakes the agent.** Pressing Continue can now tell the agent, once, to go on with the same task, in the
  conversation that was working its browser: through the Hermes plugin (`allow_gateway_injection: true`), or a command
  of yours (`"onResume"` in `browsers.json`). The menu bar shows whether it went on, with "Tell it again" when it didn't.
  Off until you set one of them up; see [docs/AGENTS.md](docs/AGENTS.md#waiting-for-your-person).

- **Sites stay signed in while an agent waits for you** (pipe mode, off until you list them): `"keepWarm"` in an agent's
  row asks for one fixed page, from inside a tab already open there, every few minutes and only during the wait. The
  agent's own commands stay refused. `browser-owner holds` shows the last result: signed in, signed out, or can't tell.
- **A click you forgot can end by itself** (`"releaseAfterMinutes"`, per agent, pipe mode, off until you set it): when you
  haven't used the agent's browser for that long, the agent gets it back and is told that you approved nothing. An open
  remote session and work in other apps don't extend it; `ask` and `stuck` always wait for you. The menu bar offers
  "Keep holding" a minute before.
- **Minimize an agent's browser to let it go on** (`"resumeOnMinimize"`, per agent, pipe mode, off until you set it): after a
  click there, minimizing its last open window frees the agent at once. Opening it again to look doesn't stop the agent; a
  click in it does. The agent is told that you approved nothing; `ask` and `stuck` still wait for you.
- **Tabs that crashed or stopped answering are shown.** Such a browser still read as "up". `browser-owner status`, `list`
  (`tabHealth`), `rainbowomma-doctor status` and the menu bar now say "2 of 2 tabs don't answer". Checked every 5 minutes
  in pipe mode; on a port, by the scheduled heal and tabs jobs. The page isn't touched. `browser-owner tab-check AGENT`
  asks now. A tab with an open message looks the same as a busy one, so only a crash Chrome reports is called a crash.
  A tab Chrome unloaded to save memory, or hasn't loaded yet after a restart, is counted apart (`notLoaded`), and
  `browser-owner status AGENT` names its site and says to reload it before working there.
- **An agent knows each of its tabs.** `browser-owner my-tabs AGENT` (MCP `my_tabs`, Hermes `rainbow_my_tabs`) lists them one
  by one: title, site, which task opened it, whether it is in use, stays, or is about to close. When it isn't certain who
  opened a tab it says "unknown", with the tasks it may belong to.
- **Several tasks at once in one agent's browser.** The job commands and `open` take `--task` and `--session`, and `job-start`
  a `--parent` for a sub-agent. Each task ends its own tabs; one another open task may have opened stays. `job-end` gives an
  action number, and an answer with an old one (`--action`) changes nothing (`stale`). In Hermes, a conversation that ends no
  longer closes the browser while another works in it. Without an id, everything is as before.
- `"profileDirectory"` in an agent's row: which Chrome profile to open when its folder has several, so no profile picker
  appears. Not for an agent with a `launcher`, which starts Chrome itself.
- **Going back after an upgrade.** `install.sh` saves the version it replaces, local edits included, in
  `~/.rainbowomma/versions` (the last five), and prints the command that goes back: `install.sh --rollback`. It also lists
  the tools whose edits are no longer active. A version installed before this one is saved the first time you upgrade.

### Fixed
- A maximized window that was minimized comes back with `browser-owner front`, the Dock icon and the menu bar. On macOS
  Chrome goes on calling it "maximized", so in pipe mode the answer was `front` and nothing opened. A window that stays
  minimized is now `no-front`, with the reason. A click on the icon no longer makes the agent wait for you.
- The approval dialog, the one-time code dialog and notifications didn't open at all when their text had anything but plain
  ASCII, such as Hebrew; an approval then came back as refused. In the approval dialog, characters that show nothing or
  turn the text around are now written out.
- The guard checks more of what a command starts, so its rules hold more evenly. Ordinary commands work as before.
- The panel lost its server when its window was covered or the Mac slept for a minute, and a press then stayed on
  "Closing…" for good. The server now lives as long as the window; opening the panel again brings that window forward; a
  panel without its server says since when it is old and offers Reopen; an action that failed says so. A window in the
  Dock no longer closes.
- Opening the panel closes an older version's panel server only when it is this `RAINBOW_HOME`'s. One that can't be told is
  left running, and the message says how to close it.
- The panel didn't open when the Mac's name lookup was slow (its server waited for DNS as it started).
- The tidy pass could misjudge which tab was used last. It now asks Chrome for that, and when Chrome can't say (pipe mode)
  it closes only blank tabs and a finished job's: duplicates and tabs past `maxTabs` stay.
- Tab housekeeping (a job's end, idle-stop, the tidy pass, the CPU sweep) looks at each tab again right before it closes or
  reloads it, and leaves it alone when it is in use, changed, or can't be told. Nothing closes while the agent waits for you.
- Tabs a finished job left open were forgotten when the next job ended within their minute, and stayed open. They now
  close at their own time.
- The guard refused ordinary work: any `python -c` that mentions `subprocess` or `os.system`, and any command touching a
  file called `approvals.json`, `auth.json`, `ports.json`, `paused.json` or `screen.json`, whoever's it was. Inline code is now
  refused when it kills, and what it starts is judged like a command of its own; those names are refused only in
  RainbowOMMA's folder. An agent can no longer `cd` into that folder (its files are read by full path).

- Pipe mode with two clients at once (two puppeteer or Playwright connections to one agent's browser): the second saw no
  pages, and opening one hung, for the first client too. Each client now has a browser session of its own, as on a port.
- While an agent waited for you, a new tab or sign-in window in its browser could stay frozen: its tool attaches to every
  new page paused, and the command that lets the page run was refused.
- Pipe mode with Playwright: a refusal while the agent waited for you, or `bringToFront` while you were at the Mac, ended
  its process. The agent now reads why it must wait instead of "Execution context was destroyed", and the same page works
  again once you continue.
- `browser-owner stop` answered "stopped" and left the browser open when its row had changed since it opened (port to pipe,
  back, or another port). It closes that browser now. It says `stopped` only after a new look at the running processes:
  `failed` when the browser is still there, `profile-busy` while a Chrome that isn't browser-owner's has the profile.
- Closing an agent's browser asks who each process is again right before every signal, also before a forced one.
- Pipe mode: a client that sent nothing for 30 seconds lost its connection. Only a client that stops reading is dropped now.

### Changed
- `rainbowomma-approve ask`: a refusal now has a `reason`, also in the receipt: `declined`, `no-answer`, `not-shown` (the
  dialog didn't open, so nobody was asked) or `unknown`. It used to read as a no in every case. The status word and the
  exit code are the same.
- The Hermes hook example no longer turns on `hooks_auto_accept`, which approved every hook: approve this one by itself.
- Every change the panel makes to `browsers.json` is written under a file lock, checked by browser-owner first, and
  replaced in one step; two windows saving at once both keep their change.

## [0.6.1] — 2026-12-13

Fixes from a code review, Google sign-in in pipe mode, and a clean PDF option.

### Added
- `office-owner pdf --clean`: accept every tracked change and delete every comment before the PDF is made (on the
  temp copy; the document itself is untouched), and fail if any remain. `--with-markup` prints them shown instead.
  Without either flag nothing changes. The Hermes tool `rainbow_convert_to_pdf` takes the same as `markup`.

### Fixed
- `doctor` printed a pipe-mode agent's broker token when its Hermes address was right, or pointed elsewhere; it is now
  always hidden.
- The pipe broker: a WebSocket client that disconnected left its writer thread behind (one per health check), and a
  message to Chrome blocked on a full pipe could stop Chrome's answers from being routed (a deadlock). Both fixed.
- `heal` and the idle clock could write back a stale copy of an agent's state and erase a stop the person had just made
  ("closed by the person"); they now write under the agent's lock, on the state as it is then.
- Two brokers starting at once could leave one browser without the tab-focus extension; two panels saving at once
  could lose one edit. Each writer now has its own temp file, and the panel's registry writes are locked.
- The Hermes plugin's own copies of the tools now match `bin/` again (the sign-in fix below had not reached them),
  and CI checks that they stay matched.
- Google refused to let you sign in to an agent's browser in pipe mode ("this browser or app may not be secure"):
  Chrome treats `--remote-debugging-pipe` as automation and sets `navigator.webdriver`. The pipe launches now add
  `--disable-blink-features=AutomationControlled`, so a pipe browser looks like a port one did. Restart an agent's
  browser (or let it close after its job) to pick this up.

## [0.6.0] — 2026-12-06

Agents stay out of your way. An agent's browser is off unless it's working, and it opens fresh, so the tab in front is
always the one it works in. No agent window comes forward by itself while you are at the Mac (a remote-desktop session
counts), and one you minimized stays down. A click in an agent's browser stops it until you say go on, in its chat or
with Continue in the menu bar. Tabs a person must sign in to again with a smart card are kept, your bookmarks can follow
you into every agent's browser, and an agent's Office documents close with its session.

### Action needed
- An agent's browser now closes when its session ends, and opens fresh. One that must stay up on one site: add
  `"stayUp": "https://…"` to its row in `browsers.json`. One that should bring its last session back: add
  `"restoreTabs": "lastJob"`.
- Tabs a person must enter again (a smart card and its PIN): list their sites under `"keepTabs"` in `browsers.json`.
- Move your agents to pipe mode (`"cdp": "pipe"` in each row) for the working tab in front, the no-jump rule for every
  browser tool, and the stop-on-click. Then run `install.sh --adapter hermes` again (Hermes) or `browser-owner mcp-config`
  (an MCP server) and restart them; `rainbowomma-doctor` names what still points at the old port.
- Reaching the Mac some other way than RustDesk or Screen Sharing: list your tool's process under `"presence": {"remote":
  [...]}`, or an idle remote session will count as nobody there.
- Want your bookmarks in the agents' browsers: `"bookmarks": "all"` at the top of `browsers.json`.
- The menu bar item (with Continue for an agent that waits) needs SwiftBar: `brew install --cask swiftbar`, then
  `install.sh --with-menubar` and choose the plugin folder it names in SwiftBar.
- Hermes Agent, only if you use the RainbowOMMA plugin (not the `rainbowomma-session-start` / `-end` hooks): restart it,
  so the plugin's new session start and end load. With the hooks, the new `finish` runs as soon as the tools are installed.
- Rebuild the desktop icons (`install/make-desktop-apps.sh`) for your icon to take your name and color.

### Added
- `office-owner done --agent NAME`: an agent's session is over. Every document it leased closes if it is saved (an
  unsaved one stays open and is said), and an app office-owner launched quits once nothing is open in it, without the
  10-minute wait. The session-end hook and the Hermes plugin run it right after `browser-owner finish`. A document or app
  the human opened is never touched.
- `"bookmarks": "all"` in `browsers.json`: every agent browser gets the human's bookmarks at each start, the bar shown,
  with no sign-in there. It is one-way: one the human deleted is gone there too, and what the agent bookmarked itself is
  kept in a folder of its own. The source is the human's own Chrome profile. The default, `"none"`, leaves them alone.
- Waiting for the person (`bin/rainbow_hold.py`). If the person clicks in an agent's browser, its next command that
  works the page is refused (cdp-broker, `browser-owner open`) until they say go on. The agent asks in its own chat,
  reminds them, then runs `browser-owner resume`; the person can also press Continue in the menu bar. Only a click counts:
  macOS's own last-mouse-down clock, which CDP input never moves. `browser-owner ask` / `stuck` mark it waiting for
  permission or stuck; `holds` lists who waits. `browser-owner recovery SITE` remembers, for every agent, what got past a
  stuck page there: a fix that worked is tried without asking, and the person hears only after the third failed try.
- The tab an agent works in is the one its window shows, and showing it never raises the window (pipe mode,
  `"cdp": "pipe"`). cdp-broker loads a small extension into the agent's Chrome at each start (`bin/rainbow_tabfocus.py`).
  A tab that opens is shown; a tab where a page starts work (a navigation, not a keep-alive reload) is shown; when the
  shown tab closes, the tab worked in before it comes back, not Chrome's neighbour. While a person is at the Mac, the
  broker answers an agent's `Target.activateTarget` / `Page.bringToFront` itself (both raise the window on macOS) and
  makes its new tabs in the background, so Hermes's own browser tools follow the rule too.
- `keepTabs` in `browsers.json`: tabs that stay open, for a session a person must enter again with a smart card and
  PIN. Set it at the top level for every agent, or in an agent's row for that agent only: `match` is a host pattern, or
  an address pattern with `://`, and `keep` (default 1) is how many tabs stay. Nothing closes or reloads them: not a
  finished job, idle-stop, heal, the tidy pass or the CPU sweep. The repository ships no site names.
- A job's tabs without the agent asking: `rainbowomma-session-start` (job-start, only in a browser that is already up) and
  `rainbowomma-session-end` (job-end: the session's tabs close once their grace runs out) are wired in the Claude Code,
  Factory Droid, Gemini CLI and Copilot CLI adapters. Tabs a finished job left close at the next heal run or the next
  job-start, never forgotten. At job-end and job-close the job's newest tab that stays comes to the front, never while
  the human is at the Mac. (#55)

### Changed
- `install.sh --adapter hermes` writes a pipe-mode agent's `browser.cdp_url` as the broker's WebSocket with its token,
  making the token if needed. Before, it wrote the plain port, which a pipe-mode browser doesn't answer.
  `rainbowomma-doctor` names a pipe-mode agent whose Hermes still points at the plain port. The README says how to move
  an agent to pipe mode.
- When an agent's window comes forward. A person is at the Mac while a remote-desktop session is open (`presence.remote`
  in `browsers.json`: by default RustDesk's connection manager and macOS Screen Sharing), or else with input in the last
  minute (`presence.idleSeconds`, default 60; it was 120). While a person is there, no agent window comes forward by
  itself: every `browser-owner open` makes its tab in the background and activates nothing (this replaces the
  once-per-job front). Nobody there: the agent that just acted comes forward. A window a person minimized stays down for
  30 minutes, even then; `open` says so, and the agent asks in its chat before `browser-owner front`. `front` shows the
  tab the agent last opened, not the first tab.
- An agent's browser is off unless it's working. The session-end hook (and the Hermes plugin) runs the new
  `browser-owner finish AGENT`, which closes the whole browser, and `restoreTabs` now defaults to `none`, so the next
  start opens a fresh window. Abandoned tabs are no longer in front, ahead of the tabs the agent is working in. It never
  runs while the agent holds a sign-in lock, never on a `managedBy` browser, and never at a peer's request.
- `stayUp` (per agent, an http(s) address): that browser never closes or idle-stops. At each session's end, every other
  tab closes, and its tab is opened again if it was gone and comes to the front. `restoreTabs` stays `lastJob` for it.
- `office-owner pdf` / `xlsx` confine their output to the source document's folder unless the human sets
  `OFFICE_CONFINE=0` (before, only the Hermes plugin turned it on).
- The guard's refusal of `pkill` / `killall` of an Office app points to `office-owner close`.
- `browser-owner status AGENT` also says where the agent's log is, its `idleMinutes`, and — while its browser is up — its
  idle clock: when it last worked there and what that was.
- The test suite no longer reads the Mac it runs on: the process table and swap come from `RAINBOW_TEST_PS` /
  `RAINBOW_TEST_SWAP` in the heal and doctor checks, so a stray Chrome or a full swap doesn't turn them red.

### Fixed
- Holds, from a code review: a held agent could still close the tab or browser being fixed. It may now send only reads
  and connection setup, and everything else is refused. A second client's command during a click check waits for its
  answer. After Continue, the click that held the agent no longer holds it again. Idle-stop, finish and the update
  restart leave a waiting agent's browser alone; the person's own stop closes it and lifts the hold.
- Presence: a remote session counts only when the program itself runs (RustDesk's own `--cm`, the `screensharingd`
  binary), not any command line that mentions them. A locked screen is away even while connected.
- Bookmarks, from a code review:
  - a bookmark the agent added inside a folder that came from the person was deleted at the next start; it now moves
    to the agent's own folder;
  - a folder in both `Bookmarks` and `AccountBookmarks` kept only one side's children; the two are now merged;
  - a source file with no bookmarks bar (valid JSON, empty roots) wiped the agent's bookmarks; it is now skipped.
- cdp-broker, from a code review:
  - a client that stopped reading (a big unread result) blocked every other client's answers and Chrome's pipe; each
    client now has its own bounded queue and writer, and a stalled one is dropped;
  - two callers at once could get an empty token, and a crash could leave one forever; it is now written whole and
    linked into place;
  - one message's frames were not capped together; they are now;
  - the events of a session whose client left went to every client; that session is detached, and its events dropped.
- The agents' activity stamps are written under a lock, so two brokers stamping at once don't lose one. A lost stamp
  could make the idle reaper stop a working agent.
- A `stayUp` browser that lost its colors never gets them back by itself, since it never stops, and heal kept trying
  in silence. Now there is one notice saying to restart it when its session can be interrupted. It is never repeated,
  and the browser is never restarted for it.
- From a code review:
  - `install.sh` overwrote a tool it had put in place and you had edited since; it now compares the recorded digest and
    saves your version first;
  - the doctor counted any file with a job's name as scheduled, and now parses it;
  - the doctor accepted a pipe-mode address with a wrong scheme or token, and now requires
    `ws://127.0.0.1:<port>/devtools/browser/<that agent's token>`, compared without showing it;
  - the doctor now names an MCP server on a port that is no agent's;
  - in the tab-focus extension, closing a background tab could override a person's tab choice in any window; only
    closing the shown tab now brings back the previous one, in that window only.
- A person's click held an agent only while it was quiet. A working agent sends several commands a second, and the
  broker compared the click to the last command, so a click seconds ago never counted. It now compares the click to the
  last check that found none: a busy agent is held within 2 s. `browser-owner open` caught by such a hold answers `held`
  with what to do, not an unexpected error.
- The test suite read the host's SwiftBar plugin folder, and on a Mac with SwiftBar it overwrote the live menu bar
  script. `RAINBOW_SWIFTBAR_DIR` (honored by `install.sh` and the doctor) now names the folder, and the suite sets its
  own.
- `install.sh --with-menubar` wrote the menu bar script and said little about the SwiftBar it needs. Without SwiftBar,
  there was no menu bar item and no Continue for a waiting agent. `rainbowomma-doctor` now names that, with
  `brew install --cask swiftbar` and the plugin folder to choose.
- `rainbowomma-doctor` and `heal` disagreed on the Dock group: the doctor only counted applets, while heal named the agents
  without one. Both now ask the same per-agent check, and the doctor names who is missing. Names are compared NFC, since
  a Mac file name can come back decomposed.
- `"bookmarks": "all"` copied nothing from a Chrome signed in to Google: it keeps the account's bookmarks in
  `AccountBookmarks`, often with no `Bookmarks` file at all. Both are read now: per root, the local ones first, then the
  account's that aren't already there.
- `rainbowomma-doctor` listed the sweep and heal jobs as missing when they ran under another name, though `install.sh`
  kept them; it now names the job that does the work.
- `install.sh --with-sweep` / `--with-heal` / `--with-tab-sweep` added a second job next to one an older install had
  scheduled under another name, so the same work ran twice. A job whose command already runs that tool for that work
  is now kept, and the installer says so.
- `browser-owner open` raised the agent's window over the one a person at the Mac was watching, every time it opened
  a tab: creating and activating a tab bring a Chrome window forward on macOS, and only the explicit "to the front" step
  checked whether someone was there. With a person at the Mac the tab now opens in the background
  (`Target.createTarget` with `background`) and nothing is activated; `finish` for a `stayUp` agent does the same.
  Nobody there: as before, the agent's window and tab come to the front.
- `browser-owner human-paint` said `painted` for a Chrome signed in to Google, whose account theme puts its own color
  back at the next start. It now writes nothing there and says to pick the color once in Chrome (⋮ → Customize Chrome),
  where it is saved with the account.
- `finish` for a `stayUp` agent left a tab open when a client was still attached to it (a browser tool's leftover
  connection from the session that just ended). Now only the kept tabs stay.
- Hermes agents' tabs stayed open after a session: the plugin closed the session's job at its end, but never started
  one, so there was nothing to close. Its session start now runs `job-start` in the agent's own browser, and its end runs
  `job-end`, then `job-close`.
- The human's own Chrome from the Dock tray or the desktop icon: when it was running with every window minimized (or with
  no window), the click activated it and nothing showed. The icon now sends Chrome's own "reopen" to that process, which
  restores a minimized window or opens one, with no Automation grant, then brings it to the front.
- The human's Chrome now takes the color in `~/.rainbowomma/human.json`: `browser-owner human-paint` writes it on the frame
  and avatar while that Chrome is closed, and `human-chrome.sh` runs it before every cold start. The name is left alone, a
  Web Store theme the human installed wins, the first write keeps a copy in `~/.rainbowomma/backup/human-chrome/`, and an
  agent is refused. The desktop icons take the human's name and color from `human.json` too, as the Dock tray already did.
- `office-owner close` right after `open` on a cold Word launch answered `gone`, dropped the lease and left the document
  open — the next open then took it for the human's. `open` now waits for the app to show the document; a close of a
  lease younger than 2 minutes looks again, and answers `unknown` (exit 3, lease kept) while the app doesn't show it.
- `office-owner xlsx` waited 90 s and failed with a bare AppleEvent timeout when Excel showed a dialog — on a new Mac
  usually the sandbox's one-time request for access to the work folder. A dialog already open now answers
  `blocked-by-dialog` at once, one that appears during the run answers it after, both naming the folder to grant.
- `office-owner sweep --dry-run` moved the idle clock of the apps it looked at (and forgot apps no longer running), so an
  app office-owner launched could stay up long after its last document closed; a dry run now changes nothing, and lists
  the leases the real sweep will drop.
- `browser-owner` refused an agent acting as the human with the idle-stop wording and wrote no receipt; it has its own
  text and a receipt now. `job-start`'s close of the last job's leftovers writes a receipt, like heal's.

## [0.5.0] — 2026-11-20

Hermes Agent gets RainbowOMMA as a native plugin. Agent browsers stop by themselves after an hour nobody works in them
(`idleMinutes`, default 60 — the clock is the agent's own commands, not a connection left open), and a nearly full swap
is said once, with each browser's memory. Agent browsers move to the latest installed Chrome with one button, or at a
set time. Fixed: an agent's second window lost its colors.

**Before upgrading:** an agent browser that must stay up needs `"idleMinutes": 0` in `browsers.json`.

### Added
- RainbowOMMA as a native Hermes Agent plugin (`hermes-plugin/rainbowomma/`, listed in the Hermes plugin catalog): the
  owners as Hermes tools, the guard on every tool call, a browser provider so Hermes's own browser tools drive the agent's
  own Chrome, `/rainbow` and a Desktop panel; it vendors the tools it needs (`hermes-plugin/tools/sync_vendor.py`).
- Swap nearly full: the heal job says so once per event (above 85 %, again after it has gone back below 70 %) — a
  notification, a log line and a receipt with how much memory each agent browser holds; `rainbowomma-doctor status` lists
  the same while it lasts. (#91)
- Agent browsers on the latest Chrome. `browser-owner status` shows the running and the installed version
  (`updatePending`); `browser-owner update <agent>` restarts one that is behind, with its tabs (`restoreTabs`). One button,
  "Update all browsers", in `rainbow-panel` (and in the menu bar while one is behind) restarts every agent browser that is
  behind: `browser-owner update all --by human`, the human's only. At a set time, off by default:
  `"browserUpdate": {"day": "sun", "time": "04:00"}` in `browsers.json` — the heal job then restarts each one at its first
  quiet moment that day (no client attached, no tab change for 10 minutes, nobody signing in). `rainbowomma-doctor status`
  names a browser that is behind.
- `office-owner save --agent NAME FILE`: saves a leased document in place (a shared lease is refused). More document apps
  can be added from a setting (`OFFICE_EXTRA_APPS`) — not yet verified against a live app.

### Changed
- Agent browsers stop by themselves when nobody works in them: `idleMinutes` defaults to 60 (`0` keeps a browser up). The
  clock is the agent's own last command in its browser — a navigation, code it runs, a download (recorded by cdp-broker
  in pipe mode, and by the guard for a browser-tool call or a command at the agent's own CDP port) — or a real change in
  its tabs; a client that only stays connected no longer keeps it up. Never while it holds a sign-in lock (auth-owner).
  Each stop is logged first: which browser, how long it was unused, and why. `rainbowomma-doctor` names a browser that
  never stops by itself. (#91)
- The guard refuses quitting Word, Excel, PowerPoint, Acrobat, Preview or an iWork app through AppleScript, or closing
  their documents or windows (`doc-app`) — `office-owner` closes only what an agent leased. An agent may not set
  `OFFICE_EXTRA_APPS`, `OFFICE_WORD_DIR` or `office_confine`.
- `office-owner pdf` / `xlsx` write their output only beside the source document; `--force` replaces only a file
  office-owner itself wrote and that is unchanged (refused, exit 2, otherwise).

### Fixed
- An agent's second window opened without its colors and name: Chrome's compiled theme (`Cached Theme.pak`) was taken
  for a foreign file, so the next start rebuilt the theme folder and lost it. A theme Chrome dropped is also installed
  again before the next start.
- `office-owner`: Word answered a loop over `every document` with -1708 for as long as it ran, so close and the
  open-paths check said `unknown`; the loops go by index now.

## [0.4.0] — 2026-11-09

Every tool answers `--help` the same way and never acts on it; every refusal and failure says what to do next (`next`);
an upgrade prints what changed; the installer counts its steps and sums up a dry run. Agent browsers stay tidy (`restoreTabs`,
`maxTabs`, a tidy pass on start and before idle-stop); Hermes works in the agent's own browser and doctor finds any Chrome
outside RainbowOMMA; the Dock lists the running agent windows by name. Fixed: `browser-owner start` refused every agent
whose browser had run under a current Chrome (its own marker links).

### Added
- Every refusal and failure says what to do next: a `next` field beside `why` — a command to run, or "ask the human"
  (`port-owner list alpha` after a refused lease, `browser-owner recover alpha --by alpha` for a hung browser,
  `rainbowomma-doctor status` after a failure). An exception caught by a "one JSON answer, always" handler reads as an
  unexpected error in that tool, with a way to report it. Status words, the other keys and exit codes are unchanged. (#59)
- An upgrade ends with what changed: `install.sh` compares the release in place (`installed-version`) with the one it
  installs and prints every release in between, short (headings and the first line of each entry), then, in full,
  anything listed under `### Action needed` (a job to reinstall, a setting to add). `rainbowomma-doctor` shows the
  installed version and where it came from. (#60)
- Hermes works in the agent's own browser: `adapters/hermes/browser-cdp.yaml` (`browser.cdp_url` = the agent's port;
  `install.sh --adapter hermes` writes one per agent). Without it Hermes opened a throwaway browser and its credential
  vault filled passwords there. With `"hermesConfig"` in an agent's row, `rainbowomma-doctor` checks that `cdp_url` is on
  the agent's own port (not missing, not another agent's) and that no browser MCP under `mcp_servers` runs without
  `--cdp-endpoint` / `--browserUrl`, and prints the fix. (#78, #79)
- `rainbowomma-doctor status` lists every Chrome that is neither the human's nor an agent's (a browser MCP started
  without `--cdp-endpoint`, a test run): who started it, through which MCP, and the `browser-owner mcp-config` line to use
  instead. (#79)
- A tidy agent browser: per agent `restoreTabs` — `lastJob` (default: the last session, less the tabs a finished job
  left), `all` or `none` (no `--restore-last-session`) — and `maxTabs` (default 8). On `start` and before every idle-stop
  a tidy pass closes exact-duplicate URLs, blank and new-tab pages and the least recently used tabs past `maxTabs` —
  never an attached tab, the most recently used one or the last one; it follows `tabSweep.mode` (a dry run only reports).
  Idle-stop closes the job's own tabs first, without asking. (#76)
- The agents by name in the Dock, with no second copy of Chrome: the Dock group starts with an "Agents" applet that lists
  every agent browser running now by its name (`browser-owner windows`, `desk-browser.sh pick`) and brings the chosen one
  to the front, un-minimized — every running icon still says "Google Chrome". `docs/DOCK.md` records the decision and the
  options looked at (a per-agent Chrome copy is ruled out: Keychain prompts, broken updates). `rainbowomma-doctor` shows
  whether the group is built and in the Dock. (#77)

### Changed
- `--help` (and `-h`) has one shape for every tool in `bin/`: what it is for, the commands with an example each, the exit
  codes, where to read more — in English and Hebrew, from the catalog (`bin/rainbow_help.py`). A command's own options
  stay with argparse (`port-owner lease --help`). A test runs `--help` on every tool. (#58)
- The installer prints numbered steps, each with one result word (`[3/5] state in ~/.rainbowomma — done`; `kept`
  for your registry; `would` in a dry run), and counts the files instead of a line per file (new · updated · replaced,
  yours saved first · unchanged). `--dry-run` ends with a summary of the files, jobs, settings and adapters it would
  touch; a failure names the step it stopped at. (#61)
- A release refuses to go out while `Formula/rainbowomma.rb` still points at an older tag than the release before it,
  so a Homebrew install can't be left a release behind. (#84)

### Fixed
- `--help` never acts: `kill-chrome.sh --help` went on to look for Chrome processes to quit, `human-chrome.sh --help`
  opened Chrome, `rainbow-panel.sh --help` opened the panel, and the guard and the session-end hook read stdin. A test runs
  every tool's `--help` against stand-ins for `open`, `osascript`, `pkill`, `pgrep`, `ps` and checks none was called.
- `browser-owner start` refused every agent whose browser had run under a current Chrome: Chrome's own marker links at
  the top of a profile (`RunningChromeVersion`, `SingletonLock`, `SingletonCookie` to a bare name; `SingletonSocket` in
  Chrome's temp folder, left behind after an idle-stop) were taken for a link out of the profile, so an idle-stopped agent
  could never start again. Exactly those are allowed now; any other link, or the same names pointing elsewhere, is
  still refused. (#82)
- tests: the `doctor status` checks run on CDP ports nothing listens on, so they pass on a Mac where real agent browsers
  hold the fixture ports. (#83)

## [0.3.1] — 2026-11-07

One window for every browser (`rainbow-panel`), issues filed only after a privacy scan (`rainbowomma-report`), a
bring-to-front that needs no Automation grant, the release in place recorded on every install, `rainbowomma-doctor
status` for the running system on one screen, and the tests passing where macOS no longer shows other processes'
environments.

### Added
- `rainbowomma-doctor status [--json]`: the running system on one screen — each agent's browser, CDP mode, idle time and
  missing colors, presence, port leases, Office (who launched it, leftover temp copies), the last errors — and every
  problem with the command that fixes it; exit 1 when something needs attention, for scripts. (#57)
- `rainbow-panel` (`bin/rainbow-panel.sh`): one native window with every browser on the Mac — open, close, bring to
  front, an agent's color and name, and adding an agent to `browsers.json` through browser-owner's own validation. A
  local server on 127.0.0.1 with a key per launch and a Host check; English and Hebrew from the catalog.
- `rainbowomma-report bug|feature --title … --body-file …`: files an issue with `gh`, after a privacy scan of the title
  and body (e-mail addresses, home paths, private and Tailscale addresses, keys, phone numbers, this Mac's user, host and
  agent names, and your own `$RAINBOW_HOME/report-deny.txt`) and a check against the issue template. A finding stops it;
  `rainbowomma-report scan FILE…` only scans. See `docs/REPORTING.md`.

### Changed
- `browser-owner front` (and the focus give-back) brings a window forward through AppKit's `NSRunningApplication` first:
  no Apple Event, so no Automation grant — it works from a Dock icon, a panel or a launchd job that was never allowed to drive
  System Events (-1743). System Events stays as the fallback.
- `install.sh` records the release it put in place in `$RAINBOW_HOME/installed-version` (`VERSION`, and whether it came
  from Homebrew, a git checkout — `git describe` — or an archive), so a check can tell an install that lags the latest
  release. A release refuses to go out when `VERSION` doesn't match its tag.

### Fixed
- tests: the guard's `kill <pid>` check passes where the OS no longer shows another process's environment (macOS 27's
  `ps -E`): there it checks that every kill is refused (fail closed); root tracking covers ownership. The framework test's
  stopped `sleep` no longer prints "Terminated: 15" into the output.
- Examples and tests carry no real-looking dates, government domains or card words: `*.agency.example` in the
  `sensitiveSites` example, days built at run time in the tab-summary test, the MCP version compared to the one asked for.
  (A privacy scanner run over the repository found nine false positives there.)

## [0.3.0] — 2026-11-07

Word recovers from a blocking dialog and never stays open over a failed conversion; agents' sign-ins open in their
own browser, never the human's; idle browsers stop by themselves; a job's tabs close when it ends (after asking);
the working agent comes forward when nobody is at the Mac; an agent's Chrome can run with no open DevTools port;
one agent at a time signs in to a site; an agent can have a macOS user of its own; quiet, rotated logs; Homebrew; and
a move from a pre-release install that keeps a stopped browser stopped.

Pull requests since 0.2.0: #26 (process start time), #27 (Homebrew), #28 (GPU in tabs), #29 (`--agent-chrome`),
#30 (install manifest), #31 (auth-owner), #32 (file tools in every adapter), #33 (isolate-agent), #34 (cdp-broker),
#48 (Word recovery, #36–#38), #49 (`--migrate-from`, #41), #50 (auto idle-stop, missing colors, #44–#45),
#51 (logs, #46), #52 (sign-ins in the agent's browser, #42), #53 (a job's tabs, #43), #54 (presence, #35).

### Added
- `install.sh --agent-chrome beta|dev|canary|cft`: a new `browsers.json` gives every agent a Chrome of its own (the
  human's ⌘Q, ⌘-Tab and updates never reach it); the installer says when that Chrome isn't installed yet.
- Homebrew: the repository is its own tap (`brew tap aviv27-dev/rainbowomma https://github.com/aviv27-dev/RainbowOMMA`,
  `brew install rainbowomma`); `rainbowomma-install` and `rainbowomma-uninstall` run the same installer into your folder.
- `browser-owner tabs` measures each agent browser's GPU process too (`SystemInfo.getProcessInfo`, `gpu` in its answer):
  it can't be pinned to one tab, so it is reported, with one notification when it stays above `gpuPercent` (15%) for
  `hotMinutes`.
- `auth-owner` (optional — `"authSites"` in `browsers.json` turns it on): one agent at a time signs in to a listed site
  (`lease`, `release`, `who`, `list`; the guard keeps the others' browser tools off it), and `code` asks the human for the
  one-time code and hands it to that agent only. MCP tools `take_login`, `ask_login_code`, `release_login`.
- The guardrail reaches the file tools of Codex (`apply_patch`, read from the patch itself), Gemini CLI, Qwen Code,
  Factory Droid, Hermes (also its V4A patches), Cursor (`preToolUse`, `beforeReadFile`) and Windsurf (`pre_read_code`,
  `pre_write_code`), not only their shells; `docs/AGENTS.md` lists what each adapter matches.
- `install/isolate-agent.sh`: an agent of its own macOS user — `create` (a hidden standard user, a sudoers rule for you
  only, a shared work folder, RainbowOMMA in its home), `run AGENT -- COMMAND`, `status`, `remove`; a dry run unless
  `--apply`.
- `"cdp": "pipe"` per agent and `cdp-broker`: the agent's Chrome runs with `--remote-debugging-pipe`, no open DevTools
  port. RainbowOMMA reaches it through a socket only you can open; its MCP server through the port, but only at a
  WebSocket path with the agent's token (`mcp-config` emits it). Several clients share the pipe; the guard refuses
  another agent's token.
- `install.sh --migrate-from DIR` (`install/migrate.py`): a pre-release install's state is copied into `$RAINBOW_HOME` —
  never moved or overwritten; a legacy stop flag named after the person becomes `offByHuman`, and set or unreadable
  means stopped; locks, broker keys and Word's temp copies stay behind; rows of `browsers.json` still pointing into the
  old folder are named. `--dry-run` only reports. Until then browser-owner reads a legacy flag as stopped. (#41)
- Built-in idle-stop: an agent with `idleMinutes` whose browser has no client attached and no tab change for that long,
  and holds no auth-owner lease, is stopped by the heal job (`--by auto-idle`, with a receipt) — no private reaper
  needed. Anything that can't be read counts as busy. (#44)
- Sign-ins stay out of the human's browser: the guard refuses an agent's `open <url>` and `open -a <a browser>`
  (`"guardOpen": "report"` only records); `browser-owner open AGENT URL` opens it as a new tab in the agent's own
  browser (http(s) only, started first if down, an `authSites` site taken for the agent); `rainbowomma-browser` is a
  `BROWSER=` launcher for frameworks' `webbrowser.open`, which never falls back to the human's browser; MCP tool
  `open_in_my_browser`. (#42)
- A job's tabs: `browser-owner job-start` / `job-end` / `job-keep` / `job-close` (MCP `job_start`, `job_end`, `keep_tabs`,
  `close_job_tabs`) — the tabs a job opened are put to the agent at its end, kept ones (and the tabs they opened)
  stay, the rest close through CDP, or by the scheduled tab job a minute later; never the last tab, a tab another
  client drives, or one that was there before. (#43)
- `browser-owner presence` and `bin/rainbow_presence.py`: one "is the human at the Mac?" answer (recent input, a locked
  screen; unknown counts as present) shared by the guard, screen-owner, the cursor proxy and browser-owner. When nobody
  is, an agent's start or `open` brings its window to the front with that tab; when someone is, it stays in the
  background. (#35)

### Changed
- `install.sh` keeps a manifest (`$RAINBOW_HOME/installed.txt`) of what it put in place, and saves a file of yours it
  would replace (`$RAINBOW_HOME/backup/`). `uninstall.sh` removes only what it installed and you did not change since,
  then puts your files back; an older install without a manifest loses only files identical to RainbowOMMA's.
- Logs: the heal and sweep jobs print only what changed (stamped with `"at"`, a heartbeat once a day); logs in
  `$RAINBOW_HOME/logs` rotate weekly, kept 4 weeks (`receipts.jsonl` stays whole); `rainbowomma-doctor logs` merges every
  log into one timeline. Reinstall (or add `--scheduled` to the jobs) to get the quiet job output. (#46)

### Fixed
- proc-owner: a recorded process mark holds only while the process is the same one — its command line and, now, its
  start time (a pid the system handed out again, to the same kind of command, is never the agent's). On macOS,
  `RAINBOW_AGENT=…` counts only in a process's environment, never as words in its own command line.
- office-owner: a damaged .docx/.rtf/.doc is refused before Word opens it (exit 2); a dialog open in Word answers
  `blocked-by-dialog` at once instead of a run of -1708s; a stuck Word that office-owner launched is quit once
  (saving ask, at most every 10 minutes) and the conversion retried once. (#36)
- office-owner: temp copies a failed conversion leaves in Word or Excel are recorded and closed — in `finally`, and by the
  sweep before it decides whether the app may quit — so a failure no longer keeps Word open for days. (#37)
- office-owner: a failure never has an empty reason — an osascript timeout says so — and the AppleScript error number
  is returned as `errno`. (#38)
- heal: colors missing on an open browser are reported again after ~4 h with how long (at most once a day) and marked
  `themePending`; an idle stop in the same run puts them back. (#45)

## [0.2.0] — 2026-10-24

### Added
- Tab housekeeping: `browser-owner tabs` measures the CPU of every tab in the agents' own browsers (through their CDP
  ports) and, for a stale tab hot for 30 minutes, reloads it, then closes it if it stays hot — never the last tab, one
  an agent drives, an excluded or `managedBy` browser, or the human's Chrome; nothing is killed. A dry run until
  `tabSweep.mode` is `apply`. `install.sh --with-tab-sweep`: every 15 minutes, a daily summary, a notification per close.

### Security
- A security review of the whole code (guard, owners, installer, CI) and its fixes. The guard now refuses: `kill -1`,
  `kill 0` and process groups; `xargs kill`; kill from inline code; commands hidden in heredocs, `| sh`, `<<<`,
  `env -S`, `find -exec`, `timeout`/`setsid`/`stdbuf`/`flock`/`script`, `sh -c --` and AppleScript's `do shell script`;
  an owner tool acting as another agent or the human (`--by`, its agent argument, `as-agent`); setting `RAINBOW_HOME`,
  `BROWSER_OWNER_REGISTRY`, `RAINBOW_AGENT` or `RAINBOW_TEST_*`; writing RainbowOMMA's state or `browsers.json` (shell
  and Write/Edit); the human's Chrome profile (shell and file tools); another agent's DevTools port on any host
  (`127.1`, `[::1]`, `0.0.0.0`); quitting or closing Chrome through AppleScript; `rm -r` of `~/.`, `~/Library`,
  `~/Documents` and the like; more ways to take a port (`php -S`, `nc -l`, `next -p`, `http.server -b`). An error while
  judging, or no python3, is a refusal (it was a pass).
- Every owner tool acts only as the caller (`RAINBOW_AGENT`): screen-owner, sim-owner, rainbowomma-clip, port-owner,
  proc-owner, office-owner, browser-owner. `human` and `human-*` are never an agent's name; screen leases last at most
  60 minutes.
- Approvals: no environment variable answers for the human (`RAINBOW_TEST_APPROVE` is gone); an approval is the asking
  agent's only and is used once even under parallel calls (locked); a command too long to read is refused, not cut; the
  reason is one short line.
- browser-owner: a link inside an agent's profile (to the human's) stops start, recover and heal; a theme folder with
  anything but the theme in it is rebuilt (the human's too); lock and log files never open through a link; a CDP message
  is capped at 32 MB; idle-stop needs a known start time; the browser MCP packages are pinned.
- proc-owner: a Python framework is its own root, and nothing at or above tmux, a login, a terminal or an editor ever is;
  a process under one agent's mark can't register as another.
- The menu bar strips newlines and `|` (no injected `bash=` items); a planted link at the pause flag counts as paused;
  receipts, approvals and state are yours only (0700/0600); an OTLP export to another URL keeps its own cursor; the
  cursor proxy holds batches, calls without an id and unreadable lines while paused.
- Installer: `--adapter` takes plain names only and paths are escaped; `uninstall.sh --purge` removes only a folder that is
  RainbowOMMA's (never your home); the Dock tray empties only a folder named RainbowOMMA; labels can't break out of
  AppleScript; the Claude Code adapter guards Write/Edit/Read too.
- CI: actions pinned by commit, no persisted credentials, tools pinned; releases only from main, with a write token
  only in the release job.

### Added
- `receipts --export-otlp`: receipts to an OpenTelemetry collector (OTLP/HTTP JSON logs, `gen_ai.agent.name`).
- Apps an agent never drives: `deniedApps` (default: terminals, System Settings, Keychain Access, Passwords, Activity
  Monitor) and per-agent `"apps"` allow/deny, for AppleScript, `open -a` and computer-use tools.
- `docs/ISOLATION.md`: separate macOS users, VMs, containers, virtual displays, credentials, and standards to watch.
- `sim-owner`: an iOS Simulator of each agent's own; the guard refuses `simctl … booted` and another agent's (or a
  shared) simulator. `rainbowomma-clip`: a clipboard of each agent's own; a named agent's `pbcopy`/`pbpaste` are refused.
- CI runs the test suite on Linux too.
- `screen-owner`: one lease for the screen (keyboard, mouse, the window in front). Foreground GUI actions take a short
  lease by themselves through the guard, so two agents never type into each other's windows; `takeover`/`handback`
  let the human stop every agent's GUI action and give it back (also in the menu bar).
- `rainbowomma-approve`: sending through Messages or Mail needs the human's "Allow once" for that exact command; no
  agent may click while the dialog is up. MCP tools: `take_screen`, `release_screen`, `ask_human_approval`.
- `browser-owner mcp-config`: a Chrome DevTools MCP or Playwright MCP entry on the agent's own browser; the guard refuses
  `--autoConnect`/`--extension` and another agent's CDP port.
- `sensitiveSites`: an agent's browser tools open them only while the human is at the Mac.
- `rainbowomma-pause` (the stop button for all agents) and `install.sh --with-menubar` (a SwiftBar item: agents as
  colored dots, open/front/close, pause with ⌘⌥⌃P, the latest receipts).
- `office-owner xlsx`: the real Excel recalculates every formula on its own copy, which then replaces the workbook (or
  goes to `--out`); `--pdf` exports the active sheet. A workbook open in Excel is never written under.
- `rainbowomma-doctor`: what's in place, what's missing and how to fix it (`--json` for agents); changes nothing.
- `uninstall.sh`, and `install.sh --adapter <framework>`: the adapter with your paths filled in, ready to merge.
- CI lints Python (ruff, real errors only) and every shell script (shellcheck, warnings and up).
- `"chrome"` per agent in `browsers.json` (`stable`, `beta`, `dev`, `canary`, `cft` or a path to a Chrome `.app`): the
  agent's browser runs as a separate app, so the human's ⌘Q and Chrome updates can't reach it. Every Chrome flavor is
  recognized as an agent's root process.
- Receipts: every acting command of every owner and every guard refusal leaves one JSON line in
  `$RAINBOW_HOME/logs/receipts.jsonl`; `bin/receipts` reads them back.
- The human at the keyboard comes first: GUI commands and MCP computer-use actions wait until the human has paused for
  5 seconds (the guard refuses them; the cursor proxy holds them, at most 30 s). The Claude Code adapter runs the guard
  before MCP computer-use actions too.
- The guard refuses `rm -r` of the home folder, the whole disk or a system folder.
- `port-owner`: a port range per agent (`"ports"` in `browsers.json`, by default 100 ports from 41000), leases inside
  it (`lease`, `env` for `eval`, `who`, `release`, `list`), and the usual dev ports kept for the human (`humanPorts`).
  The guardrail refuses `kill-port`, `fuser -k` and `lsof`/`ps` piped into `kill`, and holds an agent started with
  `RAINBOW_AGENT=<name>` to its own ports (`--port`, `PORT=`, `docker -p`, `http.server`).
- `proc-owner`: whose a process is (`RAINBOW_AGENT` in its environment, an ancestor, or the agent's Chrome; else the
  human's), `kill --by` that stops only your own, `list`, and `reap`, which stops a session's leftover servers and
  returns its idle port leases. The guardrail refuses a plain `kill <pid>` of another agent's (or, for a named agent,
  the human's) process.
- `as-agent NAME COMMAND`: runs any agent as NAME (`RAINBOW_AGENT`, `RAINBOW_SESSION`) and reaps when it exits;
  `rainbowomma-session-end`, the session-end hook for Claude Code, Gemini CLI, Factory Droid and Copilot CLI. The
  Claude Code adapter names its agent (`"env": {"RAINBOW_AGENT": "alpha"}`).
- `rainbowomma-mcp`: the owners as MCP tools (`lease_port`, `who_port`, `whose_process`, `stop_process`,
  `my_processes`, `browser_status`, `start_my_browser`, `recover_my_browser`), standard library only.
- Guardrail plug-ins for 17 agent frameworks (`docs/AGENTS.md`): Claude Code, Codex CLI, Gemini CLI, OpenCode, Kilo
  Code, Qwen Code, Factory Droid, Hermes Agent, Goose, Zed, GitHub Copilot (CLI and VS Code), Cursor, Cline, Continue,
  and drafts for Windsurf, Amp and OpenClaw. They share one hook, `bin/rainbowomma-guard`, which reads each
  framework's payload, and add the framework's own deny rules where it has them.
- `cua-color-proxy`: an MCP proxy in front of `cua-driver mcp` that gives every session of any MCP agent (Claude Code,
  OpenClaw, OpenCode, Codex CLI, Cursor, …) that agent's colored cursor, with no change to the agent.
- `CONTRIBUTING.md`, `SECURITY.md`, issue and pull request templates.
- A logo, real screenshots, and a branded social preview.

- `browser-owner front <agent>`: brings the agent's browser to the human's front, un-minimizing its windows through its
  own CDP port. `desk-browser.sh open` uses it for a browser that is already open.
- `install/make-dock-tray.sh`: the agents' browsers as one group in the Dock, right after Chrome, closed by the person's
  own Chrome in their color (`--remove` takes it out).
- `browser-owner heal` and `install.sh --with-heal`: every 30 minutes and at login, the colors Chrome Sync took come back
  (now for a closed browser; on the next start, with one notification, for an open one), and a Chrome update is noted.
- `ONLY=<agent> install/make-desktop-apps.sh`: one agent's icons, nothing archived.

### Changed
- The Claude Code guard moved to `bin/rainbowomma-guard` (installed with the other tools); the Hermes adapter files
  moved to `adapters/hermes/`.
- Desktop icons (`make-desktop-apps.sh`, `desk-browser.sh`) are made for every agent in `browsers.json`, in its own
  color, instead of three fixed agents. Every "close" icon asks for confirmation. `make-desktop-apps.sh --bin DIR`.
- The example registry uses orange, blue and green, like the screenshots and the logo.
- The English frame text reads "<label> · AI Agent · Do not touch". Existing English themes are rebuilt once.
- `bin/browsers.json` is no longer tracked: `install.sh` creates it from `examples/browsers.example.json`, and a missing
  registry gets a clear answer instead of a traceback.

### Fixed
- macOS 27 hides other processes' environments (`ps -E`), so `RAINBOW_AGENT` could no longer show whose a process was
  and the guard's `kill <pid>` rule failed open. Ownership now comes from marks the agents write: `as-agent` registers
  its shell (`proc-owner register`), the guard registers the agent framework above it and records its descendants
  (`$RAINBOW_HOME/state/proc-roots.json`, pid + command line). "Can't tell" is refused: a named agent may `kill` only
  what is provably its own, and an agent without a name no live process at all.
- An agent's theme comes back after Chrome Sync replaced it (signing in to Google inside the agent's profile).
- `office-owner` reports osascript's own reason for a failure instead of "exit 1".
- `desk-browser.sh` exits 1 with the reason on stderr when a browser didn't open or close.
- The test suite keeps all its state in a temporary folder, so it never shares a lock or lease with a live install.
- The guard reads the shell line instead of matching raw text. It now blocks `/usr/bin/pkill`, `\pkill`, wrappers
  (`sudo`, `env`, `nohup`, `xargs`), `sh -c` / `eval`, `ps | grep | xargs kill` and `lsof -ti :92xx | xargs kill`, and
  Chrome started with `open -a … --remote-debugging-port`. It no longer blocks a commit message, an `echo`, a search or
  a heredoc that only mentions `pkill`.
- The guard stops an agent from acting as the human: `--by human`, `LAUNCH_BY=human`, and the human's desktop scripts
  (`desk-browser.sh`, `kill-chrome.sh`, `human-chrome.sh`).
- `cua-color-proxy` no longer stops forwarding the agent's messages after one malformed tool call.
- `office-owner pdf` no longer replaces a PDF that is already there; `--force` replaces it on purpose.
- `office-owner` records that it launched an app only after the launch worked, and never takes over a Word the human
  opened later.
- `browser-owner idle-stop` refuses another agent (`--by` another agent's name) and a browser opened less than
  `idleMinutes` ago.
- A theme install no longer overwrites `lastStop`; it is recorded as `lastThemeInstall`.
- A theme install no longer leaks file descriptors, and sees at once when Chrome dies.
- The shell tools skip macOS's `python3` stub (it asks to install the developer tools) and look for Homebrew's Python
  first, like the wrappers.
- `office-owner close` reports a document left open even when the agent held more than one lease on it.
- Desktop icons escape the agent's label inside AppleScript.
- The example launcher no longer claims to be the human (`LAUNCH_BY`, default the agent), stops when browser-owner
  calls it (`BROWSER_OWNER_LAUNCH`), and allows only its own CDP origins instead of `*`.
- The shell tools find each other beside themselves, so `install.sh --bin DIR` works.
- Icon text shrinks to fit the circle.

### Known limitations
- `proc-owner` reads a process's environment with `ps -E` on macOS; that, `as-agent` and the session-end hooks are
  tested with fakes and on Linux, not yet with each real agent.
- `cua-color-proxy` is tested against a fake driver only; the left-to-right frame placement is not yet measured on a
  real Mac.

## [0.1.0] — 2026-10-14

First public release.

### Added
- `browser-owner`: one owner per agent Chrome (its CDP port + profile), with one lock per agent, human-only stop,
  ⌘Q detection, a careful `recover`, focus given back to the human, and a real Chrome theme in each agent's color.
- `office-owner` (= `agent-office`): per-document leases in Word / Excel / Acrobat / Preview, Word → PDF through the real
  Word, and an idle quit only for apps it launched itself.
- Colored CUA cursor per agent for Cua Driver computer use, with Hermes Agent adapters.
- **English and Hebrew** user interface: one message catalog (`bin/rainbow_i18n.py`), chosen by `RAINBOW_LANG`, the Mac's
  preferred language, or the locale. In English (LTR) the agent's name is drawn along the right part of the frame.
- `install.sh`: installs the tools, creates `browsers.json` from the example without ever overwriting yours, and with
  `--with-sweep` loads the launchd sweep with absolute paths.
- `RAINBOW_HOME`: one configurable root for logs, state and themes (default `~/.rainbowomma`).
- Claude Code guard (`adapters/claude-code/`): a PreToolUse hook that blocks pkill / killall / AppleScript-quit of Chrome /
  Chrome on a debug port, plus a settings example.
- Desktop open/close icons, the human's Chrome theme, and `kill-chrome.sh` that spares every agent browser.
- Tests on macOS in CI (fakes only — never a real browser or app).

[0.6.1]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.6.1
[0.6.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.6.0
[0.5.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.5.0
[0.4.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.4.0
[0.3.1]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.3.1
[0.3.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.3.0
[0.2.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.2.0
[0.1.0]: https://github.com/aviv27-dev/RainbowOMMA/releases/tag/v0.1.0
