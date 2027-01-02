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

Continue, pressed by the PERSON, also tells the agent (a ping), once per hold: an agent that ended its turn waiting would
otherwise never know. The ping is written with the lift, under one lock, so two clicks or two doors make one; it is
sent after that, by another process, and can't delay or undo the lift. Two ways to send it:
    onResume          browsers.json, per agent: a command (a list of words); the text comes on its stdin, the agent's
                      session in RAINBOW_HOLD_SESSION
    the Hermes plugin the process that runs the agent's conversation takes the ping and puts it in that conversation
Which conversation: the one whose tool calls worked the browser when the hold began (saw_session, from the guard). When
that isn't known for sure nothing is sent, and the person is told so — a ping never starts a new task. The session's name
(it can hold a chat id) stays in the state folder: never in a receipt, an answer or a command line.

releaseAfterMinutes (browsers.json, per agent; off until set): a hold that a CLICK made ends by itself when its person has
not used that browser for so long (Clock, in cdp-broker). Never the other two states, and nobody approved anything by it: the
receipt says "timeout", and the ping tells the agent so.

resumeOnMinimize (the same, true or false): such a hold also ends when its person minimizes the browser's last open window
(Folded). The receipt says "minimized". Opening it again to look holds nothing; a click in it does (Clicks).

What fixed a stuck page is remembered per site for every agent ($RAINBOW_HOME/state/recoveries.json): the first time
the agent asks the person; once a fix (a reload, signing in again) worked, it is tried silently next time, and the
person is told only when it hasn't worked by the third try.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

STATES = ("intervened", "needs-permission", "stuck")
CLICK = None          # tests replace it: () -> (seconds since the last mouse-down or None, frontmost app's pid or None)
RECOVERY_ALERT_AFTER = 3
SESSION_FRESH_S = 1800          # a session that worked the browser longer ago than this says nothing about who waits
SESSION_WRITE_EVERY_S = 30
PING_WAIT_S = 30                # sent, and no browser command by then: "no answer"
PING_TIMEOUT_S = 20             # onResume's command
PING_SHOWN_S = 900              # how long the last ping is worth showing
CLOCK_TICK_S = 10.0             # releaseAfterMinutes: how often the person's input is looked at while a click holds the agent
RELEASE_WARN_S = 60.0           # the menu bar says so this long before
AFTER_RELEASE_S = 30 * 60.0     # released by the clock: keepWarm goes on until the agent works again, this long at most
LOOK_EVERY_S = 0.5              # how often the last input and the app in front are looked at
FOLD_EVERY_S = 0.5              # resumeOnMinimize: how often the windows are looked at while a click holds the agent
FOLD_GAP_S = 3.0                # looks further apart than this: a window may have been open between them
BY_ITSELF = ("timeout", "minimized")     # releases nobody pressed Continue for
LOOK_GAP_S = 3.0                # looks further apart than this: what happened between them isn't known
# buttons, moves and drags, a key down, modifiers, scrolling. The run loop has to turn, or the app in front stays the first one seen
LOOK = """ObjC.import('CoreGraphics'); ObjC.import('AppKit'); ObjC.import('unistd');
const parent = $.getppid(), out = $.NSFileHandle.fileHandleWithStandardOutput;
while ($.getppid() === parent) {
  const at = Date.now() / 1000;
  const s = Math.min(...[1, 2, 3, 4, 5, 6, 7, 10, 12, 22, 25, 27].map(t => $.CGEventSourceSecondsSinceLastEventType(0, t)));
  $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.05));
  const line = at + ' ' + s + ' ' + $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier + '\\n';
  out.writeData($(line).dataUsingEncoding($.NSUTF8StringEncoding));
  $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(%s));
}""" % (LOOK_EVERY_S - 0.05)
# a line for each mouse-down (left or right) and every half second: now, when the last one was, whose window was under the pointer
CLICKED = """ObjC.import('CoreGraphics'); ObjC.import('AppKit'); ObjC.import('unistd');
ObjC.bindFunction('CFMakeCollectable', ['id', ['void *']]);
$.NSApplication.sharedApplication;
function owner() {
  try {
    const n = $.NSWindow.windowNumberAtPointBelowWindowWithWindowNumber($.NSEvent.mouseLocation, 0);
    const w = ObjC.deepUnwrap($.CFMakeCollectable($.CGWindowListCopyWindowInfo(8, n)))[0];
    return w.kCGWindowLayer >= 101 ? 0 : Number.isInteger(w.kCGWindowOwnerPID) ? w.kCGWindowOwnerPID : -1;
  } catch (e) { return -1; }
}
const parent = $.getppid(), out = $.NSFileHandle.fileHandleWithStandardOutput;
let last = 0, who = -1, said = 0;
while ($.getppid() === parent) {
  const at = Date.now() / 1000;
  const click = at - Math.min($.CGEventSourceSecondsSinceLastEventType(0, 1), $.CGEventSourceSecondsSinceLastEventType(0, 3));
  const fresh = Math.abs(click - last) > 0.05;
  if (fresh) { who = last ? owner() : -1; last = click; }
  if (fresh || at - said >= 0.5) {
    said = at;
    out.writeData($(at + ' ' + last + ' ' + who + '\\n').dataUsingEncoding($.NSUTF8StringEncoding));
  }
  $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.1));
}"""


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


def _held(h):
    return isinstance(h, dict) and h.get("state") in STATES


def _shown(h):
    return {**{k: h.get(k) for k in ("state", "why", "by", "since")}, **{k: h[k] for k in ("releaseAt", "keep", "minimize") if h.get(k)}}


def get(agent):
    """the agent's hold {"state", "why", "since", "by"} or None"""
    h = _read("holds.json").get(agent)
    return _shown(h) if _held(h) else None


def current(agent):
    """{"id", "since"} of the agent's hold or None — the id stays when a hold changes its state"""
    h = _read("holds.json").get(agent)
    return {"id": h.get("id") or h.get("since"), "since": float(h.get("since") or 0)} if _held(h) else None


def waiting(agent):
    """current(), and after a release by itself the same until the agent's first browser command (AFTER_RELEASE_S at most):
    nobody is in the browser, and the agent isn't yet"""
    d = _read("holds.json")
    if _held(d.get(agent)):
        return current(agent)
    p = d["_pings"].get(agent) if isinstance(d.get("_pings"), dict) else None
    if not isinstance(p, dict) or p.get("by") not in BY_ITSELF or p.get("wentOnAt") or not 0 <= time.time() - float(p.get("lifted") or 0) < AFTER_RELEASE_S:
        return None
    return {"id": p.get("id"), "since": float(p.get("since") or 0)}


def holds():
    return {k: _shown(v) for k, v in _read("holds.json").items() if _held(v)}


# ── which conversation an agent's browser work comes from ──
def saw_session(agent, session, via="hook", pid=None, browser=False, now=None):
    """an allowed tool call of this agent came from that session (browser: it works the agent's browser). Never raises."""
    agent, session, now = str(agent or "").strip().lower(), str(session or ""), time.time() if now is None else now
    if not agent or not session or len(session) > 300:
        return
    def rows_of(d):
        rows = [x for x in d.get(agent) if isinstance(x, dict)] if isinstance(d.get(agent), list) else []
        return rows, next((x for x in rows if (x.get("session"), x.get("via")) == (session, via)), None)
    try:
        rows, r = rows_of(_read("agent-sessions.json"))
        newest = max((x.get("browserAt") or 0 for x in rows), default=0)
        if r and r.get("pid") == pid and now - ((r.get("browserAt") or 0) if browser else r.get("at") or 0) < SESSION_WRITE_EVERY_S \
                and not (browser and (r.get("browserAt") or 0) < newest):
            return
        with _Lock("agent-sessions.json"):
            d = _read("agent-sessions.json")
            rows, r = rows_of(d)
            if r is None:
                r = {"session": session, "via": via}
                rows.append(r)
            r.update(at=now, pid=pid)
            if browser:
                r["browserAt"] = now
            d[agent] = sorted((x for x in rows if now - (x.get("at") or 0) < SESSION_FRESH_S), key=lambda x: x["at"])[-8:]
            _write("agent-sessions.json", d)
    except Exception:
        pass


def _sessions(agent, state, now):
    """→ {via: the session that waits, or None when several could be}. An agent that asked (ask / stuck) did it a moment ago in
    its own session: the last one that worked the browser. A click can't say whose: only the one session that worked it"""
    rows = _read("agent-sessions.json").get(agent)
    rows = [r for r in rows if isinstance(r, dict) and now - (r.get("at") or 0) < SESSION_FRESH_S] if isinstance(rows, list) else []
    out = {}
    for via in {r.get("via") for r in rows}:
        used = sorted((r for r in rows if r.get("via") == via and now - (r.get("browserAt") or 0) < SESSION_FRESH_S), key=lambda r: r["browserAt"])
        last = used[-1] if used and state != "intervened" and now - used[-1]["browserAt"] < 60 else None
        one = last or (used[0] if len(used) == 1 else None)
        out[via] = {"session": one["session"], "pid": one.get("pid")} if one else None
    return out


def hold(agent, state, why="", by=""):
    if state not in STATES:
        raise ValueError(f"state is one of {', '.join(STATES)}")
    with _Lock("holds.json"):
        d = _read("holds.json")
        cur = d.get(agent) if _held(d.get(agent)) else {}
        now = time.time()
        seen = {**(cur.get("sessions") or {}), **{k: v for k, v in _sessions(agent, state, now).items() if v or k not in (cur.get("sessions") or {})}}
        d[agent] = {"state": state, "why": str(why)[:300], "by": by, "since": cur.get("since") if cur.get("state") == state else now,
                    "id": cur.get("id") or secrets.token_hex(6), "sessions": seen, **({"keep": True} if cur.get("keep") else {})}
        if isinstance(d.get("_pings"), dict):                # stopped again: an unsent "continue" must not reach it now
            d["_pings"].pop(agent, None)
        _write("holds.json", d)
    return _shown(d[agent])


def resume(agent, person=False, command=False):
    """→ the hold that was lifted, or None. When it was lifted is kept (resumed_at): the click that held the agent is
    still the last mouse-down, and must not hold it again. person: they pressed Continue — the lift leaves one ping for
    the agent (command: it has an onResume), and none when nothing was held"""
    return _lift(agent, "human" if person else "", command)


def release(agent, hold_id, looked_at, command=False, by="timeout"):
    """the clock ran out, or its person minimized the browser → the hold that was lifted, or None: another hold, another state, or its person said to keep it.
    looked_at: when their input was last looked at — a click after that is a new one, and holds the agent again"""
    return _lift(agent, by, command, looked_at,
                 lambda h: h["state"] == "intervened" and not h.get("keep") and (h.get("id") or h.get("since")) == hold_id)


def _lift(agent, by, command, at=None, only=None):
    with _Lock("holds.json"):
        d = _read("holds.json")
        if only and not (_held(d.get(agent)) and only(d[agent])):
            return None
        h = d.pop(agent, None)
        acks = d.get("_resumed") if isinstance(d.get("_resumed"), dict) else {}
        acks[agent] = time.time() if at is None else at
        d["_resumed"] = acks
        pings = d.get("_pings") if isinstance(d.get("_pings"), dict) else {}
        if _held(h):
            pings.pop(agent, None)
            if by:
                pings[agent] = {**_new_ping(h, command), **({"by": by, "since": h.get("since")} if by in BY_ITSELF else {})}
        d["_pings"] = pings
        _write("holds.json", d)
    return _shown(h) if _held(h) else None


def _mark(agent, hold_id, fn):
    """change the click hold with this id, under the lock; written only when fn changed it → is it still there"""
    with _Lock("holds.json"):
        d = _read("holds.json")
        h = d.get(agent)
        if not _held(h) or h["state"] != "intervened" or (hold_id is not None and (h.get("id") or h.get("since")) != hold_id):
            return False
        was = dict(h)
        fn(h)
        if h != was:
            _write("holds.json", d)
        return True


def keep_holding(agent):
    """the person: don't let it go on by itself, wait for my Continue → was a click holding it"""
    def keep(h):
        h.pop("releaseAt", None)
        h["keep"] = True
    return _mark(agent, None, keep)


class Watch:
    """when the person last used the agent's browser. One helper process looks twice a second at the last mouse or keyboard input and
    the app in front — never at which key, or a window's title. An input belongs to that browser when it was in front at the look
    before it or the look after it, so one made just before switching away, or during a short visit, counts. Work in another app
    isn't an input there, and an open remote session is none at all. A gap between looks starts it over: nobody saw what happened"""

    def __init__(self, pids, clock=time.monotonic, argv=None):
        self.pids, self.clock, self.argv = pids, clock, argv or (["osascript", "-l", "JavaScript", "-e", LOOK] if sys.platform == "darwin" else None)
        self.mu, self.proc = threading.Lock(), None
        self.used = self.seen = self.at = self.front = None

    def look(self, at, secs, front):
        """one look: at (epoch) the last input was secs ago, and front the app in front"""
        with self.mu:
            now = self.clock()
            if not (secs >= 0 and front > 0):                     # NaN isn't either
                self.used = self.seen = None
                return
            if self.seen is None or now - self.seen > LOOK_GAP_S:
                self.used = now
            elif {front, self.front} & set(self.pids()) and now - secs > self.seen - LOOK_EVERY_S:
                self.used = max(self.used, now - secs)
            self.seen, self.at, self.front = now, at, front

    def over(self):
        with self.mu:
            self.used = self.clock() if self.seen is not None else None

    def read(self):
        """(for how long nobody used that browser, when that was last looked at) or None: not known"""
        with self.mu:
            now = self.clock()
            return None if self.used is None or now - self.seen > LOOK_GAP_S else (now - self.used, self.at)

    def start(self):
        if self.argv and (self.proc is None or self.proc.poll() is not None):
            with self.mu:
                self.used = self.seen = None
            self.proc = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            threading.Thread(target=self._follow, args=(self.proc,), daemon=True).start()

    def _follow(self, proc):
        for line in proc.stdout:
            if proc is not self.proc:
                break
            try:
                at, secs, front = line.split()
                self.look(float(at), float(secs), int(front))
            except ValueError:
                self.look(0.0, -1.0, 0)
        proc.stdout.close()

    def stop(self):
        proc, self.proc = self.proc, None
        with self.mu:
            self.used = self.seen = None
        if proc:
            proc.terminate()
            proc.wait()


class Clock:
    """releaseAfterMinutes, run by the agent's own cdp-broker. The time counts from nothing after a restart, and without the Mac's
    sleep: a release can be late, never early.
    settings(): {"minutes", "command"} as saved now, or None when they can't be told for this very browser: then nothing is released ·
    released(command): what is done after a release"""

    def __init__(self, agent, watch, settings, released, tick=CLOCK_TICK_S):
        self.agent, self.watch, self.settings, self.released, self.tick_s, self.id = agent, watch, settings, released, tick, None

    def run(self, done):
        while not done.wait(self.tick_s):
            try:
                self.tick()
            except Exception:                     # a full disk, a broken browsers.json: the hold stays, and the clock starts over
                self.id = None
        self.watch.stop()

    def tick(self):
        h = _read("holds.json").get(self.agent)
        ours = _held(h) and h["state"] == "intervened" and not h.get("keep")
        now_set = (self.settings() or {}) if ours else {}
        if not now_set.get("minutes"):
            self.id = None
            self.watch.stop()
            if ours:
                self.warn(h, None)
            return
        hold_id = h.get("id") or h.get("since")
        self.watch.start()
        if self.id != hold_id:
            self.id = hold_id
            self.watch.over()
        got = self.watch.read()
        if not got:
            self.warn(h, None)
            return
        left = now_set["minutes"] * 60 - got[0]
        if left > 0:
            self.warn(h, got[1] + left if left <= RELEASE_WARN_S else None)
            return
        self.id, command = None, now_set.get("command")
        if release(self.agent, hold_id, got[1], command=bool(command)):
            self.watch.stop()
            self.released(command)

    def warn(self, h, at):
        if bool(h.get("releaseAt")) != bool(at):
            _mark(self.agent, h.get("id") or h.get("since"),
                  lambda x: x.update(releaseAt=at) if at and not x.get("keep") else x.pop("releaseAt", None))


class Clicks(Watch):
    """where the person last clicked, for Folded: opening a minimized window from the Dock makes its browser the app in front right
    after a click, as a click in the browser does. One helper process notices each mouse-down within a tenth of a second and asks
    macOS which app's window is under the pointer — no title, no position kept"""

    def __init__(self, pids, clock=time.monotonic, argv=None):
        super().__init__(pids, clock, argv or (["osascript", "-l", "JavaScript", "-e", CLICKED] if sys.platform == "darwin" else None))
        self.real = self.sure = 0.0               # the last mouse-down in the browser, or one nobody knows where; the last surely in it

    def look(self, at, click, owner):
        """at, click: epoch. owner: the pid whose window was clicked; 0 a menu; -1 not known"""
        with self.mu:
            if not click > 0:
                self.seen = None
                return
            self.seen, self.at = self.clock(), at
            if owner == -1 or owner in set(self.pids()):
                self.real = max(self.real, click)
            if owner in set(self.pids()):
                self.sure = max(self.sure, click)

    def elsewhere(self, since):
        """for sure: no mouse-down from `since` until now was in the browser. It waits for a look made after it was asked: a click
        in the browser may follow one in the Dock at once"""
        asked = time.time()
        for _ in range(30):
            with self.mu:
                if self.seen is not None and self.clock() - self.seen > LOOK_GAP_S:
                    return False
                if self.seen is not None and self.at >= asked:       # none yet: the helper is starting
                    return self.real <= since
            threading.Event().wait(0.05)
        return False


class Folded:
    """resumeOnMinimize, run by the agent's own cdp-broker: its person clicked in its browser and then minimized the last open window
    → the agent goes on, also when both came before the command that would have been refused (began). A window that was closed or
    couldn't be told doesn't count, nor does a change after a gap between looks.
    settings(): {"minimize", "command"} as saved now, or None · clicks: a Clicks · released(command): what is done after a release"""

    def __init__(self, agent, settings, clicks, released):
        self.agent, self.settings, self.clicks, self.released = agent, settings, clicks, released
        self.id = self.at = self.open = None
        self.seed = None                          # (hold, when, its open windows): what was seen when the hold began
        self.away = False                         # the last release was this one, and nothing held the agent since

    def run(self, done, windows):
        """windows(): a context → look() → {window id: its state}, or None when that isn't known"""
        while not done.wait(FOLD_EVERY_S):
            try:
                if self.wanted():
                    self.clicks.start()
                    with windows() as look:
                        while self.tick(look) and not done.wait(FOLD_EVERY_S):
                            pass
                elif self.away:
                    self.clicks.start()           # again, if it ended
                else:
                    self.clicks.stop()
            except Exception:                     # the hold stays; a window has to be seen open again first
                self.id = self.open = None
        self.clicks.stop()

    def wanted(self):
        """(the hold, the settings) while a click holds the agent and the setting is on, else None"""
        h = _read("holds.json").get(self.agent)
        if _held(h):
            self.away = False
            if h["state"] == "intervened" and not h.get("keep"):
                now_set = self.settings() or {}
                on = bool(now_set.get("minimize"))
                if on != bool(h.get("minimize")):             # for the menu bar: it offers to keep holding
                    _mark(self.agent, h.get("id") or h.get("since"), lambda x: x.update(minimize=True) if on else x.pop("minimize", None))
                if on:
                    return h, now_set
        self.id = self.open = None
        return None

    def tick(self, look):
        """one look at the windows → is it worth another with the same connection"""
        got = self.wanted()
        if not got:
            return False
        h, now_set = got
        hold_id, at = h.get("id") or h.get("since"), time.time()
        if self.seed and self.seed[0] == hold_id:
            if self.id != hold_id or not self.open:
                self.id, self.at, self.open = self.seed
            self.seed = None
        if self.id != hold_id or not 0 <= at - self.at <= FOLD_GAP_S:
            self.open = None
        self.id, self.at = hold_id, at
        wins, now_got = look(), self.wanted()     # a look can take seconds: what is saved now counts, and only for this very hold
        if wins is None or time.time() - at > FOLD_GAP_S or not now_got or (now_got[0].get("id") or now_got[0].get("since")) != hold_id:
            self.id = self.open = None
            return False
        now_set = now_got[1]
        up = {w for w, state in wins.items() if state != "minimized"}
        if not up and self.open and self.open <= set(wins):   # each that was open is still there: minimized, not closed
            self.go_on(hold_id, at, now_set.get("command"))
            self.id = self.open = None
            return False
        self.open = up
        return True

    def go_on(self, hold_id, at, command):
        if release(self.agent, hold_id, at, command=bool(command), by="minimized"):
            self.away = True
            self.released(command)

    def began(self, at, wins, before):
        """a click just held the agent. wins: the windows then, looked at from `at` on; before: at the last look before that click.
        All minimized and none gone since → they had clicked, minimized it and were done: the hold ends here, and the message to
        read the page again goes out as after any such release"""
        got = self.wanted()
        if not got or wins is None or time.time() - at > FOLD_GAP_S:
            return
        h, now_set = got
        hold_id, up = h.get("id") or h.get("since"), {w for w, state in wins.items() if state != "minimized"}
        if wins and not up and before is not None and set(before) <= set(wins):
            self.go_on(hold_id, at, now_set.get("command"))
        elif up:
            self.seed = (hold_id, at, up)


# ── the ping: telling the agent its person pressed Continue ──
def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


def _new_ping(h, command):
    seen = h.get("sessions") or {}
    to = (seen.get("hook") or seen.get("hermes")) if command else seen.get("hermes")
    if to:
        status = "pending" if command or _alive(to.get("pid")) else "gone"
    else:
        status = "no-session" if command or "hermes" in seen else "not-configured"
    now = time.time()
    return {"id": h.get("id") or secrets.token_hex(6), "try": 1, "state": h["state"], "why": h.get("why") or "", "how": "command" if command else "hermes",
            "to": to, "status": status, "lifted": now, "at": now}


def ping_text(p):
    """what the agent reads. Its own words for what it waited for, with an address cut to its site"""
    what = {"intervened": "They had clicked in your browser and you were stopped", "needs-permission": "You had asked for permission",
            "stuck": "You had said you were stuck"}[p["state"]]
    why = re.sub(r"\bhttps?://(?:[^\s/@]*@)?([^\s/:?#]+)\S*", r"\1", str(p.get("why") or ""), flags=re.I)
    why = re.sub(r"[\x00-\x1f\x7f]+", " ", why).strip()[:200]
    if p.get("by") in BY_ITSELF:
        how = ("time passed, not because your person said so. They had clicked in it, and then didn't use it for a while" if p["by"] == "timeout" else
               "your person minimized its window, not because they said so. They had clicked in it before. Leave the window minimized")
        return (f"RainbowOMMA: your browser is yours again because {how}. They approved nothing: whatever needed their permission before still does — sending, submitting, "
                "paying. Read the page again before you act: it is as they left it, and may wait for their sign-in. If it does, ask them. Then go "
                "on with the same task. If you were not in the middle of one, do nothing.")
    return ("RainbowOMMA: your person pressed Continue — you may use your browser again (no need to run resume). " + what
            + (f": \"{why}\"" if why and p["state"] != "intervened" else "") + ". The page may have changed: read it again before you act, don't "
            "repeat a step they already did, and go on with the same task. If you were not in the middle of one, do nothing.")


def _ping_change(agent, fn):
    with _Lock("holds.json"):
        d = _read("holds.json")
        p = (d.get("_pings") or {}).get(agent)
        out = fn(p) if isinstance(p, dict) else None
        if out is not None:
            _write("holds.json", d)
        return out


def claim(agent, how, pid=None):
    """the ping that waits to be sent, for exactly one sender → {"id", "try", "text", "session"} or None. A Hermes process takes
    only the pings of conversations it runs"""
    def take(p):
        if p.get("status") != "pending" or p.get("how") != how or (how == "hermes" and (p.get("to") or {}).get("pid") != pid):
            return None
        p.update(status="sending", at=time.time())
        return {"id": p["id"], "try": p["try"], "text": ping_text(p), "session": p["to"]["session"]}
    return _ping_change(agent, take)


def sent(agent, ping_id, attempt, ok, why=""):
    """how sending that attempt went; an older attempt's answer changes nothing"""
    def done(p):
        if (p.get("id"), p.get("try"), p.get("status")) != (ping_id, attempt, "sending"):
            return None
        p.update(status="sent" if ok else "failed", at=time.time(), **({"error": str(why)[:160]} if why else {}))
        return p["status"]
    got = _ping_change(agent, done)
    if got:
        _receipt(agent, got, why)
    return got


def _receipt(agent, status, why=""):
    try:
        import rainbow_receipts
        rainbow_receipts.write("browser-owner", "ping", agent, "human", status, why=str(why)[:160] or None)
    except Exception:
        pass


def again(agent):
    """the person asks to send it again — only after it failed or got no answer"""
    def renew(p):
        if (_ping_view(p, time.time()) or {}).get("status") not in ("failed", "no-answer"):      # two clicks: one more try, not two
            return None
        p.pop("error", None)
        p.update({"try": p["try"] + 1, "at": time.time(), "status": "pending" if p["how"] == "command" or _alive((p["to"] or {}).get("pid")) else "gone"})
        return p["status"]
    return _ping_change(agent, renew)


_went = {}


def went_on(agent):
    """the agent just sent a command that works its browser: it goes on. Called for every such command, so the file is read
    only when it changed since the last look"""
    try:
        m = _path("holds.json").stat().st_mtime_ns
        if _went.get(agent) == m:
            return
        p = (_read("holds.json").get("_pings") or {}).get(agent)
        if isinstance(p, dict) and not p.get("wentOnAt"):
            _ping_change(agent, lambda p: p.setdefault("wentOnAt", time.time()))
        _went[agent] = m
    except Exception:
        pass


def _ping_view(p, now):
    if not isinstance(p, dict) or now - p.get("lifted", 0) > PING_SHOWN_S:
        return None
    status, error = p.get("status"), p.get("error")
    late = now - p.get("at", 0) > PING_WAIT_S
    if p.get("wentOnAt"):
        status, error = "continuing", None
    elif status == "sent" and late:
        status = "no-answer"
    elif status in ("pending", "sending"):
        status, error = ("failed", "nothing picked it up" if status == "pending" else "sending did not finish") if late else ("sending", None)
    return {"status": status, "at": p.get("at"), "try": p.get("try"), **({"why": error} if error else {}),
            **({"by": p["by"]} if p.get("by") in BY_ITSELF else {})}


def ping(agent):
    """how the last Continue reached the agent, or None: sending | sent | continuing (its first browser command came) | no-answer |
    failed | gone (its Hermes process ended) | no-session (can't tell which conversation waits) | not-configured"""
    d = _read("holds.json")
    return None if _held(d.get(agent)) else _ping_view((d.get("_pings") or {}).get(agent), time.time())


def pings():
    d = _read("holds.json")
    all_ = d.get("_pings") if isinstance(d.get("_pings"), dict) else {}
    return {a: v for a, p in all_.items() if not _held(d.get(a)) and (v := _ping_view(p, time.time()))}


def valid_command(v):
    """onResume from browsers.json → its words, or None when unset; ValueError on anything but a program and its words"""
    if v in (None, []):
        return None
    if not isinstance(v, list) or len(v) > 20 or not all(isinstance(x, str) and x and len(x) <= 500 and not re.search(r"[\x00-\x1f\x7f]", x) for x in v) \
            or not os.path.isabs(os.path.expanduser(v[0])):
        raise ValueError("onResume is a list of words, the first the full path of a program")
    return [os.path.expanduser(v[0])] + v[1:]


def send_later(agent, command):
    """hand a pending ping to a process of its own and return at once"""
    p = subprocess.Popen([sys.executable, "-I", os.path.realpath(__file__), "send", agent], stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    p.stdin.write(json.dumps(command).encode())
    p.stdin.close()


def send(agent, command):
    """run onResume for the pending ping. Only its exit code is kept: what it prints could hold a key"""
    p = claim(agent, "command")
    if not p:
        return None
    env = {k: v for k, v in os.environ.items() if k not in ("RAINBOW_AGENT", "RAINBOW_SESSION")}
    env.update(RAINBOW_HOLD_AGENT=agent, RAINBOW_HOLD_ID=p["id"], RAINBOW_HOLD_SESSION=p["session"])
    ok, why = False, ""
    try:
        run = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        try:
            run.communicate(p["text"].encode(), timeout=PING_TIMEOUT_S)
            ok, why = run.returncode == 0, "" if run.returncode == 0 else f"onResume ended with {run.returncode}"
        except subprocess.TimeoutExpired:
            os.killpg(run.pid, signal.SIGKILL)           # its own group (start_new_session), nothing else
            run.wait()
            why = f"onResume took more than {PING_TIMEOUT_S} s"
    except OSError as exc:
        why = f"onResume: {type(exc).__name__}"
    return sent(agent, p["id"], p["try"], ok, why)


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
                                r"Runtime\.runIfWaitingForDebugger|[A-Za-z]+\.(?:enable|disable))$")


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


def main(argv):
    """for RainbowOMMA's own processes, not for people: send AGENT (the command on stdin) · claim AGENT PID · sent AGENT ID TRY ok|WHY"""
    if argv[:1] == ["send"] and len(argv) == 2:
        send(argv[1], valid_command(json.load(sys.stdin)))
    elif argv[:1] == ["claim"] and len(argv) == 3:
        print(json.dumps({"status": "ok", "ping": claim(argv[1], "hermes", int(argv[2]))}, ensure_ascii=False))
    elif argv[:1] == ["sent"] and len(argv) == 5:
        print(json.dumps({"status": sent(argv[1], argv[2], int(argv[3]), argv[4] == "ok", "" if argv[4] == "ok" else argv[4])}))
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    sys.exit(main(sys.argv[1:]))
