#!/usr/bin/env python3
"""cdp-broker — an agent's Chrome with no open DevTools port: Chrome speaks CDP over a pipe to this broker only.

    cdp-broker AGENT          (browser-owner starts it for an agent with "cdp": "pipe" in browsers.json)

Chrome's --remote-debugging-port answers anyone on the machine who connects to it: every local program, every macOS user.
In pipe mode the agent's Chrome is started with --remote-debugging-pipe, and the broker is the only one holding the pipe:
    $RAINBOW_HOME/cdp/AGENT/cdp.sock    a unix socket (folder 0700, socket 0600) — RainbowOMMA's own tools connect here
    127.0.0.1:PORT                      the agent's CDP port, for its MCP server — a WebSocket only at
                                        /devtools/browser/<token>; /json/* and any other path are refused
    $RAINBOW_HOME/cdp/AGENT/token       that token (0600, kept across restarts); `browser-owner mcp-config AGENT` hands it out
Several clients share the one pipe: their request ids are mapped, and each gets a browser session of its own
(Target.attachToBrowserTarget), so what it discovers and auto-attaches to is its own, as with a connection to a port, and
ends when it leaves. Events go to the client whose session they belong to. When Chrome exits the broker exits; when the broker is stopped, Chrome's pipe closes.
"""
from __future__ import annotations

import base64
import collections
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import itertools
import json
import os
import secrets
import select
import socket
import struct
import subprocess
import tempfile
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # -I drops the script's folder; rainbow_presence lives beside it
try:
    import rainbow_presence  # noqa: E402
except Exception:                # an activity stamp is never a reason for the broker not to run
    rainbow_presence = None
try:
    import rainbow_tabfocus  # noqa: E402
except Exception:
    rainbow_tabfocus = None
try:
    import rainbow_hold  # noqa: E402
except Exception:
    rainbow_hold = None
try:
    import rainbow_keepwarm  # noqa: E402
except Exception:
    rainbow_keepwarm = None
CLICK_CHECK_EVERY_S = 2.0
RAISES = ("Target.activateTarget", "Page.bringToFront")   # on macOS these raise the browser window
WINDOW_WAIT_S = 2.0               # an answer about a window, or its animation
RESTS_S = 10.0                    # a maximized window that changed its place or size is left alone for so long
OWN_COMMANDS = ("RainbowOMMA.front", "RainbowOMMA.windowState")   # the broker answers these itself, for browser-owner (local only)
RUNS_CODE = ("Runtime.evaluate", "Runtime.callFunctionOn")
CONTEXTS = ("Runtime.executionContextCreated", "Runtime.executionContextDestroyed", "Runtime.executionContextsCleared")
HOLD_END_CHECK_S = 0.05     # an agent can go on right after `resume`: until this looks, its page still shows the refusal
MAX_MSG = 32 * 1024 * 1024
WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
LOCAL_PATH = "/devtools/browser/rainbowomma"
OWN_SESSION = object()            # in `pending`: the broker's own request for a client's browser session
CHROME_CMD = None                 # tests replace it: (agent row) -> argv of a fake Chrome that speaks CDP on fds 3/4


def folder(shared, agent):
    return Path(shared) / "cdp" / agent


def socket_path(shared, agent):
    return folder(shared, agent) / "cdp.sock"


def token_path(shared, agent):
    return folder(shared, agent) / "token"


def read_token(shared, agent):
    try:
        return token_path(shared, agent).read_text().strip()
    except OSError:
        return ""


def ensure_token(shared, agent):
    """the agent's token, made once (0600, in a 0700 folder) — an MCP config made with it keeps working after a restart.
    Written whole to a temporary file, then linked into place (create-if-absent): a second caller at the same moment, or a
    crash midway, never leaves or reads an empty token; an empty file left by an older version is replaced."""
    d = folder(shared, agent)
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    p = token_path(shared, agent)
    for _ in range(3):
        cur = read_token(shared, agent)
        if cur:
            return cur
        fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".token.")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(secrets.token_urlsafe(24))
            try:
                os.link(tmp, p)                  # atomic, and only if there is no token yet
            except FileExistsError:
                if not read_token(shared, agent):
                    os.replace(tmp, p)           # an empty one, from a crash: take its place
                    tmp = None
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    return read_token(shared, agent)


class Client:
    """one WebSocket client of the broker (an MCP server, browser-owner …). What it is sent goes to its own bounded queue,
    written by its own thread with a deadline: a client that stops reading never holds up Chrome's pipe or the others —
    past MAX_QUEUED bytes waiting, or a write stuck for WRITE_TIMEOUT_S, it is dropped."""
    MAX_QUEUED = 64 * 1024 * 1024
    WRITE_TIMEOUT_S = 30.0

    def __init__(self, sock):
        self.sock, self.lock, self.open = sock, threading.Lock(), True
        # the kernel's own deadline, for writes only: settimeout() is the whole socket's, so it also dropped a client that sent nothing
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("ll", int(self.WRITE_TIMEOUT_S), int(self.WRITE_TIMEOUT_S % 1 * 1e6)))
        self.local = False                                         # one of RainbowOMMA's own tools, on the unix socket
        self.root, self.ready = None, threading.Event()            # its browser session (None: Chrome gave none, shared)
        self.q, self.queued, self.cv = collections.deque(), 0, threading.Condition()
        threading.Thread(target=self._writer, daemon=True).start()

    @staticmethod
    def frame(data, op=0x81):
        n = len(data)
        return bytes([op]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536
                              else bytes([127]) + struct.pack(">Q", n)) + data

    def send(self, obj):
        self.send_raw(self.frame(json.dumps(obj).encode()))

    def send_raw(self, frame):
        with self.cv:
            if not self.open:
                return
            if self.queued + len(frame) > self.MAX_QUEUED:
                self._drop()
                return
            self.q.append(frame)
            self.queued += len(frame)
            self.cv.notify()

    def _drop(self):
        self.open = False
        self.q.clear()
        self.cv.notify_all()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)   # its reader sees the end and cleans up
        except OSError:
            pass

    def _writer(self):
        while True:
            with self.cv:
                while self.open and not self.q:
                    self.cv.wait()
                if not self.open:
                    return
                frame = self.q.popleft()
                self.queued -= len(frame)
            try:
                with self.lock:
                    self.sock.sendall(frame)
            except OSError:
                with self.cv:
                    self._drop()
                return


class Asker:
    """the broker's own questions to Chrome, answered to it alone: in `pending` and `owner` it stands where a client does"""
    open, root = True, None

    def __init__(self):
        self.cv, self.answers = threading.Condition(), {}

    def send(self, msg):
        if "id" in msg:                           # events of its sessions are nobody's
            with self.cv:
                self.answers[msg["id"]] = msg
                self.cv.notify_all()


class Broker:
    def __init__(self, a, shared):
        self.a, self.shared = a, Path(shared)
        self.clients, self.pending, self.owner = set(), {}, {}       # pending: gid → (client, id); owner: sessionId → client
        self.ids, self.mu = itertools.count(1), threading.Lock()
        self.pipe_lock = threading.Lock()                           # one message at a time into Chrome's pipe
        self.to_chrome, self.from_chrome, self.proc = None, None, None
        self.done = threading.Event()
        self._here = (0.0, True)
        self.hold_lock, self.folded, self.wins_before = threading.Lock(), None, None    # wins_before: at the last check that found no click
        self.resting = {}                         # {window id: (its bounds while maximized, when they changed)}: see window_of
        self.contexts, self.refused, self.ctx_lock = {}, set(), threading.Lock()   # contexts: sessionId → {id: its created event}
        self.quiet_since, self.click_checked = time.time(), 0.0   # quiet_since: the last click check that found none

    # ── Chrome ──
    def start_chrome(self):
        raw = os.pipe() + os.pipe()
        r1, w1, r2, w2 = [os.dup(x) for x in raw]
        for x in raw:
            os.close(x)

        def child():
            os.dup2(r1, 3); os.dup2(w2, 4); os.setsid()
        argv = CHROME_CMD(self.a) if CHROME_CMD else chrome_argv(self.a)
        self.proc = subprocess.Popen(argv, preexec_fn=child, close_fds=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r1); os.close(w2)
        self.to_chrome, self.from_chrome = w1, r2

    def to_browser(self, msg):
        data = (json.dumps(msg) + "\0").encode()
        with self.pipe_lock:                  # never self.mu: a full pipe would block the reader that routes Chrome's answers
            rest = memoryview(data)
            while rest:
                n = os.write(self.to_chrome, rest)
                if n <= 0:
                    raise OSError("Chrome's pipe is closed")
                rest = rest[n:]

    def pump_chrome(self):
        buf = b""
        while True:
            try:
                chunk = os.read(self.from_chrome, 1 << 16)
            except OSError:
                chunk = b""
            if not chunk:
                break
            buf += chunk
            while b"\0" in buf:
                one, buf = buf.split(b"\0", 1)
                try:
                    self.from_browser(json.loads(one))
                except ValueError:
                    continue
            if len(buf) > MAX_MSG:
                buf = b""
        self.done.set()

    def from_browser(self, msg):
        if "id" in msg:
            with self.mu:
                c, orig = self.pending.pop(msg["id"], (None, None))
            sid = (msg.get("result") or {}).get("sessionId")
            if c is None:
                if sid:                                   # attached for a client that left meanwhile
                    self.detach_later(sid, msg.get("sessionId"))
                return
            if sid:
                self.owner[sid] = c                       # Target.attachToTarget: that session is this client's
            if orig is OWN_SESSION:
                c.root = sid
                c.ready.set()
                if sid and not c.open:
                    self.detach_later(sid)
                return
            c.send(self.as_seen(c, {**msg, "id": orig}))
            return
        sid = msg.get("sessionId")
        if msg.get("method") == "Target.attachedToTarget":
            child_sid = (msg.get("params") or {}).get("sessionId")
            parent = self.owner.get(sid) if sid else None
            if child_sid and parent:
                self.owner[child_sid] = parent
        target = self.owner.get(sid) if sid else None
        if sid and target is None:
            return                                        # a session nobody here owns (its client is gone): dropped
        if msg.get("method") == "Runtime.executionContextCreated" and rainbow_keepwarm and \
                ((msg.get("params") or {}).get("context") or {}).get("name") == rainbow_keepwarm.WORLD:
            return                                        # where the broker's own code runs: no client works in it
        if target and msg.get("method") in CONTEXTS:
            with self.ctx_lock:                           # kept and sent in one step: renew_contexts never sends a stale one
                self.keep_context(sid, msg)
                if target.open:
                    target.send(msg)
            return
        for c in ([target] if target else [x for x in list(self.clients) if self.on_the_pipe(x)]):
            if c.open:
                c.send(self.as_seen(c, msg))
        if msg.get("method") == "Target.detachedFromTarget":
            self.forget((msg.get("params") or {}).get("sessionId"))

    def forget(self, sid):
        self.owner.pop(sid, None)
        with self.ctx_lock:
            self.contexts.pop(sid, None)
            self.refused.discard(sid)

    def keep_context(self, sid, msg):
        p = msg.get("params") or {}
        if msg["method"] == "Runtime.executionContextCreated":
            self.contexts.setdefault(sid, {})[(p.get("context") or {}).get("id")] = msg
        elif msg["method"] == "Runtime.executionContextDestroyed":
            self.contexts.get(sid, {}).pop(p.get("executionContextId"), None)
        else:
            self.contexts.pop(sid, None)

    def renew_contexts(self):
        """after a hold: a page where code was refused is told its contexts anew. Playwright and puppeteer load their helper
        script into a context once and remember a failure for as long as it lives, so the page would stay unusable."""
        with self.ctx_lock:
            for sid in self.refused:
                c = self.owner.get(sid)
                if c and c.open:
                    c.send({"method": "Runtime.executionContextsCleared", "params": {}, "sessionId": sid})
                    for m in self.contexts.get(sid, {}).values():
                        c.send(m)
            self.refused.clear()

    def refuse(self, c, msg, own, why):
        if msg["method"] not in RUNS_CODE or getattr(c, "local", True):
            c.send({**own, "error": {"code": -32000, "message": why}})
            return
        # an exception in the page is the one failure every client shows as it is (Playwright calls any other a navigation)
        err = {"type": "object", "subtype": "error", "className": "Error", "description": f"Error: {why}"}
        c.send({**own, "result": {"result": err, "exceptionDetails": {"exceptionId": 1, "text": "Uncaught", "lineNumber": 0,
                                                                      "columnNumber": 0, "exception": err}}})
        if msg["method"] == "Runtime.evaluate" and msg.get("sessionId"):       # how both load that helper script
            with self.ctx_lock:
                first = not self.refused
                self.refused.add(msg["sessionId"])
            if first:
                threading.Thread(target=self.after_hold, daemon=True).start()

    def after_hold(self):
        while not self.done.wait(HOLD_END_CHECK_S):
            if not rainbow_hold.get(self.a["name"]):
                self.renew_contexts()
                return

    @staticmethod
    def on_the_pipe(c):
        """a client Chrome gave no browser session: the pipe's own events are its events"""
        return getattr(c, "root", None) is None and (not hasattr(c, "ready") or c.ready.is_set())

    @staticmethod
    def as_seen(c, msg):
        """the client's own browser session is its connection: it never sees that session's id"""
        if msg.get("sessionId") and msg["sessionId"] == getattr(c, "root", None):
            return {k: v for k, v in msg.items() if k != "sessionId"}
        return msg

    def own_session(self, c):
        gid = next(self.ids)
        with self.mu:
            self.pending[gid] = (c, OWN_SESSION)
        self.to_browser({"id": gid, "method": "Target.attachToBrowserTarget", "params": {}})

    def detach(self, sid, parent=None):
        try:
            self.to_browser({"id": next(self.ids), "method": "Target.detachFromTarget", "params": {"sessionId": sid},
                             **({"sessionId": parent} if parent else {})})
        except OSError:
            pass

    def detach_later(self, sid, parent=None):
        """from the thread that reads Chrome's pipe: it never waits on a write"""
        self.owner.pop(sid, None)
        threading.Thread(target=self.detach, args=(sid, parent), daemon=True).start()

    @contextlib.contextmanager
    def link(self):
        """a browser session of the broker's own, for as long as the `with` lasts → ask(method, params, session, timeout, stop)
        → Chrome's result, or None (an error, no answer in time, stop() came true); whole=True: its whole answer, errors too.
        None instead of ask: no such session."""
        me = Asker()

        def ask(method, params, session=None, timeout=10.0, stop=None, whole=False):
            gid, until = next(self.ids), time.time() + timeout
            with self.mu:
                self.pending[gid] = (me, gid)
            sid = session or me.root
            self.to_browser({"id": gid, "method": method, "params": params, **({"sessionId": sid} if sid else {})})
            with me.cv:
                while gid not in me.answers and time.time() < until and not self.done.is_set() and not (stop and stop()):
                    me.cv.wait(0.25)
                got = me.answers.pop(gid, None)
            if got is None:
                with self.mu:
                    self.pending.pop(gid, None)
            return got if whole else (got or {}).get("result")
        try:
            root = (ask("Target.attachToBrowserTarget", {}) or {}).get("sessionId")
            me.root = root
            yield ask if root else None
        finally:
            me.open = False
            for sid in [s for s, o in list(self.owner.items()) if o is me]:
                self.forget(sid)
            if me.root:
                self.detach(me.root)

    def keep_warm(self):
        rows = self.a.get("keepWarm")
        if not rows or not rainbow_keepwarm:
            return

        def receipt(result, site, http):
            try:
                import rainbow_receipts
                rainbow_receipts.write("cdp-broker", "keep-warm", self.a["name"], "hold", result, site=site, http=http)
            except Exception:
                pass
        threading.Thread(target=rainbow_keepwarm.Keeper(self.a["name"], rows, self.link, receipt).run, args=(self.done,), daemon=True).start()

    def watch_hold(self, row):
        """a hold a click made ends by itself: releaseAfterMinutes, when its person hasn't used this browser for so long
        (rainbow_hold.Clock), and resumeOnMinimize, when they minimized it (rainbow_hold.Folded).
        row(): the agent's row as saved now"""
        if not rainbow_hold:
            return
        name = self.a["name"]

        def settings():
            now = row() or {}
            same = all(now.get(k) == self.a.get(k) for k in ("name", "profile", "port", "cdp"))     # else it is about another browser
            return {"minutes": now.get("releaseAfterMinutes"), "minimize": now.get("resumeOnMinimize"), "command": now.get("onResume")} if same else None

        def released(by):
            def after(command):
                try:
                    import rainbow_receipts
                    rainbow_receipts.write("cdp-broker", "resume", name, by, "released")
                except Exception:
                    pass
                if command:
                    rainbow_hold.send_later(name, command)
            return after
        def pids():
            return [self.proc.pid] if self.proc else []
        clock = rainbow_hold.Clock(name, rainbow_hold.Watch(pids), settings, released("timeout"))
        threading.Thread(target=clock.run, args=(self.done,), daemon=True).start()
        self.folded = rainbow_hold.Folded(name, settings, rainbow_hold.Clicks(pids), released("minimized"))
        threading.Thread(target=self.folded.run, args=(self.done, self.windows), daemon=True).start()

    @contextlib.contextmanager
    def windows(self):
        """→ look(): {window id: "normal" | "maximized" | "fullscreen" | "minimized"} of every window with a tab in this Chrome, or
        None when one can't be told. It asks only: no window changes or comes forward"""
        with self.link() as ask:
            def look():
                wins = self.all_windows(ask) if ask else None
                return None if wins is None or None in [state for state, _ in wins.values()] else {w: state for w, (state, _) in wins.items()}
            yield look

    def windows_now(self):
        """one look at the windows, or None: not known, or resumeOnMinimize is off. It never raises: held() is deciding"""
        try:
            if not (self.folded and (self.folded.settings() or {}).get("minimize")):
                return None
            with self.windows() as look:
                return look()
        except Exception:
            return None

    def click_elsewhere(self, since):
        """after its person let the agent go on by minimizing the browser: they clicked in the Dock, to see the window again, or in the
        menu bar, and not in the browser since then. When that isn't sure it is a click in the browser"""
        return bool(self.folded and self.folded.away and self.folded.clicks.elsewhere(since))

    def watch_tabs(self, check, every):
        """browser-owner's look at whether the tabs still answer, as one more local client: during a hold too"""
        def rounds():
            while not self.done.wait(every):
                try:
                    check()
                except Exception:
                    pass                                  # the next round asks again
        threading.Thread(target=rounds, daemon=True).start()

    def person_here(self):
        """is a person at the Mac (rainbow_presence) — asked at most every 5 s"""
        now = time.time()
        if now - self._here[0] > 5:
            try:
                self._here = (now, bool(rainbow_presence.presence()["present"])) if rainbow_presence else (now, False)
            except Exception:
                self._here = (now, True)
        return self._here[1]

    def window_of(self, ask, target_id, moving=True):
        """(window id, its state, what Chrome says) of the window that tab is in; the state is None when it can't be told.
        moving: the person may be sizing the window just now. Chrome goes on saying "maximized" for a moment then, and asking it to
        maximize would undo what they do: so it is asked only once the window rests"""
        w = ask("Browser.getWindowForTarget", {"targetId": target_id}, timeout=WINDOW_WAIT_S) or {}
        wid, box = w.get("windowId"), w.get("bounds") or {}
        says = box.get("windowState")
        if wid is None or not rainbow_presence:
            return wid, None, says
        if says != "maximized":
            self.resting.pop(wid, None)
        elif moving:
            now, known = time.monotonic(), self.resting.get(wid)
            if not known:
                self.done.wait(0.05)
                again = (ask("Browser.getWindowForTarget", {"targetId": target_id}, timeout=WINDOW_WAIT_S) or {}).get("bounds")
                if again != box:
                    return wid, "maximized", says
                self.resting[wid] = (box, 0.0)
            elif known[0] != box:
                self.resting[wid] = (box, now)
                return wid, "maximized", says
            elif known[1] and now - known[1] < RESTS_S:
                return wid, "maximized", says

        def maximize():
            got = ask("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "maximized"}}, timeout=WINDOW_WAIT_S, whole=True)
            return None if got and "result" in got else str(((got or {}).get("error") or {}).get("message") or "no answer")
        return wid, rainbow_presence.window_state(says, maximize), says

    def all_windows(self, ask, moving=True):
        """{window id: (state, what Chrome says)} of every window with a tab, or None: Chrome doesn't answer"""
        tabs, out = ask("Target.getTargets", {}, timeout=WINDOW_WAIT_S), {}
        if not tabs:
            return None
        for t in tabs.get("targetInfos") or []:
            if t.get("type") == "page" and not t.get("subtype"):             # a prerendered page has a subtype, and no window
                wid, state, says = self.window_of(ask, t["targetId"], moving)
                out[wid] = (state, says)                                     # wid None: a tab whose window can't be told
        return out

    def own_command(self, method, params):
        """RainbowOMMA.windowState {targetId} → {state} · RainbowOMMA.front {targetId?, person?} → {restored, minimized}: every
        minimized window back as it was, and that tab shown. It is somebody asking to see the browser, not the agent working in
        it: neither a hold nor a person at the Mac stops it, and it never begins or ends a hold"""
        with self.link() as ask:
            if not ask:
                raise OSError("the browser doesn't answer")
            if method == "RainbowOMMA.windowState":
                return {"state": self.window_of(ask, str(params.get("targetId") or ""))[1]}
            wins = self.all_windows(ask, moving=False) or {}
            down = {w: says for w, (state, says) in wins.items() if state == "minimized"}
            self.click_was_elsewhere(bool(params.get("person")) and bool(wins) and len(down) == len(wins))
            for w, says in down.items():
                ask("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "normal"}})
            until = time.time() + WINDOW_WAIT_S
            now = (self.all_windows(ask, moving=False) or {}) if down else wins
            while any((now.get(w) or ("",))[0] == "minimized" for w in down) and time.time() < until:      # its animation
                self.done.wait(0.1)
                now = self.all_windows(ask, moving=False) or {}
            big, until = {w for w, says in down.items() if says == "maximized"}, time.time() + 0.6
            while big and not self.done.is_set():            # on macOS "normal" also takes that away, a moment later
                for w in [w for w in big if (now.get(w) or ("",))[0] == "normal"]:
                    ask("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "maximized"}})
                    big.discard(w)
                if not big or time.time() > until:
                    break
                self.done.wait(0.1)
                now = self.all_windows(ask, moving=False) or {}
            if params.get("targetId"):
                ask("Target.activateTarget", {"targetId": str(params["targetId"])})
            left = [w for w in down if (now.get(w) or ("",))[0] == "minimized"]
            return {"restored": len(down) - len(left), "minimized": len(left)}

    def click_was_elsewhere(self, all_minimized):
        """a click on a Dock icon, the menu bar or the panel asked for `front`, and brings this browser to the front: for held() that
        would look like a click in it. When its windows were all minimized, or another app was in front, it wasn't one"""
        if not rainbow_hold or not self.proc:
            return
        try:
            with self.hold_lock:
                now = time.time()
                if not all_minimized:
                    _, front = rainbow_hold.click_and_front()
                    if front is None or front == self.proc.pid:
                        return
                self.quiet_since = now
        except Exception:
            pass

    def held(self, method):
        """the agent must wait for its person (rainbow_hold) → what it is told, else None. A command that is the agent
        working (not a read or setup) after the person clicked in this Chrome holds it. A click counts when it came after the
        last check that found none (quiet_since) — not after the last command: a working agent sends several a second, and
        a click seconds ago would never be newer than that."""
        if not rainbow_hold or rainbow_hold.allowed_while_held(method):
            return None
        name = self.a["name"]
        with self.hold_lock:                      # one decision at a time: a second client waits for the check in flight
            h = rainbow_hold.get(name)            # (the pipe's own lock is never held across it)
            now = time.time()
            since = 0.0 if h else max(self.quiet_since, rainbow_hold.resumed_at(name))     # a click before Continue never counts again
            seen = not h and self.folded and self.folded.away and self.folded.clicks.sure > since   # its helper saw it: no wait for the next check
            if not h and self.proc and (seen or now - self.click_checked >= CLICK_CHECK_EVERY_S):
                try:
                    if seen or rainbow_hold.intervened([self.proc.pid], now - since) and not self.click_elsewhere(since):
                        h = rainbow_hold.hold(name, "intervened", "the person clicked in its browser", by="click")
                        try:
                            import rainbow_receipts
                            rainbow_receipts.write("cdp-broker", "hold", name, "click", "intervened")
                        except Exception:
                            pass
                        at, wins = time.time(), self.windows_now()   # after the hold: an `ask` meanwhile replaces it, and stays
                        if wins is not None:
                            try:
                                self.folded.began(at, wins, self.wins_before)
                            except Exception:
                                pass                                 # the hold stays
                            h = rainbow_hold.get(name)               # none: they had minimized the browser already
                    else:
                        self.quiet_since, self.wins_before = now, self.windows_now()
                except Exception:
                    h = None
                self.click_checked = time.time()
            if h:
                return rainbow_hold.refusal(name, h)
        return None

    def load_tab_focus(self):
        """the tab-focus extension into this Chrome (rainbow_tabfocus): the tab the agent works in is the one shown, with no
        window raised. Its answer is RainbowOMMA's own (no client waits for it)."""
        if not rainbow_tabfocus:
            return
        try:
            folder = rainbow_tabfocus.write(self.shared / "extensions" / "tab-focus")
            self.to_browser({"id": next(self.ids), "method": "Extensions.loadUnpacked", "params": {"path": str(folder)}})
        except Exception:
            pass

    def from_client(self, c, msg):
        if not isinstance(msg, dict) or "id" not in msg or not isinstance(msg.get("method"), str):
            return
        own = {"id": msg["id"], **({"sessionId": msg["sessionId"]} if msg.get("sessionId") else {})}   # as Chrome answers:
        if msg["method"] in OWN_COMMANDS and getattr(c, "local", False):
            try:
                c.send({**own, "result": self.own_command(msg["method"], msg.get("params") or {})})
            except Exception as exc:
                c.send({**own, "error": {"code": -32000, "message": f"{type(exc).__name__}: {exc}"[:200]}})
            return
        held = self.held(msg["method"])                       # Playwright stops its process on an answer without the session
        if held:
            self.refuse(c, msg, own, held)
            return
        if msg["method"] in RAISES and self.person_here():   # a person at the Mac: never raise this window over theirs —
            c.send({**own, "result": {}})           # the tab-focus extension shows the tab without that
            return
        if msg["method"] == "Target.createTarget" and self.person_here():
            msg = {**msg, "params": {**(msg.get("params") or {}), "background": True}}
        gid = next(self.ids)
        with self.mu:
            self.pending[gid] = (c, msg["id"])
        if msg.get("sessionId"):
            self.owner.setdefault(msg["sessionId"], c)
        if rainbow_presence and rainbow_presence.counts_as_activity(msg["method"]):   # the agent working, for idle-stop (#91)
            rainbow_presence.stamp_activity(self.a["name"], f"cdp: {msg['method']}")
            if rainbow_hold:
                rainbow_hold.went_on(self.a["name"])
        out = {"id": gid, "method": msg["method"], "params": msg.get("params") or {}}
        if msg.get("sessionId") or getattr(c, "root", None):
            out["sessionId"] = msg.get("sessionId") or c.root
        self.to_browser(out)

    # ── clients ──
    def serve(self, srv, local):
        while not self.done.is_set():
            try:
                rd, _, _ = select.select([srv], [], [], 0.5)
                if not rd:
                    continue
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(conn, local), daemon=True).start()

    def handle(self, conn, local):
        try:
            conn.settimeout(10)
            req = b""
            while b"\r\n\r\n" not in req:
                chunk = conn.recv(4096)
                if not chunk or len(req) > 65536:
                    return conn.close()
                req += chunk
            head = req.split(b"\r\n\r\n", 1)[0].decode("latin-1")
            line, *hdrs = head.split("\r\n")
            parts = line.split(" ")
            path = parts[1] if len(parts) > 2 else ""
            headers = {k.strip().lower(): v.strip() for k, _, v in (h.partition(":") for h in hdrs)}
            token = read_token(self.shared, self.a["name"])
            allowed = local or (token and secrets.compare_digest(path, f"/devtools/browser/{token}"))
            if local and path.startswith("/json/version"):
                body = json.dumps({"Browser": "Chrome (RainbowOMMA pipe)", "webSocketDebuggerUrl": f"ws://localhost{LOCAL_PATH}"}).encode()
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
                return conn.close()
            if not allowed or headers.get("upgrade", "").lower() != "websocket" or "sec-websocket-key" not in headers:
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return conn.close()
            acc = base64.b64encode(hashlib.sha1(headers["sec-websocket-key"].encode() + WS_GUID).digest())
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
            conn.settimeout(None)
            c = Client(conn)
            c.local = local
            self.clients.add(c)
            try:
                self.own_session(c)
                self.ws_loop(c, req.split(b"\r\n\r\n", 1)[1])
            finally:
                with c.cv:
                    c._drop()                                 # wakes its writer thread, which then ends
                self.clients.discard(c)
                for sid in [s for s, o in list(self.owner.items()) if o is c]:
                    self.forget(sid)                          # its sessions end with it: no one else gets their events
                    if not c.root or sid == c.root:           # its browser session takes the ones under it along
                        self.detach(sid)
                with self.mu:
                    for gid in [g for g, (o, _) in self.pending.items() if o is c]:
                        self.pending.pop(gid, None)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def ws_loop(self, c, rest):
        buf, frag = rest, bytearray()

        def need(n):
            nonlocal buf
            while len(buf) < n:
                chunk = c.sock.recv(1 << 16)
                if not chunk:
                    raise OSError("closed")
                buf += chunk
            out, buf = buf[:n], buf[n:]
            return out
        while not self.done.is_set():
            b1, b2 = need(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", need(8))[0]
            if n > MAX_MSG:
                raise OSError("too large")
            mask = need(4) if b2 & 0x80 else b"\0\0\0\0"
            data = bytes(x ^ mask[i % 4] for i, x in enumerate(need(n)))
            if op == 8:
                return
            if op == 9 and len(data) < 126:                 # ping → pong
                c.send_raw(bytes([0x8A, len(data)]) + data)
                continue
            if op in (0, 1):
                if len(frag) + len(data) > MAX_MSG:          # the whole message, not one frame, is capped
                    raise OSError("too large")
                frag += data
                if b1 & 0x80:
                    while not c.ready.wait(0.5):              # its browser session first; Chrome may still be starting
                        if self.done.is_set():
                            return
                    try:
                        self.from_client(c, json.loads(bytes(frag).decode("utf-8")))
                    except ValueError:
                        pass
                    frag = bytearray()


def chrome_argv(a):
    """the agent's Chrome on a pipe — the same flags as on a port, without the port"""
    app = Path(a.get("chrome_app") or "/Applications/Google Chrome.app")
    return [str(app / "Contents" / "MacOS" / app.name[:-4]), f"--user-data-dir={a['profile']}", "--remote-debugging-pipe",
            *([f"--profile-directory={a['profileDirectory']}"] if a.get("profileDirectory") else []),
            "--disable-blink-features=AutomationControlled",  # else the pipe sets navigator.webdriver and Google refuses sign-in
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
            "--disable-features=OptimizationGuideOnDeviceModel", "--no-first-run", "--no-default-browser-check",
            *([] if a.get("restoreTabs") == "none" else ["--restore-last-session"]), "--hide-crash-restore-bubble",
            "--enable-unsafe-extension-debugging",          # the tab-focus extension loads over the pipe (Extensions.loadUnpacked)
            f"--window-name={a['label']}-CDP"]


def run(a, shared, check=None, every=300.0, row=None):
    ensure_token(shared, a["name"])
    sp = socket_path(shared, a["name"])
    try:
        sp.unlink()
    except FileNotFoundError:
        pass
    old = os.umask(0o177)
    unix = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    unix.bind(str(sp))
    os.umask(old)
    unix.listen(16)
    tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp.bind(("127.0.0.1", int(a["port"])))
    tcp.listen(16)
    b = Broker(a, shared)
    b.start_chrome()
    b.load_tab_focus()
    b.keep_warm()
    if row:
        b.watch_hold(row)
    if check:
        b.watch_tabs(check, every)
    threading.Thread(target=b.serve, args=(unix, True), daemon=True).start()
    threading.Thread(target=b.serve, args=(tcp, False), daemon=True).start()
    try:
        b.pump_chrome()
    finally:
        for s in (unix, tcp):
            s.close()
        try:
            sp.unlink()
        except OSError:
            pass
        if b.proc and b.proc.poll() is None:
            b.proc.terminate()
    return 0


def _browser_owner():
    loader = importlib.machinery.SourceFileLoader("rainbow_browser_owner", str(HERE / "browser-owner.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(json.dumps({"status": "failed", "why": "usage: cdp-broker AGENT"}))
        return 1
    bo = _browser_owner()
    reg = bo.registry()
    a = reg.get(argv[0].strip().lower())
    if not a or a.get("cdp") != "pipe":
        print(json.dumps({"status": "refused", "why": f"{argv[0]} is not an agent with \"cdp\": \"pipe\" in browsers.json"}))
        return 2
    try:
        return run(a, bo.SHARED, lambda: bo.check_tabs(a), bo.rainbow_tabhealth.EVERY_S,
                   lambda: bo.registry().get(a["name"]))       # as saved now, not at the start
    except OSError as exc:
        print(json.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
