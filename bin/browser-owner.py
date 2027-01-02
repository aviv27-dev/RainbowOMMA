#!/usr/bin/env python3
"""browser-owner — the ONE owner of every agent's Chrome on a shared Mac.

    browser-owner list | names | status AGENT | start AGENT [--by WHO] | stop AGENT --by human [--allow-reopen]
    browser-owner idle-stop AGENT --by WHO | recover AGENT [--by WHO] | front AGENT | heal | human-theme | human-paint
    browser-owner mcp-config AGENT [--tool devtools|playwright] [--format json|claude]   point a browser MCP at ITS browser

Agents are rows in browsers.json beside this file. See docs/DESIGN.md for every status word and rule.
Exit codes: 0 ok · 2 refused · 1 failure. One JSON answer, always.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I drops the script's folder; the message catalog lives beside it
import rainbow_receipts  # noqa: E402
import rainbow_presence  # noqa: E402
import rainbow_tabs  # noqa: E402
import rainbow_tabhealth  # noqa: E402
import rainbow_hold  # noqa: E402
import rainbow_keepwarm  # noqa: E402
from rainbow_i18n import direction, osa, t  # noqa: E402
import rainbow_next  # noqa: E402

HOME = Path.home()
HERE = Path(__file__).resolve().parent
REGISTRY = Path(os.environ.get("BROWSER_OWNER_REGISTRY") or HERE / "browsers.json")
SHARED = Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or str(HOME / ".rainbowomma")))   # logs, state, themes
CHROME_APP = "/Applications/Google Chrome.app"
# --remote-debugging-pipe alone makes Chrome set navigator.webdriver, and Google then refuses the person's own sign-in
# ("this browser or app may not be secure"). A port does not set it; this keeps the pipe the same.
PIPE_NOT_WEBDRIVER = "--disable-blink-features=AutomationControlled"
CHROME_ANY = re.compile(r"\.app/Contents/MacOS/(?:Google Chrome(?: Beta| Canary| Dev| for Testing)?|Chromium)(?=\s--|\s*$)")   # any flavor's main binary
CHANNELS = {"stable": "/Applications/Google Chrome.app", "beta": "/Applications/Google Chrome Beta.app",
            "dev": "/Applications/Google Chrome Dev.app", "canary": "/Applications/Google Chrome Canary.app",
            "cft": "/Applications/Google Chrome for Testing.app"}
STALE_FLAG_AFTER = 120
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 127.0.0.1 is never asked through an http_proxy
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
PORTS_BASE, PORTS_SIZE = 41000, 100    # an agent's default ports: 41000 + 100 × (CDP port − 9222) — below macOS's ephemeral 49152+
HUMAN_PORTS = [3000, 3001, 4200, 5000, 5173, 5432, 6379, 8000, 8080, 8888, 9000, 27017]   # the well-known ones stay the human's


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def expand(p):
    return str(Path(os.path.expanduser(str(p))))


PERSONAL = [HOME / "Library" / "Application Support" / n for n in
            ("Google/Chrome", "Google/Chrome Beta", "Google/Chrome Canary", "Chromium", "BraveSoftware")]


def canon(p):
    return os.path.realpath(expand(p))


def port_range(spec, cdp_port):
    """ "41000-41099" → (41000, 41099); none → the default range derived from the CDP port"""
    if not spec:
        lo = PORTS_BASE + PORTS_SIZE * (cdp_port - 9222)
        return lo, lo + PORTS_SIZE - 1
    m = re.fullmatch(r"\s*(\d{4,5})\s*-\s*(\d{4,5})\s*", str(spec))
    if not m or not 1024 <= int(m.group(1)) <= int(m.group(2)) <= 65535:
        raise ValueError(f"ports must look like 41000-41099 (1024–65535), not {spec!r}")
    return int(m.group(1)), int(m.group(2))


def human_ports(path=None):
    """the ports kept for the human: "humanPorts" at the top of browsers.json, else the usual dev-server ports"""
    try:
        got = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8")).get("humanPorts")
    except (OSError, ValueError):
        got = None
    return sorted({int(p) for p in got}) if isinstance(got, list) else list(HUMAN_PORTS)


DENIED_APPS = ["Terminal", "iTerm", "iTerm2", "System Settings", "System Preferences", "Keychain Access", "Passwords", "Activity Monitor"]


def denied_apps(agent=None, path=None):
    """the apps an agent may not drive (AppleScript, open -a, computer use): "deniedApps" at the top of browsers.json
    (default: terminals, System Settings, Keychain Access, Passwords, Activity Monitor), then the agent's own "apps":
    {"Notes": "deny", "Terminal": "allow"} on top. → lowercased names"""
    try:
        raw = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    base = raw.get("deniedApps") if isinstance(raw.get("deniedApps"), list) else DENIED_APPS
    out = {str(x).strip().lower() for x in base if str(x).strip()}
    own = ((raw.get("agents") or {}).get(agent) or {}).get("apps") if agent else None
    for app, rule in (own or {}).items() if isinstance(own, dict) else []:
        (out.add if str(rule).lower() == "deny" else out.discard)(str(app).strip().lower())
    return sorted(out)


def sensitive_sites(path=None):
    """domains an agent may open only while the human is at the Mac: "sensitiveSites" at the top of browsers.json"""
    try:
        got = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8")).get("sensitiveSites")
    except (OSError, ValueError):
        got = None
    return [str(x).strip().lower().lstrip("*.") for x in got if str(x).strip()] if isinstance(got, list) else []


def open_mode(path=None):
    """how the guardrail treats an agent's `open <url>` (it would land in the human's browser): refuse (default) · report"""
    try:
        got = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8")).get("guardOpen")
    except (OSError, ValueError):
        got = None
    return got if got in ("refuse", "report") else "refuse"


def auth_sites(path=None):
    """domains where one agent at a time signs in (auth-owner): "authSites" at the top of browsers.json — none, it's off"""
    try:
        got = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8")).get("authSites")
    except (OSError, ValueError):
        got = None
    return [str(x).strip().lower().lstrip("*.") for x in got if str(x).strip()] if isinstance(got, list) else []


def registry(path=None):
    full = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8"))
    raw = full["agents"]
    keep_all = rainbow_tabs.keep_rules(full.get("keepTabs"))      # tabs that must stay in every agent's browser
    out, ports, profiles, states, ranges = {}, {}, {}, {}, {}
    for name, r in raw.items():
        if not NAME_RE.match(name) or name == "human" or name.startswith("human-"):
            raise ValueError(f"bad agent name: {name!r}")                  # human-* is the human's (their theme folder too)
        miss = [k for k in ("label", "port", "profile", "color") if not r.get(k)]
        if miss:
            raise ValueError(f"{name}: missing {', '.join(miss)}")
        if not isinstance(r["label"], str) or len(r["label"]) > 40 or re.search(r"[\x00-\x1f\x7f|\\\"]", r["label"]):
            raise ValueError(f"{name}: a label is up to 40 characters, without control characters, |, \\ or \"")
        port = int(r["port"])
        if not 9222 <= port <= 9299:
            raise ValueError(f"{name}: port {port} outside 9222–9299")
        if port in ports:
            raise ValueError(f"{name}: port {port} already belongs to {ports[port]}")
        ports[port] = name
        if not re.match(r"^#[0-9A-Fa-f]{6}$", r.get("color", "")):
            raise ValueError(f"{name}: color must be #RRGGBB")
        a = dict(r, name=name, port=port, profile=canon(r["profile"]))
        if " " in a["profile"]:
            raise ValueError(f"{name}: profile path must not contain spaces (process matching splits on them)")
        if any(a["profile"] == os.path.realpath(str(pp)) or a["profile"].startswith(os.path.realpath(str(pp)) + os.sep) for pp in PERSONAL):
            raise ValueError(f"{name}: {a['profile']} is a personal Chrome profile — never an agent's")
        if a["profile"] in profiles:
            raise ValueError(f"{name}: profile already belongs to {profiles[a['profile']]}")
        profiles[a["profile"]] = name
        a["state"] = canon(r.get("state") or SHARED / "browsers" / f"{name}.json")
        if a["state"] in states:
            raise ValueError(f"{name}: state file already belongs to {states[a['state']]}")
        states[a["state"]] = name
        a["log"] = expand(r.get("log") or SHARED / "logs" / "browser-owner.log")
        a["lock"] = str(Path(a["state"]).with_suffix(".lock"))
        ch = str(r.get("chrome") or "stable").strip()
        app = CHANNELS.get(ch.lower()) or (expand(ch) if ch.endswith(".app") else None)
        if not app:
            raise ValueError(f"{name}: chrome must be stable, beta, dev, canary, cft or a path to a Chrome .app, not {ch!r}")
        a["chrome_app"] = app.rstrip("/")
        if r.get("launcher"):
            a["launcher"] = expand(r["launcher"])
        if r.get("managedBy"):
            a["managedBy"] = expand(r["managedBy"])
        idle = r.get("idleMinutes", DEFAULT_IDLE_MINUTES)          # #91: on by default; 0 = this browser stays up
        try:
            idle = int(idle) if idle is not None else 0
        except (TypeError, ValueError):
            raise ValueError(f"{name}: idleMinutes must be a number of minutes (0 keeps it up)") from None
        if idle < 0:
            raise ValueError(f"{name}: idleMinutes can't be negative (0 keeps it up)")
        if idle:
            a["idleMinutes"] = idle
        stay = r.get("stayUp")                                     # off by default: the browser closes when the session ends
        if stay not in (None, False, ""):
            u = urlsplit(str(stay).strip())
            if u.scheme not in ("http", "https") or not u.hostname:
                raise ValueError(f"{name}: stayUp is the address of the tab its browser stays on (https://…), not {stay!r}")
            a["stayUp"] = {"url": str(stay).strip(), "host": u.hostname.lower()}
            a.pop("idleMinutes", None)                              # it stays up: never idle-stopped
        lo, hi = port_range(r.get("ports"), port)
        for other, (olo, ohi) in ranges.items():
            if lo <= ohi and olo <= hi:
                raise ValueError(f"{name}: ports {lo}-{hi} overlap {other}'s {olo}-{ohi}")
        ranges[name] = (lo, hi)
        a["ports"] = (lo, hi)
        a["cdp"] = str(r.get("cdp") or "port").strip().lower()
        if a["cdp"] not in ("port", "pipe"):
            raise ValueError(f"{name}: cdp must be port or pipe, not {a['cdp']!r}")
        try:
            a["onResume"] = rainbow_hold.valid_command(r.get("onResume"))      # what tells the agent its person pressed Continue
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from None
        rel = r.get("releaseAfterMinutes")                         # a hold a click made ends by itself after so long; off until set
        if rel is not None and (isinstance(rel, bool) or not isinstance(rel, int) or not 0 <= rel <= 1440):
            raise ValueError(f"{name}: releaseAfterMinutes is a whole number of minutes, up to 1440 (0: wait for Continue)")
        a["releaseAfterMinutes"] = rel or None
        if not isinstance(r.get("resumeOnMinimize", False), bool):  # … or when the person minimizes the browser; off until set
            raise ValueError(f"{name}: resumeOnMinimize is true or false")
        a["resumeOnMinimize"] = r.get("resumeOnMinimize", False)
        if a["cdp"] == "pipe" and a.get("launcher"):
            raise ValueError(f"{name}: cdp pipe starts Chrome itself — it can't go with a launcher")
        pd = r.get("profileDirectory")                             # which profile inside its user-data-dir, when it has several
        if pd is not None and (not isinstance(pd, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}", pd) or ".." in pd or pd != pd.strip()):
            raise ValueError(f"{name}: profileDirectory is the plain name of a folder in its profile, like Default or Profile 1")
        a["keepWarm"] = rainbow_keepwarm.rules(r.get("keepWarm"), f"{name}: keepWarm")          # its sites, while it waits for its person
        a["restoreTabs"] = str(r.get("restoreTabs") or ("lastJob" if a.get("stayUp") else "none")).strip()   # a browser that
        # closes with every session opens fresh: last session's abandoned tabs never come back in front
        if a["restoreTabs"] not in RESTORE:
            raise ValueError(f"{name}: restoreTabs must be one of {', '.join(RESTORE)}, not {a['restoreTabs']!r}")
        try:
            a["maxTabs"] = int(rainbow_tabs.MAX_TABS if r.get("maxTabs") is None else r["maxTabs"])
        except (TypeError, ValueError):
            raise ValueError(f"{name}: maxTabs must be a number of tabs") from None
        if not 1 <= a["maxTabs"] <= 100:
            raise ValueError(f"{name}: maxTabs must be between 1 and 100")
        a["keepTabs"] = keep_all + rainbow_tabs.keep_rules(r.get("keepTabs"), f"{name}: keepTabs") \
            + ([{"match": a["stayUp"]["host"], "keep": 1, "why": STAY_WHY}] if a.get("stayUp") else [])
        a["tcp_re"] = re.compile(rf"(?:^|\s)--remote-debugging-port={port}(?:\s|$)")
        a["port_re"] = re.compile(r"(?:^|\s)--remote-debugging-pipe(?:\s|$)") if a["cdp"] == "pipe" else a["tcp_re"]
        a["dir_re"] = re.compile(r"(?:^|\s)--user-data-dir=" + re.escape(a["profile"]) + r"(?:\s|$)")
        out[name] = a
    return out


def log(a, msg):
    try:
        p = Path(a["log"])
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)     # never through a planted link
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {a['name']}: {' '.join(str(msg).split())}\n")
    except OSError:
        pass


def open_lock(path):
    """the agent's lock file, never opened through a symlink (that would truncate whatever it points to)"""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return os.fdopen(os.open(str(path), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+")


PROFILE_TOP = ("Default", "Local State", "First Run")


CHROME_MARKERS = ("RunningChromeVersion", "SingletonLock", "SingletonCookie")   # Chrome's own links, to a bare name (no "/")
CHROME_SOCKET = re.compile(r"^(?:/private)?/var/folders/[^/]+/[^/]+/T/com\.google\.Chrome\.[^/]+/SingletonSocket$")


def chrome_marker(e):
    """one of the links Chrome itself keeps at the top of a profile — a version or lock marker to a bare name, or its
    socket in Chrome's own temp folder (left behind when the browser was stopped). Anything else is not."""
    try:
        target = os.readlink(str(e))
    except OSError:
        return False
    if e.name in CHROME_MARKERS:
        return "/" not in target
    return e.name == "SingletonSocket" and bool(CHROME_SOCKET.match(target))


def profile_unsafe(a):
    """a link inside the agent's profile could lead its Chrome — or paint() — into another profile (the human's) → the reason, or None"""
    prof = Path(a["profile"])
    if not prof.exists():
        return None
    if prof.is_symlink():
        return f"{prof} is a symlink"
    real = os.path.realpath(str(prof))
    try:
        entries = list(prof.iterdir())
    except OSError as exc:
        return f"{prof}: {exc}"
    for e in [*entries, *[prof_dir(a) / x for x in ("Preferences", "Secure Preferences", "Cookies")]]:
        if e.parent == prof and e.is_symlink() and chrome_marker(e):
            continue                                  # Chrome's own marker (#82) — refusing it would refuse every start
        if e.is_symlink() or (e.exists() and not os.path.realpath(str(e)).startswith(real + os.sep)):
            return f"{e} is a link out of the agent's profile"
    return None


LEGACY_OFF = re.compile(r"^offBy[A-Z]\w*$")


def load(a):
    try:
        st = json.loads(Path(a["state"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(st, dict):
        return {}
    if "offByHuman" not in st and any(LEGACY_OFF.match(k) and k != "offByHuman" and v for k, v in st.items()):
        st["offByHuman"] = True          # a pre-release install named its stop flag after the person: stopped stays stopped
    return st


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(a, st):
    atomic_write(a["state"], json.dumps(st, ensure_ascii=False, indent=1))


def healthy(a, timeout=2.0):
    if a.get("cdp") == "pipe":                    # no port: the broker's socket answers for it
        try:
            with cdp_for(a, timeout) as c:
                c.call("Browser.getVersion")
            return True
        except Exception:
            return False
    try:
        with LOCAL.open(f"http://127.0.0.1:{a['port']}/json/version", timeout=timeout) as r:
            json.loads(r.read())
        return True
    except Exception:
        return False


def version_key(v):
    """'142.0.7444.60' → (142, 0, 7444, 60); anything unreadable → ()"""
    try:
        return tuple(int(x) for x in str(v).strip().split("."))
    except (TypeError, ValueError):
        return ()


def running_version(a, timeout=2.0):
    """the Chrome version the agent's browser runs now (its own CDP: Browser.getVersion), or None"""
    try:
        with cdp_for(a, timeout) as c:
            product = str(c.call("Browser.getVersion").get("product") or "")
    except Exception:
        return None
    return product.split("/", 1)[1] if "/" in product else None


_INSTALLED = {}


def installed_version(a):
    """the version of the Chrome app the agent's browser runs from, as it is on disk now (Chrome's own updater replaces
    the app while it runs; the running browser keeps the old version until it restarts) — cached by the plist's mtime"""
    plist = Path(a.get("chrome_app") or CHROME_APP) / "Contents" / "Info.plist"
    try:
        stamp = plist.stat().st_mtime
    except OSError:
        return None
    hit = _INSTALLED.get(str(plist))
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        out = subprocess.run(["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleShortVersionString", str(plist)],
                             capture_output=True, text=True, timeout=5).stdout.strip() or None
    except Exception:
        out = None
    _INSTALLED[str(plist)] = (stamp, out)
    return out


def update_pending(running, installed):
    """the running browser is older than the app on disk: a restart brings it up to date"""
    r, i = version_key(running), version_key(installed)
    return bool(r and i and r < i)


def processes():
    if os.environ.get("RAINBOW_TEST_PS"):        # tests: a file in ps's shape instead of this Mac's process table
        out = Path(os.environ["RAINBOW_TEST_PS"]).read_text()
    else:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) == 3:
            try:
                rows.append((int(parts[0]), int(parts[1]), parts[2]))
            except ValueError:
                pass
    return rows


def is_root(a, cmd):
    return bool(CHROME_ANY.search(cmd)) and " --type=" not in cmd and bool(a["port_re"].search(cmd)) and bool(a["dir_re"].search(cmd))


def profile_users(a, rows):
    return [pid for pid, _, cmd in rows if CHROME_ANY.search(cmd) and " --type=" not in cmd and a["dir_re"].search(cmd) and not a["port_re"].search(cmd)]


CDP_PORT = re.compile(r"(?:^|\s)--remote-debugging-port=(\d+)(?:\s|$)")
CDP_PIPE = re.compile(r"(?:^|\s)--remote-debugging-pipe(?:\s|$)")


def old_mode(a, rows, st=None):
    """this agent's own browser, still open the way its row said before: on a port after a move to pipe (or back), or on
    another port. The agent's profile alone doesn't make it ours — something of ours must be on it too: the window name
    browser-owner gives (all of it), the port its last start that worked opened Chrome on, or this agent's broker above it.
    Anything else on the profile may be someone else's and is never closed. The row's own port proves nothing: in pipe
    mode it is the broker's"""
    cmds = {pid: cmd for pid, _, cmd in rows}
    parent = {pid: ppid for pid, ppid, _ in rows}
    ours = (load(a) if st is None else st).get("startedOnPort")
    name = re.compile(r"\s--window-name=" + re.escape(f"{a['label']}-CDP") + r"(?=\s+--|\s*$)")   # ps has no quotes: up to the next flag
    broker = re.compile(r"/cdp-broker\.py\s+" + re.escape(a["name"]) + r"(?:\s|$)")
    out = []
    for pid in profile_users(a, rows):
        port = CDP_PORT.search(cmds[pid])
        if port and (int(port[1]) == ours or name.search(cmds[pid])):
            out.append(pid)
        elif CDP_PIPE.search(cmds[pid]) and broker.search(cmds.get(parent[pid], "")):
            out.append(pid)
    return out


def listener(a):
    """who LISTENS on the agent's port (lsof) — named when the port answers and it is not the agent's browser"""
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{a['port']}", "-sTCP:LISTEN", "-Fpc"], capture_output=True, text=True, timeout=5).stdout
        pid = next((l[1:] for l in out.splitlines() if l.startswith("p")), "")
        cmd = next((l[1:] for l in out.splitlines() if l.startswith("c")), "")
        return f"{cmd} (pid {pid})" if pid else ""
    except Exception:
        return ""


def foreign_roots(a, rows):
    """Chromes on this agent's port with ANOTHER profile — someone launched a browser outside the owner"""
    return [pid for pid, _, cmd in rows if CHROME_ANY.search(cmd) and " --type=" not in cmd and a["tcp_re"].search(cmd) and not a["dir_re"].search(cmd)]


def tree_of(a, rows):
    roots = [pid for pid, _, cmd in rows if is_root(a, cmd)]
    return roots, descendants(roots, rows)


def descendants(roots, rows):
    """these processes and everything under them"""
    tree = set(roots)
    changed = True
    while changed:
        changed = False
        for pid, ppid, _ in rows:
            if ppid in tree and pid not in tree:
                tree.add(pid)
                changed = True
    return tree


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


KILL_GRACE = 8.0


def same_now(tree, rows):
    """the processes of the tree that are still what they were in rows: a number whose command line changed, or that is
    gone, is not one of them any more (macOS gives numbers out again)"""
    was = {pid: cmd for pid, _, cmd in rows}
    return [pid for pid, _, cmd in processes() if pid in tree and was.get(pid) == cmd]


def terminate_tree(tree, rows, grace=None):
    """TERM, and KILL for what is left → the ones that needed KILL. rows: the process table the tree was read from; who
    each one is gets asked again right before either signal"""
    tree = same_now(tree, rows)
    for pid in sorted(tree, reverse=True):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.time() + (KILL_GRACE if grace is None else grace)
    while time.time() < deadline and any(alive(p) for p in tree):
        time.sleep(0.25)
    left = same_now(tree, rows) if any(alive(p) for p in tree) else []
    for pid in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return left


def really_down(a, probes=3, timeout=10.0, spread=30.0):
    for i in range(probes):
        if healthy(a, timeout=timeout):
            return False
        if i < probes - 1:
            time.sleep(spread / (probes - 1))
    return True


def prof_dir(a):
    """the Chrome profile the agent's browser opens: "profileDirectory" in its row, Chrome's own "Default" without it"""
    return Path(a["profile"]) / (a.get("profileDirectory") or "Default")


def profile_flag(a):
    return [f"--profile-directory={a['profileDirectory']}"] if a.get("profileDirectory") else []


def last_exit_type(a):
    try:
        return (json.loads((prof_dir(a) / "Preferences").read_text(encoding="utf-8")).get("profile") or {}).get("exit_type")
    except (OSError, ValueError):
        return None


CLEAN_QUIT_HOLD = 2 * 3600


def boot_time():
    try:
        out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True, text=True, timeout=5).stdout
        return float(re.search(r"sec = (\d+)", out).group(1))
    except Exception:
        return None


def quit_by_person(a, now=None, st=None):
    now = now or time.time()
    if last_exit_type(a) != "Normal":
        return False
    try:
        m = (prof_dir(a) / "Preferences").stat().st_mtime
    except OSError:
        return False
    b = boot_time()
    if b is None or m < b or now - m > CLEAN_QUIT_HOLD:
        return False
    # a close the OWNER made (stop / idle-stop / a theme install) also leaves "Normal" — that is not a person's ⌘Q
    st = st or load(a)
    for rec in (st.get("lastStop"), st.get("lastThemeInstall")):
        try:
            stopped = time.mktime(time.strptime(str((rec or {}).get("at", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        if -5 <= m - stopped <= 180:
            return False
    return True


def chrome_color(hex_rgb):
    """#RRGGBB → the signed 32-bit ARGB integer Chrome stores (opaque)"""
    v = 0xFF000000 | int(hex_rgb[1:], 16)
    return v - (1 << 32) if v >= (1 << 31) else v


def display_name(a):
    return t("bo.display_name", label=a["label"])


def paint(a, themed=False):
    """Write the profile's name and color into Chrome's own files — ONLY while the browser is down (Chrome rewrites them on exit).
    Merges into what is there; a file Chrome left unreadable is left alone (never replaced with a blank one).
    → list of the files changed"""
    prof = Path(a["profile"])
    color, name, changed = chrome_color(a["color"]), display_name(a), []

    def merge(path, fn):
        path = Path(path)
        st0 = None
        if path.exists():
            try:
                st0 = path.stat()
                d = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return
        else:
            d = {}
        before = json.dumps(d, sort_keys=True)
        fn(d)
        if json.dumps(d, sort_keys=True) != before:
            atomic_write(path, json.dumps(d, ensure_ascii=False))
            if st0:
                os.utime(path, (st0.st_atime, st0.st_mtime))
            changed.append(str(path))

    def prefs(d):
        d.setdefault("profile", {})["name"] = name
        if themed:
            return                 # the installed theme paints the frame — the profile color must not replace it
        th = d.setdefault("browser", {}).setdefault("theme", {})
        th.update({"user_color": color, "user_color2": color, "color_variant": 1, "color_variant2": 1, "is_grayscale": False})
        d.setdefault("extensions", {}).setdefault("theme", {})["id"] = "user_color_theme_id"
        av = d.get("account_values", {}).get("browser", {}).get("theme")
        if isinstance(av, dict):
            av.update({"user_color": color, "user_color2": color})

    def local_state(d):
        ic = d.setdefault("profile", {}).setdefault("info_cache", {}).setdefault(prof_dir(a).name, {})
        ic.update({"name": name, "is_using_default_name": False, "profile_highlight_color": color,
                   "default_avatar_fill_color": color, "default_avatar_stroke_color": color})

    merge(prof_dir(a) / "Preferences", prefs)
    merge(prof / "Local State", local_state)
    return changed



HUMAN_DIR = HOME / "Library" / "Application Support" / "Google" / "Chrome"


def bookmarks_mode(path=None):
    """browsers.json "bookmarks" (top level): "all" — every agent browser gets the human's bookmarks, the bar included, at
    each start; "none" (the default) — they are left alone"""
    try:
        got = json.loads(Path(path or REGISTRY).read_text(encoding="utf-8")).get("bookmarks")
    except (OSError, ValueError, AttributeError):
        got = None
    return "all" if got == "all" else "none"


def human_bookmarks_file(human_dir=HUMAN_DIR):
    """the Bookmarks file of the human's own Chrome profile (the one Local State says was used last)"""
    try:
        last = json.loads((Path(human_dir) / "Local State").read_text(encoding="utf-8")).get("profile", {}).get("last_used") or "Default"
    except (OSError, ValueError):
        last = "Default"
    return Path(human_dir) / last / "Bookmarks"


def human_bookmark_roots(human_dir=HUMAN_DIR):
    """the human's bookmark roots {bookmark_bar, other, synced}. A Chrome signed in to Google keeps the account's bookmarks
    in AccountBookmarks (same shape), beside Bookmarks — or instead of it. Both are read: per root, the local ones first,
    then the account's not already there (by guid). Raises ValueError when neither is readable."""
    folder = human_bookmarks_file(human_dir).parent
    got = []
    for name in ("Bookmarks", "AccountBookmarks"):
        try:
            roots = json.loads((folder / name).read_text(encoding="utf-8"))["roots"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(roots, dict) and isinstance(roots.get("bookmark_bar"), dict) and isinstance(roots.get("other"), dict):
            got.append(roots)                    # a file with no bar and no "other" is not a bookmarks file: never a reason to wipe
    if not got:
        raise ValueError(f"neither Bookmarks nor AccountBookmarks in {folder.name} has a bookmarks bar")

    def merge(a, b):
        """b's children into a's (a copy): a folder in both is merged the same way, by guid — nothing of either is lost"""
        out_ = dict(a, children=[dict(c) for c in a.get("children") or []])
        by_guid = {c.get("guid"): c for c in out_["children"] if c.get("guid")}
        for c in b.get("children") or []:
            mine_ = by_guid.get(c.get("guid")) if c.get("guid") else None
            if mine_ is None:
                out_["children"].append(c)
            elif mine_.get("type") == "folder" and c.get("type") == "folder":
                out_["children"][out_["children"].index(mine_)] = merge(mine_, c)
        return out_

    out = {}
    for key in ("bookmark_bar", "other", "synced"):
        base = None
        for roots in got:
            r = roots.get(key)
            if isinstance(r, dict):
                base = merge(r, {}) if base is None else merge(base, r)
        if base is not None:
            out[key] = base
    return out


def sync_bookmarks(a, st, human_dir=HUMAN_DIR):
    """the human's bookmarks (Bookmarks, and a signed-in Chrome's AccountBookmarks) into the agent's browser — ONLY while it is down (Chrome rewrites the file on exit). One-way:
    the bar, "other" and "mobile" become exactly the human's (one they deleted is gone here too); what the agent bookmarked
    itself is kept, in one folder of its own under "other". Never the other way. The bookmarks bar is shown.
    → {"status": synced|unchanged|skipped, ...}; st keeps which ids came from the human (bookmarksFromHuman)"""
    try:
        roots_h = human_bookmark_roots(human_dir)
    except ValueError as exc:
        return {"status": "skipped", "why": f"the human's bookmarks are not readable: {exc}"}
    dst = prof_dir(a) / "Bookmarks"
    try:
        mine = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else {"roots": {}}
    except (OSError, ValueError):
        return {"status": "skipped", "why": "the agent's own bookmarks file is not readable — left alone"}
    came = set(st.get("bookmarksFromHuman") or [])
    own_name = t("bo.own_bookmarks", label=a["label"])

    def walk(node):
        yield node
        for ch in node.get("children") or []:
            yield from walk(ch)

    human_guids = {n.get("guid") for r in roots_h.values() if isinstance(r, dict) for n in walk(r)}
    own, own_folder = [], None                           # what the agent saved itself: not from the human, now or before —

    def collect(node):                                   # anywhere in the tree, also inside a folder that came from the human
        for ch in node.get("children") or []:
            if ch.get("guid") in came or ch.get("guid") in human_guids:
                if ch.get("type") == "folder":
                    collect(ch)
            else:
                own.append(ch)                           # an agent's own folder goes whole, with what is in it

    for key, root in (mine.get("roots") or {}).items():
        if not isinstance(root, dict):
            continue
        for ch in list(root.get("children") or []):
            if ch.get("type") == "folder" and ch.get("name") == own_name and key == "other":
                own_folder = ch
                own += ch.get("children") or []
        collect({"children": [c for c in root.get("children") or [] if c is not own_folder]})
    out = {"version": 1, "roots": {}}
    next_id = [1]

    def copy(node):
        n = {k: v for k, v in node.items() if k not in ("id", "children", "meta_info", "sync_transaction_version")}
        n["id"] = str(next_id[0]); next_id[0] += 1
        if node.get("type") == "folder":
            n["children"] = [copy(ch) for ch in node.get("children") or []]
        return n

    for key in ("bookmark_bar", "other", "synced"):
        root = roots_h.get(key) if isinstance(roots_h.get(key), dict) else {"name": key, "type": "folder", "children": []}
        out["roots"][key] = copy(root)
    if own:
        folder = {"type": "folder", "name": own_name, "guid": (own_folder or {}).get("guid") or str(__import__("uuid").uuid4()),
                  "date_added": (own_folder or {}).get("date_added") or "0", "children": own}
        out["roots"]["other"]["children"].append(copy(folder))
    before = json.dumps({k: v for k, v in mine.items() if k != "checksum"}, sort_keys=True)
    after = json.dumps(out, sort_keys=True)
    st["bookmarksFromHuman"] = sorted(g for g in human_guids if g)
    changed = []
    if before != after:
        dst.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(dst, json.dumps(out, ensure_ascii=False, indent=1))   # no checksum: Chrome computes its own
        changed.append(str(dst))
    pf = prof_dir(a) / "Preferences"
    try:
        prefs = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
        if not prefs.get("bookmark_bar", {}).get("show_on_all_tabs"):
            prefs.setdefault("bookmark_bar", {})["show_on_all_tabs"] = True
            atomic_write(pf, json.dumps(prefs, ensure_ascii=False))
            changed.append(str(pf))
    except (OSError, ValueError):
        pass
    count = sum(1 for r in out["roots"].values() for n in walk(r) if n.get("type") == "url")
    return {"status": "synced" if changed else "unchanged", "bookmarks": count, "own": len(own)}


def human_conf():
    """$RAINBOW_HOME/human.json {"label", "color"} → dict ({} when missing or unreadable)"""
    try:
        d = json.loads((SHARED / "human.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def human_running(rows, data_dir=HUMAN_DIR):
    """the human's own Chrome is up: the Chrome executable (not a helper) on the default profile — no --user-data-dir, or this one"""
    dd = str(data_dir)
    for _, _, cmd in rows:
        if not CHROME_ANY.search(cmd) or " --type=" in cmd or "--remote-debugging" in cmd or "--headless" in cmd:
            continue
        m = re.search(r"--user-data-dir=(.+?)(?= --|$)", cmd)
        if not m or os.path.expanduser(m.group(1).strip().strip('"')) == dd:
            return True
    return False


def human_paint(data_dir=HUMAN_DIR, color=None, rows=None):
    """the color from human.json on the human's own Chrome (it was never painted: only the Dock circle took it) —
    frame and avatar — the same keys paint() writes for an agent, and ONLY while that Chrome is down (it rewrites them on exit).
    The name is left alone. A Chrome Web Store theme the human installed wins: then nothing is written. The first write keeps a
    copy of both files ($RAINBOW_HOME/backup/human-chrome/). → {"status": painted|unchanged|skipped|refused, ...}"""
    color = color or human_conf().get("color")
    if not color or not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(color)):
        return {"status": "skipped", "why": "no color in " + str(SHARED / "human.json")}
    if human_running(processes() if rows is None else rows, data_dir):
        return {"status": "refused", "why": "your Chrome is open: it is painted the next time it starts (quit it with ⌘Q, then open it from the icon)"}
    data_dir = Path(data_dir)
    try:
        last = json.loads((data_dir / "Local State").read_text(encoding="utf-8")).get("profile", {}).get("last_used") or "Default"
    except (OSError, ValueError):
        last = "Default"
    prefs_f, ls_f = data_dir / last / "Preferences", data_dir / "Local State"
    try:
        prefs = json.loads(prefs_f.read_text(encoding="utf-8"))
        ls = json.loads(ls_f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "skipped", "why": f"Chrome's files are not readable: {type(exc).__name__}"}
    theme_id = (prefs.get("extensions", {}).get("theme") or {}).get("id") or ""
    if theme_id not in ("", "user_color_theme_id", "autogenerated_theme_id"):
        return {"status": "skipped", "why": "a Chrome theme is installed: it keeps the frame color"}
    info = (ls.get("profile", {}).get("info_cache", {}).get(last) or {})
    if info.get("gaia_id") or info.get("user_name"):    # signed in to Google: Chrome Sync puts the account's theme back at start
        return {"status": "skipped", "signedIn": True,
                "why": "your Chrome is signed in to Google, and its account theme replaces a color written here — choose the "
                       "color once in Chrome itself (⋮ → Customize Chrome); it is saved with your account and stays"}
    c, changed = chrome_color(color), []
    bak = SHARED / "backup" / "human-chrome"
    if not bak.exists():
        bak.mkdir(parents=True, exist_ok=True)
        for f in (prefs_f, ls_f):
            shutil.copy2(f, bak / f.name)
    for path, d, fn in ((prefs_f, prefs, "prefs"), (ls_f, ls, "ls")):
        before = json.dumps(d, sort_keys=True)
        if fn == "prefs":
            d.setdefault("browser", {}).setdefault("theme", {}).update(
                {"user_color": c, "user_color2": c, "color_variant": 1, "color_variant2": 1, "is_grayscale": False})
            d.setdefault("extensions", {}).setdefault("theme", {})["id"] = "user_color_theme_id"
            av = d.get("account_values", {}).get("browser", {}).get("theme")
            if isinstance(av, dict):
                av.update({"user_color": c, "user_color2": c})
        else:
            d.setdefault("profile", {}).setdefault("info_cache", {}).setdefault(last, {}).update(
                {"profile_highlight_color": c, "default_avatar_fill_color": c, "default_avatar_stroke_color": c})
        if json.dumps(d, sort_keys=True) != before:
            st0 = path.stat()
            atomic_write(path, json.dumps(d, ensure_ascii=False))
            os.utime(path, (st0.st_atime, st0.st_mtime))
            changed.append(str(path))
    return {"status": "painted" if changed else "unchanged", "color": color, "profile": last, "files": changed}

THEMES = SHARED / "themes"
THEME_VERSION = "2"            # bump to rebuild every agent's theme (2: the name only on the free left part of the frame)
FRAME_JS = HERE / "theme-frame.js"


def rgb(hex_rgb):
    v = int(hex_rgb[1:], 16)
    return [(v >> 16) & 255, (v >> 8) & 255, v & 255]


def theme_key(a):
    # an RTL theme keeps the key it always had; an LTR one (the name on the other side of the frame) gets its own
    return f"{THEME_VERSION}:{a['color'].upper()}:{a['label']}" + ("" if direction() == "rtl" else ":ltr2")   # ltr2: the English frame text changed


def build_theme(a, text=None, title=None):
    base = rgb(a["color"])
    light = (0.299 * base[0] + 0.587 * base[1] + 0.114 * base[2]) / 255 > 0.65
    frame = base if light else [int(c * 0.82) for c in base]
    inactive = [int(c * 0.9) for c in base] if light else [int(c * 0.7) for c in base]
    tint = [int(c + (255 - c) * 0.78) for c in base]
    ink = [int(c * 0.35) for c in base]
    d = THEMES / a["name"]
    if d.is_symlink() or d.is_file():
        d.unlink()
    elif d.exists():
        shutil.rmtree(d)                  # Chrome reads this folder at every start: nothing but what is built here may be in it
    d.mkdir(parents=True, exist_ok=True)
    manifest = {"manifest_version": 3, "name": title or t("bo.theme_title", label=a["label"]), "version": f"{THEME_VERSION}.{int(time.time()) % 100000}",
                "description": "browser-owner — the agent's browser theme (RainbowOMMA)",
                "theme": {"images": {}, "colors": {
                    "frame": frame, "frame_inactive": inactive, "frame_incognito": frame, "toolbar": tint,
                    "tab_text": ink, "tab_background_text": ink if light else [255, 255, 255],
                    "tab_background_text_inactive": ink if light else [235, 235, 235],
                    "bookmark_text": ink, "toolbar_button_icon": ink, "omnibox_background": [255, 255, 255], "omnibox_text": [20, 20, 20],
                    "ntp_background": tint, "ntp_text": ink}}}
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", str(FRAME_JS), str(d / "frame.png"), text or t("bo.frame_text", label=a["label"]),
                            *map(str, frame), "dark" if light else "light", direction()],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and (d / "frame.png").exists():
            manifest["theme"]["images"] = {"theme_frame": "frame.png", "theme_frame_inactive": "frame.png"}
    except Exception:
        pass                       # a theme without the written name is still a solid color
    atomic_write(d / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    return d


# "Cached Theme.pak" is Chrome's own: it compiles the theme into it on install and paints the frame from it at every later
# start (the unpacked extension itself does not outlive the session that loaded it). Rebuilding the folder because of
# that file threw the frame away at the agent's second start.
THEME_FILES = {"manifest.json", "frame.png", "Cached Theme.pak"}
THEME_KEYS = {"manifest_version", "name", "version", "description", "theme"}


def theme_clean(name):
    """the theme folder holds only what build_theme writes (no script, no extra key Chrome would run)"""
    d = THEMES / name
    try:
        if d.is_symlink() or {x.name for x in d.iterdir()} - THEME_FILES or any(x.is_symlink() for x in d.iterdir()):
            return False
        return set(json.loads((d / "manifest.json").read_text(encoding="utf-8"))) <= THEME_KEYS
    except (OSError, ValueError):
        return not d.exists()


def theme_saved(a):
    """the theme extension Chrome has recorded as the profile's theme (a real extension id, not the built-in user color)"""
    try:
        d = json.loads((prof_dir(a) / "Preferences").read_text(encoding="utf-8"))
        tid = (d.get("extensions", {}).get("theme") or {}).get("id") or ""
        return tid if re.fullmatch(r"[a-p]{32}", tid) else ""
    except (OSError, ValueError):
        return ""


def install_theme(a, folder, timeout=25.0):
    """Chrome with NO window on the agent's profile, a DevTools pipe, Extensions.loadUnpacked → the theme's id, then that instance
    (our own child, nothing else) is closed. → (ok, id_or_reason)"""
    raw = os.pipe() + os.pipe()
    r1, w1, r2, w2 = [os.dup(x) for x in raw]    # above 3/4, so the dup2 below cannot clobber them
    for x in raw:
        os.close(x)                              # else our copy of Chrome's write end is never closed: no EOF if it dies

    def child():
        os.dup2(r1, 3); os.dup2(w2, 4); os.setsid()
    app = Path(a.get("chrome_app") or CHROME_APP)
    chrome = str(app / "Contents" / "MacOS" / app.name[:-4])
    p = subprocess.Popen([chrome, f"--user-data-dir={a['profile']}", *profile_flag(a), "--remote-debugging-pipe", "--enable-unsafe-extension-debugging",
                          PIPE_NOT_WEBDRIVER,
                          "--no-startup-window", "--no-first-run", "--no-default-browser-check"],
                         preexec_fn=child, close_fds=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(r1); os.close(w2)
    ans = b""
    try:
        os.write(w1, (json.dumps({"id": 1, "method": "Extensions.loadUnpacked", "params": {"path": str(folder)}}) + "\0").encode())
        import select
        t0 = time.time()
        while time.time() - t0 < timeout and b"\0" not in ans:
            rd, _, _ = select.select([r2], [], [], 1.0)
            if rd:
                chunk = os.read(r2, 65536)
                if not chunk:
                    break
                ans += chunk
        if b'"result"' in ans:
            t1 = time.time()
            while time.time() - t1 < 10 and not theme_saved(a):
                time.sleep(0.5)
            time.sleep(1.0)
    except OSError as exc:
        ans = json.dumps({"error": {"message": str(exc)}}).encode()
    finally:
        for fd in (w1, r2):
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            p.terminate(); p.wait(timeout=15)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    try:
        msg = json.loads(ans.split(b"\0")[0].decode() or "{}")
    except ValueError:
        msg = {}
    if msg.get("result", {}).get("id"):
        if theme_saved(a) != msg["result"]["id"]:
            return False, "Chrome loaded the theme but did not save it in the profile"
        return True, msg["result"]["id"]
    return False, (msg.get("error") or {}).get("message") or "no answer from Chrome"


def ensure_theme(a, st):
    """install (or rebuild) the agent's theme when it is missing or its color/name changed — only while its browser is down.
    A failure is recorded and the start goes on with the profile color (never blocks the agent)."""
    if st.get("theme") == theme_key(a) and theme_saved(a):
        if not theme_clean(a["name"]):
            build_theme(a)           # something was added to its folder: Chrome would load it at the next start
            log(a, "theme folder had foreign files — rebuilt")
        return "kept"                # only while the profile really carries it: signing in to Google lets Chrome Sync replace it
    try:
        ok, res = install_theme(a, build_theme(a))
    except Exception as exc:
        ok, res = False, f"{type(exc).__name__}: {exc}"[:160]
    st["lastThemeInstall"] = {"at": now_iso()}      # its windowless Chrome quit cleanly too — never a person's ⌘Q (lastStop stays the real one)
    if ok:
        st.update({"theme": theme_key(a), "themeId": res, "themeAt": now_iso()})
        st.pop("themeError", None)
        log(a, f"theme installed ({a['color']})")
        return "installed"
    st["themeError"] = str(res)[:200]
    log(a, f"theme NOT installed: {res}")
    return "failed"


RESTORE = ("lastJob", "all", "none")
DEFAULT_IDLE_MINUTES = 60   # an agent browser nobody works in for this long is stopped (#91); "idleMinutes": 0 keeps it up   # restoreTabs: none (default: a fresh window) · lastJob (default with stayUp) · all


def restore_flags(a):
    """--restore-last-session unless the agent's row says restoreTabs "none" (then it opens on a fresh window)"""
    return [] if a.get("restoreTabs") == "none" else ["--restore-last-session"]


def chrome_args(a):
    port = a["port"]
    return [f"--user-data-dir={a['profile']}", *profile_flag(a), f"--remote-debugging-port={port}",
            f"--remote-allow-origins=http://127.0.0.1:{port},http://localhost:{port}",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
            "--disable-features=OptimizationGuideOnDeviceModel", "--no-first-run", "--no-default-browser-check",
            *restore_flags(a), "--hide-crash-restore-bubble", f"--window-name={a['label']}-CDP"]


def tidy_apply():
    """the tidy pass acts only when tabSweep.mode is "apply" — a dry run (the default) only reports, like the sweep"""
    try:
        raw = json.loads(Path(REGISTRY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    return rainbow_tabs.config(raw)["mode"] == "apply"


def tidy_tabs(a, when):
    """the tidy pass on the agent's own browser (#76) → its answer, or None when it can't run (never blocks start or idle-stop)"""
    if a.get("managedBy") or a.get("tabSweep") is False or a.get("restoreTabs") == "all":
        return None
    try:
        with cdp_for(a, timeout=10) as c:
            res = rainbow_tabs.tidy(c, SHARED, a["name"], a.get("maxTabs", rainbow_tabs.MAX_TABS), tidy_apply())
    except Exception as exc:
        log(a, f"tidy on {when} failed: {type(exc).__name__}: {exc}"[:200])
        return None
    if res["close"]:
        log(a, f"tidy on {when}: {res['status']} " + ", ".join(f"{x['site']} ({x['reason']})" for x in res["close"])[:300])
    if res["closed"]:
        rainbow_receipts.write("browser-owner", "tidy", a["name"], when, "closed", tabs=len(res["closed"]))
    return res


def launch_pipe(a):
    """pipe mode: the cdp-broker starts Chrome on a pipe and stays its only CDP client"""
    Path(a["profile"]).mkdir(parents=True, exist_ok=True)
    log_path = SHARED / "logs" / f"cdp-broker-{a['name']}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as out:
        subprocess.Popen([sys.executable, "-I", str(HERE / "cdp-broker.py"), a["name"]], stdout=out, stderr=out,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(25):
        if healthy(a):
            return 0, "CDP up on its pipe (cdp-broker)"
        time.sleep(1)
    return 1, t("bo.port_silent", port=a["port"])


def launch(a):
    if a.get("cdp") == "pipe":
        return launch_pipe(a)
    if a.get("launcher"):
        if not Path(a["launcher"]).exists():
            return 1, t("bo.launcher_missing", path=a["launcher"])
        env = dict(os.environ, **{a.get("launcherEnv") or "BROWSER_OWNER_LAUNCH": "1"})
        r = subprocess.run(["bash", a["launcher"]], capture_output=True, text=True, timeout=60, env=env, start_new_session=True)
        return r.returncode, (r.stdout or r.stderr or "").strip()
    Path(a["profile"]).mkdir(parents=True, exist_ok=True)
    app = a.get("chrome_app") or CHROME_APP
    if not Path(app).exists() and app != CHROME_APP:
        return 1, t("bo.no_chrome_app", path=app)
    r = subprocess.run(["open", "-g", "-n", "-a", app, "--args", *chrome_args(a)], capture_output=True, text=True,
                       timeout=30, start_new_session=True)
    if r.returncode != 0:
        return r.returncode, (r.stderr or "open failed").strip()
    for _ in range(25):
        if healthy(a):
            return 0, f"CDP up on {a['port']}"
        time.sleep(1)
    return 1, t("bo.port_silent", port=a["port"])


FOCUS_NO_PERMISSION = "no-permission"


def front_pid():
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "System Events" to get unix id of first process whose frontmost is true'],
                           capture_output=True, text=True, timeout=5)
        if r.returncode != 0 and "-1743" in (r.stderr or ""):
            return FOCUS_NO_PERMISSION
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    except Exception:
        return None


FRONT_JXA = ("ObjC.import('AppKit'); const a = $.NSRunningApplication.runningApplicationWithProcessIdentifier(%d); "
             "a.isNil() ? 'none' : String(a.activateWithOptions($.NSApplicationActivateAllWindows | $.NSApplicationActivateIgnoringOtherApps))")


def set_front(pid):
    """bring that process's windows forward. AppKit's NSRunningApplication goes first: it sends no Apple Event, so it needs no
    Automation grant — a panel, a Dock icon or a launchd job that was never allowed to drive System Events (-1743) still
    works. System Events stays as the fallback."""
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", FRONT_JXA % int(pid)], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip() == "true":
            return True
    except Exception:
        pass
    try:
        r = subprocess.run(["osascript", "-e", f'tell application "System Events" to set frontmost of (first process whose unix id is {int(pid)}) to true'],
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


class Cdp:
    """a tiny standard-library WebSocket client for the browser's own CDP endpoint (browser-owner runs on whatever python3 is
    there, with -I — no websocket package). One connection: flattened sessions (Target.attachToTarget) live as long as it."""
    def __init__(self, port, timeout=5.0, unix=None):
        import base64
        import socket
        if unix:                                     # the cdp-broker's socket (pipe mode): no port, no /json
            path, host = "/devtools/browser/rainbowomma", "localhost"
            self.sk = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sk.settimeout(timeout)
            try:
                self.sk.connect(unix)
            except OSError:
                self.sk.close()
                raise
        else:
            with LOCAL.open(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as r:
                url = json.loads(r.read())["webSocketDebuggerUrl"]
            path, host = "/" + url.split("/", 3)[3], f"127.0.0.1:{port}"
            self.sk = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.rest, self.ids = b"", 0
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.sk.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                             f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = self.sk.recv(4096)
                if not chunk or len(buf) > 65536:
                    raise OSError("cdp: handshake closed")
                buf += chunk
            if b" 101 " not in buf.split(b"\r\n", 1)[0]:
                raise OSError("cdp: handshake refused")
            self.rest = buf.split(b"\r\n\r\n", 1)[1]
        except BaseException:
            self.sk.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sk.close()

    def _recv_exact(self, n):
        while len(self.rest) < n:
            chunk = self.sk.recv(65536)
            if not chunk:
                raise OSError("cdp: closed")
            self.rest += chunk
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def _send(self, obj):
        import struct
        data = json.dumps(obj).encode()
        n = len(data)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else
                               bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        mask = os.urandom(4)
        self.sk.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv_msg(self):
        import struct
        while True:
            b1, b2 = self._recv_exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            if n > 32 * 1024 * 1024:
                raise OSError("cdp: a message larger than 32 MB")          # a squatter on the port can't make us read forever
            payload = self._recv_exact(n)
            if b1 & 0x0F == 1:
                return json.loads(payload.decode("utf-8"))

    def call(self, method, params=None, session=None):
        """one CDP command (in a flattened session when given) → its result; events in between are skipped. Raises on an error"""
        self.ids += 1
        msg = {"id": self.ids, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._send(msg)
        while True:
            m = self._recv_msg()
            if m.get("id") == self.ids:
                if "error" in m:
                    raise OSError(f"cdp {method}: {m['error'].get('message')}")
                return m.get("result") or {}


def cdp_for(a, timeout=5.0):
    """a CDP connection to the agent's own browser: its port, or in pipe mode the broker's socket"""
    c = Cdp(None, timeout, unix=str(SHARED / "cdp" / a["name"] / "cdp.sock")) if a.get("cdp") == "pipe" else Cdp(a["port"], timeout)
    c.keep_rules = a.get("keepTabs") or []        # keepTabs: those tabs read as in use — nothing closes or reloads them
    c.held = lambda: rainbow_hold.get(a["name"])  # its person has the browser: no housekeeping under them (rainbow_tabs.in_the_way)
    if a.get("cdp") != "pipe":
        c.last_use = lambda: pages_by_last_use(a["port"])      # the pipe has nothing that says it
    return c


def pages_by_last_use(port):
    """the page tabs' ids, most recently used first: the one thing /json/list says and CDP doesn't. Raises on any failure"""
    with LOCAL.open(f"http://127.0.0.1:{port}/json/list", timeout=3) as r:
        return [x["id"] for x in json.loads(r.read()) if x.get("type") == "page"]


def _cdp_browser_calls(port, calls, timeout=5.0):
    """calls = [(method, params)] on one connection → their results, in order. Raises on any failure."""
    with Cdp(port, timeout) as c:
        return [c.call(method, params) for method, params in calls]


def real_state(c, window, says):
    """rainbow_presence.window_state over this connection"""
    def maximize():
        try:
            c.call("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "maximized"}})
        except OSError as exc:
            return str(exc)
    return rainbow_presence.window_state(says, maximize)


def restore_windows(a):
    """activating an app never un-minimizes its windows: through the agent's own CDP, every minimized window of its
    browser goes back to normal, and the tab already shown is activated (never another tab). → windows restored (0 also when
    CDP did not answer)"""
    try:
        with cdp_for(a) as c:
            targets = c.call("Target.getTargets").get("targetInfos", [])
            wins = {}
            for tid in [x["targetId"] for x in targets if x.get("type") == "page"]:
                try:
                    r = c.call("Browser.getWindowForTarget", {"targetId": tid})
                    wins[r["windowId"]] = (r.get("bounds") or {}).get("windowState")
                except Exception:
                    continue
            todo = [w for w, says in wins.items() if real_state(c, w, says) == "minimized"]
            for w in todo:
                c.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "normal"}})
                if wins[w] == "maximized":       # on macOS "normal" also takes that away
                    c.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "maximized"}})
        shown = []
        if a.get("cdp") != "pipe":
            try:                                 # Chrome lists the most recently active page first: the one already shown
                shown = pages_by_last_use(a["port"])[:1]
            except Exception:
                shown = []
        else:
            shown = [x["targetId"] for x in targets if x.get("type") == "page"][:1]
        if shown:                                # on macOS this also de-miniaturizes that window (Chrome's windowState can lag the Dock)
            with cdp_for(a) as c:
                c.call("Target.activateTarget", {"targetId": shown[0]})
        return len(todo)
    except Exception:
        return 0


def _auth_owner():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("rainbow_auth_owner", str(HERE / "auth-owner.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def do_open(a, url, by, key=None):
    """open URL in the agent's OWN browser — never in the human's. When its window comes forward (on macOS creating or
    activating a tab raises it over whatever the person is looking at; the agent drives the tab by its id, it needs no
    focus): nobody at the Mac — every time (#35); a person at the Mac — once, at the job's first open, and never while its
    window is minimized (a person minimizing it means "not now"); every other open makes the tab in the background and
    activates nothing. `front` stays the explicit way to ask for the person.
    Its browser is started first if it is down (the usual start rules: a browser the human closed stays closed); a site
    listed in authSites is taken for this agent first (auth-owner). key: the task that opens it (rainbow_tabs.task_key)."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        u = None
    if not u or u.scheme not in ("http", "https") or not u.hostname:
        return 2, {"status": "refused", "why": "only an http(s) address opens in an agent's browser"}
    h = rainbow_hold.get(a["name"]) if by != "human" else None
    if h:
        return 2, {"status": "held", "state": h["state"], "why": rainbow_hold.refusal(a["name"], h)}
    sites = auth_sites()
    if sites:
        ao = _auth_owner()
        site = ao.covered(u.hostname, sites)
        if site:
            code, res = ao.cmd_lease(a["name"], site, ao.DEFAULT_MINUTES, 0)
            if code:
                return code, res
    if not healthy(a):
        code, res = do_start(a, by)
        if code or res.get("status") not in ("started", "already-up"):
            return code or 1, res
    present = by != "human" and rainbow_presence.presence()["present"]
    st = load(a) if a.get("state") else {}
    try:
        with cdp_for(a, timeout=10) as c:
            pages = rainbow_tabs.pages_of(c)
            mini = bool(pages) and window_minimized(c, pages[0]["id"])
            held = by != "human" and minimized_hold(st, mini)
            loud = by == "human" or not (present or held)
            tid = c.call("Target.createTarget", {"url": u.geturl(), **({} if loud else {"background": True})}).get("targetId")
            if tid and loud:
                c.call("Target.activateTarget", {"targetId": tid})
            try:
                mine = bool(tid and key) and rainbow_tabs.job_claim(c, SHARED, a["name"], tid, key)
            except OSError:                                     # it is open all the same; only whose it is isn't recorded
                mine = False
    except OSError:
        h = rainbow_hold.get(a["name"]) if by != "human" else None   # the broker held it just now (the person clicked in it)
        if h:
            return 2, {"status": "held", "state": h["state"], "why": rainbow_hold.refusal(a["name"], h)}
        raise
    if tid:
        st["workTab"] = tid                                     # the tab it works in: `front` shows this one
    if a.get("state"):
        save(a, st)
    shown = by != "human" and loud and do_front(a)[0] == 0      # nobody at the Mac (#35): the agent that just acted is in front
    why = (" — brought to the front, nobody at the Mac" if shown else " — in the background, its window minimized by a person"
           if held else " — in the background, a person is at the Mac" if present else "")
    log(a, f"open by {by}: {u.hostname}{why}")
    out = {"status": "opened", "targetId": tid, "site": u.hostname, "front": shown, **({"recorded": mine} if key else {})}
    if held:
        out.update(minimized=True, why=t("bo.minimized_hold", label=a["label"], mins=held))
    return 0, out


MINIMIZE_HOLD_S = 30 * 60      # a window a person minimized comes forward again by itself only after this long


def minimized_hold(st, mini, now=None):
    """a person minimized the agent's window (RainbowOMMA never does): for MINIMIZE_HOLD_S from when that was first seen it
    stays down — not even nobody-at-the-Mac brings it back; only `front` (the agent asks the person first). → the minutes
    left (0: no hold). Updates st (minimizedSeenAt)."""
    if not mini:
        st.pop("minimizedSeenAt", None)
        return 0
    st.setdefault("minimizedSeenAt", now_iso())
    left = MINIMIZE_HOLD_S - (_iso_ago(st["minimizedSeenAt"]) or 0)
    return max(0, int((left + 59) // 60))


def window_minimized(c, target_id):
    """the window that tab is in is minimized (Browser.getWindowForTarget) — False when it can't be told"""
    try:
        r = c.call("Browser.getWindowForTarget", {"targetId": target_id})
        says = (r.get("bounds") or {}).get("windowState")
        if says == "maximized":
            try:                                              # in pipe mode the broker looks: a question isn't the agent working
                says = c.call("RainbowOMMA.windowState", {"targetId": target_id}).get("state")
            except OSError:
                says = real_state(c, r.get("windowId"), says)
        return says == "minimized"
    except Exception:
        return False


def front_by_broker(a, by):
    """pipe mode: the broker brings the windows back and shows the tab the agent works in → its answer; None: ask Chrome (a port,
    or a broker started before this version)"""
    if a.get("cdp") != "pipe":
        return None
    try:
        work = (load(a) if a.get("state") else {}).get("workTab")
        with cdp_for(a, timeout=20) as c:
            work = work if work and any(p["id"] == work for p in rainbow_tabs.pages_of(c)) else None
            got = c.call("RainbowOMMA.front", {**({"targetId": work} if work else {}), "person": by == "human"})
        return {**got, "tab": work}
    except Exception:
        return None


def do_front(a, by="agent"):
    """the agent's browser to the front for the human — a minimized window comes back first. A window that stays minimized is a
    failure, even though its app is in front"""
    roots = tree_of(a, processes())[0]
    if not roots:
        return 1, {"status": "down", "why": t("bo.front_down", label=a["label"])}
    got = front_by_broker(a, by)
    restored, work = (got.get("restored", 0), got["tab"]) if got else (restore_windows(a), show_work_tab(a))
    ok = set_front(roots[0])
    if got and got.get("minimized"):
        return 1, {"status": "no-front", "pid": roots[0], "restored": restored, "why": t("bo.front_minimized", label=a["label"])}
    return (0 if ok else 1), {"status": "front" if ok else "no-front", "pid": roots[0], "restored": restored,
                              **({"tab": work} if work else {})}


def show_work_tab(a):
    """the tab the agent works in (the last one it opened, kept in its state) becomes the shown one — so whoever brings
    the window forward sees what it is doing, not the first tab. → its id, or None"""
    try:
        tid = (load(a) if a.get("state") else {}).get("workTab")
        if not tid:
            return None
        with cdp_for(a, timeout=5) as c:
            if not any(p["id"] == tid for p in rainbow_tabs.pages_of(c)):
                return None
            c.call("Target.activateTarget", {"targetId": tid})
            return tid
    except Exception:
        return None


def give_focus_back(a, before, wait=4.0):
    if before is None:
        return "unknown"
    if before == FOCUS_NO_PERMISSION:
        return FOCUS_NO_PERMISSION
    deadline = time.time() + wait
    while time.time() < deadline:
        now = front_pid()
        if now in (None, FOCUS_NO_PERMISSION):
            return "unknown" if now is None else FOCUS_NO_PERMISSION
        _, tree = tree_of(a, processes())
        if now in tree and before not in tree:
            return "restored" if set_front(before) and front_pid() == before else "lost"
        if now != before:
            return "user-moved"
        time.sleep(0.5)
    return "kept"


def view(a, st=None, rows=None):
    """the read-only picture of one agent's browser"""
    rows = processes() if rows is None else rows
    st = load(a) if st is None else st
    roots, tree = tree_of(a, rows)
    up = healthy(a)
    foreign = foreign_roots(a, rows)
    busy = profile_users(a, rows)
    if up and not roots:
        status = "blocked"
    elif up:
        status = "up"
    elif busy:
        status = "profile-busy"
    else:
        status = "hung" if roots else "down"
    running = running_version(a) if status == "up" else None
    installed = installed_version(a) if status == "up" else None
    return {"agent": a["name"], "label": a["label"], "color": a["color"], "port": a["port"], "status": status, "up": status == "up",
            "roots": roots, "processes": len(tree), "foreignRoots": foreign, "cdp": a.get("cdp", "port"), "profileBusy": busy, "oldMode": old_mode(a, rows, st), "offByHuman": bool(st.get("offByHuman")), "themePending": bool(st.get("themePending")),
            "idleMinutes": a.get("idleMinutes"), "idleSince": st.get("idleSince"),
            "offAt": st.get("offAt"), "lastExitType": last_exit_type(a), "lastStart": st.get("lastStart"),
            "lastStop": st.get("lastStop"), "managedBy": a.get("managedBy"),
            "version": running, "installedVersion": installed, "updatePending": update_pending(running, installed),
            "tabHealth": rainbow_tabhealth.read(SHARED, a["name"], roots) if status == "up" else None}


def check_tabs(a):
    """one round of asking the agent's open tabs whether they answer (rainbow_tabhealth) → what `status` shows, or None when
    its browser isn't up. cdp-broker makes these rounds in pipe mode; the scheduled jobs where nobody did lately"""
    roots = tree_of(a, processes())[0]
    if a.get("managedBy") or not roots or not healthy(a):
        return None
    with cdp_for(a) as c:
        rainbow_tabhealth.check(c, SHARED, a["name"], roots)
    return rainbow_tabhealth.read(SHARED, a["name"], roots, sites=True)


def check_due_tabs(reg):
    for name, a in reg.items():
        try:
            if rainbow_tabhealth.due(SHARED, name):
                check_tabs(a)
        except Exception as exc:                 # a look that failed says nothing, and never stops the job it rides on
            log(a, f"tab check: {type(exc).__name__}")


def reconcile(a, st, v):
    if not st.get("offByHuman") or v["status"] != "up":
        return st
    try:
        off = time.mktime(time.strptime(st.get("offAt", "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        off = 0
    if time.time() - off < STALE_FLAG_AFTER:
        return st
    st["offByHuman"] = False
    st["reconciledAt"] = now_iso()
    save(a, st)
    log(a, "offByHuman cleared — its browser is up (opened outside the owner)")
    return st


def blocked(v, a=None):
    who = (f"pid {v['foreignRoots']}" if v.get("foreignRoots") else "") or (listener(a) if a else "") or t("bo.unknown_process")
    return 1, {"status": "blocked", "why": t("bo.blocked", port=v["port"], label=v["label"], who=who)}


def profile_busy(v):
    if v.get("oldMode") and set(v["oldMode"]) == set(v["profileBusy"]):       # the agent's own browser: its person can stop it
        return 1, {"status": "profile-busy", "why": t("bo.old_mode", label=v["label"], pids=v["oldMode"]),
                   "next": t("bo.old_mode_next", agent=v["agent"])}
    return 1, {"status": "profile-busy", "why": t("bo.profile_busy", label=v["label"], pids=v["profileBusy"])}


def do_start(a, by):
    st = load(a)
    v = view(a, st)
    if v["status"] == "blocked":
        return blocked(v, a)
    if v["status"] == "profile-busy":
        return profile_busy(v)
    st = reconcile(a, st, v)
    bad = profile_unsafe(a)
    if bad:
        return 2, {"status": "refused", "why": f"{bad} — the profile must be the agent's own folder; ask the human to check it"}
    if st.get("offByHuman") and by != "human":
        return 2, {"status": "refused", "why": t("bo.refused_off", label=a["label"], at=st.get("offAt"))}
    if by == "human" and st.get("offByHuman"):
        st["offByHuman"] = False
        save(a, st)
    if v["status"] == "up":
        return 0, {"status": "already-up"}
    if v["status"] == "hung":
        return 1, {"status": "hung", "why": t("bo.hung", label=a["label"], pids=v["roots"])}
    if by != "human" and quit_by_person(a, st=st):
        return 2, {"status": "closed-by-person", "why": t("bo.closed_by_person", label=a["label"])}
    theme = ensure_theme(a, st) if not a.get("noTheme") else "off"
    painted = paint(a, themed=theme in ("installed", "kept"))
    marks = sync_bookmarks(a, st) if bookmarks_mode() == "all" and not a.get("managedBy") else None
    away = by != "human" and not rainbow_presence.presence()["present"]     # nobody here: show the agent's window (#35)
    before = front_pid() if by != "human" and not away else None
    rc, text = launch(a)
    ok = rc == 0 and healthy(a, timeout=5)
    focus = ("front" if do_front(a)[0] == 0 else "unknown") if ok and away else give_focus_back(a, before) if ok and by != "human" else "human"
    tidied = tidy_tabs(a, "start") if ok and by != "human" else None    # the human opened it to look: nothing closes under them
    st["lastStart"] = {"at": now_iso(), "by": by, "ok": ok, "out": text[:200], "painted": len(painted), "focus": focus, "theme": theme,
                       **({"bookmarks": marks.get("status")} if marks else {})}
    if ok:                                    # a start that failed says nothing about what is open; a pipe start's port is the broker's
        st["startedOnPort"] = a.get("port") if a.get("cdp", "port") == "port" else None
    save(a, st)
    log(a, f"start by {by}: {'ok' if ok else 'FAILED'} {text[:200]}")
    return (0 if ok else 1), {"status": "started" if ok else "failed", "detail": text[:200], **({"tidy": tidied} if tidied else {})}


STOP_CHECK_S = 3.0


def do_stop(a, by, allow_reopen=False):
    if by != "human":
        return 2, {"status": "refused", "why": t("bo.only_human_stops", label=a["label"])}
    if rainbow_hold.get(a["name"]):           # the person closed it: nothing is left to wait for
        rainbow_hold.resume(a["name"])
    rows = processes()
    roots, tree = tree_of(a, rows)
    st = load(a)
    old = old_mode(a, rows, st)               # opened before its row changed (port to pipe, another port): still its browser
    tree = set(tree) | descendants(old, rows)
    st.update({"offByHuman": not allow_reopen, "offAt": None if allow_reopen else now_iso(),
               "lastStop": {"at": now_iso(), "by": by, "pids": len(tree), **({"allowReopen": True} if allow_reopen else {})}})
    save(a, st)
    left = terminate_tree(tree, rows) if tree else []
    log(a, f"stop by {by}: {len(tree)} processes, {len(left)} needed KILL" + (f", {len(old)} opened in its previous mode" if old else ""))
    res = {"processes": len(tree), "killed": len(left)}
    deadline = time.time() + STOP_CHECK_S
    while True:                               # "stopped" only when a new look says so; a killed process takes a moment to go
        try:
            now = processes()
            running = sorted(set(same_now(tree, rows)) | set(tree_of(a, now)[0]) | set(old_mode(a, now, st)))
        except (OSError, subprocess.SubprocessError) as exc:
            return 1, {"status": "failed", "why": t("bo.stop_unknown", label=a["label"], err=type(exc).__name__), **res}
        if not running or time.time() >= deadline:
            break
        time.sleep(0.25)
    if running:
        return 1, {"status": "failed", "why": t("bo.stop_running", label=a["label"], pids=running), **res}
    other = profile_users(a, now)             # not ours to close, and not "stopped" either
    if other:
        return 1, {"status": "profile-busy", "why": t("bo.stop_busy", label=a["label"], pids=other), **res}
    return 0, {"status": "stopped", "processes": len(tree), "killed": len(left)}


def started_ago(st):
    try:
        return time.time() - time.mktime(time.strptime(str((st.get("lastStart") or {}).get("at", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def do_idle_stop(a, by):
    if rainbow_hold.get(a["name"]):           # waiting for its person: quiet, not idle — and they may be fixing its page
        return 2, {"status": "refused", "why": t("bo.held_kept", label=a["label"])}
    if not a.get("idleMinutes"):
        return 2, {"status": "refused", "why": t("bo.no_idle", label=a["label"])}
    if (by in a.get("peers", ()) and by != a["name"]) or by == "human":   # one agent never closes another agent's browser
        return 2, {"status": "refused", "why": t("bo.idle_not_yours", by=by, label=a["label"])}
    rows = processes()
    roots, tree = tree_of(a, rows)
    if not tree:
        return 0, {"status": "not-running"}
    st = load(a)
    ago = started_ago(st)
    if ago is None:                                            # opened outside the owner: how long it has been idle can't be told
        return 2, {"status": "refused", "why": t("bo.idle_too_soon", label=a["label"], mins=0, idle=a["idleMinutes"])}
    if 0 <= ago < a["idleMinutes"] * 60:   # opened more recently than its idle time — cannot be idle yet
        return 2, {"status": "refused", "why": t("bo.idle_too_soon", label=a["label"], mins=int(ago // 60), idle=a["idleMinutes"])}
    jobs = None                          # first: what its job opened closes (no question — it is idle), then the tidy pass
    try:
        with cdp_for(a, timeout=10) as c:
            jobs = rainbow_tabs.idle_close(c, SHARED, a["name"])
    except Exception as exc:
        log(a, f"idle-stop: closing the job's tabs failed: {type(exc).__name__}: {exc}"[:200])
    tidied = tidy_tabs(a, "idle-stop") if jobs is not None else None    # its CDP answered: tidy too
    st["lastStop"] = {"at": now_iso(), "by": by, "pids": len(tree), "idle": True}
    save(a, st)
    left = terminate_tree(tree, rows)
    log(a, f"idle-stop by {by}: {len(tree)} processes, {len(left)} needed KILL")
    return 0, {"status": "stopped", "processes": len(tree), "killed": len(left), "idle": True,
               **({"jobTabs": jobs} if jobs and jobs.get("closed") else {}), **({"tidy": tidied} if tidied else {})}


STAY_WHY = "stayUp"


def do_finish(a, by, session=None):
    """a session is over. Default: the agent's browser closes — all of it — and its next start opens fresh (restoreTabs
    "none"), so nothing left behind is ever in front. stayUp: the browser stays, on its one tab — every other tab closes,
    that tab is opened if it is gone, and comes to the front. Never while the agent holds a sign-in lock (auth-owner); never
    a managedBy one; only the agent itself or the human. session: the conversation that ended — while another one's task is open,
    only this one's tabs close (#203)."""
    if a.get("managedBy"):
        return 2, {"status": "refused", "why": t("bo.managed", label=a["label"], by=a["managedBy"])}
    if by in a.get("peers", ()) and by != a["name"]:
        return 2, {"status": "refused", "why": t("bo.idle_not_yours", by=by, label=a["label"])}
    rows = processes()
    if view(a, rows=rows)["status"] != "up":
        return 0, {"status": "not-running"}
    if rainbow_hold.get(a["name"]):           # its person is fixing or checking its page: the browser stays as it is
        return 0, {"status": "kept", "why": t("bo.held_kept", label=a["label"])}
    holders = _auth_holders()
    if holders is None or a["name"] in holders:
        return 0, {"status": "kept", "why": "holds a sign-in lock (auth-owner)" if holders else "auth leases unreadable"}
    if session and rainbow_tabs.tasks_of(rainbow_tabs.load_state(rainbow_tabs.jobs_path(SHARED, a["name"]))):
        mine = rainbow_tabs.task_key(session=session)
        with cdp_for(a, timeout=10) as c:                       # no answer: an error, and the browser stays
            if rainbow_tabs.others_open(c, SHARED, a["name"], session):
                rainbow_tabs.job_end(c, SHARED, a["name"], grace=0, key=mine)     # nobody is left to answer: what only an answer closes stays
                closed = rainbow_tabs.job_close(c, SHARED, a["name"], only_expired=True).get("closed") or []
                log(a, f"finish by {by}: another conversation still works in the browser — {len(closed)} tabs of the one that ended closed")
                return 0, {"status": "kept", "why": t("bo.other_task", label=a["label"]), "closed": closed}
    if a.get("stayUp"):
        return finish_stay(a, by)
    _, tree = tree_of(a, rows)
    st = load(a)
    st["lastStop"] = {"at": now_iso(), "by": by, "pids": len(tree), "finish": True}
    save(a, st)
    left = terminate_tree(tree, rows)
    log(a, f"finish by {by}: the session is over — browser closed ({len(tree)} processes, {len(left)} needed KILL)")
    return 0, {"status": "stopped", "processes": len(tree), "killed": len(left)}


def finish_stay(a, by):
    """stayUp at a session's end: the stay tab (opened first when it is gone), every other tab closes, the stay tab in front"""
    url, opened = a["stayUp"]["url"], None
    with cdp_for(a, timeout=10) as c:
        pages = rainbow_tabs.pages_of(c)
        stay = [p for p in pages if p.get("keep") == STAY_WHY]
        here = rainbow_presence.presence()["present"]       # a person at the Mac: never raise the agent's window over theirs
        if not stay:
            opened = c.call("Target.createTarget", {"url": url, **({"background": True} if here else {})}).get("targetId")
            pages = rainbow_tabs.pages_of(c)
            stay = [p for p in pages if p["id"] == opened or p.get("keep") == STAY_WHY]
        closed = rainbow_tabs.close_tabs(c, [p["id"] for p in pages if not p.get("keep")], attached_too=True)   # the session is over:
        # a client still attached to a tab (its browser tool's leftover connection) doesn't keep that tab
        front = None
        st_ = load(a) if a.get("state") else {}
        held = minimized_hold(st_, bool(stay) and window_minimized(c, stay[0]["id"]))
        if stay:
            st_["workTab"] = stay[0]["id"]
        if a.get("state"):
            save(a, st_)
        if stay and not here and not held:                   # never over a person, never a window a person just minimized
            try:
                c.call("Target.activateTarget", {"targetId": stay[0]["id"]})
                front = stay[0]["id"]
            except OSError:
                pass
    with rainbow_tabs.jobs_lock(SHARED, a["name"]):
        js = rainbow_tabs.load_state(rainbow_tabs.jobs_path(SHARED, a["name"]))
        js.update({"pending": {}, "start": None, "before": [], "kept": [], "tasks": {}})
        rainbow_tabs.save_state(rainbow_tabs.jobs_path(SHARED, a["name"]), js)
    log(a, f"finish by {by}: stays up on {a['stayUp']['host']} — {len(closed)} other tabs closed" + (", the tab reopened" if opened else ""))
    return 0, {"status": "stays-up", "tab": front, "closed": closed, **({"reopened": True} if opened else {})}


UPDATE_QUIET_S = 10 * 60                     # an update restart waits for this long with no client and no tab change


def do_update(a, by):
    """restart the agent's browser so it runs the Chrome now on disk — only when it is behind. Its session comes back as
    restoreTabs says. An agent restarts its own browser only; never one the human closed or a managedBy one."""
    if a.get("managedBy"):
        return 2, {"status": "refused", "why": t("bo.managed", label=a["label"], by=a["managedBy"])}
    if by in a.get("peers", ()) and by != a["name"]:
        return 2, {"status": "refused", "why": t("bo.idle_not_yours", by=by, label=a["label"])}
    st = load(a)
    v = view(a, st=st)
    if v["status"] != "up":
        return 0, {"status": v["status"], "why": "not running — it starts on the version on disk"}
    if not v["updatePending"]:
        return 0, {"status": "up-to-date", "version": v["version"], "installedVersion": v["installedVersion"]}
    rows = processes()
    _, tree = tree_of(a, rows)
    st["lastStop"] = {"at": now_iso(), "by": by, "pids": len(tree), "update": True}
    save(a, st)
    left = terminate_tree(tree, rows)
    log(a, f"update by {by}: {v['version']} → {v['installedVersion']} ({len(tree)} processes, {len(left)} needed KILL)")
    code, res = do_start(a, a["name"])          # back as the agent itself: in the background, focus given back, nothing of the human's changed
    after = running_version(a, timeout=5) if code == 0 else None
    return code, {"status": "updated" if code == 0 else res.get("status", "failed"), "from": v["version"],
                  "to": after or v["installedVersion"], **({"why": res.get("why")} if code else {})}


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def update_schedule(raw=None):
    """browsers.json "browserUpdate": {"day": "daily" | "mon" … "sun", "time": "HH:MM"} → (day, (h, m)), or None: off
    (the default — the human decides when browsers restart). A bad value is off too, never a guess."""
    if raw is None:
        try:
            raw = json.loads(Path(REGISTRY).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    cfg = (raw or {}).get("browserUpdate") if isinstance(raw, dict) else None
    if not isinstance(cfg, dict):
        return None
    day = str(cfg.get("day") or "").strip().lower()[:3] if str(cfg.get("day") or "").strip().lower() != "daily" else "daily"
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(cfg.get("time") or "").strip())
    if day not in (*DAYS, "daily") or not m:
        return None
    return day, (int(m.group(1)), int(m.group(2)))


def update_due(schedule, now=None):
    """→ today's date (the window's key) while today's update window is open: from the set time to midnight on the set day"""
    if not schedule:
        return None
    now = time.localtime() if now is None else now
    day, (h, m) = schedule
    if day != "daily" and DAYS[now.tm_wday] != day:
        return None
    return time.strftime("%Y-%m-%d", now) if (now.tm_hour, now.tm_min) >= (h, m) else None


UPDATE_STATE = SHARED / "state" / "browser-update.json"


def auto_update(reg, rows=None, now=None, schedule=None):
    """heal's part, only at the time the human set ("browserUpdate"; off by default): every agent browser that runs an older
    Chrome than the one on disk restarts on it — each one only when it is safe: up, no command from its agent and no tab
    change for UPDATE_QUIET_S, nobody signing in, not closed by the human, not managedBy. One that is busy is tried again
    at the next heal run, until the day's window closes. Anything it can't read means busy."""
    window = update_due(update_schedule() if schedule is None else schedule, now)
    if not window:
        return []
    try:
        done = json.loads(UPDATE_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    if done.get("window") == window and done.get("complete"):
        return []
    rows = processes() if rows is None else rows
    holders, out = _auth_holders(), []
    for name, a in reg.items():
        if a.get("managedBy"):
            continue
        st = load(a)
        v = view(a, st=st, rows=rows)
        if v["status"] != "up" or not v["updatePending"]:
            continue
        why = None
        if rainbow_hold.get(name):
            why = "waiting for its person (held)"
        elif holders is None or name in holders:
            why = "signing in (auth-owner)" if holders else "auth leases unreadable"
        else:
            try:
                last_at, _what = activity(a, st)
                if time.time() - last_at < UPDATE_QUIET_S:
                    why = "in use (a command or a tab change in the last 10 min)"
            except Exception as exc:
                why = type(exc).__name__
        if why:
            out.append({"agent": name, "update": "waiting", "why": why, "from": v["version"], "to": v["installedVersion"]})
            continue
        res = locked_update(a, reg, "auto-update")
        out.append({"agent": name, "update": res.get("status"), "from": res.get("from"), "to": res.get("to")})
    complete = not any(x["update"] in ("waiting", "busy") for x in out)
    atomic_write(UPDATE_STATE, json.dumps({"window": window, "complete": complete, "at": now_iso(), "results": out}, ensure_ascii=False))
    if out and complete:
        notify("RainbowOMMA", t("bo.update_done", n=sum(1 for x in out if x["update"] == "updated")))
    return out


def locked_update(a, reg, by):
    """do_update under the agent's lock (busy when another owner command holds it)"""
    try:
        lk = open_lock(a["lock"])
    except OSError as exc:
        return {"status": "failed", "why": f"lock: {type(exc).__name__}"}
    with lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"status": "busy", "why": t("bo.busy")}
        a["peers"] = list(reg)
        try:
            code, res = do_update(a, by)
        except Exception as exc:
            res = {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
    st = load(a)
    if any(st.pop(k, None) is not None for k in ("updateSnap", "updateQuietSince")):
        save(a, st)
    rainbow_receipts.write("browser-owner", "update", a["name"], by, res.get("status"), version=res.get("to"))
    return res


def update_all(reg, by):
    """the one button: every agent browser that is behind restarts on the Chrome on disk now (the human pressed it — no
    waiting for a quiet moment); up-to-date, closed and managedBy ones are left as they are"""
    out = []
    for name, a in reg.items():
        if a.get("managedBy"):
            out.append({"agent": name, "update": "excluded"})
            continue
        v = view(a)
        if v["status"] != "up" or not v["updatePending"]:
            out.append({"agent": name, "update": "up-to-date" if v["status"] == "up" else v["status"], "version": v.get("version")})
            continue
        res = locked_update(a, reg, by)
        out.append({"agent": name, "update": res.get("status"), "from": res.get("from"), "to": res.get("to"),
                    **({"why": res["why"]} if res.get("why") else {})})
    bad = [x for x in out if x["update"] not in ("updated", "up-to-date", "down", "excluded")]
    return (1 if bad else 0), {"status": "updated" if any(x["update"] == "updated" for x in out) else "nothing" if not bad else "failed",
                               "agents": out}


def do_recover(a, by):
    st = load(a)
    rows = processes()
    v = view(a, st, rows)
    if v["status"] == "blocked":
        return blocked(v, a)
    if v["status"] == "profile-busy":
        return profile_busy(v)
    st = reconcile(a, st, v)
    if st.get("offByHuman") and by != "human":
        return 2, {"status": "refused", "why": t("bo.refused_off_short", label=a["label"], at=st.get("offAt"))}
    if v["status"] == "up":
        return 0, {"status": "healthy"}
    roots, tree = tree_of(a, rows)
    if len(roots) > 1:
        return 1, {"status": "failed", "why": t("bo.many_roots", label=a["label"], roots=roots)}
    if tree and by != "human":
        if not really_down(a):
            return 0, {"status": "healthy", "why": t("bo.healthy_recheck")}
        if healthy(a, timeout=5):
            return 0, {"status": "healthy", "why": t("bo.healthy_last")}
    if tree:
        rows = processes()
        roots2, tree2 = tree_of(a, rows)
        if roots2 != roots:
            return 1, {"status": "failed", "why": t("bo.tree_changed", before=roots, after=roots2)}
        tree = tree2
    left = terminate_tree(tree, rows) if tree else []
    if tree:
        log(a, f"recover by {by}: closed a hung browser ({len(tree)} processes, {len(left)} KILL)")
        time.sleep(1)
    return do_start(a, by)


CHROME_VER_FILE = SHARED / "chrome-version.json"
DOCK_APPS = Path(os.path.expanduser(os.environ.get("RAINBOW_DOCK_APPS") or "~/Applications/RainbowOMMA"))   # make-dock-tray.sh's


def chrome_version():
    try:
        out = subprocess.run(["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleShortVersionString", f"{CHROME_APP}/Contents/Info.plist"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out or None
    except Exception:
        return None


def notify(title, text):
    try:
        subprocess.run(["osascript", "-e", f"display notification {osa(text)} with title {osa(title)}"],
                       capture_output=True, timeout=5)
    except Exception:
        pass


THEME_ESCALATE_RUNS = 8            # heal runs every 30 min: ~4 h uncolored, then say it again (at most once a day)
AUTH_LEASES = None                 # tests replace it: () -> {site: {"holder": …}}


def _iso_ago(text):
    try:
        return time.time() - time.mktime(time.strptime(str(text or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def _auth_holders():
    if AUTH_LEASES:
        return {v.get("holder") for v in AUTH_LEASES().values()}
    try:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("rainbow_auth_owner", str(HERE / "auth-owner.py"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return {v.get("holder") for v in mod.leases().values()}
    except Exception:
        return None                                      # can't tell → treated as busy by the caller


def idle_signals(a):
    """→ (a client is attached to one of its tabs, a fingerprint of its tabs) through the agent's own CDP; raises if unreadable"""
    with cdp_for(a, timeout=5) as c:
        pages = [x for x in c.call("Target.getTargets").get("targetInfos", []) if x.get("type") == "page"]
    attached = any(x.get("attached") for x in pages)
    snap = "|".join(sorted(f"{x.get('targetId')}={x.get('url')}" for x in pages))
    return attached, hashlib.sha256(snap.encode()).hexdigest()[:16]


def merge_state(a, fields, wait=2.0):
    """write these fields into the agent's state under its lock, on the state as it is NOW — a stop the person made since
    the caller read it stays. Never blocks for long (the lock may be held by a start): after `wait` s it gives up → False.
    None of its callers holds the lock (flock is per open file: a second open + LOCK_EX here would wait on ourselves)."""
    try:
        lk = open_lock(a["lock"])
    except OSError:
        return False
    with lk:
        until = time.time() + wait
        while True:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= until:
                    return False
                time.sleep(0.1)
        cur = load(a)
        cur.update(fields)
        save(a, cur)
        return True


def activity(a, st):
    """when the agent last worked in its browser → (epoch seconds, what it was), from the newer of: its last command there
    (rainbow_presence.last_activity — cdp-broker in pipe mode, the guard for a browser tool call) and the last real change
    in its tabs (one opened, closed or navigated — idle_signals' fingerprint). A client that only stays connected is not
    activity. Raises when the tabs can't be read (then it is busy: never a stop on a guess)."""
    _attached, snap = idle_signals(a)
    if st.get("idleSnap") != snap:
        st.update({"idleSnap": snap, "idleSince": now_iso()})
        merge_state(a, {"idleSnap": snap, "idleSince": st["idleSince"]})   # never a whole stale snapshot over a stop
    tabs_at = time.time() - (_iso_ago(st.get("idleSince")) or 0)
    cmd = rainbow_presence.last_activity(a["name"]) or {}
    if (cmd.get("at") or 0) > tabs_at:
        return cmd["at"], str(cmd.get("via") or "a command")
    return tabs_at, "a change in its tabs"


def auto_idle(reg, rows=None):
    """the built-in reaper (#44, #91): an agent browser with no command from its agent and no change in its tabs for
    idleMinutes (default 60) is stopped like `idle-stop --by auto-idle` — a client that stays connected without sending
    anything doesn't keep it up. Never while the agent holds a sign-in lock on a site (auth-owner); never a managedBy one or
    one with "idleMinutes": 0. Anything it can't read means busy. Each stop is logged first: which browser, for how long
    nobody worked in it, and why it may stop."""
    rows = processes() if rows is None else rows
    holders, out = _auth_holders(), []
    for name, a in reg.items():
        if not a.get("idleMinutes") or a.get("managedBy"):
            continue
        st = load(a)
        if view(a, st=st, rows=rows)["status"] != "up":
            continue
        if holders is None or name in holders:
            out.append({"agent": name, "idle": "busy", "why": "holds a sign-in lock (auth-owner)" if holders else "auth leases unreadable"})
            continue
        if rainbow_hold.get(name):
            out.append({"agent": name, "idle": "busy", "why": "waiting for its person (held)"})
            continue
        try:
            last_at, last_what = activity(a, st)
        except Exception as exc:
            out.append({"agent": name, "idle": "unknown", "why": f"{type(exc).__name__}"})
            continue
        quiet = max(0.0, time.time() - last_at)
        if quiet < a["idleMinutes"] * 60:
            out.append({"agent": name, "idle": "active" if quiet < 60 else "quiet", "minutes": int(quiet // 60), "last": last_what})
            continue
        try:
            lk = open_lock(a["lock"])
        except OSError:
            continue
        with lk:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                continue
            why = (f"no command from {name} and no change in its tabs for {int(quiet // 60)} min (idleMinutes {a['idleMinutes']}; "
                   f"last: {last_what}); no sign-in lock")
            log(a, f"auto-idle: stopping — {why}")
            a["peers"] = list(reg)
            code, res = do_idle_stop(a, "auto-idle")
        rainbow_receipts.write("browser-owner", "idle-stop", name, "auto-idle", res.get("status"), minutes=int(quiet // 60), why=why)
        log(a, f"auto-idle: → {res.get('status')}")
        out.append({"agent": name, "idle": res.get("status"), "minutes": int(quiet // 60), "why": why})
    return out


SWAP = None                                   # tests replace it: () -> (used MB, total MB) or None
RSS = None                                    # tests replace it: () -> {pid: resident KB}
SWAP_HIGH, SWAP_LOW = 0.85, 0.70              # an event starts above 85 % of swap in use, and ends below 70 %
SWAP_STATE = SHARED / "state" / "swap-alert.json"


def swap_usage():
    """(used MB, total MB) of macOS swap (sysctl vm.swapusage), or None when it can't be read"""
    if SWAP:
        return SWAP()
    if os.environ.get("RAINBOW_TEST_SWAP"):      # tests: "used,total" in MB instead of this Mac's swap
        used, total = (float(x) for x in os.environ["RAINBOW_TEST_SWAP"].split(","))
        return used, total
    try:
        out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, timeout=5).stdout
        total = float(re.search(r"total\s*=\s*([\d.]+)M", out).group(1))
        used = float(re.search(r"used\s*=\s*([\d.]+)M", out).group(1))
        return used, total
    except Exception:
        return None


def resident_kb():
    if RSS:
        return RSS()
    out = subprocess.run(["ps", "-axo", "pid=,rss="], capture_output=True, text=True, timeout=10).stdout
    got = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            got[int(parts[0])] = int(parts[1])
    return got


def browser_memory(reg, rows=None):
    """[{agent, label, mb, processes}] — what each agent browser holds in memory now (all its Chrome processes), largest first"""
    rows = processes() if rows is None else rows
    rss = resident_kb()
    out = []
    for name, a in reg.items():
        _, tree = tree_of(a, rows)
        if tree:
            out.append({"agent": name, "label": a["label"], "mb": round(sum(rss.get(p, 0) for p in tree) / 1024),
                        "processes": len(tree), "idleMinutes": a.get("idleMinutes") or 0})
    return sorted(out, key=lambda x: -x["mb"])


def swap_alert(reg, rows=None):
    """heal's part (#91): when swap is nearly full, say so ONCE for the whole event — one notification, a log line and a
    receipt, with how much memory each agent browser holds — and again only after swap has gone back below SWAP_LOW"""
    use = swap_usage()
    if not use or use[1] <= 0:
        return None
    used, total = use
    share = used / total
    try:
        st = json.loads(SWAP_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if share < SWAP_LOW and st.get("active"):
        atomic_write(SWAP_STATE, json.dumps({"active": False, "endedAt": now_iso()}))
        return {"swap": "back", "usedMB": round(used), "totalMB": round(total)}
    if share < SWAP_HIGH or st.get("active"):
        return {"swap": "high" if st.get("active") else "ok", "usedMB": round(used), "totalMB": round(total)}
    mem = browser_memory(reg, rows)
    listing = ", ".join(f"{x['label']} {x['mb'] / 1024:.1f} GB" + ("" if x["idleMinutes"] else " (stays up)") for x in mem) or "—"
    notify("RainbowOMMA", t("bo.swap_high", used=f"{used / 1024:.1f}", total=f"{total / 1024:.1f}", browsers=listing))
    for name, a in reg.items():
        if any(x["agent"] == name for x in mem):
            log(a, f"swap {used / 1024:.1f} of {total / 1024:.1f} GB in use — agent browsers: {listing}")
            break
    rainbow_receipts.write("browser-owner", "swap-high", None, "heal", "warned", usedMB=round(used), totalMB=round(total),
                           browsers={x["agent"]: x["mb"] for x in mem})
    atomic_write(SWAP_STATE, json.dumps({"active": True, "since": now_iso(), "usedMB": round(used), "totalMB": round(total),
                                         "browsers": mem}, ensure_ascii=False))
    return {"swap": "warned", "usedMB": round(used), "totalMB": round(total), "browsers": mem}


def job_leftovers(reg):
    """heal's part (#55): the tabs a finished job left pending — a session that ended can't answer for them — close once
    their grace ran out, in every agent browser that is up. Never one another client drives, never the last tab."""
    out = []
    for name, a in reg.items():
        if a.get("managedBy") or not rainbow_tabs.has_pending(SHARED, name):
            continue
        try:
            if not healthy(a):
                continue
            with cdp_for(a, timeout=10) as c:
                r = rainbow_tabs.job_close(c, SHARED, name, only_expired=True)
        except Exception as exc:
            out.append({"agent": name, "status": "unknown", "why": type(exc).__name__})
            continue
        if r.get("closed"):
            rainbow_receipts.write("browser-owner", "job-close", name, "heal", "closed", tabs=len(r["closed"]))
            out.append({"agent": name, "closed": r["closed"]})
    return out


def heal(reg):
    """keep every agent's colors: a CLOSED browser whose theme is gone (Chrome Sync, a settings reset) gets it back now
    (windowless install, under its lock); an OPEN one is never restarted from here — one notification, and its next start
    puts it back. A Chrome update is recorded, with one notification on whether every theme and Dock applet is in place."""
    check_due_tabs(reg)
    idle = auto_idle(reg)                    # first: a browser it stops gets its colors back in this same run
    updates = auto_update(reg)               # then: a browser behind the Chrome on disk restarts on it, when it is safe
    jobs = job_leftovers(reg)                # and: a finished job's tabs nobody kept, once their grace ran out (#55)
    try:
        swap = swap_alert(reg)               # and: swap nearly full → said once per event, with each browser's memory
    except Exception as exc:
        swap = {"swap": "unknown", "why": type(exc).__name__}
    out = []
    for name, a in reg.items():
        if a.get("managedBy") or a.get("noTheme"):
            continue
        st = load(a)
        if (st.get("theme") == theme_key(a) and theme_saved(a)
                and not any(k in st for k in ("themeMissingSince", "themeMissingRuns", "themePending", "themeEscalatedAt"))):
            out.append({"agent": name, "theme": "ok"})            # nothing to write: no lock needed
            continue
        try:                                     # every write below is under the agent's lock, on a state read under it —
            lk = open_lock(a["lock"])            # never over a stop the person made a moment ago (offByHuman, lastStop)
        except OSError:
            out.append({"agent": name, "theme": "busy"})
            continue
        with lk:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                out.append({"agent": name, "theme": "busy"})
                continue
            st = load(a)
            if st.get("theme") == theme_key(a) and theme_saved(a):
                if any(st.pop(k, None) is not None for k in ("themeMissingSince", "themeMissingRuns", "themePending", "themeEscalatedAt")):
                    save(a, st)
                out.append({"agent": name, "theme": "ok"})
                continue
            if profile_unsafe(a):
                out.append({"agent": name, "theme": "profile-unsafe"})
                continue
            v = view(a, st=st, rows=processes())   # under the lock: a start that just finished is seen
            if v["roots"] or v.get("profileBusy"):
                stays = bool(a.get("stayUp"))           # a stayUp browser never stops by itself: its next start is the person's
                if not st.get("themeMissingSince"):
                    st["themeMissingSince"] = now_iso()
                    notify("RainbowOMMA", t("bo.heal_missing_stays" if stays else "bo.heal_missing_open", label=a["label"], agent=name))
                    log(a, "heal: theme missing while the browser is open — " + ("it stays up: told the person, once, to restart it"
                                                                                 if stays else "put back on the next start"))
                st["themeMissingRuns"] = int(st.get("themeMissingRuns") or 0) + 1
                st["themePending"] = True            # re-applied at the next stop — the idle one included
                gone = _iso_ago(st["themeMissingSince"]) or 0
                again = _iso_ago(st.get("themeEscalatedAt"))
                if not stays and st["themeMissingRuns"] >= THEME_ESCALATE_RUNS and (again is None or again >= 86400):
                    st["themeEscalatedAt"] = now_iso()
                    notify("RainbowOMMA", t("bo.heal_missing_still", label=a["label"], hours=int(gone // 3600)))
                    log(a, f"heal: theme still missing after {int(gone // 3600)} h of open browser — told the human again")
                save(a, st)
                out.append({"agent": name, "theme": "missing-open", "since": st.get("themeMissingSince"), "runs": st["themeMissingRuns"]})
                continue
            res = ensure_theme(a, st)
            for k in ("themeMissingSince", "themeMissingRuns", "themePending", "themeEscalatedAt"):
                st.pop(k, None)
            save(a, st)
            log(a, f"heal: theme {res} while the browser was closed")
            out.append({"agent": name, "theme": res})
    if (THEMES / "human-human").exists() and not theme_clean("human-human"):     # the human loaded it into their own Chrome
        build_theme({"name": "human-human", "label": t("bo.human_label"), "color": "#B0BEC5"}, text=t("bo.human_text"),
                    title=t("bo.human_title"))
        out.append({"agent": "human", "theme": "rebuilt"})
    ver, prev = chrome_version(), None
    try:
        prev = json.loads(CHROME_VER_FILE.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        pass
    missing_apps = dock_missing(reg)
    if ver and ver != prev:
        atomic_write(CHROME_VER_FILE, json.dumps({"version": ver, "at": now_iso(), "previous": prev}, ensure_ascii=False))
        if prev:
            bad = [x["agent"] for x in out if x["theme"] not in ("ok", "kept", "installed")] + missing_apps
            notify("RainbowOMMA", t("bo.heal_chrome_ok", ver=ver) if not bad else t("bo.heal_chrome_check", ver=ver, names=", ".join(bad)))
    return {"status": "healed", "chrome": ver, "chromeChanged": bool(prev and ver != prev), "agents": out, "dockMissing": missing_apps,
            "idle": idle, "updates": updates, "swap": swap, "jobTabs": jobs}


def dock_missing(reg, folder=None):
    """the agents without their applet in the Dock group (make-dock-tray.sh: "<n> · <label> — …"); [] when there is no group.
    Names are compared NFC — a Mac file name can come back decomposed. The doctor asks the same."""
    import unicodedata
    folder = DOCK_APPS if folder is None else Path(folder)
    apps = [unicodedata.normalize("NFC", p.name) for p in folder.glob("*.app")] if folder.exists() else []
    return [x["label"] for x in reg.values()
            if apps and not any(unicodedata.normalize("NFC", f"· {x['label']} —") in n for n in apps)]


def _broker():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("rainbow_cdp_broker", str(HERE / "cdp-broker.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


MCP_TOOLS = {   # the browser MCP servers an agent can point at ITS OWN browser — never the human's (no --autoConnect, no extension)
    "devtools": lambda port: ["-y", "chrome-devtools-mcp@1.11.0", "--browserUrl", f"http://127.0.0.1:{port}"],     # pinned: it drives
    "playwright": lambda port: ["-y", "@playwright/mcp@0.0.83", "--cdp-endpoint", f"http://127.0.0.1:{port}"],      # a browser's CDP
}


def mcp_config(a, tool="devtools", fmt="json"):
    """a ready-made MCP server entry that drives the agent's own browser through its CDP port (in pipe mode: the
    broker's WebSocket, with the agent's token in its path)"""
    server = {"command": "npx", "args": MCP_TOOLS[tool](a["port"])}
    if a.get("cdp") == "pipe":
        tok = _broker().ensure_token(SHARED, a["name"])
        ws = f"ws://127.0.0.1:{a['port']}/devtools/browser/{tok}"
        server["args"] = [x if not x.startswith("http://127.0.0.1:") else ws for x in server["args"]]
        server["args"] = ["--wsEndpoint" if x == "--browserUrl" else x for x in server["args"]]
    name = f"{a['name']}-browser"
    if fmt == "claude":
        return {"status": "ok", "name": name, "command": f"claude mcp add-json --scope user {name} '{json.dumps(server)}'"}
    return {"status": "ok", "name": name, "mcpServers": {name: server}}


def tabs(reg, only=None, apply=None, scheduled=False):
    """tab housekeeping across the agents' own browsers (rainbow_tabs): a tab hot for long and stale is reloaded, then closed.
    apply=None → the registry's tabSweep.mode (dry-run unless it says apply)"""
    try:
        raw = json.loads(Path(REGISTRY).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    cfg = rainbow_tabs.config(raw)
    apply = cfg["mode"] == "apply" if apply is None else apply
    results = []
    for name, a in reg.items():
        if only and name != only:
            continue
        if a.get("managedBy") or a.get("tabSweep") is False or name in cfg["exclude"]:
            results.append({"agent": name, "status": "excluded", "tabs": []})
            continue
        try:
            lk = open_lock(a["lock"])
        except OSError:
            results.append({"agent": name, "status": "busy", "tabs": []})
            continue
        with lk:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                results.append({"agent": name, "status": "busy", "tabs": []})     # starting or stopping right now
                continue
            try:
                r = rainbow_tabs.sweep_agent(a, cfg, apply, view, SHARED, cdp_for)
                if r["status"] == "swept" and rainbow_tabs.has_pending(SHARED, name):
                    with cdp_for(a, timeout=10) as c:      # a job's tabs nobody kept, once their grace ran out (#43)
                        r["jobTabs"] = rainbow_tabs.job_close(c, SHARED, name, only_expired=True)
            except Exception as exc:
                r = {"agent": name, "status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200], "tabs": []}
        for tab in r["tabs"]:
            if not tab.get("action"):
                continue
            what = f"tab {tab['action']}{'' if tab.get('done') else ' (dry run)' if tab['action'] in ('reload', 'close') else ''}: " \
                   f"{rainbow_tabs.host(tab['url'])} at {tab['cpu']}% for {tab['hotForMinutes']} min, seen {tab['seenForHours']} h"
            log(a, what)
            if tab.get("done"):
                rainbow_receipts.write("browser-owner", f"tab-{tab['action']}", name, "tab-sweep", "done",
                                       site=rainbow_tabs.host(tab["url"]), cpu=tab["cpu"], minutes=tab["hotForMinutes"])
                if tab["action"] == "close":
                    notify("RainbowOMMA", f"{a['label']}: closed a tab that kept a CPU core busy — {rainbow_tabs.host(tab['url'])} "
                                          f"({tab['cpu']}% for {tab['hotForMinutes']} min, after a reload)")
        if r.get("gpuAlert"):
            log(a, f"GPU process at {r['gpu']}% of a core for {r['gpuHotMinutes']} min")
            notify("RainbowOMMA", f"{a['label']}: its browser's GPU process has used {r['gpu']}% of a core for "
                                  f"{r['gpuHotMinutes']} min — a tab with animation or video? `browser-owner tabs {name}`")
        results.append(r)
    counts = rainbow_tabs.summarize(results, cfg["cpuPercent"])
    out = {"status": "swept", "mode": "apply" if apply else "dry-run", "counts": counts, "agents": results}
    if scheduled:
        check_due_tabs(reg)
        prev = rainbow_tabs.daily(SHARED, counts)
        if prev and any(prev[k] for k in ("reloaded", "closed", "wouldReload", "wouldClose")):
            line = (f"tabs on {prev['day']}: {prev['reloaded']} reloaded, {prev['closed']} closed"
                    + (f" · dry run: would reload {prev['wouldReload']}, close {prev['wouldClose']}" if prev["wouldReload"] or prev["wouldClose"] else ""))
            notify("RainbowOMMA", line)
            out["daily"] = prev
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="browser-owner")
    ap.add_argument("cmd", choices=["list", "names", "windows", "status", "start", "stop", "idle-stop", "recover", "update", "finish", "front", "heal", "mcp-config", "human-theme", "human-paint",
                                    "tabs", "tab-check", "open", "job-start", "job-end", "job-keep", "job-close", "my-tabs", "presence",
                                    "ask", "stuck", "resume", "keep-holding", "holds", "recovery"])
    ap.add_argument("agent", nargs="?")
    ap.add_argument("url", nargs="*", help="open: the address to open in the agent's own browser · job-keep: the tab ids to keep")
    ap.add_argument("--why", default="", help="ask / stuck: what the agent needs from its person, in a line")
    ap.add_argument("--again", action="store_true", help="resume --by human: tell the agent once more, after the first time failed or got no answer")
    ap.add_argument("--worked", help="recovery SITE --worked FIX: that fix (reload, relogin …) got the agent past the page")
    ap.add_argument("--failed", help="recovery SITE --failed FIX: that fix didn't")
    ap.add_argument("--grace", type=float, default=rainbow_tabs.JOB_GRACE_S, help="job-end: seconds before unkept tabs close by themselves")
    ap.add_argument("--task", help="job-* / open: the task's own id, when the agent has several at once")
    ap.add_argument("--session", help="job-* / open / finish: the conversation's id")
    ap.add_argument("--parent", help="job-start: the task a sub-agent works for; its tabs go there when it ends")
    ap.add_argument("--action", type=int, help="job-keep / job-close: the number job-end gave; an answer to an earlier one changes nothing")
    ap.add_argument("--by", default="agent", help="human | keepalive | host | <agent name>")
    ap.add_argument("--allow-reopen", action="store_true", help="stop: the human closes it now, the agents may open it again")
    ap.add_argument("--tool", choices=sorted(MCP_TOOLS), default="devtools", help="mcp-config: which browser MCP server")
    ap.add_argument("--format", choices=["json", "claude"], default="json", help="mcp-config: an mcpServers entry, or a claude mcp add-json line")
    ap.add_argument("--apply", action="store_true", help="tabs: act now (reload / close), whatever tabSweep.mode says")
    ap.add_argument("--scheduled", action="store_true", help="tabs / heal: the launchd run — tabs: tabSweep.mode decides, one summary a "
                    "day; heal: prints only what changed (stamped), and rotates the logs")
    a = ap.parse_args(argv)
    me = (os.environ.get("RAINBOW_AGENT") or "").strip().lower()
    if me and a.by.strip().lower() not in (me, "agent", "keepalive"):        # an agent acts as itself — never as the human or a peer
        rainbow_receipts.write("browser-owner", a.cmd, a.agent or me, me, "refused", why=f"--by {a.by.strip().lower()}")
        print(rainbow_next.dumps({"status": "refused", "why": t("bo.act_as_self", me=me, by=a.by.strip().lower())}, ensure_ascii=False))
        return 2
    if me and a.by.strip().lower() == "agent":
        a.by = me
    try:
        reg = registry()
    except FileNotFoundError:
        print(rainbow_next.dumps({"status": "failed", "why": t("bo.no_registry", path=REGISTRY)}, ensure_ascii=False))
        return 1
    except Exception as exc:
        print(rainbow_next.dumps({"status": "failed", "why": f"registry: {type(exc).__name__}: {exc}"[:300]}, ensure_ascii=False))
        return 1
    if a.cmd == "human-paint":
        if me:                                                    # the human's own Chrome: never painted by an agent
            print(rainbow_next.dumps({"status": "refused", "why": f"you are {me}: only the human's own launcher paints the human's Chrome"}))
            return 2
        out = human_paint()
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return 0 if out["status"] in ("painted", "unchanged", "skipped") else 2
    if a.cmd == "human-theme":
        d = build_theme({"name": "human-human", "label": t("bo.human_label"), "color": "#B0BEC5"}, text=t("bo.human_text"),
                        title=t("bo.human_title"))
        print(rainbow_next.dumps({"status": "built", "folder": str(d)}, ensure_ascii=False))
        return 0
    if a.cmd == "tabs":
        only = (a.agent or "").strip().lower() or None
        if me and only != me:                                     # an agent sweeps its own browser only
            print(rainbow_next.dumps({"status": "refused", "why": f"you are {me}: `browser-owner tabs {me}` sweeps your own tabs only"}))
            return 2
        if only and only not in reg:
            print(rainbow_next.dumps({"status": "failed", "why": t("bo.unknown_agent", agent=repr(only), names=", ".join(reg))}, ensure_ascii=False))
            return 1
        try:
            print(rainbow_next.dumps(tabs(reg, only, True if a.apply else None, a.scheduled), ensure_ascii=False))
            return 0
        except Exception as exc:   # one JSON answer, always
            print(rainbow_next.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
            return 1
    if a.cmd == "tab-check":
        if me and me != (a.agent or "").strip().lower():
            print(rainbow_next.dumps({"status": "refused", "why": f"you are {me}: `browser-owner tab-check {me}` asks your own tabs only"}))
            return 2
        ag = reg.get((a.agent or "").strip().lower())
        if not ag:
            print(rainbow_next.dumps({"status": "failed", "why": t("bo.unknown_agent", agent=repr(a.agent), names=", ".join(reg))}, ensure_ascii=False))
            return 1
        try:
            got = check_tabs(ag)
            print(rainbow_next.dumps({"status": "checked", "agent": ag["name"], **got} if got else {"status": "not-checked", "agent": ag["name"], "browser": view(ag)["status"]}, ensure_ascii=False))
            return 0 if got else 1
        except Exception as exc:   # one JSON answer, always
            print(rainbow_next.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
            return 1
    if a.cmd == "heal":
        try:
            res = heal(reg)
            for x in res["agents"]:
                if x["theme"] not in ("ok", "kept"):
                    rainbow_receipts.write("browser-owner", "heal", x["agent"], "heal", x["theme"])
            if a.scheduled:                  # the launchd job: changes only (and a daily heartbeat), stamped, logs rotated
                rainbow_receipts.quiet_print("heal", res)
            else:
                print(rainbow_next.dumps(res, ensure_ascii=False))
            return 0
        except Exception as exc:   # one JSON answer, always
            print(rainbow_next.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
            return 1
    if a.cmd == "presence":                  # is the human at the Mac? (the same answer every tool uses)
        print(rainbow_next.dumps(rainbow_presence.presence(), ensure_ascii=False))
        return 0
    if a.cmd == "names":
        # plain words for shell callers (kill-chrome --all): the agents this owner may stop — no JSON parsing in bash
        print(" ".join(n for n, x in reg.items() if not x.get("managedBy")))
        return 0
    if a.cmd == "windows":
        # the agent browsers running now, by the name their window carries (--window-name) — what the Dock's "Agents"
        # applet lists, so a minimized agent window can be found by name (#77)
        try:
            rows = processes()
            up = [x for x in reg.values() if view(x, rows=rows).get("status") == "up"]
            print(rainbow_next.dumps({"windows": [{"agent": x["name"], "label": x["label"], "color": x["color"],
                                                   "window": f"{x['label']}-CDP"} for x in up]}, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(rainbow_next.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
            return 1
    if a.cmd == "list" or (a.cmd == "status" and not a.agent):
        try:
            rows = processes()
            print(rainbow_next.dumps({"agents": [view(x, rows=rows) for x in reg.values()]}, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(rainbow_next.dumps({"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
            return 1
    if a.cmd == "holds":                                          # who waits for their person (the menu bar reads this)
        print(rainbow_next.dumps({"holds": rainbow_hold.holds(), "pings": rainbow_hold.pings(), "keepWarm": rainbow_keepwarm.last()}, ensure_ascii=False))
        return 0
    if a.cmd == "recovery":                                       # what fixed a stuck page on that site, for every agent
        site = (a.agent or "").strip().lower()
        if not site:
            print(rainbow_next.dumps({"status": "failed", "why": "recovery SITE [--worked FIX | --failed FIX]"}))
            return 1
        out = rainbow_hold.record_recovery(site, a.worked or a.failed, bool(a.worked)) if (a.worked or a.failed) else rainbow_hold.recovery(site)
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return 0
    if a.cmd == "update" and (a.agent or "").strip().lower() == "all":    # the one button — the human's only
        if a.by.strip().lower() != "human":
            print(rainbow_next.dumps({"status": "refused", "why": t("bo.update_all_human")}, ensure_ascii=False))
            return 2
        try:
            code, out = update_all(reg, "human")
        except Exception as exc:   # one JSON answer, always
            code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    ag = reg.get((a.agent or "").strip().lower())
    if not ag:
        print(rainbow_next.dumps({"status": "failed", "why": t("bo.unknown_agent", agent=repr(a.agent), names=", ".join(reg))}, ensure_ascii=False))
        return 1
    try:
        key = rainbow_tabs.task_key(a.task, a.session)
        rainbow_tabs.task_key(a.parent)
        if a.parent and not a.task:
            raise ValueError("--parent goes with --task")
    except ValueError as exc:
        print(rainbow_next.dumps({"status": "failed", "why": str(exc)}, ensure_ascii=False))
        return 1
    if a.cmd == "my-tabs":                                        # every tab and whose it is: the agent's own, or its person's question
        try:
            if me and me != ag["name"]:
                code, out = 2, {"status": "refused", "why": f"you are {me}: only {ag['name']} or its person"}
            elif not healthy(ag):
                code, out = 1, {"status": "down", "why": t("bo.front_down", label=ag["label"])}
            else:
                with cdp_for(ag, timeout=10) as c:
                    code, out = 0, rainbow_tabs.my_tabs(c, SHARED, ag["name"])
        except Exception as exc:   # one JSON answer, always
            code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    if a.cmd == "status":
        out = dict(view(ag), log=ag["log"], idleMinutes=ag.get("idleMinutes") or 0, **({"hold": rainbow_hold.get(ag["name"])}
                                                                                    if rainbow_hold.get(ag["name"]) else {}))
        if out.get("tabHealth") and me in ("", ag["name"]):      # the sites: for the human and the agent itself; a peer sees counts
            out["tabHealth"] = rainbow_tabhealth.read(SHARED, ag["name"], out["roots"], sites=True)
        if out.get("status") == "up" and ag.get("idleMinutes") and not ag.get("managedBy"):
            try:                                 # the idle clock heal goes by: when it last worked here, and what that was
                at, what = activity(ag, load(ag))
                out["lastActivity"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(at)), "what": what,
                                       "minutesAgo": int(max(0.0, time.time() - at) // 60)}
            except Exception as exc:
                out["lastActivity"] = {"unknown": type(exc).__name__}
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return 0
    if a.cmd == "mcp-config":
        print(rainbow_next.dumps(mcp_config(ag, a.tool, a.format), ensure_ascii=False))
        return 0
    if a.cmd in ("job-start", "job-end", "job-keep", "job-close"):   # a job's tabs (#43): the agent's own, through its own CDP
        try:
            if a.cmd == "job-keep":
                code, out = 0, rainbow_tabs.job_keep(SHARED, ag["name"], a.url or [], key=key, action=a.action)
            elif not healthy(ag):
                code, out = 1, {"status": "down", "why": t("bo.front_down", label=ag["label"])}
            else:
                with cdp_for(ag, timeout=10) as c:
                    if a.cmd == "job-start":
                        code, out = 0, rainbow_tabs.job_start(c, SHARED, ag["name"], key=key, session=a.session, parent=a.parent)
                    elif a.cmd == "job-end":
                        code, out = rainbow_tabs.job_end(c, SHARED, ag["name"], max(0.0, min(a.grace, 3600.0)),
                                                         activate=not rainbow_presence.presence()["present"], key=key)
                    else:
                        code, out = 0, rainbow_tabs.job_close(c, SHARED, ag["name"], activate=not rainbow_presence.presence()["present"],
                                                                   key=key, action=a.action)
            code = {"stale": 2, "refused": 2, "failed": 1}.get(out.get("status"), code)
        except Exception as exc:   # one JSON answer, always
            code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
        if out.get("closed"):
            rainbow_receipts.write("browser-owner", "job-close", ag["name"], ag["name"], "closed", tabs=len(out["closed"]))
        if out.get("closedFromLastJob"):
            rainbow_receipts.write("browser-owner", "job-close", ag["name"], "job-start", "closed", tabs=len(out["closedFromLastJob"]))
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    if a.cmd == "keep-holding":              # releaseAfterMinutes, resumeOnMinimize: the person wants this hold to wait for their Continue
        if me or a.by.strip().lower() != "human":
            print(rainbow_next.dumps({"status": "refused", "why": t("bo.keep_human")}, ensure_ascii=False))
            return 2
        out = {"status": "kept" if rainbow_hold.keep_holding(ag["name"]) else "not-held"}
        rainbow_receipts.write("browser-owner", a.cmd, ag["name"], a.by, out["status"])
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return 0
    if a.cmd in ("ask", "stuck", "resume"):  # waiting for its person (rainbow_hold): the agent itself, or the person
        if me and me != ag["name"]:
            print(rainbow_next.dumps({"status": "refused", "why": f"you are {me}: only {ag['name']} or its person"}, ensure_ascii=False))
            return 2
        if a.cmd == "resume":
            person = not me and a.by.strip().lower() == "human"
            if a.again:
                was = None
                out = {"status": "told-again" if person and rainbow_hold.again(ag["name"]) else "nothing-to-send"}
            else:
                was = rainbow_hold.resume(ag["name"], person=person, command=bool(ag["onResume"]))
                out = {"status": "resumed" if was else "not-held", **({"was": was["state"]} if was else {})}
            if person and (was or out["status"] == "told-again"):       # the lift is done and stays, whatever becomes of the ping
                try:
                    if ag["onResume"]:
                        rainbow_hold.send_later(ag["name"], ag["onResume"])
                except Exception:
                    pass
                out["told"] = (rainbow_hold.ping(ag["name"]) or {}).get("status")
        else:
            h = rainbow_hold.hold(ag["name"], "needs-permission" if a.cmd == "ask" else "stuck", a.why, by=a.by)
            out = {"status": "held", "state": h["state"], "next": t("bo.held_next", agent=ag["name"])}
        rainbow_receipts.write("browser-owner", a.cmd, ag["name"], a.by, out["status"], why=a.why or None)
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return 0
    if a.cmd == "finish":                    # a session ended: off by default, or stayUp on its one tab
        if me and me != ag["name"]:
            code, out = 2, {"status": "refused", "why": t("bo.idle_not_yours", by=me, label=ag["label"])}
        else:
            ag["peers"] = list(reg)
            try:
                with open_lock(ag["lock"]) as lk:
                    fcntl.flock(lk, fcntl.LOCK_EX)
                    code, out = do_finish(ag, a.by if a.by != "agent" else ag["name"], a.session)
            except Exception as exc:   # one JSON answer, always
                code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
        rainbow_receipts.write("browser-owner", "finish", ag["name"], a.by, out.get("status"), closed=len(out.get("closed") or []))
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    if a.cmd == "front":                     # the human's request; changes nothing the owner keeps, so no lock
        code, out = do_front(ag, a.by)
        rainbow_receipts.write("browser-owner", "front", ag["name"], "human", out.get("status"), restored=out.get("restored"))
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    if ag.get("managedBy"):
        print(rainbow_next.dumps({"status": "refused", "why": t("bo.managed", label=ag["label"], by=ag["managedBy"])}, ensure_ascii=False))
        return 2
    ag["peers"] = list(reg)
    try:
        lk = open_lock(ag["lock"])
    except OSError as exc:
        print(rainbow_next.dumps({"status": "failed", "why": f"lock: {type(exc).__name__}: {exc}"[:200]}, ensure_ascii=False))
        return 1
    with lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(rainbow_next.dumps({"status": "busy", "why": t("bo.busy")}, ensure_ascii=False))
            return 1
        fn = {"start": do_start, "stop": do_stop, "idle-stop": do_idle_stop, "recover": do_recover, "open": do_open,
              "update": do_update}[a.cmd]
        try:
            code, out = fn(ag, a.by.strip().lower(), a.allow_reopen) if a.cmd == "stop" else \
                fn(ag, (a.url or [""])[0], a.by.strip().lower(), key) if a.cmd == "open" else fn(ag, a.by.strip().lower())
        except Exception as exc:   # one JSON answer, always
            code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
    rainbow_receipts.write("browser-owner", a.cmd, ag["name"], a.by.strip().lower(), out.get("status"), why=out.get("why"))
    print(rainbow_next.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__))); __import__("rainbow_help").handle(__file__)   # --help: one shape, never acts
    sys.exit(main())
