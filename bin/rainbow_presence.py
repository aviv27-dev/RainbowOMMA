"""rainbow_presence — is the human at the Mac? One answer for every tool that has to decide (the guard, browser-owner,
the cursor proxy, screen-owner), instead of a copy each.

    idle_seconds()    seconds since the last keyboard or mouse input (HIDIdleTime) — a remote screen-sharing session's
                      input counts too — or None when it can't be read
    screen_locked()   the console session's screen is locked, or None when unknown
    presence()        {"present": True|False, "why": "…"} — in doubt, PRESENT: a wrong "absent" would take the focus
                      from someone typing. (The sensitive-sites rule reads idle_seconds() itself and treats unknown as
                      absent — each caller decides what "can't tell" means for it.)

    remote_session()  a remote-desktop session into this Mac is open (a process in presence.remote) — its name, or None

A person is AT THE MAC when a remote-desktop session is open (a headless Mac reached over RustDesk, Screen Sharing …:
looking without touching is still being there), or else when the screen isn't locked and there was input in the last
presence.idleSeconds (default 60). browsers.json, top level, all optional:
    "presence": {"idleSeconds": 60, "remote": ["rustdesk --cm", "/screensharingd"]}
— "remote" are pieces of a process's command line that exist only while someone is connected (RustDesk's connection
manager, macOS's per-connection Screen Sharing daemon); list your own tool's. RAINBOW_TEST_IDLE_S fakes the idle time in
tests; RAINBOW_HUMAN_PRESENT_S overrides idleSeconds.

An AGENT's activity in its own browser, for idle-stop (#91): the last command it sent there (a navigation, code it ran,
a download …) — not a connection held open without commands. Written by whatever sees the command go by (cdp-broker in
pipe mode, the guard for a browser tool call), read by browser-owner:

    stamp_activity(agent, via)   record that the agent just sent a command (throttled: at most one write per 30 s)
    last_activity(agent)         {"at": epoch seconds, "via": "…"} or None
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

IDLE = None                      # tests replace it: () -> seconds or None
LOCKED = None                    # tests replace it: () -> True / False / None
PS = None                        # tests replace it: () -> [command line, …]
DEFAULT_IDLE_S = 60
DEFAULT_REMOTE = ("rustdesk --cm", "/screensharingd")


def config():
    """browsers.json "presence" (beside this file, or BROWSER_OWNER_REGISTRY) → {"idleSeconds", "remote"}; defaults when absent"""
    path = os.environ.get("BROWSER_OWNER_REGISTRY") or os.path.join(os.path.dirname(os.path.realpath(__file__)), "browsers.json")
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8")).get("presence") or {}
    except (OSError, ValueError, AttributeError):
        got = {}
    got = got if isinstance(got, dict) else {}
    try:
        idle = float(os.environ.get("RAINBOW_HUMAN_PRESENT_S") or got.get("idleSeconds") or DEFAULT_IDLE_S)
    except (TypeError, ValueError):
        idle = DEFAULT_IDLE_S
    remote = got.get("remote")
    remote = [str(x) for x in remote if str(x).strip()] if isinstance(remote, list) else list(DEFAULT_REMOTE)
    return {"idleSeconds": max(5.0, idle), "remote": remote}


def remote_session(patterns=None):
    """a remote-desktop session into this Mac is open: the first presence.remote piece found in a running command line"""
    patterns = config()["remote"] if patterns is None else patterns
    if not patterns:
        return None
    try:
        if PS:
            lines = PS()
        elif "RAINBOW_TEST_REMOTE" in os.environ:                # tests: the command lines that exist ("" = none)
            lines = [x for x in os.environ["RAINBOW_TEST_REMOTE"].split("\n") if x]
        else:
            lines = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, timeout=5).stdout.splitlines()
    except Exception:
        return None
    for pat in patterns:
        if any(matches_process(pat, ln) for ln in lines):
            return pat
    return None


def matches_process(pattern, command_line):
    """a presence.remote pattern against one command line: its first word is the program (the executable's own name,
    case aside — RustDesk's is "RustDesk"; a leading "/" just marks it as a program), every further word an exact argument.
    "rustdesk --cm" is RustDesk's connection manager — never a process that merely mentions those words."""
    words, argv = str(pattern).lower().split(), str(command_line).lower().split()
    if not words or not argv:
        return False
    if argv[0].rsplit("/", 1)[-1] != words[0].lstrip("/"):
        return False
    return all(w in argv[1:] for w in words[1:])


def idle_seconds():
    if IDLE:
        return IDLE()
    if os.environ.get("RAINBOW_TEST_IDLE_S"):
        return float(os.environ["RAINBOW_TEST_IDLE_S"])
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=3).stdout
        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        return int(m.group(1)) / 1e9 if m else None
    except Exception:
        return None


def screen_locked():
    if LOCKED:
        return LOCKED()
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["ioreg", "-n", "Root", "-d", "1"], capture_output=True, text=True, timeout=3).stdout
        if "CGSSessionScreenIsLocked" not in out:
            return False if "IOConsoleUsers" in out else None
        return bool(re.search(r'"CGSSessionScreenIsLocked"\s*=\s*Yes', out))
    except Exception:
        return None


def presence():
    cfg = config()
    limit = cfg["idleSeconds"]
    if screen_locked():                                     # a locked screen is nobody working, connected or not
        return {"present": False, "why": "screen locked"}
    remote = remote_session(cfg["remote"])
    if remote:
        return {"present": True, "why": f"remote session open ({remote})"}
    idle = idle_seconds()
    if idle is None:
        return {"present": True, "why": "unknown — counted as present"}
    if idle < limit:
        return {"present": True, "why": f"input {int(idle)} s ago"}
    return {"present": False, "why": f"no input for {int(idle)} s"}


# ── an agent's last command in its own browser (#91) ──
ACTIVITY_WRITE_EVERY_S = 30
_last_write = {}

# CDP methods that are not the agent working: RainbowOMMA's own reads and housekeeping, and a client setting up its
# connection. Everything else an agent sends (Page.navigate, Runtime.evaluate, Input.*, Browser.setDownloadBehavior …) is.
NOT_ACTIVITY = re.compile(r"^(?:Target\.(?:getTargets|getTargetInfo|getBrowserContexts|attachToTarget|detachFromTarget|setDiscoverTargets|"
                          r"setAutoAttach|closeTarget|activateTarget)|Browser\.(?:getVersion|getWindowForTarget|close)|SystemInfo\..*|"
                          r"Performance\..*|Page\.getNavigationHistory|Runtime\.runIfWaitingForDebugger|[A-Za-z]+\.(?:enable|disable))$")


def activity_path():
    root = os.environ.get("RAINBOW_HOME") or os.path.join(os.path.expanduser("~"), ".rainbowomma")
    return Path(os.path.expanduser(root)) / "state" / "browser-activity.json"


def counts_as_activity(method):
    return isinstance(method, str) and bool(method) and not NOT_ACTIVITY.match(method)


def stamp_activity(agent, via, now=None):
    """the agent just sent a command to its own browser. Never raises: a stamp that can't be written is skipped."""
    agent = str(agent or "").strip().lower()
    if not agent:
        return False
    now = time.time() if now is None else now
    if now - _last_write.get(agent, 0) < ACTIVITY_WRITE_EVERY_S:
        return False
    try:
        p = activity_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        import fcntl
        with open(p.with_suffix(".lock"), "a") as lk:   # several brokers and the guard write it: one at a time, or a stamp is lost
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                d = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                d = {}
            d[agent] = {"at": now, "via": str(via)[:80]}
            fd, tmp = tempfile.mkstemp(prefix=".browser-activity.", dir=str(p.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            os.replace(tmp, p)
        _last_write[agent] = now
        return True
    except Exception:
        return False


def window_state(says, maximize):
    """the state of a browser window, from Chrome's windowState. A window that is maximized and then minimized goes on saying
    "maximized" on macOS (Chrome looks at that last). Asking Chrome to maximize it tells: it refuses for a minimized window, and
    does nothing to one that is maximized. maximize(): asks → None (done) or the error's text. → the state, or None: not known"""
    if says != "maximized":
        return says or None
    why = maximize()
    return "maximized" if why is None else "minimized" if "minimized" in why and "restore it to normal" in why else None


def last_activity(agent):
    try:
        d = json.loads(activity_path().read_text(encoding="utf-8"))
        rec = d.get(str(agent).strip().lower()) if isinstance(d, dict) else None
        return rec if isinstance(rec, dict) and isinstance(rec.get("at"), (int, float)) else None
    except (OSError, ValueError):
        return None

