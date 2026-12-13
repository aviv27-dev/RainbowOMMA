#!/usr/bin/env python3
"""agent-office / office-owner — the ONE owner of the shared Office/PDF apps an AI agent touches.

    office-owner open|save|close|renew --agent NAME <file> · office-owner pdf --agent NAME <file.docx> [--out file.pdf] [--force] [--clean | --with-markup]
    office-owner xlsx --agent NAME <book.xlsx> [--out other.xlsx] [--pdf sheet.pdf] [--force]   formulas recalculated by Excel
    office-owner sweep [--max-age-h 3] [--dry-run] · office-owner list · office-owner apps

A document is closed only if the agent leased it, nobody had it open before, and the app says it is saved (checked in the
same AppleScript that closes it). `pdf` converts through the real Word, on a uniquely named temp copy closed by name, so
parallel conversions never touch the human's documents. Before Word is asked, a damaged file is refused (it would open a
dialog that blocks every later conversion), and a dialog already open in Word is reported as blocked-by-dialog; a stuck
Word that office-owner launched is quit once (saving ask, at most every 10 minutes) and the conversion retried once.
Temp copies a failure leaves open are recorded, and the sweep closes them before it decides whether to quit. An app is
quit only if office-owner itself launched it, after 10 idle minutes with no documents open — an app that was already
running is the human's and is never quit. A failure always says why (a timeout too), with the AppleScript error number.
Exit codes: 0 done · 3 left open · 2 refused (a damaged file) · 1 failure (blocked-by-dialog included).
"""
from __future__ import annotations

import argparse
import re
import zipfile
import fcntl
import shutil
import json
import tempfile
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I drops the script's folder; the message catalog lives beside it
import rainbow_receipts  # noqa: E402
from rainbow_i18n import t  # noqa: E402
import rainbow_next  # noqa: E402

ROOT = Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or str(Path.home() / ".rainbowomma")))   # logs, state, work folder
LEASES = ROOT / "state" / "doc_leases"
LOG = ROOT / "logs" / "agent-office.log"
SEP = "␞"          # ␞ — never inside a file path, unlike ", "
APPS = {
    # AppleScript app name · collection · how to read a document's POSIX path · "is it safe to close" · close statement
    "word": ("Microsoft Word", "documents", "POSIX path of (full name of d as text)", "saved of d", "close d saving no"),
    "excel": ("Microsoft Excel", "workbooks", "POSIX path of (full name of d as text)", "saved of d", "close d saving no"),
    "acrobat": ("Adobe Acrobat", "documents", "POSIX path of (file alias of d)", "not (modified of d)", "close d saving no"),
    "preview": ("Preview", "documents", "path of d", "not (modified of d)", "close d saving no"),
}
EXT_APP = {".doc": "word", ".docx": "word", ".rtf": "word", ".xls": "excel", ".xlsx": "excel", ".csv": "excel", ".pdf": "acrobat"}
RUN = None   # tests replace it: (script) -> (code, stdout)
TIMEOUT_S = 20
APPS_STATE = LEASES.parent / "office_apps.json"     # app → {launchedBy, pid, launchedAt, lastActivity}
INFLIGHT = LEASES.parent / "office_inflight"         # one file per running conversion: {app, pid}
TEMPS = LEASES.parent / "office_temps.json"           # [{app, name, pid, at}] — every temp copy office-owner opened, until it is closed
OUTPUTS = LEASES.parent / "office_outputs.json"       # path → [size, mtime_ns] of each file office-owner wrote, as it left it
# On by default: --out / --pdf stay in the source document's folder, and --force replaces only a file office-owner wrote
# itself and nobody changed since. OFFICE_CONFINE=0 turns it off — the human's setting; the guard refuses an agent setting it.
CONFINE = os.environ.get("OFFICE_CONFINE", "1") != "0"
RECOVER = LEASES.parent / "office_recover.json"       # app → when office-owner last quit a stuck copy of it (once per 10 min)
RECOVER_EVERY_S = 600
RETRY_ERRNO = {-1712, -1708, -609, -600}               # timed out · "missing value" · connection invalid · not running
IDLE_QUIT_S = 600
PDF_TIMEOUT_S = 100
WORD_DIR = Path(os.environ.get("OFFICE_WORD_DIR") or (ROOT / "word-convert"))
APP_BIN = {"word": "/Microsoft Word.app/Contents/MacOS/", "excel": "/Microsoft Excel.app/Contents/MacOS/",
           "acrobat": "/Adobe Acrobat.app/Contents/MacOS/", "preview": "/Preview.app/Contents/MacOS/"}
PGREP = None   # tests replace it: (app) -> pid | None
APP_NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .+_-]{0,59}$")
SUITES = {      # how an added app is asked for its documents: AppleScript's standard suite, or Microsoft Office's
    "standard": ("documents", "path of d", "not (modified of d)", "close d saving no"),
    "office": (None, "POSIX path of (full name of d as text)", "saved of d", "close d saving no"),
}
OFFICE_COLLECTIONS = ("documents", "workbooks", "presentations")


def add_apps(spec):
    """more document apps than the built-in four, from OFFICE_EXTRA_APPS (JSON) — the human's setting, never an agent's:
        {"textedit": {"app": "TextEdit", "extensions": [".txt"]},
         "powerpoint": {"app": "Microsoft PowerPoint", "suite": "office", "collection": "presentations", "extensions": [".pptx"]}}
    An added app is asked with fixed AppleScript expressions (SUITES) — the setting chooses among them, it never supplies
    script text. A built-in app can't be replaced; a bad entry is skipped and named in the answer. → the keys skipped."""
    skipped = []
    try:
        rows = json.loads(spec) if isinstance(spec, str) else spec
    except ValueError:
        return ["(not JSON)"]
    if not isinstance(rows, dict):
        return ["(not an object)"]
    for key, row in rows.items():
        key = str(key).strip().lower()
        name = str((row or {}).get("app") or "").strip() if isinstance(row, dict) else ""
        suite = str(row.get("suite") or "standard") if isinstance(row, dict) else ""
        coll = str(row.get("collection") or "documents") if isinstance(row, dict) else ""
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", key) or key in BUILTIN_APPS or not APP_NAME_OK.match(name)
                or suite not in SUITES or (suite == "office" and coll not in OFFICE_COLLECTIONS)):
            skipped.append(key or "?")
            continue
        base, path_of, saved, close = SUITES[suite]
        APPS[key] = (name, coll if suite == "office" else base, path_of, saved, close)
        APP_BIN[key] = f"/{name}.app/Contents/MacOS/"
        for ext in row.get("extensions") or []:
            ext = str(ext).strip().lower()
            if re.fullmatch(r"\.[a-z0-9]{1,10}", ext) and ext not in BUILTIN_EXT:
                EXT_APP[ext] = key
    return skipped


BUILTIN_APPS, BUILTIN_EXT = frozenset(APPS), frozenset(EXT_APP)
EXTRA_SKIPPED = add_apps(os.environ["OFFICE_EXTRA_APPS"]) if os.environ.get("OFFICE_EXTRA_APPS") else []


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(LOG), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {' '.join(str(msg).split())}\n")     # one line: a path can't forge more
    except OSError:
        pass


def osa(script, timeout=None):
    """→ (code, stdout) — or, on a failure, (code, the reason osascript gave); a hang (a dialog, a permission prompt) is a
    failure, never an answer — and a failure always says why"""
    if RUN:
        return RUN(script)
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout or TIMEOUT_S)
        if r.returncode:                       # the reason is on stderr (e.g. "Microsoft Word got an error: …") — say it
            return r.returncode, ((r.stderr or "").strip() or (r.stdout or "").strip() or f"osascript exit {r.returncode} with no message")
        return r.returncode, (r.stdout or "").strip()
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {int(timeout or TIMEOUT_S)} s (osascript)"


ERRNO = re.compile(r"\((-\d{2,5})\)\s*$|error number (-\d{2,5})", re.M)


def failure(code, msg):
    """→ (reason, AppleScript error number or None): never empty; the number is read from the text, which is localized"""
    msg = (msg or "").strip()
    m = ERRNO.search(msg)
    errno = int(m.group(1) or m.group(2)) if m else None
    if code == 124 and not msg:
        msg = "timeout (osascript)"
    return (msg or f"exit {code} with no message")[:300], errno


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def norm(p):
    try:
        return os.path.realpath(os.path.expanduser(str(p)))
    except Exception:
        return str(p)


def running(app):
    code, out = osa(f'tell application "System Events" to (name of processes) contains {q(APPS[app][0])}')
    if code != 0:
        return None
    return out.strip() == "true"


def open_paths(app):
    """the POSIX paths of every open document · [] = the app is not running · None = could not tell (never "gone")"""
    r = running(app)
    if r is None:
        return None
    if not r:
        return []
    name, coll, path_of, _, _ = APPS[app]
    # by index, not `repeat with d in (every document)`: Word sometimes answers that form with -1708 ("every document
    # doesn't understand count") for as long as it runs, while `count of documents` and `document i` keep working
    script = (f'with timeout of {TIMEOUT_S - 5} seconds\ntell application {q(name)}\nset out to {{}}\n'
              f'repeat with i from 1 to (count of {coll})\ntry\nset d to {coll[:-1]} i\nset end of out to ({path_of})\non error\nset end of out to "?"\nend try\nend repeat\n'
              f'set AppleScript\'s text item delimiters to {q(SEP)}\nreturn ((count of out) as text) & {q(SEP)} & (out as text)\nend tell\nend timeout')
    code, out = osa(script)
    if code != 0:
        return None
    n, _, rest = out.partition(SEP)
    if not n.strip().isdigit():
        return None
    paths = rest.split(SEP) if int(n) else []
    if len(paths) != int(n) or any(p in ("?", "missing value", "") for p in paths):
        return None            # one document the app cannot place → the whole list is untrusted
    return sorted({f for p in paths for f in forms(p)})


def forms(path):
    """the spellings one file can have: as given (absolute) and resolved — /var vs /private/var, a symlinked folder"""
    a = os.path.abspath(os.path.expanduser(str(path)))
    return sorted({a, norm(a)})


def close_if_saved(app, paths):
    """ONE AppleScript: find the document at one of these spellings of ONE path; if exactly one and it is saved → close it.
    → closed|unsaved|ambiguous|gone|unknown. A document whose path can't be read yet (still loading) makes "no hit" unknown,
    never gone."""
    r = running(app)
    if r is None:
        return "unknown"
    if not r:
        return "gone"
    name, coll, path_of, saved_expr, close_stmt = APPS[app]
    plist = "{" + ", ".join(q(p) for p in paths) + "}"
    script = (f'with timeout of {TIMEOUT_S - 5} seconds\ntell application {q(name)}\nset hits to {{}}\nset unread to 0\n'
              f'repeat with i from 1 to (count of {coll})\ntry\nset d to {coll[:-1]} i\nif {plist} contains ({path_of}) then set end of hits to i\n'
              f'on error\nset unread to unread + 1\nend try\nend repeat\n'
              f'if (count of hits) is 0 and unread > 0 then return "unknown"\n'
              f'if (count of hits) is 0 then return "gone"\nif (count of hits) > 1 then return "ambiguous"\nset d to {coll[:-1]} (item 1 of hits)\n'
              f'if not ({saved_expr}) then return "unsaved"\n{close_stmt}\nreturn "closed"\nend tell\nend timeout')
    code, out = osa(script)
    return out.strip() if code == 0 and out.strip() in ("closed", "unsaved", "ambiguous", "gone") else "unknown"


def save_doc(app, paths):
    """ONE AppleScript: find the document at one of these spellings of ONE path; if exactly one → save it where it is.
    → saved|ambiguous|gone|unknown. Acrobat has no plain save in its dictionary: unsupported."""
    if app == "acrobat":
        return "unsupported"
    r = running(app)
    if r is None:
        return "unknown"
    if not r:
        return "gone"
    name, coll, path_of, _saved, _close = APPS[app]
    plist = "{" + ", ".join(q(p) for p in paths) + "}"
    script = (f'with timeout of {TIMEOUT_S - 5} seconds\ntell application {q(name)}\nset hits to {{}}\n'
              f'repeat with i from 1 to (count of {coll})\ntry\nset d to {coll[:-1]} i\nif {plist} contains ({path_of}) then set end of hits to i\nend try\nend repeat\n'
              f'if (count of hits) is 0 then return "gone"\nif (count of hits) > 1 then return "ambiguous"\nset d to {coll[:-1]} (item 1 of hits)\n'
              f'save d\nreturn "saved"\nend tell\nend timeout')
    code, out = osa(script)
    return out.strip() if code == 0 and out.strip() in ("saved", "ambiguous", "gone") else "unknown"


def cmd_save(agent, path):
    """save a document the agent leased, in place. One the human already had open (a shared lease) is theirs to save."""
    ds = mine(agent, path)
    if not ds:
        return 1, {"status": "failed", "why": t("ao.no_lease")}
    d = ds[0]
    if d.get("shared"):
        return 2, {"status": "refused", "why": "the human had this document open before you: saving it is theirs to do",
                   "next": "ask the human to save it, or work on a copy of your own"}
    res = save_doc(d["app"], d.get("paths") or forms(d["path"]))
    if res == "saved":
        touch(d["app"])
        log(f"saved {agent} {d['app']} {d['path']}")
        return 0, {"status": "saved"}
    why = {"gone": "the document is not open in the app any more", "ambiguous": "more than one open document has this path",
           "unsupported": "this app has no plain save through AppleScript — save from the app, or export a copy",
           "unknown": "the app did not answer (a dialog or a permission prompt may be open)"}[res]
    return (3 if res in ("gone", "ambiguous") else 1), {"status": "failed", "why": why}


def leases():
    out = []
    for f in sorted(LEASES.glob("*.json")) if LEASES.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not (isinstance(d, dict) and d.get("app") in APPS and isinstance(d.get("agent"), str) and isinstance(d.get("path"), str)):
                continue                  # not a lease this tool wrote: never act on it (it could name the human's document)
            d["_file"] = str(f)
            out.append(d)
        except (OSError, ValueError):
            pass
    return out


def write_lease(d):
    f = Path(d["_file"]) if d.get("_file") else LEASES / f"{d['id']}.json"
    LEASES.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + f.name + ".", suffix=".tmp", dir=str(LEASES))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({k: v for k, v in d.items() if k != "_file"}, ensure_ascii=False, indent=1))
    os.replace(tmp, f)


class leases_lock:

    def __enter__(self):
        LEASES.mkdir(parents=True, exist_ok=True)
        self.fh = open(LEASES / ".lock", "w")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def reread(d):
    """the lease as it is on disk NOW (None = gone)"""
    try:
        cur = json.loads(Path(d["_file"]).read_text(encoding="utf-8"))
        cur["_file"] = d["_file"]
        return cur
    except (OSError, ValueError):
        return None


def cmd_open(agent, path, app=None):
    p = Path(norm(path))
    if not p.exists():
        return 1, {"status": "failed", "why": t("ao.no_file", path=p)}
    app = app or EXT_APP.get(p.suffix.lower())
    if app not in APPS:
        return 1, {"status": "failed", "why": t("ao.bad_app")}
    was = app_pid(app)                       # running before we open → the human's; recorded only once the open worked
    before = open_paths(app)
    shared = before is None or any(x in before for x in forms(path))
    if not RUN:
        r = subprocess.run(["open", "-g", "-a", APPS[app][0], str(p)], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return 1, {"status": "failed", "why": (r.stderr or "open failed").strip()[:200]}
    note_use(app, "office-owner/" + agent, was)
    shown = None
    if not RUN and not shared:              # `open -g` returns before the app shows it: wait, so a close right after finds it
        want, end = set(forms(path)), time.time() + OPEN_WAIT_S
        while time.time() < end:
            now_open = open_paths(app)
            if now_open and want & set(now_open):
                shown = True
                break
            time.sleep(0.5)
        else:
            shown = False
    lease = {"id": uuid.uuid4().hex[:12], "agent": agent, "app": app, "path": str(p), "paths": forms(path), "name": p.name,
             "openedAt": time.time(), "shared": shared}
    write_lease(lease)
    log(f"open {agent} {app} {p}{' (shared — never auto-closed)' if shared else ''}")
    return 0, {"status": "opened", "lease": lease["id"], "shared": shared, **({"shown": shown} if shown is not None else {})}


def _close_lease(d, reason):
    if d.get("shared"):
        return "shared"
    paths = d.get("paths") or forms(d["path"])
    res = close_if_saved(d["app"], paths)
    fresh = time.time() - float(d.get("openedAt") or 0) < FRESH_S
    end = time.time() + CLOSE_WAIT_S
    while res in ("gone", "unknown") and fresh and time.time() < end:    # just opened: the app may still be loading it
        time.sleep(1)
        res = close_if_saved(d["app"], paths)
    if res == "gone" and fresh:
        log(f"close {d['agent']} {d['app']} {d['path']}: not shown by the app yet — lease kept ({reason})")
        return "unknown"
    if res in ("closed", "gone"):
        os.remove(d["_file"])
        if res == "closed":
            log(f"closed {d['agent']} {d['app']} {d['path']} ({reason})")
    return res


def mine(agent, path):
    fs = set(forms(path))
    return [d for d in leases() if d["agent"] == agent and fs & set(d.get("paths") or forms(d["path"]))]


def cmd_close(agent, path):
    ds = mine(agent, path)
    if not ds:
        return 1, {"status": "failed", "why": t("ao.no_lease")}
    results = [_close_lease(d, "by agent") for d in ds]
    res = next((r for r in results if r not in ("closed", "gone")), results[-1])     # one left open → say so
    return (0 if res in ("closed", "gone") else 3), {"status": res, **({"results": results} if len(results) > 1 else {})}


def cmd_renew(agent, path):
    ds = mine(agent, path)
    for d in ds:
        d["openedAt"] = time.time()
        d.pop("warned", None)
        write_lease(d)
    return (0 if ds else 1), {"status": "renewed" if ds else "no-lease", "count": len(ds)}


def drop_closed(ls, dry=False):
    """leases whose document is no longer open → dropped (dry: only reported, nothing removed)"""
    kept, dropped, cache = [], [], {}
    for d in ls:
        app = d["app"]
        if time.time() - float(d.get("openedAt") or 0) < FRESH_S:
            kept.append(d)
            continue
        if app not in cache:
            cache[app] = open_paths(app)
        now_open = cache[app]
        if now_open is not None and not (set(d.get("paths") or forms(d["path"])) & set(now_open)):
            if dry:
                dropped.append(d)
                continue
            try:
                os.remove(d["_file"])
            except OSError:
                pass
            dropped.append(d)
            log(f"lease dropped — no longer open: {d['agent']} {d['app']} {d['path']}")
        else:
            kept.append(d)
    return kept, dropped


FRESH_S = 120
OPEN_WAIT_S = 20        # open: how long to wait for the app to show the document (a cold launch takes seconds)
CLOSE_WAIT_S = 15       # close of a lease younger than FRESH_S that the app does not show yet: how long to look again


# ── office-owner: who launched each app, Word→PDF, quitting what the owner launched ──────────────────────────────────────────
def app_pid(app):
    """the app's main process id, or None"""
    if PGREP:
        return PGREP(app)
    try:
        out = subprocess.run(["pgrep", "-f", APP_BIN[app]], capture_output=True, text=True, timeout=5).stdout.split()
        return int(out[0]) if out else None
    except Exception:
        return None


def apps_state():
    try:
        return json.loads(APPS_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_apps_state(st):
    APPS_STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".office_apps.", suffix=".tmp", dir=str(APPS_STATE.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(st, ensure_ascii=False, indent=1))
    os.replace(tmp, APPS_STATE)


_UNSET = object()
CLAIM_S = 300      # a record with no pid may adopt the app's pid only this soon after the owner's own launch


def note_use(app, by, was=_UNSET):
    """was: the app's pid before the owner launched anything (None = not running) — by default, read now"""
    st = apps_state()
    rec = st.get(app) or {}
    pid = app_pid(app)
    if (pid if was is _UNSET else was) is None:
        rec = {"launchedBy": by, "launchedAt": time.time(), "pid": pid}
    elif not rec or (rec.get("pid") and rec["pid"] != pid):
        rec = {"launchedBy": "human", "seenAt": time.time(), "pid": pid}
    rec["lastActivity"] = time.time()
    st[app] = rec
    save_apps_state(st)
    return rec


def claimable(rec):
    return time.time() - float(rec.get("launchedAt") or 0) < CLAIM_S


def touch(app):
    st = apps_state()
    rec = st.get(app)
    if rec is None:
        return
    rec["lastActivity"] = time.time()
    if rec.get("pid") is None and rec.get("launchedBy") != "human" and claimable(rec):
        rec["pid"] = app_pid(app)
    st[app] = rec
    save_apps_state(st)


class inflight:
    """one file per running conversion — the sweep never quits an app with work in flight (dead pids are ignored)"""

    def __init__(self, app):
        self.app = app

    def __enter__(self):
        INFLIGHT.mkdir(parents=True, exist_ok=True)
        self.f = INFLIGHT / f"{os.getpid()}-{uuid.uuid4().hex[:8]}.json"
        self.f.write_text(json.dumps({"app": self.app, "pid": os.getpid(), "at": time.time()}), encoding="utf-8")
        return self

    def __exit__(self, *exc):
        try:
            self.f.unlink()
        except OSError:
            pass


def inflight_for(app):
    n = 0
    for f in INFLIGHT.glob("*.json") if INFLIGHT.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            os.kill(int(d["pid"]), 0)
            n += d.get("app") == app
        except (OSError, ValueError, KeyError):
            try:
                f.unlink()                 # a dead converter's record
            except OSError:
                pass
    return n


def _xml_ok(fh):
    """well-formed XML, and no DTD (an Office part never has one; none is ever expanded here)"""
    import xml.parsers.expat
    par = xml.parsers.expat.ParserCreate()

    def no_dtd(*a):
        raise ValueError("a DTD in a document part")
    par.StartDoctypeDeclHandler = no_dtd
    par.EntityDeclHandler = no_dtd
    try:
        par.ParseFile(fh)
        return True
    except (xml.parsers.expat.ExpatError, ValueError):
        return False


def preflight(path):
    """→ why Word would choke on this file (a damaged .docx opens a modal dialog that blocks every later conversion), or None"""
    ext = path.suffix.lower()
    try:
        if ext == ".docx":
            if not zipfile.is_zipfile(path):
                return "not a .docx (not a zip package)"
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                for part in ("[Content_Types].xml", "word/document.xml"):
                    if part not in names:
                        return f"damaged .docx: {part} is missing"
                    if z.getinfo(part).file_size > 512 * 1024 * 1024:
                        return f"damaged .docx: {part} is too large"
                    with z.open(part) as fh:
                        if not _xml_ok(fh):
                            return f"damaged .docx: {part} is not well-formed XML"
        elif ext == ".rtf":
            with open(path, "rb") as fh:
                if not fh.read(16).lstrip(b"\xef\xbb\xbf").startswith(b"{\\rtf"):
                    return "not an .rtf (no {\\rtf header)"
        elif ext == ".doc":
            with open(path, "rb") as fh:
                head = fh.read(8)
            if head != bytes.fromhex("d0cf11e0a1b11ae1") and not head.startswith(b"{\\rtf"):
                return "not a Word .doc (no OLE header)"
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError) as exc:
        return f"can't be read: {type(exc).__name__}: {exc}"[:200]
    return None


def app_dialog(app):
    """→ True when the app shows a modal dialog or sheet (it then blocks every AppleScript call — the sandbox's file-access
    sheet "Grant Access" too), False when it doesn't, None when that can't be told (not running, or no Accessibility
    permission for System Events)"""
    if not running(app):
        return None
    code, out = osa(f'tell application "System Events" to tell process {q(APPS[app][0])}\n'
                    'set n to count of (windows whose subrole is "AXDialog" or subrole is "AXSystemDialog")\n'
                    'repeat with w in windows\nset n to n + (count of sheets of w)\nend repeat\nreturn n as text\nend tell', 10)
    return int(out) > 0 if code == 0 and out.strip().isdigit() else None


def word_dialog():
    return app_dialog("word")


def word_stuck():
    """Word runs, shows no window at all, and doesn't answer how many documents it has"""
    if not running("word"):
        return False
    code, _ = osa('with timeout of 8 seconds\ntell application "Microsoft Word" to count of documents\nend timeout', 12)
    if code == 0:
        return False
    code, out = osa('tell application "System Events" to count of windows of process "Microsoft Word"', 10)
    return code == 0 and out.strip() == "0"


def recover_word():
    """quit a stuck Word ONCE (saving ask — never discards anyone's changes): only one office-owner launched, with no window
    open, at most once per 10 minutes. → True when it quit"""
    st = apps_state().get("word") or {}
    if not str(st.get("launchedBy", "")).startswith("office-owner/") or (st.get("pid") and st["pid"] != app_pid("word")):
        return False                                   # the human's Word is theirs to fix
    try:
        last = float(json.loads(RECOVER.read_text(encoding="utf-8")).get("word") or 0)
    except (OSError, ValueError, AttributeError):
        last = 0.0
    if time.time() - last < RECOVER_EVERY_S or not word_stuck():
        return False
    RECOVER.parent.mkdir(parents=True, exist_ok=True)
    RECOVER.write_text(json.dumps({"word": time.time()}), encoding="utf-8")
    osa('with timeout of 20 seconds\ntell application "Microsoft Word" to quit saving ask\nend timeout', 25)
    for _ in range(20):
        if app_pid("word") is None:
            break
        time.sleep(1)
    gone = app_pid("word") is None
    log(f"recover word — stuck (no window, no answer): quit {'done' if gone else 'did not finish'}")
    return gone


def note_temps(app, names, add):
    """the temp copies office-owner opened in an app (with its pid), so a failure can't leave them for ever — the sweep
    closes them before it decides whether the app may quit"""
    TEMPS.parent.mkdir(parents=True, exist_ok=True)
    pid = app_pid(app) if add else None
    with open(TEMPS.with_suffix(".lock"), "w") as lk:     # its own lock: parallel conversions, and the sweep under leases_lock
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            cur = json.loads(TEMPS.read_text(encoding="utf-8")) if TEMPS.exists() else []
            cur = [x for x in cur if isinstance(x, dict) and str(x.get("name", "")).startswith("ofc-")]
        except (OSError, ValueError):
            cur = []
        if add:
            cur += [{"app": app, "name": n, "pid": pid, "at": time.time()} for n in names]
        else:
            cur = [x for x in cur if not (x["app"] == app and x["name"] in names)]
        tmp = TEMPS.with_name(f".{TEMPS.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(cur), encoding="utf-8")
        os.replace(tmp, TEMPS)


def word_has(names):
    """→ whether Word still holds any of these documents (True when it can't say)"""
    code, out = osa(f'with timeout of 10 seconds\ntell application "Microsoft Word"\nset r to "no"\nrepeat with x in (documents as list)\n'
                    f'try\nif {{name of x}} is in {{{", ".join(q(n) for n in names)}}} then set r to "yes"\nend try\nend repeat\nreturn r\n'
                    f'end tell\nend timeout', 15)
    return not (code == 0 and out.strip() == "no")


def temps_of(app, pid):
    try:
        cur = json.loads(TEMPS.read_text(encoding="utf-8")) if TEMPS.exists() else []
    except (OSError, ValueError):
        return []
    return [x["name"] for x in cur if isinstance(x, dict) and x.get("app") == app and str(x.get("name", "")).startswith("ofc-")
            and (x.get("pid") in (None, pid))]


def note_output(dest):
    """remember a file office-owner just wrote (size and time), so a later --force can tell it from anyone else's"""
    try:
        st = Path(dest).stat()
        OUTPUTS.parent.mkdir(parents=True, exist_ok=True)
        with open(OUTPUTS.with_suffix(".lock"), "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                cur = json.loads(OUTPUTS.read_text(encoding="utf-8")) if OUTPUTS.exists() else {}
            except (OSError, ValueError):
                cur = {}
            cur = {k: v for k, v in (cur.items() if isinstance(cur, dict) else []) if k != norm(dest)}
            cur[norm(dest)] = [st.st_size, st.st_mtime_ns]
            tmp = OUTPUTS.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(dict(list(cur.items())[-500:]), ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, OUTPUTS)
    except OSError:
        pass


def wrote_it(dest):
    """is this file exactly what office-owner last wrote there?"""
    try:
        st = Path(dest).stat()
        return json.loads(OUTPUTS.read_text(encoding="utf-8")).get(norm(dest)) == [st.st_size, st.st_mtime_ns]
    except (OSError, ValueError, AttributeError):
        return False


def out_refusal(dest, src, force):
    """under OFFICE_CONFINE: why this output path is not allowed, or None"""
    if not CONFINE or norm(dest) == norm(src):
        return None
    if Path(norm(dest)).parent != Path(norm(src)).parent:
        return t("ao.out_folder", folder=Path(norm(src)).parent)
    if force and Path(dest).exists() and not wrote_it(dest):
        return t("ao.force_foreign", path=dest)
    return None


PDF_CLEAN = ('if (count of revisions of d) is not 0 then accept all revisions d\ntry\n  delete all comments d\nend try\n'
             'if (count of revisions of d) is not 0 then error "Unaccepted revisions remain"\n'
             'if (count of Word comments of d) is not 0 then error "Comments remain"\nset print revisions of d to false\n')
PDF_MARKUP = 'set print revisions of d to true\nset show revisions of d to true\n'


def pdf_policy(clean=False, with_markup=False):
    """the AppleScript run on the temp copy before it is saved as PDF — the source document is never changed.
    clean: accept every tracked change and delete every comment, and fail if any remain; with_markup: print them shown."""
    if clean and with_markup:
        raise ValueError("--clean and --with-markup are mutually exclusive")
    return PDF_MARKUP if with_markup else PDF_CLEAN if clean else ""


def cmd_pdf(agent, src, out=None, force=False, clean=False, with_markup=False):
    p = Path(norm(src))
    if not p.exists():
        return 1, {"status": "failed", "why": t("ao.no_file", path=p)}
    ext = p.suffix.lower()
    if ext not in (".doc", ".docx", ".rtf"):
        return 1, {"status": "failed", "why": t("ao.pdf_types")}
    dest = Path(norm(out)) if out else p.with_suffix(".pdf")
    if dest.suffix.lower() != ".pdf" or dest.resolve() == p.resolve():
        return 1, {"status": "failed", "why": t("ao.pdf_out")}
    if dest.exists() and not force:          # never silently replace a PDF someone already has
        return 1, {"status": "failed", "why": t("ao.pdf_exists", path=dest)}
    why = out_refusal(dest, p, force)
    if why:
        return 2, {"status": "refused", "why": why}
    policy = pdf_policy(clean, with_markup)
    bad = preflight(p)
    if bad:                                  # a damaged file opens a dialog in Word that blocks every conversion after it
        log(f"pdf REFUSED {agent} {p} ({bad})")
        return 2, {"status": "refused", "why": t("ao.damaged", detail=bad)}
    if word_dialog():
        log(f"pdf BLOCKED {agent} {p} (a dialog is open in Word)")
        return 1, {"status": "blocked-by-dialog", "why": t("ao.word_dialog")}
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    base = "ofc-pdf-" + uuid.uuid4().hex[:12]
    tmp, tmp_pdf = WORD_DIR / (base + ext), WORD_DIR / (base + ".pdf")
    shutil.copy2(p, tmp)
    with leases_lock():
        note_use("word", "office-owner/" + agent)
    names = [tmp.name, tmp_pdf.name]
    close_mine = (f'repeat with x in (documents as list)\ntry\nset n to name of x\nif n is {q(names[0])} or n is {q(names[1])} '
                  f'then close x saving no\nend try\nend repeat')
    script = (f'with timeout of {PDF_TIMEOUT_S - 10} seconds\ntell application "Microsoft Word"\nlaunch\nopen (POSIX file {q(str(tmp))})\n'
              f'set d to document {q(tmp.name)}\n{policy}save as d file name {q(str(tmp_pdf))} file format format PDF\n{close_mine}\n'
              f'end tell\nend timeout')
    ok, retried = False, False
    try:
        with inflight("word"):
            for attempt in (1, 2):
                note_temps("word", names, add=True)
                try:
                    code, msg = osa(script, PDF_TIMEOUT_S)
                    ok = tmp_pdf.exists() and tmp_pdf.stat().st_size > 0
                finally:                     # closed by name even when the conversion failed — never left in Word
                    if not ok and running("word"):
                        osa(f'with timeout of 15 seconds\ntell application "Microsoft Word"\n{close_mine}\nend tell\nend timeout')
                    if ok or not running("word") or not word_has(names):
                        note_temps("word", names, add=False)
                reason, errno = failure(code, msg)
                if ok or attempt == 2 or not (code == 124 or errno in RETRY_ERRNO):
                    break
                if word_dialog():            # a dialog — retrying would only fail again; the human closes it
                    log(f"pdf BLOCKED {agent} {p} ({reason})")
                    return 1, {"status": "blocked-by-dialog", "why": t("ao.word_dialog"), "errno": errno}
                if not recover_word():
                    break
                retried = True
                log(f"pdf retry {agent} {p} after quitting a stuck Word ({reason})")
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    with leases_lock():
        touch("word")
    if not ok:
        try:
            tmp_pdf.unlink()
        except OSError:
            pass
        log(f"pdf FAILED {agent} {p} ({reason}{', errno ' + str(errno) if errno else ''}{', after one retry' if retried else ''})")
        out_ = {"status": "failed", "why": t("ao.pdf_failed", detail=reason[:160])}
        if errno:
            out_["errno"] = errno
        return 1, out_
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_pdf), str(dest))
    note_output(dest)
    log(f"pdf {agent} {p} -> {dest}")
    return 0, {"status": "converted", "pdf": str(dest), "renderer": "Microsoft Word"}


def cmd_xlsx(agent, src, out=None, pdf=None, force=False):
    """recalculate every formula through the real Excel (a workbook written by a script has no computed values), on a
    uniquely named copy closed by name — never the human's open workbook. The result replaces the source (or goes to
    --out); --pdf also exports the active sheet."""
    p = Path(norm(src))
    if not p.exists():
        return 1, {"status": "failed", "why": t("ao.no_file", path=p)}
    ext = p.suffix.lower()
    if ext not in (".xlsx", ".xlsm", ".xls"):
        return 1, {"status": "failed", "why": t("ao.xlsx_types")}
    dest = Path(norm(out)) if out else p
    if dest.suffix.lower() != ext:
        return 1, {"status": "failed", "why": t("ao.xlsx_out", ext=ext)}
    pdf_dest = Path(norm(pdf)) if pdf else None
    if pdf_dest and pdf_dest.suffix.lower() != ".pdf":
        return 1, {"status": "failed", "why": t("ao.pdf_out")}
    if pdf_dest and pdf_dest.exists() and not force:
        return 1, {"status": "failed", "why": t("ao.pdf_exists", path=pdf_dest)}
    if dest != p and dest.exists() and not force:
        return 1, {"status": "failed", "why": t("ao.pdf_exists", path=dest)}
    why = out_refusal(dest, p, force) or (pdf_dest and out_refusal(pdf_dest, p, force))
    if why:
        return 2, {"status": "refused", "why": why}
    if app_dialog("excel"):                  # a dialog already open blocks every call — say so now, not after a long timeout
        log(f"xlsx BLOCKED {agent} {p} (a dialog is open in Excel)")
        return 1, {"status": "blocked-by-dialog", "why": t("ao.excel_dialog", folder=WORD_DIR)}
    now_open = open_paths("excel")
    if now_open is None or set(forms(dest)) & set(now_open or []):
        return 1, {"status": "failed", "why": t("ao.xlsx_open", path=dest)}       # never write under a workbook someone has open
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    base = "ofc-xlsx-" + uuid.uuid4().hex[:12]
    tmp, tmp_pdf = WORD_DIR / (base + ext), WORD_DIR / (base + ".pdf")
    shutil.copy2(p, tmp)
    with leases_lock():
        note_use("excel", "office-owner/" + agent)
    close_mine = (f'repeat with x in (workbooks as list)\ntry\nif name of x is {q(tmp.name)} then close x saving no\nend try\nend repeat')
    export = f'save as active sheet of wb filename {q(str(tmp_pdf))} file format PDF file format\n' if pdf_dest else ""
    script = (f'with timeout of {PDF_TIMEOUT_S - 10} seconds\ntell application "Microsoft Excel"\nlaunch\n'
              f'open workbook workbook file name {q(str(tmp))}\nset wb to workbook {q(tmp.name)}\n'
              f'repeat with i from 1 to (count of worksheets of wb)\ncalculate (worksheet i of wb)\nend repeat\n'   # by index: "repeat with sh in" fails (-50)
              f'save wb\n{export}{close_mine}\nend tell\nend timeout')
    before = tmp.stat().st_mtime_ns
    try:
        with inflight("excel"):
            note_temps("excel", [tmp.name], add=True)
            ok = False
            try:
                code, msg = osa(script, PDF_TIMEOUT_S)
                ok = code == 0 and tmp.exists() and tmp.stat().st_mtime_ns != before and (not pdf_dest or (tmp_pdf.exists() and tmp_pdf.stat().st_size > 0))
            finally:
                if not ok and running("excel"):
                    osa(f'with timeout of 15 seconds\ntell application "Microsoft Excel"\n{close_mine}\nend tell\nend timeout')
                note_temps("excel", [tmp.name], add=False)
        with leases_lock():
            touch("excel")
        if not ok and app_dialog("excel"):    # e.g. the sandbox asking for the work folder: the human answers it, once
            log(f"xlsx BLOCKED {agent} {p} (a dialog is open in Excel)")
            return 1, {"status": "blocked-by-dialog", "why": t("ao.excel_dialog", folder=WORD_DIR)}
        if not ok:
            reason, errno = failure(code, msg if code else (msg or "Excel answered, but the workbook was not saved"))
            if errno == -1712:
                reason += " — " + t("ao.excel_maybe_dialog", folder=WORD_DIR)
            log(f"xlsx FAILED {agent} {p} ({reason}{', errno ' + str(errno) if errno else ''})")
            out_ = {"status": "failed", "why": t("ao.xlsx_failed", detail=reason[:160])}
            if errno:
                out_["errno"] = errno
            return 1, out_
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), str(dest))                     # replaces the source (or --out) only now, recalculated
        if dest != p:
            note_output(dest)
        res = {"status": "recalculated", "xlsx": str(dest), "renderer": "Microsoft Excel"}
        if pdf_dest:
            pdf_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp_pdf), str(pdf_dest))
            note_output(pdf_dest)
            res["pdf"] = str(pdf_dest)
        log(f"xlsx {agent} {p} -> {dest}{' + ' + str(pdf_dest) if pdf_dest else ''}")
        return 0, res
    finally:
        for f in (tmp, tmp_pdf):
            try:
                f.unlink()
            except OSError:
                pass


def idle_quit(dry=False, idle_s=None):
    """quit an app ONLY if the owner launched it (the same process), idle ≥ 10 min (idle_s: `done` passes 0 — the session
    that used it is over), no lease or conversion on it, no documents"""
    idle_s = IDLE_QUIT_S if idle_s is None else idle_s
    out, st = [], apps_state()
    for app, rec in list(st.items()):
        if app not in APPS or not isinstance(rec, dict):
            st.pop(app, None)
            continue
        pid = app_pid(app)
        if pid is None:
            st.pop(app, None)                      # not running any more — forget it
            continue
        if rec.get("launchedBy") == "human" or (rec.get("pid") and rec["pid"] != pid):
            if rec.get("pid") and rec["pid"] != pid:
                st[app] = {"launchedBy": "human", "seenAt": time.time(), "pid": pid}
            continue
        if rec.get("pid") is None:
            if not claimable(rec):                 # no pid of ours was ever seen: whoever runs it now, it is not ours
                st[app] = {"launchedBy": "human", "seenAt": time.time(), "pid": pid}
                continue
            rec["pid"] = pid
        if time.time() - float(rec.get("lastActivity") or 0) < idle_s:
            continue
        if inflight_for(app) or any(d["app"] == app for d in leases()):
            continue
        if dry:
            out.append({"app": app, "would": "quit if it has no documents"})
            continue
        name, coll = APPS[app][0], APPS[app][1]
        mine_ = temps_of(app, pid)             # temp copies a failed conversion left: office-owner's own, never leased
        close_ = (f'repeat with x in ({coll} as list)\ntry\nif {{name of x}} is in {{{", ".join(q(n) for n in mine_)}}} then close x saving no\n'
                  f'end try\nend repeat\n') if mine_ else ""
        code, res = osa(f'with timeout of 15 seconds\ntell application {q(name)}\n{close_}if (count of {coll}) is 0 then\nquit\nreturn "quit"\n'
                        f'end if\nreturn "busy " & (count of {coll})\nend tell\nend timeout')
        res = res.strip() if code == 0 else "unknown"
        if mine_ and code == 0:
            note_temps(app, mine_, add=False)
            log(f"closed {len(mine_)} leftover temp cop{'y' if len(mine_) == 1 else 'ies'} in {app}")
        if res == "quit":
            st.pop(app, None)
            log(f"quit {app} — launched by {rec.get('launchedBy')}, idle {int((time.time() - float(rec.get('lastActivity') or 0)) / 60)} min, no documents")
        out.append({"app": app, "result": res})
    if not dry:                                    # a dry run changes nothing, the forgetting included
        save_apps_state(st)
    return out


def cmd_sweep(max_age_h=3.0, dry=False):
    now, report = time.time(), []
    ls = leases()
    ls, dropped = drop_closed(ls, dry)        # a dry run says what the real one would drop, and changes nothing
    report += [{"path": d["path"], "agent": d["agent"], "app": d["app"], ("would" if dry else "result"): ("drop" if dry else "dropped")}
               for d in dropped]
    for d in ls:
        age_h = (now - float(d.get("openedAt") or now)) / 3600
        if age_h < max_age_h:
            if not dry:
                touch(d["app"])             # a live lease keeps its app "in use" — a dry run never moves the idle clock
            continue
        if dry:
            report.append({"path": d["path"], "agent": d["agent"], "app": d["app"], "ageH": round(age_h, 1), "would": "check"})
            continue
        d = reread(d)
        if not d or (now - float(d.get("openedAt") or now)) / 3600 < max_age_h:
            continue
        res = _close_lease(d, f"sweep, {age_h:.1f}h")
        if res in ("unsaved", "unknown", "ambiguous") and not d.get("warned"):
            d["warned"] = now
            write_lease(d)
            log(f"left open — {res}: {d['agent']} {d['app']} {d['path']} ({age_h:.1f}h)")
        report.append({"path": d["path"], "agent": d["agent"], "app": d["app"], "ageH": round(age_h, 1), "result": res})
    apps = idle_quit(dry)
    return 0, {"status": "swept", "items": report, "apps": apps}


def cmd_done(agent):
    """an agent's session is over: every document it leased closes — a saved one; an unsaved one is left open and said
    (never anyone's work lost) — and an app office-owner launched quits once nothing is open in it, without the 10-minute
    wait. A document the human opened, or an app they started, is never touched."""
    report = []
    for d in [x for x in leases() if x.get("agent") == agent]:
        d = reread(d)
        if not d:
            continue
        res = _close_lease(d, "session end")
        if res in ("unsaved", "unknown", "ambiguous") and not d.get("warned"):
            d["warned"] = time.time()
            write_lease(d)
            log(f"left open at session end — {res}: {d['agent']} {d['app']} {d['path']}")
        report.append({"path": d["path"], "app": d["app"], "result": res})
    return 0, {"status": "done", "items": report, "apps": idle_quit(idle_s=0)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="agent-office")
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("open"); o.add_argument("--agent", required=True); o.add_argument("--app"); o.add_argument("file")
    c = sub.add_parser("close"); c.add_argument("--agent", required=True); c.add_argument("file")
    sv = sub.add_parser("save"); sv.add_argument("--agent", required=True); sv.add_argument("file")
    r = sub.add_parser("renew"); r.add_argument("--agent", required=True); r.add_argument("file")
    s = sub.add_parser("sweep"); s.add_argument("--max-age-h", type=float, default=3.0); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--scheduled", action="store_true", help="the launchd run: print only what changed (stamped), rotate the logs")
    sub.add_parser("list")
    dn = sub.add_parser("done", help="an agent's session is over: its documents close, apps the owner launched quit")
    dn.add_argument("--agent", required=True)
    x = sub.add_parser("xlsx"); x.add_argument("--agent", required=True); x.add_argument("--out"); x.add_argument("--pdf")
    x.add_argument("--force", action="store_true"); x.add_argument("file")
    pd = sub.add_parser("pdf"); pd.add_argument("--agent", required=True); pd.add_argument("--out"); pd.add_argument("--force", action="store_true"); pd.add_argument("file")
    pg = pd.add_mutually_exclusive_group(); pg.add_argument("--clean", action="store_true", help="accept all tracked changes and delete all comments first (on the temp copy); fail if any remain")
    pg.add_argument("--with-markup", action="store_true", help="print tracked changes and comments shown")
    sub.add_parser("apps")
    a = ap.parse_args(argv)
    if getattr(a, "agent", None) is not None and rainbow_receipts.acting_as(a.agent):
        print(rainbow_next.dumps({"status": "refused", "why": rainbow_receipts.acting_as(a.agent)}, ensure_ascii=False))
        return 2
    if a.cmd in ("pdf", "xlsx"):            # NOT under the leases lock: conversions run in parallel (each its own copy)
        try:
            code, out = (cmd_pdf(a.agent.strip().lower(), a.file, a.out, a.force, a.clean, a.with_markup) if a.cmd == "pdf"
                         else cmd_xlsx(a.agent.strip().lower(), a.file, a.out, a.pdf, a.force))
        except Exception as exc:
            code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
        rainbow_receipts.write("office-owner", a.cmd, a.agent.strip().lower(), a.agent.strip().lower(), out.get("status"),
                               file=a.file, pdf=out.get("pdf"), xlsx=out.get("xlsx"), why=out.get("why"))
        print(rainbow_next.dumps(out, ensure_ascii=False))
        return code
    try:
        with leases_lock():
            if a.cmd == "apps":
                st = apps_state()
                code, out = 0, {"apps": {k: dict(v, running=app_pid(k) is not None, inflight=inflight_for(k)) for k, v in st.items()}}
            elif a.cmd == "open":
                code, out = cmd_open(a.agent.strip().lower(), a.file, a.app)
            elif a.cmd == "close":
                code, out = cmd_close(a.agent.strip().lower(), a.file)
            elif a.cmd == "save":
                code, out = cmd_save(a.agent.strip().lower(), a.file)
            elif a.cmd == "renew":
                code, out = cmd_renew(a.agent.strip().lower(), a.file)
            elif a.cmd == "sweep":
                code, out = cmd_sweep(a.max_age_h, a.dry_run)
            elif a.cmd == "done":
                code, out = cmd_done(a.agent.strip().lower())
            else:
                code, out = 0, {"leases": [{k: v for k, v in d.items() if k != "_file"} for d in leases()]}
    except Exception as exc:
        code, out = 1, {"status": "failed", "why": f"{type(exc).__name__}: {exc}"[:200]}
    if a.cmd in ("open", "close"):
        rainbow_receipts.write("office-owner", a.cmd, a.agent.strip().lower(), a.agent.strip().lower(), out.get("status"),
                               file=a.file, why=out.get("why"))
    elif a.cmd == "done":
        for x in out.get("items", []) + out.get("apps", []):
            rainbow_receipts.write("office-owner", "done", a.agent.strip().lower(), a.agent.strip().lower(), x.get("result"),
                                   file=x.get("path"), app=x.get("app"))
    elif a.cmd == "sweep" and not a.dry_run:
        for x in out.get("items", []) + out.get("apps", []):
            if x.get("result") in ("closed", "quit", "dropped"):
                rainbow_receipts.write("office-owner", "sweep", x.get("agent"), "sweep", x["result"], file=x.get("path"), app=x.get("app"))
    if a.cmd == "sweep" and a.scheduled:
        rainbow_receipts.quiet_print("sweep", out)
    else:
        print(rainbow_next.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__))); __import__("rainbow_help").handle(__file__)   # --help: one shape, never acts
    sys.exit(main())
