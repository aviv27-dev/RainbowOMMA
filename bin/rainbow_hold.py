"""rainbow_hold — an agent that must wait for its person: held until they say go on.

    intervened        the person clicked in the agent's browser (to free it, to sign it in): it stops there and asks
                      them, in its own chat, for permission to continue — a fix can take a while, and until they have
                      fixed or checked it, it must not go on
    needs-permission  the agent asked the person before an action (browser-owner ask)
    stuck             the agent can't get past a page by itself (browser-owner stuck)

A held agent's browser commands are refused (cdp-broker; browser-owner open) with what to do: ask the person in your
chat; when they say go on, `browser-owner resume <agent>`. The person can also press "continue" in the menu bar. The
agent reminds them while it waits. One file, $RAINBOW_HOME/state/holds.json, under a lock; every change is a receipt.

How a CLICK is told from the agent's own input: the agent drives its pages through CDP, which posts no system input
event; the person's click (at the Mac, or over a remote desktop) does. seconds_since_click() reads macOS's own clock
of the last mouse-down (CGEventSourceSecondsSinceLastEventType) and front_pid() the app in front — moving the mouse
over the window is not a click and holds nothing.

What fixed a stuck page is remembered per site for every agent ($RAINBOW_HOME/state/recoveries.json): the first time
the agent asks the person; once a fix (a reload, signing in again) worked, it is tried silently next time, and the
person is told only when it hasn't worked by the third try.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

STATES = ("intervened", "needs-permission", "stuck")
CLICK = None          # tests replace it: () -> (seconds since the last mouse-down or None, frontmost app's pid or None)
RECOVERY_ALERT_AFTER = 3


def root():
    return Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or os.path.join(os.path.expanduser("~"), ".rainbowomma")))


def _path(name):
    return root() / "state" / name


def _read(name):
    try:
        d = json.loads(_path(name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name, d):
    p = _path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=f".{name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


class _Lock:
    def __init__(self, name):
        self.p = _path(name + ".lock")

    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.p, "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *e):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def get(agent):
    """the agent's hold {"state", "why", "since", "by"} or None"""
    h = _read("holds.json").get(agent)
    return h if isinstance(h, dict) and h.get("state") in STATES else None


def holds():
    return {k: v for k, v in _read("holds.json").items() if isinstance(v, dict) and v.get("state") in STATES}


def hold(agent, state, why="", by=""):
    if state not in STATES:
        raise ValueError(f"state is one of {', '.join(STATES)}")
    with _Lock("holds.json"):
        d = _read("holds.json")
        cur = d.get(agent) if isinstance(d.get(agent), dict) else {}
        d[agent] = {"state": state, "why": str(why)[:300], "by": by, "since": cur.get("since") if cur.get("state") == state else time.time()}
        _write("holds.json", d)
    return d[agent]


def resume(agent):
    """→ the hold that was lifted, or None. When it was lifted is kept (resumed_at): the click that held the agent is
    still the last mouse-down, and must not hold it again"""
    with _Lock("holds.json"):
        d = _read("holds.json")
        h = d.pop(agent, None)
        acks = d.get("_resumed") if isinstance(d.get("_resumed"), dict) else {}
        acks[agent] = time.time()
        d["_resumed"] = acks
        _write("holds.json", d)
    return h if isinstance(h, dict) and h.get("state") in STATES else None


def resumed_at(agent):
    """when the agent's last hold was lifted (epoch seconds), or 0"""
    acks = _read("holds.json").get("_resumed")
    try:
        return float((acks or {}).get(agent) or 0)
    except (TypeError, ValueError):
        return 0.0


# what a held agent may still send: reading and setting up a connection — never navigating, typing, running code, or
# closing the tab or browser the person is fixing
ALLOWED_WHILE_HELD = re.compile(r"^(?:Target\.(?:getTargets|getTargetInfo|attachToTarget|detachFromTarget|setDiscoverTargets|"
                                r"setAutoAttach|getBrowserContexts)|Browser\.(?:getVersion|getWindowForTarget)|SystemInfo\.getInfo|"
                                r"[A-Za-z]+\.(?:enable|disable))$")


def allowed_while_held(method):
    return bool(ALLOWED_WHILE_HELD.match(str(method or "")))


def click_and_front():
    """(seconds since the last mouse-down anywhere — the person's own input, never CDP's —, the frontmost app's pid)"""
    if CLICK:
        return CLICK()
    if os.environ.get("RAINBOW_TEST_CLICK"):
        s, _, p = os.environ["RAINBOW_TEST_CLICK"].partition(",")
        return (float(s) if s else None), (int(p) if p else None)
    if sys.platform != "darwin":
        return None, None
    js = ("ObjC.import('CoreGraphics'); ObjC.import('AppKit');"
          "const s = Math.min($.CGEventSourceSecondsSinceLastEventType(0, 1), $.CGEventSourceSecondsSinceLastEventType(0, 3));"
          "s + ' ' + $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier")
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, text=True, timeout=5).stdout.split()
        return float(out[0]), int(out[1])
    except Exception:
        return None, None


def intervened(tree, since_agent_s):
    """the person clicked in the agent's browser since its last command: the app in front is one of its Chrome processes
    (tree: their pids) and the last mouse-down came after the agent last acted (since_agent_s: seconds ago)"""
    secs, front = click_and_front()
    return secs is not None and front in set(tree or ()) and secs < max(0.0, since_agent_s)


def refusal(agent, h):
    """what a held agent is told when it tries to go on"""
    what = {"intervened": "your person clicked in your browser — they are working in it (freeing a stuck page, signing in)",
            "needs-permission": "you asked your person for permission",
            "stuck": "you said you are stuck"}[h["state"]]
    return (f"RainbowOMMA: wait — {what}. Ask them in your chat for permission to continue, and remind them while you wait; "
            f"when they say go on, run `browser-owner resume {agent}`.")


# ── what fixed a stuck page, per site, for every agent ──
def recovery(site):
    """{"fix": "reload"|"relogin"|… or None, "worked": n, "failed": n, "tries": n, "askPerson": bool} for that site"""
    r = _read("recoveries.json").get(site) or {}
    fix = r.get("fix")
    tries = int(r.get("tries") or 0)
    return {"site": site, "fix": fix, "worked": int(r.get("worked") or 0), "failed": int(r.get("failed") or 0), "tries": tries,
            "askPerson": not fix or tries >= RECOVERY_ALERT_AFTER}


def record_recovery(site, fix, worked):
    """the agent tried `fix` on a stuck `site`: it worked (it becomes the site's fix, tries back to 0) or it didn't (one more
    try; after RECOVERY_ALERT_AFTER failed tries in a row the person is told)"""
    with _Lock("recoveries.json"):
        d = _read("recoveries.json")
        r = d.get(site) if isinstance(d.get(site), dict) else {}
        if worked:
            r.update(fix=fix, worked=int(r.get("worked") or 0) + 1, tries=0, at=time.time())
        else:
            r.update(failed=int(r.get("failed") or 0) + 1, tries=int(r.get("tries") or 0) + 1, at=time.time())
            r.setdefault("fix", None)
        d[site] = r
        _write("recoveries.json", d)
    return recovery(site)
