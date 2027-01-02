#!/usr/bin/env python3
"""rainbowomma-doctor — is everything RainbowOMMA needs in place on this Mac? Changes nothing.

    rainbowomma-doctor            one line per check: ✓ ok · ✗ needed and missing (with the fix) · – optional and missing
    rainbowomma-doctor --json     the same as one JSON answer
    rainbowomma-doctor logs [--since 2026-11-01] [-n 200]   every log RainbowOMMA writes, as one timeline
    rainbowomma-doctor status [--json]   the running system: agents, presence, ports, Office, recent errors — each problem with its fix

Exit codes: 0 everything needed is in place · 1 something needed is missing.
"""
from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # -I drops the script's folder; the message catalog lives beside it
from rainbow_i18n import t  # noqa: E402

MAC = sys.platform == "darwin"


def _load(name, file):
    loader = importlib.machinery.SourceFileLoader(name, str(HERE / file))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def check(name, ok, detail="", fix="", needed=True):
    return {"check": name, "ok": bool(ok), "needed": needed, "detail": detail, "fix": "" if ok else fix}


def osa_ok(script):
    """→ True ok · False refused (no permission) · None could not tell"""
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    if r.returncode == 0:
        return True
    return False if "-1743" in (r.stderr or "") or "not allowed" in (r.stderr or "").lower() else None


# Inventory of user-level settings only. A hook can be present but disabled.
GUARD_CLIENTS = {
    "Claude Code": ("~/.claude/settings.json", "PreToolUse"),
    "Codex CLI": ("~/.codex/hooks.json", "PreToolUse"),
    "Gemini CLI": ("~/.gemini/settings.json", "BeforeTool"),
    "Cursor": ("~/.cursor/hooks.json", "beforeShellExecution"),
}


def guard_config(path, event):
    try:
        config = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        groups = config.get("hooks", {}).get(event, [])
        if not isinstance(groups, list):
            return "unknown"
        result = "missing"
        for group in groups:
            for entry in group.get("hooks", [group]):
                command = entry.get("command")
                if not isinstance(command, str) or "rainbowomma-guard" not in command:
                    continue
                # This is an inventory. Never execute shell fragments or evaluate user regexes.
                words = shlex.split(command)
                if len(words) != 1 or Path(words[0]).name != "rainbowomma-guard":
                    result = "unknown"
                    continue
                if event == "PreToolUse":
                    matcher = group.get("matcher", "")
                    if matcher not in ("", "*", ".*"):
                        if not isinstance(matcher, str) or not re.fullmatch(r"\^?\w+(?:\|\w+)*\$?", matcher):
                            result = "unknown"
                            continue
                        if "Bash" not in matcher.strip("^$").split("|"):
                            if result == "missing":
                                result = "other_tool"
                            continue
                return "configured"
        return result
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError, AttributeError, TypeError):
        return "unknown"


def guard_checks():
    for client, (path, event) in GUARD_CLIENTS.items():
        state = guard_config(path, event)
        advice = t("dr.probe_hint") if client in ("Claude Code", "Codex CLI") else t("dr.guard_manual")
        if client == "Codex CLI":
            advice += " " + t("dr.trust")
        detail = t("dr.config_" + state) + " · " + path
        if state == "configured":
            detail += " · " + advice
        if state == "missing":
            advice = t("dr.guard_fix") + " " + advice
        yield dict(check(t("dr.guard_client", client=client), state == "configured", detail,
                         advice, needed=False),
                   client=client, configuration=state, verification="unverified")


def run_checks(launch_agents=None):
    out = [check(t("dr.python"), sys.version_info >= (3, 9), sys.version.split()[0], t("dr.python_fix"))]
    bo = _load("rainbow_browser_owner", "browser-owner.py")
    try:
        reg = bo.registry()
        out.append(check(t("dr.registry"), True, t("dr.agents", n=len(reg), names=", ".join(reg))))
    except FileNotFoundError:
        reg = {}
        out.append(check(t("dr.registry"), False, str(bo.REGISTRY), t("bo.no_registry", path=bo.REGISTRY)))
    except Exception as exc:
        reg = {}
        out.append(check(t("dr.registry"), False, f"{type(exc).__name__}: {exc}"[:200], t("dr.registry_fix")))
    for app in sorted({a["chrome_app"] for a in reg.values() if not a.get("managedBy")}):
        out.append(check(t("dr.chrome", app=Path(app).name), not MAC or Path(app).exists(), app, t("dr.chrome_fix", app=Path(app).name)))
    root = bo.SHARED
    try:
        (root / "logs").mkdir(parents=True, exist_ok=True)
        probe = root / "logs" / ".doctor"
        probe.write_text("ok"); probe.unlink()
        out.append(check(t("dr.state"), True, str(root)))
    except OSError as exc:
        out.append(check(t("dr.state"), False, f"{root}: {exc}", t("dr.state_fix", path=root)))
    try:
        iv = json.loads((root / "installed-version").read_text())
        out.append(check(t("dr.version"), bool(iv.get("version")), f'{iv.get("version")} ({iv.get("source")}, {iv.get("at")})',
                         t("dr.version_fix"), needed=False))
    except (OSError, ValueError, AttributeError):
        out.append(check(t("dr.version"), False, str(root / "installed-version"), t("dr.version_fix"), needed=False))
    for tool in ("browser-owner", "office-owner", "port-owner", "proc-owner", "rainbowomma-guard", "rainbow_i18n.py"):
        out.append(check(t("dr.tool", tool=tool), (HERE / tool).exists(), str(HERE / tool), t("dr.tool_fix")))
    if MAC:
        ok = osa_ok('tell application "System Events" to get name of first process whose frontmost is true')
        out.append(check(t("dr.system_events"), ok is not False, "" if ok else t("dr.unknown") if ok is None else "-1743",
                         t("dr.system_events_fix")))
        hid = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True).stdout if shutil.which("ioreg") else ""
        out.append(check(t("dr.hid"), "HIDIdleTime" in hid, "", t("dr.hid_fix"), needed=False))
    else:
        out.append(check(t("dr.macos"), False, sys.platform, t("dr.macos_fix"), needed=False))
    for app in ("Microsoft Word", "Microsoft Excel"):
        out.append(check(t("dr.app", app=app), Path(f"/Applications/{app}.app").exists(), "", t("dr.app_fix", app=app), needed=False))
    cua = os.environ.get("CUA_DRIVER") or ("/Applications/CuaDriver.app/Contents/MacOS/cua-driver"
                                          if Path("/Applications/CuaDriver.app").exists() else shutil.which("cua-driver"))
    out.append(check(t("dr.cua"), bool(cua), cua or "", t("dr.cua_fix"), needed=False))
    la = Path(launch_agents or os.path.expanduser("~/Library/LaunchAgents"))
    for label, flag in (("com.rainbowomma.agent-office-sweep", "--with-sweep"), ("com.rainbowomma.heal", "--with-heal")):
        other = job_scheduled(la, label)
        out.append(check(t("dr.job", label=label), bool(other), "" if other in (True, None) else str(other), t("dr.job_fix", flag=flag), needed=False))
    out.extend(guard_checks())
    tray = Path(os.path.expanduser(os.environ.get("RAINBOW_DOCK_APPS") or "~/Applications/RainbowOMMA"))   # the agents' group in the Dock (#77)
    apps = sorted(tray.glob("*.app")) if tray.is_dir() else []
    docked = None
    if MAC and apps:
        try:
            docked = str(tray) in subprocess.run(["defaults", "read", "com.apple.dock", "persistent-apps"], capture_output=True,
                                                 text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            docked = None
    try:                                                  # the same per-agent check heal makes, so the two never disagree
        missing = _load("rainbow_browser_owner_dock", "browser-owner.py").dock_missing(reg, tray)
    except Exception:
        missing = []
    out.append(check(t("dr.dock"), bool(apps) and docked is not False and not missing,
                     t("dr.dock_detail", n=len(apps), agents=len(reg)) + ("" if docked is None else " · " + t("dr.dock_in" if docked else "dr.dock_out"))
                     + (" · " + t("dr.dock_missing", names=", ".join(missing)) if missing else ""),
                     t("dr.dock_fix"), needed=False))
    mb = menubar_state()
    if mb["plugin"]:                                      # the menu bar item was installed: is there a SwiftBar to show it?
        out.append(check(t("dr.menubar"), mb["swiftbar"], str(mb["plugin"]), t("dr.menubar_fix", folder=mb["plugin"].parent), needed=False))
    stays = sorted(n for n, a in reg.items() if not a.get("idleMinutes") and not a.get("managedBy") and not a.get("stayUp"))
    out.append(check(t("dr.idle_policy"), not stays, t("dr.idle_stays", names=", ".join(stays)) if stays else t("dr.idle_all"),
                     t("dr.idle_fix"), needed=False))
    for h in hermes_findings(reg):                       # only agents whose row names their Hermes config
        out.append(check(t("dr.hermes", agent=h["agent"]), h["ok"], h["what"], h["fix"]))
    return out


# ── Hermes and browser MCPs: the agent works in its own browser (#78, #79) ──
BROWSER_MCP = re.compile(r"@playwright/mcp|chrome-devtools-mcp|mcp-server-puppeteer|puppeteer-mcp")
ATTACHED = re.compile(r"--cdp-endpoint|--browserUrl|--browser-url|--wsEndpoint|--ws-endpoint")
LOOPBACK_PORT = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\]):(\d+)")


def yaml_block(text, key):
    """the lines under a top-level `key:` in a YAML file (enough for Hermes' config; no YAML library on a stock Mac)"""
    out, on = [], False
    for ln in text.splitlines():
        if on:
            if not ln.strip() or ln[:1] in (" ", "\t") or ln.lstrip().startswith("#"):
                out.append(ln)
                continue
            break
        if re.match(rf"^{re.escape(key)}:\s*(?:#.*)?$", ln):
            on = True
    return "\n".join(out)


def yaml_value(block, key):
    m = re.search(rf"^\s*{re.escape(key)}:\s*(\S.*?)\s*(?:#.*)?$", block, re.M)
    return m.group(1).strip().strip("'\"") if m else None


def yaml_children(block):
    """{name: its lines} for each entry right under a block (mcp_servers → one per server)"""
    kids, name, buf, ind = {}, None, [], None
    for ln in block.splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        cur = len(ln) - len(ln.lstrip())
        ind = cur if ind is None else ind
        m = re.match(r"^\s*([^\s:#'\"][^:]*|'[^']+'|\"[^\"]+\"):\s*(.*)$", ln)
        if cur == ind and m:
            if name:
                kids[name] = "\n".join(buf)
            name, buf = m.group(1).strip().strip("'\""), [m.group(2)]
        elif name:
            buf.append(ln)
    if name:
        kids[name] = "\n".join(buf)
    return kids


SWIFTBAR_APPS = ("/Applications/SwiftBar.app", "~/Applications/SwiftBar.app")


def menubar_state(root=None, apps=SWIFTBAR_APPS):
    """{"plugin": the RainbowOMMA menu bar script install.sh --with-menubar wrote (its own folder, or SwiftBar's plugin
    folder) or None, "swiftbar": SwiftBar is installed} — the script alone shows nothing: SwiftBar runs it"""
    root = Path(os.path.expanduser(root or os.environ.get("RAINBOW_HOME") or "~/.rainbowomma"))
    folders = [root / "swiftbar"]
    pd = os.environ.get("RAINBOW_SWIFTBAR_DIR")           # tests (and anyone) name the plugin folder; else SwiftBar's own setting
    if pd is None:
        try:
            pd = subprocess.run(["defaults", "read", "com.ameba.SwiftBar", "PluginDirectory"], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pd = ""
    if pd:
        folders.insert(0, Path(os.path.expanduser(pd)))
    plugin = next((f for d in folders if d.is_dir() for f in sorted(d.glob("rainbowomma.*.sh"))), None)
    return {"plugin": plugin, "swiftbar": any(Path(os.path.expanduser(a)).exists() for a in apps)}


JOB_WORK = {"com.rainbowomma.heal": ({"browser-owner"}, "heal"), "com.rainbowomma.tabs": ({"browser-owner"}, "tabs"),
            "com.rainbowomma.agent-office-sweep": ({"agent-office", "office-owner"}, "sweep")}


def job_scheduled(la, label):
    """the job is there: True under its own name, the other label when the same work runs under another name (an install
    from before the jobs had these names — install.sh keeps it too), or False"""
    la = Path(la)
    tools, cmd = JOB_WORK.get(label, (set(), None))
    import plistlib
    own = la / f"{label}.plist"
    if own.exists():                                      # a file by that name must be a real job for that work
        try:
            d = plistlib.loads(own.read_bytes())
            args = [str(x) for x in (d.get("ProgramArguments") or [d.get("Program") or ""])]
            if not cmd or ({Path(x).name.removesuffix(".py") for x in args} & tools and cmd in args):
                return True
        except Exception:
            pass
    if not cmd or not la.is_dir():
        return False
    import plistlib
    for f in sorted(la.glob("*.plist")):
        try:
            d = plistlib.loads(f.read_bytes())
        except Exception:
            continue
        args = [str(x) for x in (d.get("ProgramArguments") or [d.get("Program") or ""])]
        if {Path(x).name.removesuffix(".py") for x in args} & tools and cmd in args:
            return d.get("Label") or f.stem
    return False


TOKEN = None    # tests replace it: (agent) -> its broker token


def pipe_url_ok(url, agent, port):
    """a pipe-mode agent's address: exactly ws://127.0.0.1:<its port>/devtools/browser/<its token> (compared, never shown)"""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(url).strip())
        tok = TOKEN(agent) if TOKEN else _load("rainbow_cdp_broker_doc", "cdp-broker.py").read_token(
            Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or "~/.rainbowomma")), agent)
    except Exception:
        return False
    import hmac
    return (u.scheme == "ws" and u.hostname in ("127.0.0.1", "localhost") and u.port == int(port) and bool(tok)
            and u.path.startswith("/devtools/browser/") and hmac.compare_digest(u.path.rsplit("/", 1)[-1], tok))


def redact(url):
    """an address with any token in its path hidden"""
    return re.sub(r"(/devtools/browser/)[^\s/'\"]+", r"\1…", str(url))


def hermes_findings(reg, read=None):
    """each agent with "hermesConfig" in browsers.json: does its Hermes work in the agent's own browser? → [{agent, ok, what, fix}]"""
    read = read or _read
    by_port = {a["port"]: n for n, a in reg.items()}
    out = []
    for name, a in reg.items():
        path = a.get("hermesConfig")
        if not path:
            continue
        own = a["port"]
        text = read(path)
        if not text:
            out.append({"agent": name, "ok": False, "what": t("dr.hermes_unread", path=path), "fix": t("dr.hermes_path_fix")})
            continue
        bad = []
        cdp = yaml_value(yaml_block(text, "browser"), "cdp_url")
        fix = t("dr.hermes_cdp_fix", path=path, own=own, agent=name)
        if not cdp:
            bad.append((t("dr.hermes_no_cdp"), fix))
        else:
            m = LOOPBACK_PORT.search(cdp)
            port = int(m.group(1)) if m else None
            if port != own:
                other = by_port.get(port)
                bad.append((t("dr.hermes_cdp_other", other=other, port=port) if other else t("dr.hermes_cdp_wrong", url=redact(cdp), own=own), fix))
            elif a.get("cdp") == "pipe" and not pipe_url_ok(cdp, name, own):   # only the broker's WebSocket with its token
                bad.append((t("dr.hermes_cdp_pipe", url=redact(cdp)), t("dr.hermes_cdp_pipe_fix", agent=name)))
        for server, body in yaml_children(yaml_block(text, "mcp_servers")).items():
            if not BROWSER_MCP.search(body):
                continue
            tool = "playwright" if "playwright" in body else "devtools"
            mfix = t("dr.mcp_fix", agent=name, tool=tool)
            if not ATTACHED.search(body):
                bad.append((t("dr.mcp_stray", server=server), mfix))
            else:
                m = LOOPBACK_PORT.search(body)
                port = int(m.group(1)) if m else None
                if port is not None and port != own:
                    bad.append((t("dr.mcp_other", server=server, other=by_port[port]) if by_port.get(port)
                                else t("dr.mcp_wrong_port", server=server, port=port, own=own), mfix))
                elif a.get("cdp") == "pipe":
                    w = re.search(r"wss?://[^\s'\"]+", body)
                    if not (w and pipe_url_ok(w.group(0), name, own)):
                        bad.append((t("dr.mcp_pipe", server=server), t("dr.hermes_cdp_pipe_fix", agent=name)))
        if not bad:
            out.append({"agent": name, "ok": True, "what": redact(cdp), "fix": ""})   # a pipe token is never shown
        for what, f in bad:
            out.append({"agent": name, "ok": False, "what": what, "fix": f})
    return out


def stray_browsers(rows, reg, own=None):
    """every Chrome (any flavor) that is neither the human's nor a registry agent's — a browser MCP started without
    --cdp-endpoint, a test run … → [{pid, profile, agent (who started it, if known), via (which MCP, if seen)}]"""
    bo = _load("rainbow_browser_owner_s", "browser-owner.py")
    own = own or {}
    cmds = {pid: (ppid, cmd) for pid, ppid, cmd in rows}
    personal = [os.path.realpath(str(x)) for x in bo.PERSONAL]
    out = []
    for pid, ppid, cmd in rows:
        if not bo.CHROME_ANY.search(cmd) or " --type=" in cmd:
            continue
        if any(a["dir_re"].search(cmd) for a in reg.values()):
            continue                                                   # an agent's own browser
        m = re.search(r"--user-data-dir=(.+?)(?=\s--|$)", cmd)
        prof = os.path.realpath(os.path.expanduser(m.group(1))) if m else None
        if prof is None or any(prof == x or prof.startswith(x + os.sep) for x in personal):
            continue                                                   # the human's Chrome
        via, p, seen = None, ppid, set()
        while p in cmds and p not in seen and p > 1:
            seen.add(p)
            c = cmds[p][1]
            if "@playwright/mcp" in c or "mcp-server-playwright" in c:
                via = "Playwright MCP"
            elif "chrome-devtools-mcp" in c:
                via = "Chrome DevTools MCP"
            elif "puppeteer" in c.lower():
                via = "Puppeteer"
            if via:
                break
            p = cmds[p][0]
        who = (own.get(pid) or ("human", "none"))[0]
        out.append({"pid": pid, "profile": prof, "agent": who if who in reg else None, "via": via})
    return out


def stray_problem(sb):
    who = (f", started by {sb['agent']}" if sb["agent"] else "") + (f" through {sb['via']}" if sb["via"] else "")
    what = f"a Chrome outside RainbowOMMA (pid {sb['pid']}{who}): no colors, no owner, no idle-stop"
    if sb["agent"]:
        tool = "playwright" if sb["via"] == "Playwright MCP" else "devtools"
        fix = (f"browser-owner mcp-config {sb['agent']} --tool {tool}  (point its MCP at its own browser), "
               f"then stop that Chrome: proc-owner kill {sb['pid']} --by human")
    else:
        fix = f"proc-owner whose {sb['pid']}  (who started it) — a browser MCP without --cdp-endpoint starts a Chrome of its own"
    return {"what": what, "fix": fix}


def _read(path):
    try:
        return Path(os.path.expanduser(path)).read_text(encoding="utf-8")
    except OSError:
        return ""


def _json(*argv, timeout=30):
    """one tool's JSON answer (the last line it prints), or {} — the status screen asks the tools, it never guesses"""
    try:
        r = subprocess.run([str(HERE / argv[0]), *argv[1:]], capture_output=True, text=True, timeout=timeout)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {}


def _ago_min(iso):
    import time
    try:
        return int((time.time() - time.mktime(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))) // 60)
    except (ValueError, TypeError):
        return None


BAD_STATUS = ("refused", "failed", "blocked", "busy", "blocked-by-dialog")


def status():
    """the running system on one screen: → {"agents", "ports", "presence", "office", "errors", "problems"}; each problem
    has a fix. Read-only: it only asks the tools."""
    problems = []
    listing = _json("browser-owner", "list").get("agents", [])
    agents = []
    fixes = {"hung": "browser-owner recover {a} --by {a}", "blocked": "port-owner who {port}  (something else answers on its port)",
             "profile-busy": "a Chrome outside the owner uses its profile — close it, then browser-owner start {a} --by {a}"}
    for v in listing:
        a, st = v.get("agent"), v.get("status")
        quiet = _ago_min(v.get("idleSince")) if st == "up" else None
        row = {"agent": a, "status": st, "cdp": v.get("cdp", "port"), "port": v.get("port"), "color": v.get("color"),
               "themePending": v.get("themePending", False), "offByHuman": v.get("offByHuman", False),
               "idle": f"{quiet}/{v['idleMinutes']} min" if quiet is not None and v.get("idleMinutes") else None}
        th = v.get("tabHealth") or {}
        if th.get("notAnswering"):
            row["tabs"] = f"{th['notAnswering']} of {th['pages']} tabs don't answer" + (f" ({th['crashed']} crashed)" if th.get("crashed") else "")
            problems.append({"what": f"{a}: {row['tabs']}",
                             "fix": f"look at its window: answer a message it shows, or reload the tab (which ones: browser-owner status {a})"})
        agents.append(row)
        if st in fixes:
            problems.append({"what": f"{a}: browser {st}", "fix": fixes[st].format(a=a, port=v.get("port"))})
        if v.get("updatePending"):
            problems.append({"what": f"{a}: its browser runs Chrome {v.get('version')} — {v.get('installedVersion')} is installed",
                             "fix": f"browser-owner update {a} --by human  (every agent at once: browser-owner update all --by human; "
                                    "at a set time: \"browserUpdate\" in browsers.json)"})
        if row["themePending"]:
            problems.append({"what": f"{a}: its colors are missing while its browser is open",
                             "fix": f"stop and start it when it suits you (browser-owner stop {a} --by human; desk icon to open)"})
    try:
        bo_ = _load("rainbow_browser_owner_swap", "browser-owner.py")
        use = bo_.swap_usage()
        if use and use[1] > 0 and use[0] / use[1] >= bo_.SWAP_HIGH:
            mem = bo_.browser_memory(bo_.registry())
            problems.append({"what": f"swap {use[0] / 1024:.1f} of {use[1] / 1024:.1f} GB in use — agent browsers: "
                                     + (", ".join(f"{x['agent']} {x['mb'] / 1024:.1f} GB" for x in mem) or "none running"),
                             "fix": "stop the agent browsers you don't need now (browser-owner stop <agent> --by human); "
                                    "give each an idleMinutes so it stops by itself"})
    except Exception:
        pass
    ports = _json("port-owner", "list")
    presence = _json("browser-owner", "presence")
    office = _json("office-owner", "apps").get("apps", {})
    root = Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or str(Path.home() / ".rainbowomma")))
    try:
        temps = json.loads((root / "state" / "doc_leases").parent.joinpath("office_temps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        temps = []
    if temps:
        problems.append({"what": f"{len(temps)} temp cop{'y' if len(temps) == 1 else 'ies'} left open in Office by failed conversions",
                         "fix": "office-owner sweep  (closes them, then quits an idle Office it launched)"})
    import rainbow_receipts
    recent = [r for r in rainbow_receipts.read(n=400) if r.get("status") in BAD_STATUS and (_ago_min(r.get("at")) or 0) <= 24 * 60]
    if any(r.get("status") == "blocked-by-dialog" for r in recent[-5:]):
        problems.append({"what": "Word showed a dialog that blocked a conversion", "fix": "close the dialog in Word (or quit Word), then retry"})
    try:
        po = _load("rainbow_proc_owner_s", "proc-owner.py")
        preg = po.registry()
        rows, own = po.ownership(preg)
        strays = stray_browsers(rows, preg, own)
    except Exception:
        strays = []
    problems += [stray_problem(x) for x in strays]
    return {"agents": agents, "strays": strays, "ports": {"leases": len(ports.get("leases", [])), "byAgent": {
                n: sum(1 for x in ports.get("leases", []) if x.get("agent") == n) for n in ports.get("ranges", {})}},
            "presence": presence, "office": {k: {"launchedBy": v.get("launchedBy"), "running": v.get("running"),
                                                 "inflight": v.get("inflight")} for k, v in office.items()},
            "officeTemps": len(temps), "errors": [{k: r.get(k) for k in ("at", "tool", "action", "agent", "status", "why")} for r in recent[-5:]],
            "errors24h": len(recent), "problems": problems}


def print_status(s):
    print("Agents")
    for a in s["agents"] or [{"agent": "—", "status": "no agents (browsers.json)"}]:
        extra = " · ".join(x for x in (a.get("tabs"), a.get("cdp") == "pipe" and "pipe", a.get("idle") and f"idle {a['idle']}",
                                       a.get("offByHuman") and "closed by the human", a.get("themePending") and "colors missing") if x)
        print(f"  {a['agent']:<10} {a['status']:<14} {extra}")
    pr = s["presence"] or {}
    print(f"Presence   {'here' if pr.get('present') else 'away' if pr else 'unknown'} ({pr.get('why', '—')})")
    print(f"Ports      {s['ports']['leases']} leased" + "".join(f" · {n} {c}" for n, c in s["ports"]["byAgent"].items() if c))
    print("Office     " + (", ".join(f"{k} {'running' if v['running'] else 'not running'} ({v['launchedBy'] or '—'})"
                                     for k, v in s["office"].items()) or "nothing launched by office-owner")
          + (f" · {s['officeTemps']} temp copies left" if s["officeTemps"] else ""))
    print(f"Errors     {s['errors24h']} in the last 24 h")
    for e in s["errors"]:
        print(f"  {str(e.get('at'))[11:16]} {e.get('agent') or '—'}: {e.get('tool')} {e.get('action')} → {e.get('status')}"
              + (f" — {str(e.get('why'))[:90]}" if e.get("why") else ""))
    if s["problems"]:
        print("Needs attention")
        for p in s["problems"]:
            print(f"  ✗ {p['what']}\n    → {p['fix']}")
    else:
        print("Nothing needs attention.")


TS = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]\s?(.*)$")


def log_files():
    """every log RainbowOMMA writes: $RAINBOW_HOME/logs, and an agent's own `log` when browsers.json puts it elsewhere"""
    root = Path(os.path.expanduser(os.environ.get("RAINBOW_HOME") or str(Path.home() / ".rainbowomma")))
    files = sorted((root / "logs").glob("*.log")) if (root / "logs").is_dir() else []
    try:
        reg = json.loads(Path(os.environ.get("BROWSER_OWNER_REGISTRY") or HERE / "browsers.json").read_text(encoding="utf-8"))
        for row in (reg.get("agents") or {}).values():
            if isinstance(row, dict) and isinstance(row.get("log"), str):
                f = Path(os.path.expanduser(row["log"]))
                if f.is_file() and f not in files:
                    files.append(f)
    except (OSError, ValueError, AttributeError):
        pass
    return files


def merged_logs(since="", n=200):
    """→ [(time, file, line)] from every log, oldest first: "[YYYY-mm-dd HH:MM:SS] …" lines and JSON lines with "at";
    a line without a time (an old job's stdout) can't be placed, and is counted, not shown"""
    got, untimed = [], 0
    for f in log_files():
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for ln in lines:
            m = TS.match(ln)
            if m:
                when, text = m.group(1).replace(" ", "T"), m.group(2)
            elif ln.startswith("{"):
                try:
                    d = json.loads(ln)
                    when, text = str(d.get("at") or "")[:19], ln
                except ValueError:
                    when = ""
            else:
                when = ""
            if not when:
                untimed += bool(ln.strip())
                continue
            if when >= since:
                got.append((when, f.name, text))
    got.sort(key=lambda x: x[0])
    return got[-n:] if n else got, untimed


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["guard-probe"]:
        # An active PreToolUse hook stops this exact call before the shell runs.
        print(json.dumps({"status": "unverified", "tool": "Bash", "fix": t("dr.probe_failed")}, ensure_ascii=False))
        return 1
    if argv[:1] == ["status"]:                   # rainbowomma-doctor status [--json]: the running system on one screen
        sys.path.insert(0, str(HERE))
        st = status()
        if "--json" in argv:
            print(json.dumps({"status": "attention" if st["problems"] else "ok", **st}, ensure_ascii=False))
        else:
            print_status(st)
        return 1 if st["problems"] else 0
    if argv[:1] == ["logs"]:                     # rainbowomma-doctor logs [--since 2026-11-01] [-n 200]
        lp = argparse.ArgumentParser(prog="rainbowomma-doctor logs")
        lp.add_argument("--since", default=""); lp.add_argument("-n", type=int, default=200)
        la = lp.parse_args(argv[1:])
        rows, untimed = merged_logs(la.since.replace(" ", "T"), la.n)
        for when, name, text in rows:
            print(f"{when}  {name}  {text}")
        if untimed:
            print(f"({untimed} lines without a time were left out)")
        return 0
    ap = argparse.ArgumentParser(prog="rainbowomma-doctor")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    checks = run_checks()
    bad = [c for c in checks if c["needed"] and not c["ok"]]
    if a.json:
        print(json.dumps({"status": "problems" if bad else "ok", "checks": checks}, ensure_ascii=False))
    else:
        for c in checks:
            mark = "✓" if c["ok"] else ("✗" if c["needed"] else "–")
            line = f"{mark} {c['check']}" + (f" — {c['detail']}" if c["detail"] else "")
            print(line + (f"\n    → {c['fix']}" if c["fix"] else ""))
        print(t("dr.summary_bad", n=len(bad)) if bad else t("dr.summary_ok"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__))); __import__("rainbow_help").handle(__file__)   # --help: one shape, never acts
    sys.exit(main())
