#!/usr/bin/env python3
"""rainbow-panel — RainbowOMMA's control window: every browser on the shared Mac in one place.

A sidebar (overview, compare settings, each agent, the settings for all, the health check) beside the page it chose. The actions are the desktop icons' (desk-browser.sh, one line back), the state is browser-owner's, the agents are
browsers.json — changed only through browser-owner's own validation, so a bad row is refused and the file stays as it was.

A standard-library HTTP server on 127.0.0.1 only, with a random key per launch: every /api call must carry it (X-Panel-Key) and
come with the panel's own Host, so no web page in any browser on this Mac can drive it.
The window is rainbow-panel.js (a native AppKit window with a web view — no browser profile is opened), a process this one
starts: the server lives as long as its window, however long that is covered, on another Space or asleep with the Mac.

    rainbow-panel.py [--port 8790]        prints {"url": ...} once listening; ends a minute after the last request
    rainbow-panel.py --window FOLDER      with its window: ends when the window does, and closes it when it is stopped
    rainbow-panel.sh                      what an icon runs: brings the window forward, or starts this with --window
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import signal
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rainbow_settings  # noqa: E402
import rainbow_queue  # noqa: E402
from rainbow_i18n import LANGS, M, direction, lang, t  # noqa: E402

DESK = Path(os.environ.get("RAINBOW_DESK") or HERE / "desk-browser.sh")
HUMAN_CHROME = HERE / "human-chrome.sh"
CHROME_EXE = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HUMAN_COLOR = "#B0BEC5"                     # the human's default color (browser-owner human-theme, the Dock group)
IDLE_EXIT, IDLE_LOOK_S = 60, 5
_spec = importlib.util.spec_from_file_location("browser_owner", HERE / "browser-owner.py")
bo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bo)

KEY = secrets.token_urlsafe(24)
LAST = [time.time()]
LOCK = threading.Lock()
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
VIEW_KEYS = ("agent", "label", "color", "port", "status", "up", "offByHuman", "offAt", "lastStop", "lastStart", "managedBy",
             "updatePending", "version", "installedVersion")


def human_running(rows):
    """the human's own Chrome: the Chrome executable itself (no helper), no DevTools port or pipe, not headless, and either no
    --user-data-dir or the default personal one — the same rule as human-chrome.sh"""
    personal = str(bo.PERSONAL[0])
    for _pid, _ppid, cmd in rows:
        if not cmd.startswith(CHROME_EXE) or " --type=" in cmd or "--headless" in cmd or "--remote-debugging-" in cmd:
            continue
        if "--user-data-dir=" in cmd and f"--user-data-dir={personal}" not in cmd:
            continue
        return True
    return False


def human():
    """the human's row: their name and color from $RAINBOW_HOME/human.json (as the Dock group shows them), else the defaults"""
    try:
        h = json.loads((bo.SHARED / "human.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        h = {}
    label = str(h.get("label") or "").strip()[:40] or t("bo.human_label")
    return {"label": label, "color": h["color"] if HEX.match(str(h.get("color") or "")) else HUMAN_COLOR}


def texts():
    """the window's words in every language it can show (the language is the window's own choice, not a setting)"""
    return {lg: {k.split(".", 1)[1]: (M[k].get(lg) or M[k]["en"]) for k in M if k.startswith(("panel.", "mb.ping_"))} for lg in LANGS}


DEMO = False                                  # --demo: fixed generic agents; nothing on this Mac is read, nothing is written
DEMO_AGENTS = [("alpha", "Alpha", "#8E24AA", "up"), ("bravo", "Bravo", "#E53935", "up"), ("charlie", "Charlie", "#1E88E5", "down"),
               ("delta", "Delta", "#00897B", "up"), ("echo", "Echo", "#F4511E", "up"), ("foxtrot", "Foxtrot", "#3949AB", "down"),
               ("golf", "Golf", "#D81B60", "up"), ("hotel", "Hotel", "#00ACC1", "up"), ("india", "India", "#6D4C41", "down"),
               ("juliet", "Juliet", "#43A047", "up")]


def demo_raw():
    agents = {}
    for i, (n, label, color, _st) in enumerate(DEMO_AGENTS):
        agents[n] = {"label": label, "port": 9222 + i, "profile": f"~/agents/{n}-profile", "color": color}
    agents["alpha"].update(stayUp="https://portal.example/", cdp="pipe", keepTabs=[{"match": "*.portal.example", "keep": 1, "why": "smart card"}])
    agents["bravo"].update(idleMinutes=30, apps={"Notes": "deny"})
    agents["charlie"].update(maxTabs=12, restoreTabs="lastJob")
    agents["echo"].update(tabSweep=False, idleMinutes=0)
    agents["golf"].update(chrome="beta")
    agents["juliet"].update(idleMinutes=30, restoreTabs="all", cdp="pipe")
    agents["delta"].update(managedBy="~/bin/other-tool")
    return {"bookmarks": "all", "presence": {"idleSeconds": 60}, "tabSweep": {"mode": "dry-run"}, "agents": agents}


def demo_state():
    agents = [{"agent": n, "label": label, "color": color, "port": 9222 + i, "status": st, "up": st == "up", "offByHuman": n == "foxtrot",
               "offAt": "2026-01-01T10:15:00", "lastStop": None, "lastStart": None, "managedBy": "other-tool" if n == "delta" else None,
               "updatePending": n == "golf", "version": "120.0", "installedVersion": "121.0",
               "lastActivity": time.time() - 60 * (2 + 7 * i) if st == "up" else None}
              for i, (n, label, color, st) in enumerate(DEMO_AGENTS)]
    return {"human": {"label": t("bo.human_label"), "color": HUMAN_COLOR, "running": True}, "agents": agents, "nextPort": 9232,
            "demo": True}


DEMO_HOLDS = {"bravo": {"state": "needs-permission", "why": "Send the signed form?", "at": "2026-01-01T10:20:00"},
              "hotel": {"state": "stuck", "why": "The page asks for a code from your phone"}}
DEMO_PINGS = {"echo": {"status": "failed"}}
DEMO_DOCTOR = {"status": "problems", "checks": [
    {"check": "browsers.json", "ok": True, "needed": True, "detail": "10 agents", "fix": ""},
    {"check": "background jobs", "ok": True, "needed": True, "detail": "heal, idle", "fix": ""},
    {"check": "Dock", "ok": False, "needed": True, "detail": "hotel has no Dock icon", "fix": "install/make-dock-tray.sh"},
    {"check": "menu bar", "ok": True, "needed": False, "detail": "SwiftBar", "fix": ""}]}


def run_tool(*argv, timeout=60):
    """one of the tools beside this one → (exit code, its JSON answer or {})"""
    try:
        r = subprocess.run([str(HERE / argv[0]), *argv[1:]], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 1, {}
    try:
        return r.returncode, json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return r.returncode, {}


RUN = run_tool                                # tests replace it


def queue():
    now = time.time()
    if DEMO:
        snapshot = {"bravo": {"state": "needs-permission", "since": now - 780},
                    "hotel": {"state": "stuck", "since": now - 240},
                    "_pings": {"echo": {"status": "failed", "at": now - 55, "lifted": now - 60}}}
        events = [("echo", "failed", now - 55), ("echo", "released", now - 60),
                  ("hotel", "stuck", now - 240), ("bravo", "needs-permission", now - 780)]
        return rainbow_queue.project(demo_raw()["agents"], snapshot, events, now)
    # One read keeps a newer hold and an older Continue from appearing together.
    agents = bo.registry()
    try:
        data = json.loads(bo.rainbow_hold._path("holds.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("queue")
    return rainbow_queue.project(agents, data, rainbow_queue.recent(agents), time.time())


def holds():
    if DEMO:
        return {"holds": DEMO_HOLDS, "pings": DEMO_PINGS}
    out = RUN("browser-owner", "holds", timeout=20)[1]
    return {"holds": out.get("holds") or {}, "pings": out.get("pings") or {}}      # pings: what became of the last Continue


def summary():
    if DEMO:
        return {"paused": False, "presence": {"present": False, "why": "away"}, "screen": {"holder": None}, "demo": True}
    paused = (bo.SHARED / "state" / "paused.json").exists() or (bo.SHARED / "state" / "paused.json").is_symlink()
    return {"paused": paused, "presence": RUN("browser-owner", "presence", timeout=20)[1],
            "screen": RUN("screen-owner", "who", timeout=20)[1], "demo": False}


def doctor():
    if DEMO:
        return DEMO_DOCTOR
    code, out = RUN("rainbowomma-doctor", "--json", timeout=120)
    return out if out.get("checks") is not None else {"status": "unknown", "checks": []}


def settings():
    raw = demo_raw() if DEMO else json.loads(Path(bo.REGISTRY).read_text(encoding="utf-8"))
    return {"schema": rainbow_settings.schema(), "values": rainbow_settings.values(raw=raw), "demo": DEMO}


def save_settings(who, changes):
    if who != "global" and (not isinstance(who, str) or not bo.NAME_RE.match(who)):
        return {"ok": False, "line": t("panel.not_registered")}
    try:
        saved = rainbow_settings.apply(who, changes, Path(bo.REGISTRY), check=bo.registry)
    except Exception as exc:
        return {"ok": False, "line": f"✗ {exc}"[:240]}
    return {"ok": True, "saved": saved, "line": t("panel.saved")}


def save_many(changes, expect):
    """one change for several agents, all or none; the answer carries what Undo sends back"""
    try:
        got = rainbow_settings.apply_many(changes, expect, Path(bo.REGISTRY), check=bo.registry)
    except rainbow_settings.Changed as exc:
        return {"ok": False, "line": t("panel.changed_meanwhile", what=str(exc))}
    except Exception as exc:
        return {"ok": False, "line": f"✗ {exc}"[:240]}
    return {"ok": True, "line": t("panel.saved_settings"), **got}


def resume(who, again=False):
    """Continue: exactly `browser-owner resume <agent> --by human` (--again: tell it once more), for a registered agent only"""
    if not isinstance(who, str) or who not in bo.registry():
        return {"ok": False, "line": t("panel.not_registered")}
    code, out = RUN("browser-owner", "resume", who, "--by", "human", *(["--again"] if again is True else []), timeout=30)
    return {"ok": code == 0, "line": t("panel.resumed") if code == 0 else t("panel.failed")}


CONTROLS = {"pause": ("rainbowomma-pause", "on"), "unpause": ("rainbowomma-pause", "off"),
            "takeover": ("screen-owner", "takeover"), "handback": ("screen-owner", "handback")}


def control(action):
    if action not in CONTROLS:
        return {"ok": False, "line": t("panel.unknown_action")}
    code, out = RUN(*CONTROLS[action], timeout=30)
    return {"ok": code == 0, "line": t("panel.done") if code == 0 else t("panel.failed")}


def state():
    if DEMO:
        return demo_state()
    rows = bo.processes()
    agents = []
    for a in bo.registry().values():
        v = bo.view(a, rows=rows)
        agents.append(dict({k: v.get(k) for k in VIEW_KEYS}, lastActivity=(bo.rainbow_presence.last_activity(a["name"]) or {}).get("at")))
    used = {a["port"] for a in agents}
    return {"human": dict(human(), running=human_running(rows)),
            "agents": agents, "nextPort": next((p for p in range(9222, 9300) if p not in used), None)}


def act(action, who):
    if action == "update-all" and who == "all":       # the one button: every agent browser behind the Chrome on disk restarts on it
        r = subprocess.run([str(HERE / "browser-owner"), "update", "all", "--by", "human"], capture_output=True, text=True, timeout=900)
        try:
            res = json.loads((r.stdout or "").strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"ok": False, "line": t("panel.failed")}
        n = sum(1 for x in res.get("agents", []) if x.get("update") == "updated")
        bad = [x["agent"] for x in res.get("agents", []) if x.get("update") not in ("updated", "up-to-date", "down", "excluded")]
        return {"ok": not bad, "line": t("panel.update_failed", names=", ".join(bad)) if bad else
                t("panel.update_done", n=n) if n else t("panel.update_none")}
    if action not in ("open", "close", "front") or not (who == "human" or bo.NAME_RE.match(who or "")):
        return {"ok": False, "line": t("panel.unknown_action")}
    if action == "front":
        if who == "human":
            r = subprocess.run([str(HUMAN_CHROME)], capture_output=True, text=True, timeout=30)
            return {"ok": r.returncode == 0, "line": t("panel.human_front_ok") if r.returncode == 0 else t("panel.failed")}
        r = subprocess.run([str(HERE / "browser-owner"), "front", who], capture_output=True, text=True, timeout=30)
        return {"ok": r.returncode == 0, "line": t("panel.front_ok") if r.returncode == 0 else t("panel.front_failed")}
    r = subprocess.run(["bash", str(DESK), action, who], capture_output=True, text=True, timeout=120)
    line = ((r.stdout if r.returncode == 0 else r.stderr) or r.stdout or "").strip().splitlines()[-1:] or [t("panel.no_answer")]
    return {"ok": r.returncode == 0, "line": line[0]}


def write_registry(mutate):
    """change browsers.json through browser-owner's own validation: a bad row is refused and the file is left untouched"""
    rainbow_settings.write(lambda raw: mutate(raw["agents"]), Path(bo.REGISTRY), check=bo.registry)   # the one locked writer


def set_style(who, color=None, label=None):
    if color is not None and not HEX.match(color):
        return {"ok": False, "line": t("panel.bad_color")}
    if label is not None:
        label = label.strip()[:30]
        if not label:
            return {"ok": False, "line": t("panel.empty_label")}
    if who == "human":
        return {"ok": False, "line": t("panel.human_fixed")}

    def m(agents):
        if who not in agents:
            raise ValueError(t("panel.not_registered"))
        if color:
            agents[who]["color"] = color
        if label:
            agents[who]["label"] = label
    try:
        write_registry(m)
    except Exception as exc:
        return {"ok": False, "line": f"✗ {exc}"[:200]}
    return {"ok": True, "line": t("panel.saved")}


def add_agent(name, label, color):
    name = (name or "").strip().lower()
    if not bo.NAME_RE.match(name) or name == "human" or name.startswith("human-"):
        return {"ok": False, "line": t("panel.bad_name")}
    if not HEX.match(color or ""):
        return {"ok": False, "line": t("panel.bad_color")}
    st = state()
    if not st["nextPort"]:
        return {"ok": False, "line": t("panel.no_port")}

    def m(agents):
        if name in agents:
            raise ValueError(t("panel.exists"))
        agents[name] = {"label": (label or name).strip()[:30] or name, "port": st["nextPort"],
                        "profile": f"~/agents/{name}-profile", "color": color}
    try:
        write_registry(m)
    except Exception as exc:
        return {"ok": False, "line": f"✗ {exc}"[:200]}
    return {"ok": True, "line": t("panel.added", port=st["nextPort"])}


def page():
    """the window's page, in the panel's language and direction (the window can switch language on its own)"""
    html = (HERE / "rainbow-panel.html").read_text(encoding="utf-8")
    return (html.replace("__LANG__", lang()).replace("__DIR__", direction())
                .replace("/*RAINBOW_TEXT*/null", json.dumps(texts(), ensure_ascii=False).replace("</", "<\\/"))).encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _ok(self):
        LAST[0] = time.time()
        host_ok = self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
        return host_ok and secrets.compare_digest(self.headers.get("X-Panel-Key") or "", KEY)

    GETS = {"/api/queue": queue, "/api/state": lambda: state(), "/api/settings": lambda: settings(), "/api/holds": lambda: holds(),
            "/api/summary": lambda: summary(), "/api/doctor": lambda: doctor()}

    def do_GET(self):
        LAST[0] = time.time()
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":   # every route: the panel's own Host
            return self._send(403, {"error": "forbidden"})
        if self.path.split("?")[0] == "/":
            return self._send(200, page(), "text/html; charset=utf-8")
        fn = self.GETS.get(self.path)
        if not fn:
            return self._send(404, {"error": "not found"})
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        try:
            return self._send(200, fn())
        except Exception as exc:
            if self.path == "/api/queue":
                return self._send(500, {"error": "queue-unavailable"})
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}"[:200]})

    def do_POST(self):
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200000)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if DEMO:                                  # the demo changes nothing, whatever is asked
            return self._send(403, {"ok": False, "error": "demo", "line": t("panel.demo_refused")})
        if not isinstance(b, dict):
            return self._send(400, {"error": "bad json"})
        if self.path == "/api/settings":          # these two have the file's own lock: a browser that is opening never delays a save
            return self._send(200, save_settings(b.get("who"), b.get("changes")))
        if self.path == "/api/settings/many":
            return self._send(200, save_many(b.get("changes"), b.get("expect")))
        with LOCK:
            if self.path == "/api/resume":
                return self._send(200, resume(b.get("who"), b.get("again")))
            if self.path == "/api/control":
                return self._send(200, control(b.get("action")))
            if self.path == "/api/act":
                return self._send(200, act(b.get("action"), b.get("who")))
            if self.path == "/api/style":
                return self._send(200, set_style(b.get("who"), b.get("color"), b.get("label")))
            if self.path == "/api/agent":
                return self._send(200, add_agent(b.get("name"), b.get("label"), b.get("color")))
        self._send(404, {"error": "not found"})


class Server(ThreadingHTTPServer):
    def server_bind(self):                        # http.server also asks DNS for this Mac's name, which can take half a minute
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def commands(*which):
    """{pid: its command line} for `ps` with these arguments; nothing when ps fails"""
    out = subprocess.run(["ps", "-ww", *which, "-o", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    return {int(r.split(None, 1)[0]): r.split(None, 1)[1] for r in out.splitlines() if len(r.split(None, 1)) == 2}


def is_window(command, run):
    """a panel window of this RAINBOW_HOME (it was given this home's "raise" file) — another home's is never touched"""
    return (command.split(None, 1)[0].rsplit("/", 1)[-1] == "osascript" and f" {HERE / 'rainbow-panel.js'} http" in command
            and f" {run / 'raise'} " in command)


def close_windows(run):
    """close this home's windows left from before: their server is gone, or is being replaced"""
    for pid in [p for p, c in commands("-ax").items() if is_window(c, run)]:
        if is_window(commands("-p", str(pid)).get(pid, "-"), run):            # asked again right before: the number may be another's by now
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass


def open_window(url, run):
    """close any window of this home left from before, then open this server's own → its process"""
    run.mkdir(parents=True, exist_ok=True)
    (run / "pid").write_text(f"{os.getpid()}\n")
    close_windows(run)
    return subprocess.Popen(["osascript", "-l", "JavaScript", str(HERE / "rainbow-panel.js"), url, t("panel.title"), str(run / "raise"),
                             str(HERE / "rainbow-panel.sh")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", metavar="FOLDER", help="open the panel's window, and live as long as it does; FOLDER is $RAINBOW_HOME/panel")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--demo", action="store_true", help="fixed generic agents; reads nothing on this Mac and changes nothing")
    a = ap.parse_args(argv)
    if a.demo and a.window:
        ap.error("--demo has no window of its own")
    global DEMO
    DEMO = a.demo
    srv = Server(("127.0.0.1", a.port), H)
    url = f"http://127.0.0.1:{a.port}/#{KEY}"
    win = open_window(url, Path(a.window)) if a.window else None
    print(json.dumps({"url": url, "title": t("panel.title")}, ensure_ascii=False), flush=True)
    if win:
        def stop(*_):
            win.terminate()
            os._exit(0)
        signal.signal(signal.SIGTERM, stop)
        threading.Thread(target=lambda: (win.wait(), os._exit(0)), daemon=True).start()
        srv.serve_forever()

    def reaper():
        while True:
            time.sleep(IDLE_LOOK_S)
            if time.time() - LAST[0] > IDLE_EXIT:
                os._exit(0)
    threading.Thread(target=reaper, daemon=True).start()
    srv.serve_forever()


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__))); __import__("rainbow_help").handle(__file__)   # --help: one shape, never acts
    sys.exit(main())
