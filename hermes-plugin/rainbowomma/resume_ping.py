"""resume_ping — the person pressed Continue: tell this agent, in the conversation that waits.

rainbow_hold leaves one ping per Continue in the state folder. The Hermes process that runs the conversation takes it (once: the
claim is made under a lock) and hands it to Hermes, which starts a turn there; the answer goes to that chat like any other.
Hermes lets a plugin do that only with plugins.entries.rainbowomma.allow_gateway_injection: true.
"""
from __future__ import annotations

import logging
import os
import sys
import threading

logger = logging.getLogger(__name__)
LOOK_EVERY_S = 2
CLI = "cli"                                            # the terminal chat has no session key: this process is the conversation


def current_session(ctx):
    """the conversation the running tool call belongs to → {"session", "pid"}, or None (a cron run, an older Hermes)"""
    try:
        if ctx.session_surface() == "cli":
            return {"session": CLI, "pid": os.getpid()}
        mod = sys.modules.get("gateway.session_context")
        key = mod.bound_session_key() if mod else ""
        return {"session": key, "pid": os.getpid()} if key else None
    except Exception:
        return None


class ResumePing:
    def __init__(self, ctx, rb):
        self.ctx, self.rb = ctx, rb
        self._thread, self._stop, self._seen, self._lock = None, threading.Event(), None, threading.Lock()

    def start(self):
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._loop, name="rainbowomma-resume", daemon=True)
                self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(LOOK_EVERY_S):
            try:
                self.look()
            except Exception as exc:
                logger.warning("rainbowomma continue: %s: %s", type(exc).__name__, exc)

    def look(self):
        """→ True when a ping was handed over. A process starts only when the holds file changed"""
        try:
            at = (self.rb.home / "state" / "holds.json").stat().st_mtime_ns
        except OSError:
            return False
        if at == self._seen:
            return False
        ok, out = self.rb.run("rainbow_hold.py", "claim", self.rb.me, str(os.getpid()), timeout=20)
        if ok:
            self._seen = at                            # a claim writes the file: the next look finds nothing and settles
        p = out.get("ping") if ok else None
        if not isinstance(p, dict):
            return False
        why = "Hermes did not accept it: set plugins.entries.rainbowomma.allow_gateway_injection to true"
        try:
            took = self.ctx.inject_message(p["text"]) if p["session"] == CLI else self.ctx.inject_message(p["text"], session_key=p["session"])
        except Exception as exc:
            took, why = False, f"Hermes: {type(exc).__name__}"
        self.rb.run("rainbow_hold.py", "sent", self.rb.me, p["id"], str(p["try"]), "ok" if took else why, timeout=20)
        return bool(took)
