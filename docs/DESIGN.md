# RainbowOMMA — design

## 1. Principles
1. **One owner per resource; everyone else asks it.** Owners: `browser-owner` (agent browsers), `office-owner` (= `agent-office`)
   (documents agents open), the human (their own Chrome).
2. **The human first.** Only the human closes an agent's browser for good (`stop --by human`); a person's ⌘Q is
   respected; a new window never stays in front of the human; an app the human launched is never quit (office-owner
   quits only apps it launched itself, after 10 idle minutes with no documents open).
3. **Unknown = do nothing.** A port that answers but is not the agent's browser is `blocked`, not "up". A profile in use
   is `profile-busy`. An app that cannot answer means "keep the lease". A process table that changed during the probes
   means "do not kill".
4. **One JSON answer, always** (exit 0 ok · 2 refused · 1 failure) — agents parse it; humans read the why in English or Hebrew (§7).

## 2. Components (repo layout)
| Path | What |
|---|---|
| `bin/browser-owner(.py)` | the owner. `list · names · status · start · stop [--allow-reopen] · idle-stop · recover · front · human-theme`, `--by WHO` |
| `browsers.json` (beside the tools; `install.sh` creates it from `examples/browsers.example.json`) | the registry: one row per agent — `port` (9222–9299, unique), `profile` (unique real path, no spaces, never a personal Chrome dir), `color`, `label`; optional `launcher`, `managedBy`, `idleMinutes`, `noTheme`, `ports` (`"41000-41099"`), `chrome` (`stable` · `beta` · `dev` · `canary` · `cft` · a path to a Chrome `.app`); top-level `humanPorts` |
| `bin/port-owner(.py)` | every agent's ports: a range per agent (`ports` in the registry, default 41000 + 100 × (CDP port − 9222)), leases inside it, `humanPorts` never leased: `lease · env · who · release · list` — §8 |
| `bin/rainbow_tabs.py` | tab housekeeping for `browser-owner tabs`: per-tab CPU through CDP, the reload-then-close rule — §15 |
| `bin/proc-owner(.py)` | whose a process is (a mark the agent wrote — its registered root or a process seen under it —, `RAINBOW_AGENT` where the OS shows environments, or the agent's Chrome tree; else not provably any agent's): `whose · kill --by · list · reap · register` — §9 |
| `bin/as-agent`, `bin/rainbowomma-session-end` | run any agent as a named agent (`RAINBOW_AGENT` + `RAINBOW_SESSION`, reap on exit) · the session-end hook adapters run — §9 |
| `bin/rainbowomma-mcp(.py)` | the owners as MCP tools for any MCP agent (stdio, standard library only) — §10 |
| `bin/theme-frame.js` | draws the agent's name onto the theme's frame image (AppKit via JXA — no image library) |
| `bin/office-owner` = `bin/agent-office(.py)` | document leases in Word/Excel/Acrobat/Preview, real-Word → PDF, quitting only the apps it launched: `open · close · renew · pdf · sweep · list · apps` |
| `bin/kill-chrome.sh` | the human's broom: closes their Chrome + headless leftovers, spares every agent browser; `--all` goes through the owner |
| `bin/desk-browser.sh`, `install/make-desktop-apps.sh` | colored desktop icons: open/close each agent, the human's Chrome, all agents (`ONLY=<agent>`: one agent's) |
| `install/make-dock-tray.sh`, `install/dock_tray.py`, `install/icon-lib.sh` | the agents' browsers as one group in the Dock after Chrome (`--remove`) · the Dock placement · the shared icon drawing |
| `examples/agent-shortcut` | `<agent>-browser <cmd>` = `browser-owner <cmd> <agent>` (kept for callers that know the old name) |
| `examples/agent-launcher.sh` | an agent with its own launcher; the owner calls it back with `<LAUNCHER_ENV>=1` |
| `bin/rainbowomma-guard(.py)` | the one pre-tool hook every guardrail adapter runs; reads each framework's hook payload — §5 |
| `adapters/<framework>/` | one folder per agent framework: hook wiring, native deny rules, plugins — see `docs/AGENTS.md` |
| `bin/cua-color-proxy(.py)` | MCP stdio proxy in front of `cua-driver mcp`: every session of an MCP agent wears that agent's cursor theme — §6 |
| `bin/rainbow_i18n.py` | the message catalog (English + Hebrew) and the language choice — §7 |
| `bin/rainbowomma-doctor(.py)` | checks what's in place (python, registry, each agent's Chrome, state folder, tools, System Events permission; optional Word, Excel, Cua, jobs, guard) and how to fix what isn't; changes nothing |
| `uninstall.sh` | takes out the tools and the launchd jobs; `--purge` also `browsers.json` and `$RAINBOW_HOME`; never the agents' profiles |
| `install.sh` | copies the tools, creates `browsers.json` from the example (never overwrites), the state folders, `--with-sweep` / `--with-heal` the launchd jobs with absolute paths, and `--adapter <framework>` an adapter with the user's paths filled in under `$RAINBOW_HOME/adapters/` |
| `bin/human-chrome.sh` | opens (or brings to front) the human's own Chrome, never an agent's |
| `bin/desk-browser.sh` | what the desktop icons run: `open\|close <agent>`, `open\|close human`, `close agents` |
| `tools/cursor-themes/build_cursor_themes.py`, `cua.default.lottie` | one Cua cursor theme per agent in its color — §6 |
| `adapters/hermes/cua-cursor-theme.patch`, `adapters/hermes/cursor-config.yaml` | Hermes Agent: select the agent's cursor theme per session — §6 |
| `install/rollback.py` | saves the version an upgrade replaces in `$RAINBOW_HOME/versions` and puts it back (`install.sh --rollback`); checks every saved file before it writes anything |
| `install/com.rainbowomma.heal.plist` | the launchd heal template (every 30 min, at login); `install.sh --with-heal` writes it with absolute paths |
| `install/com.rainbowomma.agent-office-sweep.plist` | the launchd sweep template; `install.sh --with-sweep` writes it with absolute paths |
| `.github/workflows/tests.yml`, `release.yml` | tests on macOS for every push and PR · a release from a `v*` tag or by hand from the Actions tab |
| `tests/test_rainbowomma.py` | fake process table, fake osascript, fake Chrome — never touches a real browser |

## 3. browser-owner — behavior that was measured, not guessed
- **Identity.** An agent's browser = a root Chrome process with BOTH `--remote-debugging-port=<its port>` and
  `--user-data-dir=<its profile>` as whole argument values (`=92220` or `…-personal` are not it). Kills reach only that
  root and its descendants, re-validated right before the signal. One exception: the human's `stop` also closes a Chrome
  on this profile from before its row changed, when something of ours is on it too: the whole window
  name browser-owner gives, the port its last start that worked opened Chrome on, or this agent's broker as its parent.
  `stopped` means a new process table no longer has it.
- **Status words.** `up` (its own root answers) · `blocked` (the port answers, not from its root — the listener is named
  via lsof) · `profile-busy` (its profile is open in a Chrome without its port) · `hung` · `down`.
- **"The human closed it."** `stop --by human` remembers `offByHuman`; agent/keepalive starts are `refused` until the
  human opens it. `--allow-reopen` closes without that memory. A stale flag (browser up again ≥2 min after the stop, its
  own root answering) is cleared — only under the lock, never by `status` (status never writes).
- **⌘Q.** Chrome writes `exit_type: Normal` for ⌘Q *and* for reboot/logout/AppleScript quit/our own SIGTERM. It counts as
  a person's quit only if the Preferences file was written after the last boot, ≤2 h ago, and not within ~3 min of an
  owner stop. Then agent starts answer `closed-by-person`.
- **Recover.** For anyone but the human: three probes over ≥30 s and one more look before any kill (a Mac deep in swap
  must not lose a logged-in session to one missed probe).
- **Focus.** `open -g` is NOT enough — Chrome activates itself when its window appears. The owner records the front app
  before the start and gives the front back once if the agent's window took it; never against a newer choice of the
  human (`user-moved`); no Automation consent → `no-permission`, recorded as such.
- **CDP origins.** New agents get `--remote-allow-origins=http://127.0.0.1:<port>,http://localhost:<port>`, not `*`.
  Python websocket-client sends that Origin; Node `ws`, urllib, Playwright and Vercel's agent-browser CLI send none.
- **Theme (the "rainbow").** Chrome's built-in profile color is always a pale tonal shade — useless at a glance. A real
  theme (an unpacked theme extension) paints the whole frame. Branded Chrome ≥137 ignores `--load-extension`, so the
  owner installs it through the DevTools **pipe**: Chrome with `--remote-debugging-pipe --enable-unsafe-extension-debugging
  --no-startup-window` (no window at all), `Extensions.loadUnpacked`, then **wait until the profile's Preferences record
  the theme id** (closing at once lost it — Chrome applies the theme asynchronously), then close that instance (recorded
  as an owner stop), then start normally. Pipe fds must be 3/4 in the child: dup the pipe ends above 4 first, use
  `close_fds=False`. A windowless Chrome does not exit when the pipe closes; a windowed one does. A failed install falls
  back to the profile color and records `themeError`. Rebuilt when `THEME_VERSION`, color or label changes.
  Chrome compiles the installed theme into `Cached Theme.pak` inside the theme folder and paints the frame from it at
  every later start; the folder may hold only that file, `manifest.json` and `frame.png` (anything else — a script, a link —
  rebuilds it), so the cache is never thrown away and the agent's next window keeps its color and name.
- **Name collision.** Do NOT call any tool `agent-browser`: Hermes Agent looks up Vercel's `agent-browser` CLI on PATH.

- **Front for the human.** `front` un-minimizes first: activating an app never de-miniaturizes its windows, so through the
  agent's own CDP port (a standard-library WebSocket client, no package) every minimized window of its browser goes back
  to `normal`, and the tab already shown is activated, never another tab. No Automation grant is needed. Then the
  browser's root process is brought to the front. Local CDP calls never go through an `http_proxy`.
  A window that is maximized and then minimized goes on saying `maximized` on macOS. Asking Chrome to maximize it tells
  (`rainbow_presence.window_state`): it refuses for a minimized window and does nothing to an open maximized one; no macOS
  permission. While its person sizes such a window, Chrome is a moment behind and the question would undo that, so the
  broker asks only about a window that rests: the same bounds in two looks, and for 10 s after they changed. In pipe mode the broker does the work itself (`RainbowOMMA.front`, only over its own socket): its rule never
  to raise a window over a person, and a hold, are for the agent's commands and not for a person asking to see the
  browser. The click on the icon isn't a click in the browser: when every window was minimized, or another app was in
  front, it doesn't count for a hold. A window still minimized afterwards is `no-front`, exit 1.
- **A theme Chrome Sync replaced.** Signing in to Google inside an agent profile lets Chrome Sync swap the agent's theme
  for the account's (`extensions.theme.id` emptied). The theme counts as installed only while the profile carries it, so
  the next start puts it back. `heal` (the `com.rainbowomma.heal` launchd job: every 30 minutes and at login) does it
  sooner for a closed browser, under its lock. An open browser is never restarted for its colors: `themeMissingSince`
  and one notification. A Chrome update (`CFBundleShortVersionString`, kept in `chrome-version.json`) gets one
  notification saying whether every agent still has its theme and, if the Dock tray was built, its applet.
- **Idle browsers stop by themselves (`idleMinutes`, default 60; #44, #91).** Every heal run (30 min) checks each agent
  browser: no command from its agent and no tab added, closed or navigated for `idleMinutes`, and no auth-owner lease (a
  sign-in lock on a site) → `idle-stop --by auto-idle`, logged first (which browser, for how long nobody worked in it,
  and why) and with a receipt. A command is what the agent sends to its own browser — a navigation, code it runs, a
  download: cdp-broker records each one in pipe mode, and the guard records an allowed browser-tool call or a command at
  the agent's own CDP port (`rainbow_presence.stamp_activity`, `$RAINBOW_HOME/state/browser-activity.json`). RainbowOMMA's
  own reads and a client setting up its connection don't count, and a client that only stays connected doesn't keep the
  browser up. Anything it can't read counts as busy. `"idleMinutes": 0` (or `managedBy`) keeps a browser up;
  `rainbowomma-doctor` names those.
- **Swap nearly full (#91).** Above 85 % of swap in use, heal says so once for the event — a notification, a log line and
  a receipt with how much memory each agent browser holds — and again only after it has gone back below 70 %.
  `rainbowomma-doctor status` lists the same while it lasts.
- **Colors missing for long.** A theme missing on an open browser is said once, then again after 8 runs (~4 h) with how
  long, at most once a day; `themePending` shows in `status`. The idle-stop runs before the theme check, so a browser it
  stops gets its colors back in the same run.

## 4. agent-office
A document is identified by its full path (every spelling: `/var` vs `/private/var`). It is closed only if the agent
leased it, nobody had it open before (else the lease is born `shared`), and the app says it is saved — checked in the
SAME AppleScript that closes it. Never `tell application` an app that is not running (it would launch on the human's
screen). One lock for open/renew/close/sweep; the sweep re-reads each lease before closing; leases < 2 min are not
dropped (`open -g` returns before the app lists the document); leases of documents closed by hand are dropped.

**Word → PDF (`pdf`).** Always the real Word (LibreOffice renders complex Word layouts differently). The source is copied to a
uniquely named file (`ofc-pdf-<hex>`) inside ONE fixed work folder — Word's sandbox asks permission per folder, so a fixed
folder means one grant ever. Only documents with that name (or its PDF) are closed; `active document` is never used, so a
human typing in another Word window is never touched. Conversions run in parallel; a dialog or a hang ends in a timeout
(100 s), the copy is closed by name and the call fails clearly. Use LibreOffice only for spreadsheets and slides.

**Quitting apps (`sweep` → idle quit).** Every use records who launched the app: if it was already running when
office-owner first touched it, it is the human's and is never quit. An app office-owner launched is quit when it has been
idle ≥ 10 minutes, no lease or conversion is in flight on it, the SAME process is still running (a relaunch by someone else
makes it the human's), and — checked inside the quit AppleScript itself — it has no documents open. One window per agent
working in parallel is fine; the app is shared, the documents are not.

- **xlsx through Excel.** A workbook written by a script (openpyxl, pandas) carries formulas without computed values.
  `office-owner xlsx` has the real Excel open a uniquely named copy, recalculate every sheet (by index — `repeat with sh
  in (worksheets of wb)` fails with -50), save, optionally export the active sheet to PDF, and close that copy by name.
  Only then does the copy replace the source (or go to `--out`). A workbook open in Excel — or when Excel can't say — is
  never written under.
- **A blocked Word.** One modal dialog (a damaged .docx: "unreadable content") blocks every AppleScript call to Word, so
  every later conversion failed (-1712, then -1708) until a person quit Word. Now: a .docx is checked first (a zip with
  well-formed `[Content_Types].xml` and `word/document.xml`, no DTD), a .rtf/.doc by its header — refused (exit 2)
  before Word sees it; a dialog or sheet in Word (System Events, `AXDialog`) answers `blocked-by-dialog` at once; a
  Word office-owner launched that shows no window and doesn't answer is quit once (`saving ask`, at most every
  10 minutes) and the conversion retried once. The human's Word is never quit.
- **Leftover copies.** Every temp copy office-owner opens is recorded with the app's pid (`office_temps.json`) until it
  is closed; closing runs in `finally`. The sweep closes those copies — only `ofc-*` names of that pid, never a leased
  or a person's document — before it asks whether the app has documents left and may quit.
- **Never "()".** osascript's timeout and a failure with no output have a reason (`timeout after N s`); the AppleScript
  error number (`-1712`, `-1708` …) is read from the text, whatever its language, into `errno` in the answer.

## 5. Agent adapters (the guardrails)
- **One guard, many frameworks.** `bin/rainbowomma-guard.py` splits the shell line into simple commands (through pipes,
  `;`/`&&`, `$( )`, backticks, `sh -c`, `eval`, and wrappers like `sudo`/`env`/`xargs`; heredoc bodies are data) and
  judges each command by its name (`/usr/bin/pkill` is `pkill`): `pkill`, `killall`, `kill` with a process search
  (`pgrep`, or `ps`/`lsof` on Chrome or a 92xx port), AppleScript quitting Chrome, Chrome on a debug port (its binary
  or `open -a`), and an agent acting as the human (`--by human`, `LAUNCH_BY=human`, the desktop scripts, or setting the
  human's own settings such as `RAINBOW_HOME`, `OFFICE_EXTRA_APPS` or `OFFICE_WORD_DIR`). It also refuses AppleScript
  that quits a shared document app (Word, Excel, PowerPoint, Acrobat, Preview, Pages, Numbers, Keynote) or closes its
  documents or windows (`doc-app`): a document the human has open, unsaved, is gone with it — `office-owner` closes only
  the agent's own leased documents. Reading from those apps or bringing one forward goes through. It finds the command in each
  framework's payload (`tool_input.command`, Cursor's `command`, Windsurf's `tool_info.command_line`, Copilot CLI's
  `toolArgs` JSON text, Cline's `tool_call.input` / `preToolUse.parameters`) and refuses with exit 2 and the reason
  on stderr, or Cline's `{"cancel": true}` with `--format cline`. A payload it can't read is let through.
- **In-process.** `judge(event) → (why, command)` is the same decision without the hook's exit codes (`why` is None when
  nothing is refused; an error while judging is a refusal). `main()` prints it for the hook frameworks; a host that loads
  the guard itself — the Hermes plugin — calls it directly.
- **Native rules as a second layer** where a framework has them: Claude Code and Qwen `permissions.deny`, Codex exec
  policy `forbidden`, Gemini policy TOML, OpenCode / Kilo `permission.bash`, Factory `commandBlocklist`, Zed
  `always_deny`. Plugins where a framework only takes code: OpenCode / Kilo (`tool.execute.before`), OpenClaw
  (`before_tool_call`, draft).
- **Per-framework caveats** (Codex loads new hooks untrusted, Hermes needs hook consent, Copilot fails open on a hook
  timeout, Cline's refusal cancels the task, Warp's denylist only asks) are in `docs/AGENTS.md`.
Pattern rules only see the direct command — the owner-side checks stay the real protection.

## 6. The agent's CUA cursor (computer use)
Cua Driver draws an agent cursor overlay per session and supports installed cursor **themes** (dotLottie,
`cua.cursor-theme/2`: 12 action animations, 128×128 at 30 fps, vector shapes only). Its built-in default is tinted per session
name; an installed custom theme keeps its own colors.

- `tools/cursor-themes/build_cursor_themes.py` copies Cua's default source and swaps its single base color for each agent's
  color from `browsers.json`, giving `com.rainbowomma.cursor.<agent>`; `--install` runs `cua-driver cursor-theme
  validate / build / install`, so the driver itself checks every theme.
- Hermes Agent: apply `adapters/hermes/cua-cursor-theme.patch` (selects the profile's theme right after `start_session`) and
  add `adapters/hermes/cursor-config.yaml` to the profile. Reduced motion keeps the overlay from redrawing at rest.
- A theme is selected per session, because the driver has no global default. **`bin/cua-color-proxy`** handles this for
  every MCP client. It runs `cua-driver mcp` as a child and relays MCP stdio both ways unchanged. Before the first action on
  a session, it sends its own `start_session` (with `cursor_theme`) and `set_agent_cursor_theme`, and swallows their
  answers, so the agent never sees them and its request ids are untouched. Rules from the 0.21 session contract:
  - A call without `session` uses the transport's implicit session. The driver drops that session after 5 idle minutes or
    an `end_session`, so the proxy themes it again after 240 s without actions, or after the agent ends it.
  - A labelled session is themed once. A label the agent ended is never touched again, because `start_session` would
    revive it, and ordinary actions do not.
  - A failure, such as a theme that is not installed or no answer within 10 s, is logged to
    `$RAINBOW_HOME/logs/cua-color-proxy.log`, and the agent's call goes through as it came.
  - Tests drive it with a fake `cua-driver mcp`. *Not yet run against the real driver.*

```bash
python3 tools/cursor-themes/build_cursor_themes.py --registry ~/bin/browsers.json --install
cua-driver cursor-theme list            # com.rainbowomma.cursor.<agent> …
```

## 7. Language and the configurable root
- **One message catalog:** `bin/rainbow_i18n.py` holds every text a person sees, in `en` and `he`: `why`, notifications,
  desktop icon names, the profile and theme names, and the frame text. The Python tools import it, and the shell scripts
  call it (`rainbow_i18n.py KEY name=value`). The language is `RAINBOW_LANG`, else the Mac's first preferred language
  (`defaults read -g AppleLanguages`, checked before `LANG`, which the launchd job sets to `en_US`), else the locale, else
  English. Status words, exit codes and JSON keys are never translated.
- **Adding a language:** add its text to every entry in `M`, its code to `LANGS`, and to `RTL` if it reads right to
  left. A test checks that every message has every language.
- **Direction on the frame:** Chrome lays the frame image from the window's left edge. In RTL the tab strip grows from the
  right, so the name is drawn twice on the free left part. In LTR the tabs grow from the left, so the name repeats along
  the rest of the 3000 px image, and the right part of any window width carries it. The RTL theme key is unchanged, so
  existing Hebrew installs are not rebuilt. LTR has its own key, so switching language rebuilds the theme once. *The LTR
  placement is not yet measured on a real Mac.*
- **One root:** `RAINBOW_HOME` (default `~/.rainbowomma`) holds logs, state, themes and the Word work folder.

## 8. port-owner — ports have owners too
- **Ranges, not a free-for-all.** Each agent owns a contiguous range (default 100 ports from 41000 + 100 × (CDP port − 9222),
  all below macOS's ephemeral 49152+; overlapping ranges are refused by the registry). The human owns everything else;
  `humanPorts` (default 3000, 3001, 4200, 5000, 5173, 5432, 6379, 8000, 8080, 8888, 9000, 27017) is never leased.
- **A lease is a promise, checked twice.** `lease` picks the first port in the range that is not kept for the human, not
  leased, not listened on (`lsof`) and binds on every interface. A lease nobody listens on is dropped after 10 minutes,
  so a crashed agent's ports come back. One lock file serializes every change.
- **The guard.** `kill-port`, `fkill`, `fuser -k` and `kill` with `ps`/`lsof`/`pgrep` are refused for every agent. With
  `RAINBOW_AGENT=<name>` in the agent's environment, `--port N`, `--port=N`, `VAR_PORT=N`, `docker -p HOST:…` and
  `python -m http.server N` must name a port in that agent's range (or leased to it); without it, only ports another
  agent owns or holds are refused. A port that appears only in text (a commit message, an `echo`) is not a claim.

## 9. proc-owner — every process has an owner
- **Who.** Ownership comes from marks the agents write themselves, never from reading another process's environment
  alone (macOS 27 no longer shows it, even to the same user). `as-agent` registers its own shell as the agent's root
  (`proc-owner register AGENT`, in `$RAINBOW_HOME/state/proc-roots.json`, keyed by pid *and* command line, so a
  reused pid is never the agent's); the guard registers the agent framework above it (the first ancestor that isn't a
  shell, a wrapper or python — never launchd, a login shell or a GUI app's helper such as an editor's) and, every
  10 s, records what runs under a root, so a server stays its agent's after it is re-parented to launchd. A live root
  stays its first agent's. A process is an agent's by such a mark, by a marked ancestor, by `RAINBOW_AGENT` in its
  environment where the OS still shows it (Linux, older macOS), or by being in the agent's Chrome tree. Anything else
  is "human" with `"via": "none"`: not provably any agent's.
- **Stop only your own.** `kill PID --by AGENT` sends TERM (`--force`: KILL after 5 s) only when the process is that
  agent's; `--by human` may stop any; pid 1 and the caller itself never. The guard applies the same rule to a plain
  `kill <pid>`: with `RAINBOW_AGENT` set, only what is provably the agent's own; without it, no live process at all
  (nothing can be shown to be the caller's). "Can't tell" is a refusal. `kill $VAR` and
  `kill %1` can't be resolved from the text and are let through.
- **After a session.** `reap AGENT` stops the agent's servers that outlived their session: processes of that agent,
  re-parented to launchd (ppid 1) and listening on a port. Never its Chrome, never the caller or its ancestors (the
  agent running the hook), and with `--session ID` only that session's (`RAINBOW_SESSION`, set by `as-agent`). Then
  the agent's leases nobody listens on go back. `as-agent` reaps on exit; frameworks with a session-end hook run
  `rainbowomma-session-end`, which does nothing without `RAINBOW_AGENT`.

## 10. rainbowomma-mcp — the owners as MCP tools
- One stdio MCP server per agent (`--agent NAME` or `RAINBOW_AGENT`), standard library only, newline-delimited JSON-RPC:
  `initialize` (answers the client's protocol version), `tools/list`, `tools/call`, `ping`.
- Each tool runs the same command-line owner as the agent (`RAINBOW_AGENT` set) and returns its one JSON answer as
  `structuredContent` and text; a non-zero exit (refused or failed) is `isError`. Acting tools need the agent name;
  `who_port` and `whose_process` work without it.

## 11. Receipts and the human at the keyboard
- **Receipts.** `bin/rainbow_receipts.py` appends one JSON line per acting command (start, stop, idle-stop, recover, front,
  heal changes; lease and release; kill and reap; open, close, pdf and what the sweep closed or quit) and per guard
  refusal to `$RAINBOW_HOME/logs/receipts.jsonl`, under a lock. Read-only commands leave none; a receipt that can't be
  written never stops the tool. `bin/receipts` reads them back by agent, tool and time.
- **Wait for the human.** macOS's `HIDIdleTime` (`ioreg -c IOHIDSystem`) says how long ago the keyboard or mouse was
  used. Under `RAINBOW_HUMAN_IDLE_S` (5 s), the guard refuses GUI-driving commands (`osascript` to System Events with
  keystroke/click, `cliclick`) and MCP computer-use actions (any tool named `…cua…`/`…computer…` except screenshots,
  `get_*`, `list_*` and session calls), and the cursor proxy holds the action until the human pauses, at most
  `RAINBOW_HUMAN_WAIT_S` (30 s). Unknown idle time (not macOS, no `ioreg`) never blocks.
- **`rm -r` of home.** The guard refuses a recursive `rm` of `/`, `~`, `$HOME`, `/Users/<name>` or a system folder.
- **Logs.** Everything lands under `$RAINBOW_HOME/logs`, every line with its time. The launchd jobs (`heal --scheduled`,
  `sweep --scheduled`) print a JSON line stamped `"at"` only when their answer changed (a counter ticking doesn't
  count) and once a day as a heartbeat. Once a week each `*.log` is renamed `NAME.log.YYYY-Www`, and rotated logs older
  than 4 weeks go; `receipts.jsonl` stays whole (the OTLP cursor counts its lines). `rainbowomma-doctor logs` shows every
  log — an agent's own `log` elsewhere too — as one timeline.

## 12. Wave B: browser MCPs, sensitive sites, the stop button
- **Browser MCPs on the agent's own browser.** `browser-owner mcp-config` prints `npx chrome-devtools-mcp --browserUrl
  http://127.0.0.1:<port>` or `npx @playwright/mcp --cdp-endpoint …` for the agent's own CDP port. The guard refuses
  `chrome-devtools-mcp --autoConnect` and `@playwright/mcp --extension` (they attach to the human's Chrome), and for a
  named agent any `127.0.0.1:92xx`/`localhost:92xx` that is another agent's CDP port.
- **Sensitive sites.** `sensitiveSites` (top of `browsers.json`): a domain matches itself and its subdomains. A browser
  tool whose action looks like navigation (`navigate`, `goto`, `new_page`, `open`, `url`) with a `url` to one of them,
  or `open`/a Chrome binary with such a URL, is refused unless the human used the keyboard or mouse in the last
  `RAINBOW_HUMAN_PRESENT_S` (120 s). Unknown idle time counts as absent.
- **The stop button.** `rainbowomma-pause` keeps `$RAINBOW_HOME/state/paused.json`. While it exists the guard refuses
  every command and tool call it sees, and the cursor proxy holds each action up to `RAINBOW_PAUSE_WAIT_S` (60 s), then
  answers it with `isError` without forwarding it. Read-only calls (screenshots, `get_*`) pass. Pausing and resuming
  leave receipts.
- **The menu bar.** `rainbowomma-menubar` prints a SwiftBar menu from `browser-owner list`, the pause flag and the latest
  receipts; every item runs the same tool a human would (`desk-browser.sh`, `rainbowomma-pause`, `rainbowomma-doctor`).
  `install.sh --with-menubar` writes the plugin into SwiftBar's plugin folder (or `$RAINBOW_HOME/swiftbar`).

## 13. Wave C: the screen, the human's takeover, approvals
- **One screen lease** (`$RAINBOW_HOME/state/screen.json`, under a lock): `{holder, until}`. A foreground GUI action by a
  named agent (AppleScript to System Events with keystroke/click, `cliclick`, an MCP computer-use tool that isn't Cua)
  takes or renews a 15 s lease through the guard; while another agent holds it, the action is refused with how long
  it has left. `screen-owner take` holds it longer (an agent can't take it while the human types). Cua's background
  actions don't need it.
- **The human's takeover** (`holder: "human"`, default 30 min, `handback` ends it): the guard refuses every GUI action,
  background ones too, and the cursor proxy holds them, then answers with `isError`.
- **Approvals.** The guard refuses AppleScript that sends through Messages or Mail (`send`, a new outgoing message)
  unless that exact command (its shell words) was approved: `rainbowomma-approve ask` shows the human a dialog with
  the command, "Allow once" stores its hash for 5 minutes, and the guard consumes it. While the dialog is up
  (`approval-pending.json`), no agent may click or type, so it can't press "Allow" itself. Anything but "Allow once" is
  `refused`, and `reason` (also in the receipt) says which: `declined`, `no-answer`, `not-shown` (the dialog didn't open,
  so nobody was asked) or `unknown`. The agent never opens the dialog again by itself.

## 15. Tab housekeeping (`browser-owner tabs`, `bin/rainbow_tabs.py`)
- **Measure.** One CDP connection per agent browser, on its own port only (the browser must be `up`: its listener is its
  own tree). Every page tab is attached in a flattened session; `Performance.getMetrics` twice, `sampleSeconds` apart:
  ΔTaskDuration / ΔTimestamp is the share of one core its renderer's main thread spent. The GPU process
  (`SystemInfo.getProcessInfo`, its cpuTime over the same window) can't be pinned to a tab: it is reported per browser,
  with one notification per hot spell (≥ `gpuPercent` for `hotMinutes`); a reload or close takes its load with the tab.
- **The rule** (`plan()`, no I/O): hot = ≥ `cpuPercent`. A tab hot in every run for `hotMinutes` and stale (seen for
  `minAgeHours`, or on the same URL for `idleMinutes`) is reloaded (`Page.reload`); still hot `hotMinutes` after that,
  it is closed (`Target.closeTarget`). A navigation starts its clock over; cooling down for `hotMinutes` re-arms the
  reload. Never: the browser's last tab, a tab another client is attached to (an agent driving it), an agent with
  `"tabSweep": false`, in `tabSweep.exclude` or `managedBy`. No process is signalled.
- **One more look.** Every path that closes a tab, and the sweep's reload, asks Chrome again right before each one
  (`in_the_way()`): it is still there, no client is attached, `keepTabs` doesn't keep it, its address is the one the
  decision was about, it isn't the last tab, and the agent isn't waiting for its person. No answer means no action. The
  tidy pass also plans again before each tab. At `finish` a leftover client doesn't count, only `keepTabs` and `stayUp`.
  The sweep detaches its own measurement first, so it neither counts as a client nor hides one. Chrome has no "close
  unless attached": a client that comes in between that look and the command right after it isn't seen. Text a person
  typed into a tab with no client isn't seen either.
- **Tasks and conversations** (#203). `tabs-job-AGENT.json` holds the job without an id, and under `tasks` one record per
  `--task` or `--session`: when it began, the tabs that were there before, its own for certain (`open --task`, or a
  sub-agent's), what it keeps, what waits to close, its conversation, its parent, and an action number. Chrome doesn't say
  who opened a tab, so a tab that appeared while two tasks were open is "maybe" both's: the first to end leaves it, the last
  one is asked. One that may be the job's without an id closes only by an answer, never by time. A record counts only in the
  run of the browser it began in (`Target.getBrowserContexts`' default context) and for 24 hours; after that its tabs
  are left alone. When the run can't be told, nothing closes for a task. Two writers wait for each other (`jobs_lock`). The
  record coordinates; it isn't a security boundary. A person's click still holds the agent's whole browser.
- **State and reports.** `$RAINBOW_HOME/state/tabs-AGENT.json` (first seen, URL since, hot since, reloaded), the
  agent's lock while it runs; each action a log line, each done one a receipt (the site's host only); a notification
  for every close; with `--scheduled` (the launchd job), the day's totals, and one summary notification the next day.
- **Dry run first.** `tabSweep.mode` is `dry-run` unless set to `apply`; `--apply` acts once, by hand. An agent may sweep
  its own browser only (owner and guard).
- **A tidy browser** (#76). Per agent, `restoreTabs` decides what a relaunch (after an idle-stop, a crash, a heal) brings
  back: `lastJob` (the default — the last session, less the tabs a finished job left), `all` (everything, untouched) or
  `none` (no `--restore-last-session`: a fresh window). On `start` (not when the human opens it) and before every
  idle-stop, a tidy pass (`tidy_plan()`, no I/O) closes exact-duplicate URLs (the most recently used copy stays), blank
  and new-tab pages, and the least recently used tabs past `maxTabs` (default 8). Never: a tab another client is
  attached to, the most recently used tab, the browser's last tab. The order of use is Chrome's `/json/list` on a port;
  `Target.getTargets` has none, so in pipe mode (or without an answer) only blank tabs and a finished job's close, and the
  answer says `"lastUse": "unknown"`. It follows `tabSweep.mode`: a dry run reports (log,
  answer), `apply` closes. Before idle-stop the tabs the agent's job opened close first, with no question asked — the
  agent is idle by definition — and their addresses are kept (`lastJobUrls`), so the restored session drops them once.
  Human-activated tabs aren't tracked, so the pass never runs while the human is the one opening the browser.
- **Off unless working** (`finish`). A session's end (the session-end hook, or the Hermes plugin) runs
  `browser-owner finish AGENT`: the agent's browser closes — the owner's stop, recorded in `lastStop` with `finish`,
  so a later start never reads it as a person's ⌘Q — and `restoreTabs` defaults to `none`, so the next start opens a
  fresh window. Never while the agent holds a sign-in lock, never a `managedBy` browser, never by a peer. `stayUp`
  (an http(s) address, per agent) instead keeps the browser up: no idle-stop, its tab is a `keepTabs` rule (host, keep 1),
  and `finish` closes every other tab, opens that one if it is gone, and activates it; `restoreTabs` stays `lastJob`.
- **Tabs that must stay** (`keepTabs`). Rules from the install's own `browsers.json` (top level for every agent, a row
  adds its own): `match` — a host pattern (fnmatch on the host) or, with `://`, on the whole address; `keep` (default 1)
  — how many of its tabs stay, in Chrome's order; `why`. The rules ride on the agent's CDP connection (`cdp_for`), and
  `pages_of()` / the sweep's `sample()` report a kept tab as attached, so every closing path — a job's end, idle-stop,
  heal's job leftovers, the tidy pass, the CPU sweep — already leaves it alone. A bad rule is a registry error that names
  the agent. The repository ships no site names; an install lists its own.

## 16. auth-owner — one agent at a time signs in (optional)
- **Off by default.** Only sites under `"authSites"` in `browsers.json` count (a host or any subdomain of it).
- **The lease.** `lease AGENT SITE` (≤ 60 min, default 10; `--wait` ≤ 600 s queues) in `$RAINBOW_HOME/state/auth.json`,
  under a lock; the same agent renews; `release` gives it back. The guard refuses an agent's browser tools (and `open`,
  a Chrome command line) on a listed site unless that agent holds it; an agent without a name is refused there.
- **The code.** `code AGENT SITE` works only for the holder: a dialog asks the human for the one-time code, which goes
  back in that agent's answer and never into a receipt or a log.

## 17. cdp-broker — an agent's Chrome on a pipe (`"cdp": "pipe"`)
- **Why.** `--remote-debugging-port` serves CDP, unauthenticated, to every local process and every macOS user. In pipe
  mode Chrome gets `--remote-debugging-pipe` (fds 3/4, NUL-separated JSON) from `cdp-broker`, started by `browser-owner
  start`; the browser is recognized by its profile and the pipe flag; `kill-chrome.sh` spares it.
- **Who may talk to it.** `$RAINBOW_HOME/cdp/AGENT/cdp.sock` (folder 0700, socket 0600) for browser-owner, tabs and
  front — HTTP `/json/version` and a WebSocket. On `127.0.0.1:PORT`, only a WebSocket at `/devtools/browser/<token>`
  (`token`, 0600, made once and kept so an MCP config stays valid); anything else is 403. `mcp-config` emits that
  endpoint (`--wsEndpoint` / `--cdp-endpoint`). The guard refuses another agent's `cdp/` folder.
- **Many clients, one pipe.** Request ids are remapped per client; a reply goes back to its sender with its own id; an
  event with a `sessionId` goes to the client that attached that session (and its child sessions). To Chrome the pipe is
  one connection, and it keeps discovery and auto-attach per connection: shared, a second puppeteer saw no pages. So each
  client gets a browser session (`Target.attachToBrowserTarget`): what it sends without a `sessionId` goes through it,
  what comes back loses that id, and detaching it when the client leaves ends everything the client attached.
- **The broker's own answers** carry the request's `sessionId`, as Chrome's do (Playwright stops its process otherwise).
  Code refused during a hold comes back as an exception in the page, the one failure Playwright and puppeteer show as it
  is. Both load a helper script into a page's context once and remember a failure, so when the hold ends the broker tells
  them the contexts of those pages anew. RainbowOMMA's own tools, on the unix socket, get a plain error.
- **Keep-warm** (`rainbow_keepwarm`, `"keepWarm"`). All clients of an agent share one key, so letting "the keep-alive
  script" through a hold would let the agent through. The broker does it instead, with fixed code, in a browser session of
  its own and an isolated world of the page; a row's values enter that code as JSON data. It compares the answer inside the
  page and gets back one word and the HTTP status. It isn't activity, and no client is told of it — except one that
  listens to the page's network events, which sees the request as it sees any the page makes.
  Chrome exits → the broker exits and removes its socket; stopping the browser stops its tree, and the broker with it.
- **A forgotten click** (`releaseAfterMinutes`, `rainbow_hold.Clock`). While a click holds its agent, a helper
  process of the broker looks twice a second at how long ago the last input was (`CGEventSourceSecondsSinceLastEventType`;
  CDP and keep-warm post none) and at the app in front; no key, no title. An input counts when the browser was in front at
  the look before or after it. A gap over 3 s starts the clock over. Every 10 s the broker compares, with the agent's row
  as saved then; a row about another browser releases nothing. A click after the last look is newer than the
  release, so it holds again. `resume … timeout` is the receipt; the ping of that release also marks keep-warm's extra time.
- **Minimized by its person** (`resumeOnMinimize`, `rainbow_hold.Folded`). While a click holds its agent, the broker asks its
  Chrome twice a second, in a session of its own, for the window of each tab (`Browser.getWindowForTarget`, and for a
  maximized one the question under "Front for the human"): no macOS permission, no window changes. An open window has to be seen first; the look that finds all of them minimized, with none
  of the open ones gone, releases. The hold and the row are read again after the look, just before the release. No answer,
  a look that took over 3 s, or as long between two, and one has to be seen open again.
  The agent is held only at its next command. When all windows are minimized by then, and none is gone since the last check
  that found no click, the hold and its release come together: two receipts, the message, and the command goes through.
  After such a release Chrome can stay the app in front, or comes to the front by a click in the Dock, and either looks
  like a click in the browser. So until the next hold a helper process (`rainbow_hold.Clicks`) asks macOS at each
  mouse-down whose window is under the pointer. The Dock, the menu bar and menus don't hold the agent; a click in the
  browser does, however soon: the helper's word is used at the next command, without the two seconds between other
  checks. A click it can't place, or no helper, counts as one in the browser.
- **Tab health** (`rainbow_tabhealth`). A browser whose tabs all crashed still answers, so one round asks each page tab
  `Inspector.enable` (one with no process sends `Inspector.targetCrashed` at once) and `Page.enable` (answered by the page's
  process, 3 s). No code runs in the page; both are allowed during a hold and neither is activity. Measured on Chromium
  158 on Linux: a busy loop and an open alert, confirm or prompt are both silent; a frozen or discarded tab, one waiting
  for its first byte and one paused in a debugger answer, and a discarded one isn't reloaded. Where Chrome
  drops the discarded tab's process (Chrome 159 on a Mac), and for tabs a restart hasn't loaded yet, `targetCrashed` comes
  too: they count as crashed only if `Page.getNavigationHistory` says the page wasn't restored or reloaded, or if the same
  tab was seen with a process before. So a reloaded page that crashes before its first round isn't reported, and during a
  hold (history is refused) neither is a tab first seen crashed. Those are "not loaded": counted apart (`notLoaded`),
  never as not answering. Measured on Chrome 158 after a restart: `Runtime.evaluate` in such a tab waits until it is
  loaded, `Page.reload` loads it, and Chrome loads some by itself later. So `status AGENT` tells the agent to reload it
  before working there; nothing reloads by itself, since a reload can lose a form or send a request again. Silent counts after two
  rounds in a row, at least a minute and at most 45 minutes apart, for the same tab of the same browser process. The
  broker makes the rounds in pipe mode (as a local client of its own); `heal` and `tabs --scheduled` where nobody did in
  the last 10 minutes. `list` gives counts only; `status AGENT` adds the sites
  for the human and the agent itself. Only the host of an http(s) address is ever stored.
- **Limits.** Same user, same powers: an agent running as you could read the token if the guard didn't stop it. Can't
  go with a `launcher`. Real Chrome hasn't been tried behind it yet.

## 14. Wave D: simulators, clipboards, Linux
- **Simulators.** `sim-owner` keeps one simulator per agent, named `rainbowomma-<agent>` (created with `simctl create`
  the first time, booted on lease). Ownership comes from the name, so nothing else needs storing. With `RAINBOW_AGENT`
  set, the guard refuses `simctl … booted`, a UDID or `rainbowomma-*` name of another agent, and an `xcodebuild
  -destination` that names a simulator that isn't the agent's own (a shared `name=iPhone 16` included).
- **Clipboards.** The system clipboard stays the human's: a named agent's `pbcopy`, `pbpaste` and AppleScript `the
  clipboard` are refused. `rainbowomma-clip` keeps each agent's clips as 0600 files under `$RAINBOW_HOME/state/clip/`.
  (A computer-use paste with ⌘V can't be seen by a pre-tool hook.)
- **Linux.** Ports, processes, the guard, receipts, the MCP server and the simulator lease have no macOS-only parts;
  CI runs the whole suite on Linux too, with the macOS parts faked as on macOS.
- **Receipts to OpenTelemetry.** `receipts --export-otlp [URL]` (default `$OTEL_EXPORTER_OTLP_ENDPOINT`) posts the
  receipts written since the last export as one OTLP/HTTP JSON logs request to `<URL>/v1/logs`: body `tool action →
  status`, `gen_ai.agent.name`, every other field as `rainbowomma.*`, WARN for refusals and failures. A cursor beside
  the receipts moves only after the collector accepted them.
- **Apps an agent never drives.** `deniedApps` (top of `browsers.json`; default: terminals, System Settings/Preferences,
  Keychain Access, Passwords, Activity Monitor) and per agent `"apps": {"<App>": "deny" | "allow"}`. The guard refuses
  AppleScript to such an app or its process (System Events itself excluded), `open -a`/`-b` of it, and a computer-use
  action whose `app`/`bundle_id`/`process` argument names it (`com.apple.Terminal` → `terminal`).
- **Beyond one session.** Separate macOS users, VMs, containers, virtual displays and credentials: `docs/ISOLATION.md`.

