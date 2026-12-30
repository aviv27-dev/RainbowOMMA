#!/usr/bin/env python3
"""rainbow_settings — every option in browsers.json the panel can show and change, with its type, its default, when a change
takes effect, and one validated, locked write.

The registry parser (browser-owner registry()) stays the authority: a write is checked field by field here (strictly — the
readers fall back to a default on nonsense, so nonsense must never reach the file), then the whole file goes through
registry() on a private copy, and only then replaces browsers.json in one atomic step. A refused write leaves the file byte for
byte as it was. Fields this module doesn't know are kept as they are. One writer at a time across processes (browsers.json.lock).

    schema()                        → [{key, scope, kind, section, default, timing, editable, …}]
    values(path=None)               → {"global": {...}, "agents": {name: {...}}} as written, with the effective defaults
    apply(who, changes, path=None)  → [keys saved]; raises ValueError (the file untouched). who: an agent or "global".
                                       A value of None removes the key: the default applies again.
    apply_many(changes, expect, path=None) → {"before", "after"}; several agents at once, all or none. expect: what the person
                                       was shown as the old values — if one changed since, nothing is written. Undo is
                                       apply_many(before, after). Only BULK fields: never a name, a colour, a port, a path.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
BAD_TEXT = re.compile(r"[\x00-\x1f\x7f|\\\"]")
APP_NAME = re.compile(r"^[^\x00-\x1f\x7f|\\\"/]{1,80}$")
CHANNELS = ("stable", "beta", "dev", "canary", "cft")
DAYS = ("daily", "mon", "tue", "wed", "thu", "fri", "sat", "sun")

# timing: when a saved change is seen — "start": the agent's next browser start · "op": the next operation that reads it.
# Saving never restarts a browser.
F = dict
AGENT_FIELDS = [
    F(key="label", kind="text", max=40, section="identity", timing="start", required=True),
    F(key="color", kind="color", section="identity", timing="start", required=True),
    F(key="noTheme", kind="bool", default=False, section="identity", timing="start"),
    F(key="idleMinutes", kind="int", min=0, max=1440, default=60, section="behavior", timing="op"),
    F(key="releaseAfterMinutes", kind="int", min=0, max=1440, default=0, section="behavior", timing="op"),
    F(key="resumeOnMinimize", kind="bool", default=False, section="behavior", timing="op"),
    F(key="stayUp", kind="url", default="", section="behavior", timing="start"),
    F(key="restoreTabs", kind="choice", choices=("none", "lastJob", "all"), default="none", section="behavior", timing="start"),
    F(key="maxTabs", kind="int", min=1, max=100, default=8, section="behavior", timing="op"),
    F(key="tabSweep", kind="bool", default=True, section="behavior", timing="op", falseOnly=True),
    F(key="chrome", kind="chrome", default="stable", section="connection", timing="start"),
    F(key="cdp", kind="choice", choices=("port", "pipe"), default="port", section="connection", timing="start"),
    F(key="port", kind="int", min=9222, max=9299, section="connection", timing="start", required=True),
    F(key="ports", kind="readonly", section="connection"),      # a range change needs port-owner's leases moved: read-only
    F(key="apps", kind="apps", default={}, section="protection", timing="op"),
    F(key="keepTabs", kind="rules", default=[], section="protection", timing="op", pipeRestart=True),
    *[F(key=k, kind="readonly", section="infrastructure")
      for k in ("profile", "profileDirectory", "keepWarm", "state", "log", "launcher", "launcherEnv", "onResume", "managedBy", "hermesConfig")],
]
# what may change for several agents at once. An agent's name, colour, ports and files are its own; cdp needs changes outside
# this file too (the agent's own config), one agent at a time
BULK = ("noTheme", "idleMinutes", "releaseAfterMinutes", "resumeOnMinimize", "stayUp", "restoreTabs", "maxTabs", "tabSweep", "chrome", "apps", "keepTabs")
GLOBAL_FIELDS = [
    F(key="bookmarks", kind="choice", choices=("none", "all"), default="none", section="general", timing="start"),
    F(key="presence.idleSeconds", kind="int", min=5, max=3600, default=60, section="presence", timing="op"),
    F(key="presence.remote", kind="list", default=["rustdesk --cm", "/screensharingd"], section="presence", timing="op"),
    F(key="guardOpen", kind="choice", choices=("refuse", "report"), default="refuse", section="protection", timing="op"),
    F(key="deniedApps", kind="list", default=["Terminal", "iTerm", "iTerm2", "System Settings", "System Preferences",
                                               "Keychain Access", "Passwords", "Activity Monitor"], section="protection", timing="op"),
    F(key="sensitiveSites", kind="hosts", default=[], section="protection", timing="op"),
    F(key="authSites", kind="hosts", default=[], section="protection", timing="op"),
    F(key="humanPorts", kind="ports", default=[], section="protection", timing="op"),
    F(key="keepTabs", kind="rules", default=[], section="protection", timing="op", pipeRestart=True),
    F(key="tabSweep.mode", kind="choice", choices=("dry-run", "apply"), default="dry-run", section="tabs", timing="op"),
    F(key="tabSweep.cpuPercent", kind="float", min=0.1, max=800, default=10, section="tabs", timing="op"),
    F(key="tabSweep.gpuPercent", kind="float", min=0.1, max=800, default=15, section="tabs", timing="op"),
    F(key="tabSweep.hotMinutes", kind="float", min=0.1, max=1440, default=30, section="tabs", timing="op"),
    F(key="tabSweep.minAgeHours", kind="float", min=0.1, max=720, default=6, section="tabs", timing="op"),
    F(key="tabSweep.idleMinutes", kind="float", min=0.1, max=10080, default=120, section="tabs", timing="op"),
    F(key="tabSweep.sampleSeconds", kind="float", min=0.1, max=60, default=10, section="tabs", timing="op"),
    F(key="tabSweep.exclude", kind="list", default=[], section="tabs", timing="op"),
    F(key="browserUpdate", kind="schedule", default=None, section="updates", timing="op"),
]
for _f in AGENT_FIELDS:
    _f["scope"] = "agent"
for _f in GLOBAL_FIELDS:
    _f["scope"] = "global"


def schema():
    out = []
    for f in AGENT_FIELDS + GLOBAL_FIELDS:
        d = {k: (list(v) if isinstance(v, tuple) else v) for k, v in f.items()}
        d["editable"] = f["kind"] != "readonly"
        if f["scope"] == "agent":
            d["bulk"] = f["key"] in BULK
            d["resets"] = f["section"] in ("behavior", "protection")       # "Reset to defaults" on an agent's page
        out.append(d)
    return out


def field(scope, key):
    for f in AGENT_FIELDS if scope == "agent" else GLOBAL_FIELDS:
        if f["key"] == key:
            return f
    return None


def _get(d, key):
    for part in key.split("."):
        if not isinstance(d, dict) or part not in d:
            return None
        d = d[part]
    return d


def _set(d, key, value):
    parts = key.split(".")
    for part in parts[:-1]:
        if not isinstance(d.get(part), dict):
            d[part] = {}
        d = d[part]
    if value is None:
        d.pop(parts[-1], None)
    else:
        d[parts[-1]] = value


def _hosts(v, f):
    out = []
    for x in _strs(v, f):
        h = x.lower().lstrip("*.")
        if not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*", h):
            raise ValueError(f"{f['key']}: {x!r} is not a host name")
        out.append(x.lower())
    return out


def _strs(v, f):
    if not isinstance(v, list) or len(v) > 200:
        raise ValueError(f"{f['key']}: a list of up to 200 lines")
    out = []
    for x in v:
        if not isinstance(x, str) or not x.strip() or len(x) > 200 or re.search(r"[\x00-\x1f\x7f]", x):
            raise ValueError(f"{f['key']}: every line is text of up to 200 characters")
        if x.strip() not in out:
            out.append(x.strip())
    return out


def coerce(f, v):
    """the value as it goes into the file, or None (remove the key); ValueError on anything else"""
    k, kind = f["key"], f["kind"]
    if kind == "readonly":
        raise ValueError(f"{k} is read-only here")
    if v is None:
        if f.get("required"):
            raise ValueError(f"{k} is required")
        return None
    if kind == "text":
        if not isinstance(v, str) or not v.strip() or len(v.strip()) > f["max"] or BAD_TEXT.search(v):
            raise ValueError(f"{k}: up to {f['max']} characters, without control characters, |, \\ or \"")
        return v.strip()
    if kind == "color":
        if not isinstance(v, str) or not HEX.match(v):
            raise ValueError(f"{k}: a color is #RRGGBB")
        return v.upper()
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError(f"{k}: true or false")
        if f.get("falseOnly"):                          # "tabSweep": false opts out; true is the default — no key
            return None if v else False
        return True if v else None
    if kind in ("int", "float"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
            raise ValueError(f"{k}: a number")
        if kind == "int" and int(v) != v:
            raise ValueError(f"{k}: a whole number")
        v = int(v) if kind == "int" else float(v)
        if not f["min"] <= v <= f["max"]:
            raise ValueError(f"{k}: between {f['min']} and {f['max']}")
        return v
    if kind == "choice":
        if v not in f["choices"]:
            raise ValueError(f"{k}: one of {', '.join(f['choices'])}")
        return v
    if kind == "chrome":
        if not isinstance(v, str) or not (v.strip().lower() in CHANNELS or (v.strip().endswith(".app") and len(v) < 300
                                                                             and not re.search(r"[\x00-\x1f\x7f]", v))):
            raise ValueError(f"{k}: stable, beta, dev, canary, cft or a path to a Chrome .app")
        return v.strip().lower() if v.strip().lower() in CHANNELS else v.strip()
    if kind == "url":
        if v == "":
            return None
        u = urlsplit(v.strip()) if isinstance(v, str) else None
        if not u or u.scheme not in ("http", "https") or not u.hostname or len(v) > 500:
            raise ValueError(f"{k}: an http(s) address, or empty")
        return v.strip()
    if kind == "list":
        return _strs(v, f)
    if kind == "hosts":
        return _hosts(v, f)
    if kind == "ports":
        if not isinstance(v, list) or len(v) > 200 or not all(isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= 65535 for p in v):
            raise ValueError(f"{k}: a list of port numbers (1–65535)")
        return sorted(set(v))
    if kind == "apps":
        if not isinstance(v, dict) or len(v) > 200:
            raise ValueError(f"{k}: app → allow or deny")
        out = {}
        for app, rule in v.items():
            if not isinstance(app, str) or not APP_NAME.match(app.strip()) or rule not in ("allow", "deny"):
                raise ValueError(f"{k}: app → allow or deny")
            out[app.strip()] = rule
        return out or None
    if kind == "rules":
        import rainbow_tabs
        if not isinstance(v, list):
            raise ValueError(f"{k}: a list of rules")
        out = []
        for r in v:
            if not isinstance(r, dict) or set(r) - {"match", "keep", "why"}:
                raise ValueError(f"{k}: each rule has match, keep and why")
            r = {x: r[x] for x in ("match", "keep", "why") if r.get(x) not in (None, "")}
            if "why" in r and (not isinstance(r["why"], str) or len(r["why"]) > 80 or re.search(r"[\x00-\x1f\x7f]", r["why"])):
                raise ValueError(f"{k}: a reason is up to 80 characters")
            if "keep" in r and (isinstance(r["keep"], bool) or not isinstance(r["keep"], int) or not 1 <= r["keep"] <= 50):
                raise ValueError(f"{k}: keep is a number of tabs, 1 to 50")
            out.append(r)
        rainbow_tabs.keep_rules(out, k)                 # its own checks: a bad match or keep raises
        return out or None
    if kind == "schedule":
        if not isinstance(v, dict) or set(v) - {"day", "time"}:
            raise ValueError(f"{k}: off, or a day and a time")
        day, tm = str(v.get("day") or "").lower(), str(v.get("time") or "")
        if day not in DAYS or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            raise ValueError(f"{k}: day is daily or mon…sun, time is HH:MM")
        return {"day": day, "time": tm}
    raise ValueError(f"{k}: unknown kind")


def _registry_path(path=None):
    if path:
        return Path(path)                                # browser-owner's REGISTRY, the same default as here
    return Path(os.environ.get("BROWSER_OWNER_REGISTRY") or Path(__file__).resolve().parent / "browsers.json")


def values(path=None, raw=None):
    """what browsers.json says (or raw, already read), with each field's effective default where it says nothing"""
    if raw is None:
        raw = json.loads(_registry_path(path).read_text(encoding="utf-8"))
    out = {"global": {}, "agents": {}}
    for f in GLOBAL_FIELDS:
        got = _get(raw, f["key"])
        out["global"][f["key"]] = {"value": got if got is not None else f.get("default"), "set": got is not None}
    for name, row in (raw.get("agents") or {}).items():
        vals = {}
        for f in AGENT_FIELDS:
            got = _said(row, f["key"]) if isinstance(row, dict) else None
            dflt = f.get("default")
            if f["key"] == "restoreTabs" and got is None and row.get("stayUp"):
                dflt = "lastJob"                         # a browser that stays up brings its tab back
            if f["key"] == "ports" and got is None:
                dflt = "auto"
            if f["key"] == "launcherEnv" and isinstance(got, dict):
                got = sorted(got)                        # the names only: values can be secrets
            if f["key"] == "keepWarm" and isinstance(got, list):
                got = [r["match"] for r in got if isinstance(r, dict) and isinstance(r.get("match"), str)]    # the sites; the rest is in the file
            if f["key"] == "onResume" and isinstance(got, list):
                got = str(got[0]) if got else None       # the program only, not its words
            vals[f["key"]] = {"value": got if got is not None else dflt, "set": got is not None}
        out["agents"][name] = vals
    return out


def _indent(text):
    """the file's own indentation, so that one changed value is one changed line"""
    m = re.match(r"\s*\{[ \t]*\r?\n([ \t]+)\S", text)
    return m.group(1) if m else 1


def _said(row, key):
    """what the row says; stayUp: false is another way to say nothing"""
    got = row.get(key)
    return None if key == "stayUp" and not got else got


def write(mutate, path=None, check=None):
    """browsers.json changed by mutate(raw) under the cross-process lock; check(path) (browser-owner's registry()) runs on a
    private copy first. Anything raised leaves the file as it was."""
    path = _registry_path(path)
    lockp = path.with_name(path.name + ".lock")
    fd = os.open(str(lockp), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        old = path.read_text(encoding="utf-8")
        raw = json.loads(old)
        mutate(raw)
        text = json.dumps(raw, ensure_ascii=False, indent=_indent(old)) + "\n"
        cfd, cpath = tempfile.mkstemp(prefix=f".{path.stem}.panel-check.", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(cfd, "w", encoding="utf-8") as f:
                f.write(text)
            if check:
                check(Path(cpath))
        finally:
            Path(cpath).unlink(missing_ok=True)
        tfd, tpath = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(tfd, "w", encoding="utf-8") as f:
                f.write(text)
            try:
                os.chmod(tpath, path.stat().st_mode & 0o777)
            except OSError:
                pass
            os.replace(tpath, path)
        finally:
            Path(tpath).unlink(missing_ok=True)


def apply(who, changes, path=None, check=None):
    """save changes ({key: value}) for one agent or for "global" → the keys saved; ValueError → nothing written"""
    if not isinstance(changes, dict) or not changes or len(changes) > 50:
        raise ValueError("nothing to save")
    scope = "global" if who == "global" else "agent"
    clean = {}
    for key, v in changes.items():
        f = field(scope, key)
        if not f:
            raise ValueError(f"{key}: not a setting")
        clean[key] = coerce(f, v)

    def mutate(raw):
        if scope == "global":
            target = raw
        else:
            agents = raw.get("agents") or {}
            if who not in agents or not isinstance(agents[who], dict):
                raise ValueError(f"{who}: not registered")
            target = agents[who]
        for key, v in clean.items():
            _set(target, key, v)
        if scope == "global":                           # an emptied group goes ({"presence": {}} says nothing)
            for top in ("presence", "tabSweep"):
                if raw.get(top) == {}:
                    raw.pop(top)
    write(mutate, path, check)
    return sorted(clean)


def apply_many(changes, expect, path=None, check=None):
    """{agent: {key: value or None}} saved together, or not at all → what the file said before and says now (None: not there)"""
    if not isinstance(changes, dict) or not changes or len(changes) > 100 or not isinstance(expect, dict):
        raise ValueError("nothing to save")
    clean = {}
    for who, ch in changes.items():
        if not isinstance(ch, dict) or not ch or not isinstance(expect.get(who), dict) or set(expect[who]) != set(ch):
            raise ValueError("nothing to save")
        for key in ch:
            if key not in BULK:
                raise ValueError(f"{key}: not a setting to change for several agents")
        clean[who] = {key: coerce(field("agent", key), v) for key, v in ch.items()}
    before = {}

    def mutate(raw):
        agents = raw.get("agents") or {}
        for who, ch in clean.items():
            row = agents.get(who)
            if not isinstance(row, dict):
                raise ValueError(f"{who}: not registered")
            if row.get("managedBy"):
                raise ValueError(f"{who}: managed by another program")
            before[who] = {key: _said(row, key) for key in ch}
            for key in ch:
                if before[who][key] != expect[who][key]:
                    raise Changed(f"{who}: {key}")
            for key, v in ch.items():
                _set(row, key, v)
    write(mutate, path, check)
    return {"before": before, "after": clean}


class Changed(ValueError):
    """the file no longer says what the person was shown"""
