#!/usr/bin/env python3
"""rainbow-panel (settings, holds, controls, demo) and the menu bar's layout — a temporary home and registry; never the real one.
Run: python3 tests/test_panel.py        (the headless-page check runs only where node + playwright are installed)
"""
import http.client, importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"
ENV_BEFORE = dict(os.environ)
HOME = Path(tempfile.mkdtemp(prefix="rainbow-panel-home-"))
os.environ.update(RAINBOW_HOME=str(HOME), RAINBOW_LANG="en", RAINBOW_TRACK_ROOT="off", RAINBOW_TEST_REMOTE="",
                  RAINBOW_SWIFTBAR_DIR=tempfile.mkdtemp(prefix="rainbow-swiftbar-"))
REG = HOME / "browsers.json"
os.environ["BROWSER_OWNER_REGISTRY"] = str(REG)


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_").replace(".", "_"), str(BIN / name))
    spec = importlib.util.spec_from_loader(loader.name, loader); m = importlib.util.module_from_spec(spec); loader.exec_module(m); return m


results = []
def check(name, cond, info=""):
    results.append(bool(cond)); print(("✅ " if cond else "❌ ") + name + ("" if cond else f"  — {info}"))


RAW = {"bookmarks": "none", "somethingNew": {"kept": True},
       "agents": {"alpha": {"label": "Alpha", "port": 9222, "profile": str(HOME / "alpha"), "color": "#FB8C00", "futureKey": 7},
                  "bravo": {"label": "Bravo", "port": 9223, "profile": str(HOME / "bravo"), "color": "#1E88E5", "cdp": "pipe"}}}
REG.write_text(json.dumps(RAW, indent=1))

panel = load("rainbow-panel.py")
panel.bo.REGISTRY = REG
rs = panel.rainbow_settings
ran = []
panel.RUN = lambda *argv, timeout=60: ran.append(argv) or (0, {"status": "ok"})

import socket as _so
_fqdn, _so.getfqdn = _so.getfqdn, lambda *a: 1 / 0
srv = panel.Server(("127.0.0.1", 0), panel.H)             # fails here if the server asks DNS for a name
_so.getfqdn = _fqdn
PORT = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()


def req(method, path, body=None, host=None, key=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = {"Host": host or f"127.0.0.1:{PORT}"}
    if key is not False:
        h["X-Panel-Key"] = key or panel.KEY
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h)
    r = c.getresponse(); out = r.read(); c.close()
    try:
        return r.status, json.loads(out)
    except ValueError:
        return r.status, out.decode("utf-8", "replace")


def check_files():
    return list(HOME.glob(".browsers.panel-check.*"))


# ── the gate: every route needs the panel's own Host; every /api GET also the launch key ──
for path in ("/", "/api/state", "/api/settings", "/api/holds", "/api/queue", "/api/summary", "/api/doctor"):
    s_evil, _ = req("GET", path, host="evil.example")
    check(f"gate: GET {path} from another Host → 403", s_evil == 403, s_evil)
for path in ("/api/state", "/api/settings", "/api/holds", "/api/queue", "/api/summary", "/api/doctor"):
    s_nokey, _ = req("GET", path, key=False); s_bad, _ = req("GET", path, key="nope")
    check(f"gate: GET {path} without the key (or a wrong one) → 403", s_nokey == 403 and s_bad == 403, (s_nokey, s_bad))
s_page, page_body = req("GET", "/")
check("gate: the page itself loads on the panel's Host and carries no key", s_page == 200 and panel.KEY not in page_body, s_page)
for path in ("/api/settings", "/api/settings/many", "/api/resume", "/api/control"):
    s_p, _ = req("POST", path, {"who": "alpha"}, key=False)
    check(f"gate: POST {path} without the key → 403", s_p == 403, s_p)

# ── settings: the schema and values; a valid save; a refused one leaves the file byte for byte ──
s_set, st = req("GET", "/api/settings")
check("settings: the schema lists agent and global fields, and values carry each agent with what is set and what is default",
      s_set == 200 and any(f["key"] == "idleMinutes" and f["scope"] == "agent" for f in st["schema"])
      and any(f["key"] == "guardOpen" and f["scope"] == "global" for f in st["schema"])
      and st["values"]["agents"]["alpha"]["idleMinutes"] == {"value": 60, "set": False}
      and st["values"]["agents"]["bravo"]["cdp"] == {"value": "pipe", "set": True}, st.get("values", {}).get("agents", {}).get("alpha"))
before = REG.read_bytes()
for who, changes, why in [("alpha", {"idleMinutes": -1}, "below the range"), ("alpha", {"profile": "/x"}, "read-only"),
                          ("alpha", {"nope": 1}, "unknown field"), ("alpha", {"label": "a|b"}, "a | in the label"),
                          ("alpha", {"maxTabs": True}, "a bool for a number"), ("alpha", {"ports": "41000-41099"}, "ports is read-only in v1"),
                          ("alpha", {"color": "red"}, "not #RRGGBB"), ("ghost", {"label": "G"}, "not registered"),
                          ("../x", {"label": "G"}, "a bad name"), ("global", {"guardOpen": "maybe"}, "not a choice"),
                          ("global", {"presence.idleSeconds": 1}, "below the range"),
                          ("alpha", {"keepTabs": [{"match": "*.x.example", "keep": 99}]}, "keep above 50")]:
    s_r, r = req("POST", "/api/settings", {"who": who, "changes": changes})
    check(f"settings refused ({why}): nothing written, no check file left", s_r == 200 and not r["ok"] and REG.read_bytes() == before
          and not check_files(), (r, check_files()))
s_ok, r_ok = req("POST", "/api/settings", {"who": "alpha", "changes": {"idleMinutes": 15, "restoreTabs": "all", "label": "Alpha 2"}})
after = json.loads(REG.read_text())
check("settings: a valid agent save is written, the unknown fields kept, no check file left",
      r_ok["ok"] and after["agents"]["alpha"]["idleMinutes"] == 15 and after["agents"]["alpha"]["restoreTabs"] == "all"
      and after["agents"]["alpha"]["label"] == "Alpha 2" and after["agents"]["alpha"]["futureKey"] == 7
      and after["somethingNew"] == {"kept": True} and not check_files(), (r_ok, after["agents"]["alpha"]))
s_g, r_g = req("POST", "/api/settings", {"who": "global", "changes": {"presence.idleSeconds": 120, "bookmarks": "all",
                                                                       "browserUpdate": {"day": "sun", "time": "03:30"}}})
after = json.loads(REG.read_text())
check("settings: a valid global save — a dotted key lands in its group, a schedule as {day, time}",
      r_g["ok"] and after["presence"] == {"idleSeconds": 120} and after["bookmarks"] == "all"
      and after["browserUpdate"] == {"day": "sun", "time": "03:30"}, (r_g, after))
s_d, r_d = req("POST", "/api/settings", {"who": "alpha", "changes": {"idleMinutes": None}})
after = json.loads(REG.read_text())
check("settings: Default (null) removes the key; the value shown goes back to the default",
      r_d["ok"] and "idleMinutes" not in after["agents"]["alpha"]
      and rs.values(raw=after)["agents"]["alpha"]["idleMinutes"] == {"value": 60, "set": False}, after["agents"]["alpha"])
s_d2, r_d2 = req("POST", "/api/settings", {"who": "global", "changes": {"presence.idleSeconds": None}})
check("settings: emptying a group removes the group", r_d2["ok"] and "presence" not in json.loads(REG.read_text()))
check("settings: the registry still loads after every save", set(panel.bo.registry(REG)) == {"alpha", "bravo"})

# ── several agents at once: all or none, Undo, and never over someone else's change ──
def many(changes, expect):
    return req("POST", "/api/settings/many", {"changes": changes, "expect": expect})[1]
def rows():
    return json.loads(REG.read_text())["agents"]


def put(who, **kv):                                   # an edit from outside the panel
    raw = json.loads(REG.read_text()); raw["agents"][who].update(kv); REG.write_text(json.dumps(raw, indent=1))


put("bravo", idleMinutes=45); start = REG.read_bytes(); rows0 = rows()
m = many({"alpha": {"idleMinutes": 20}, "bravo": {"idleMinutes": 20}}, {"alpha": {"idleMinutes": None}, "bravo": {"idleMinutes": 45}})
check("many: one value for two agents, saved together; the answer says what each had",
      m["ok"] and [rows()[w]["idleMinutes"] for w in ("alpha", "bravo")] == [20, 20]
      and m["before"] == {"alpha": {"idleMinutes": None}, "bravo": {"idleMinutes": 45}}, m)
u = many(m["before"], m["after"])
check("many: Undo puts back exactly what was there — a key that was not set is gone again", u["ok"] and rows() == rows0, (u, rows()))
c = many({"alpha": {"idleMinutes": 45, "maxTabs": 12}}, {"alpha": {"idleMinutes": None, "maxTabs": None}})
put("alpha", idleMinutes=5); held = REG.read_bytes(); u2 = many(c["before"], c["after"])
check("many: Undo after someone else changed one of the values is refused, whole — their change stays",
      c["ok"] and not u2["ok"] and "alpha: idleMinutes" in u2["line"] and REG.read_bytes() == held, (c, u2))
REG.write_bytes(start)
for changes, expect, why in [
        ({"alpha": {"idleMinutes": 20}, "bravo": {"idleMinutes": 20}}, {"alpha": {"idleMinutes": None}, "bravo": {"idleMinutes": 30}}, "one of them changed meanwhile"),
        ({"alpha": {"idleMinutes": 20}, "ghost": {"idleMinutes": 20}}, {"alpha": {"idleMinutes": None}, "ghost": {"idleMinutes": None}}, "one is not registered"),
        ({"alpha": {"idleMinutes": 20}, "bravo": {"idleMinutes": -5}}, {"alpha": {"idleMinutes": None}, "bravo": {"idleMinutes": 45}}, "one value is out of range"),
        ({"alpha": {"idleMinutes": 20}}, {}, "no old value given"), ({}, {}, "nothing to change"), (["alpha"], {}, "not an object")]:
    r = many(changes, expect)
    check(f"many refused ({why}): no agent changed", not r["ok"] and REG.read_bytes() == start and not check_files(), r)
for key, v in [("label", "X"), ("color", "#000000"), ("port", 9300), ("ports", "41000-41099"), ("profile", "/x"), ("launcher", "/x"),
               ("launcherEnv", {}), ("onResume", ["x"]), ("cdp", "pipe"), ("managedBy", "x"), ("nope", 1)]:
    r = many({"alpha": {key: v}}, {"alpha": {key: rows()["alpha"].get(key)}})
    check(f"many refused: {key} is never changed for several agents", not r["ok"] and REG.read_bytes() == start, r)
check("many: the page is told which fields may be changed together",
      {f["key"] for f in rs.schema() if f.get("bulk")} == set(rs.BULK) and not {"label", "color", "port", "ports", "profile", "launcher", "cdp"} & set(rs.BULK))
raw_f = json.loads(REG.read_text()); raw_f["agents"]["alpha"]["stayUp"] = False
REG.write_text(json.dumps(raw_f, indent="\t")); was_l = REG.read_text().splitlines()
off = req("GET", "/api/settings")[1]["values"]["agents"]["alpha"]["stayUp"]
r = many({"alpha": {"stayUp": "https://portal.example/"}}, {"alpha": {"stayUp": None}}); now_l = REG.read_text().splitlines()
check("settings: stayUp false reads as not set, and can be changed like it", off == {"value": "", "set": False} and r["ok"] and r["before"] == {"alpha": {"stayUp": None}}, (off, r))
check("settings: a save keeps the file's own indentation — one value, one changed line",
      len(was_l) == len(now_l) and sum(a != b for a, b in zip(was_l, now_l)) == 1, REG.read_text()[:200])
REG.write_bytes(start)
put("bravo", managedBy="another"); managed = REG.read_bytes()
r = many({"bravo": {"idleMinutes": 20}}, {"bravo": {"idleMinutes": 45}})
check("many refused: an agent another program manages", not r["ok"] and REG.read_bytes() == managed, r)
REG.write_bytes(start)
both = [None, None]
def race(i, v):
    both[i] = many({"alpha": {"maxTabs": v}, "bravo": {"maxTabs": v}}, {"alpha": {"maxTabs": None}, "bravo": {"maxTabs": None}})
th = [threading.Thread(target=race, args=(i, v)) for i, v in enumerate((11, 12))]
[x.start() for x in th]; [x.join(20) for x in th]
check("many: two windows at once → one is saved for both agents, the other is told", sorted(b["ok"] for b in both) == [False, True]
      and rows()["alpha"]["maxTabs"] == rows()["bravo"]["maxTabs"] in (11, 12), (both, rows()))
REG.write_bytes(start)
put("alpha", onResume=["/opt/tool", "--token", "s3cret"])
seen = req("GET", "/api/settings")[1]
check("settings: the Continue command shows its program only, never its words; read-only",
      seen["values"]["agents"]["alpha"]["onResume"]["value"] == "/opt/tool" and "s3cret" not in json.dumps(seen)
      and not next(f for f in seen["schema"] if f["key"] == "onResume")["editable"], seen["values"]["agents"]["alpha"]["onResume"])
REG.write_bytes(start)

# ── Continue and the controls: exactly the human's own commands ──
ran.clear()
s_res, r_res = req("POST", "/api/resume", {"who": "bravo"})
s_res2, r_res2 = req("POST", "/api/resume", {"who": "ghost"})
s_res3, r_res3 = req("POST", "/api/resume", {"who": "bravo; rm -rf ~"})
check("resume: a registered agent → browser-owner resume <agent> --by human; any other name runs nothing",
      r_res["ok"] and ran == [("browser-owner", "resume", "bravo", "--by", "human")] and not r_res2["ok"] and not r_res3["ok"], (ran, r_res2))
ran.clear(); req("POST", "/api/resume", {"who": "bravo", "again": True}); req("POST", "/api/resume", {"who": "bravo", "again": "--x"})
check("resume: 'tell it again' adds --again; anything but true does not",
      ran == [("browser-owner", "resume", "bravo", "--by", "human", "--again"), ("browser-owner", "resume", "bravo", "--by", "human")], ran)
panel.RUN = lambda *argv, timeout=60: (0, {"holds": {}, "pings": {"bravo": {"status": "no-answer"}}})
check("holds: what became of the last Continue comes along", req("GET", "/api/holds")[1] == {"holds": {}, "pings": {"bravo": {"status": "no-answer"}}})
panel.RUN = lambda *argv, timeout=60: ran.append(argv) or (0, {"status": "ok"})
ran.clear()
outs = {a: req("POST", "/api/control", {"action": a})[1] for a in ("pause", "unpause", "takeover", "handback", "rm")}
check("controls: pause/unpause → rainbowomma-pause on/off, takeover/handback → screen-owner; an unknown one runs nothing",
      ran == [("rainbowomma-pause", "on"), ("rainbowomma-pause", "off"), ("screen-owner", "takeover"), ("screen-owner", "handback")]
      and all(outs[a]["ok"] for a in ("pause", "unpause", "takeover", "handback")) and not outs["rm"]["ok"], (ran, outs["rm"]))

# Queue: a single read-only projection, even when old delivery and new hold coexist.
import time
now_q = time.time()
secret_q = "https://example.invalid/private?token=synthetic"
data_q = {"alpha": {"state": "stuck", "since": now_q - 40, "why": secret_q},
          "bravo": {"state": "needs-permission", "since": now_q - 100, "why": secret_q},
          "_pings": {"alpha": {"status": "failed", "lifted": now_q - 80, "at": now_q - 75, "error": secret_q}}}
qh = HOME / "state" / "holds.json"
qh.parent.mkdir(exist_ok=True)
qh.write_text(json.dumps(data_q))
qr = HOME / "logs" / "receipts.jsonl"
qr.parent.mkdir(exist_ok=True)
qr.write_text("broken\n" + "".join(json.dumps(dict(tool="browser-owner", at="2026-01-01T10:20:00+0000",
              action="ping", status="failed", agent=n, why=secret_q)) + "\n" for n in ("alpha", "other")))
qcode, qbody = req("GET", "/api/queue")
check("queue: oldest first, suppress older notification and private fields", qcode == 200
      and [r["agent"] for r in qbody["waiting"]] == ["bravo", "alpha"] and not qbody["deliveries"]
      and secret_q not in json.dumps(qbody) and [r["agent"] for r in qbody["timeline"]] == ["alpha"], qbody)
q_log = HOME / "logs" / "browser-owner.log"
q_log.write_text("[2026-01-02 12:00:00] bravo: start by human: FAILED " + secret_q + "\n"
                 "[2026-01-02 12:01:00] alpha: open by human: " + secret_q + "\n")
qbody = req("GET", "/api/queue")[1]
check("queue: merges known Doctor log events without carrying log text",
      [e["event"] for e in qbody["timeline"]] == ["start-failed", "failed"] and secret_q not in json.dumps(qbody), qbody)
del data_q["alpha"]
data_q["_pings"]["alpha"]["wentOnAt"] = now_q - 5
qh.write_text(json.dumps(data_q))
qbody = req("GET", "/api/queue")[1]
check("queue: observed activity never turns a failed delivery into success",
      qbody["deliveries"] == [dict(agent="alpha", delivery="failed", released=now_q - 80, observed=now_q - 5)]
      and secret_q not in json.dumps(qbody) and json.loads(qh.read_text()) == data_q)
with qr.open("a") as stream:
    for action, status, by in (("hold", "intervened", "click"), ("resume", "released", "timeout"), ("ping", "sent", "click")):
        print(json.dumps(dict(tool="cdp-broker", at="2026-01-03T10:20:00+0000", agent="alpha",
                              action=action, status=status, by=by, why=secret_q)), file=stream)
data_q["_pings"]["alpha"]["by"] = "timeout"
qh.write_text(json.dumps(data_q))
qbody = req("GET", "/api/queue")[1]
check("queue: broker click and automatic release have distinct events and no free text",
      sorted(e["event"] for e in qbody["timeline"]) == ["failed", "intervened", "start-failed", "timeout"]
      and qbody["deliveries"][0]["timeout"] and secret_q not in json.dumps(qbody), qbody)
qh.write_text("broken")
check("queue: unreadable state is not an empty queue or a raw error",
      req("GET", "/api/queue") == (500, {"error": "queue-unavailable"}))
qh.unlink()

# ── demo: fixed generic agents, nothing read, every POST refused ──
before = REG.read_bytes(); ran.clear()
panel.DEMO = True
panel.bo.REGISTRY = HOME / "absent.json"           # a slip in demo mode would fail here instead of reading a real file
_, d_state = req("GET", "/api/state"); _, d_set = req("GET", "/api/settings"); _, d_holds = req("GET", "/api/holds")
_, d_sum = req("GET", "/api/summary"); _, d_doc = req("GET", "/api/doctor")
check("demo: state, settings, holds, summary and doctor come from the fixed demo set, nothing run",
      d_state.get("demo") and [a["agent"] for a in d_state["agents"]][:3] == ["alpha", "bravo", "charlie"] and d_set.get("demo")
      and "bravo" in d_holds["holds"] and d_sum.get("demo") and d_doc["checks"] and not ran, (d_state, ran))
check("demo: ten agents", len(d_state["agents"]) == len(d_set["values"]["agents"]) == 10)
posts = [req("POST", p, b) for p, b in [("/api/settings", {"who": "alpha", "changes": {"label": "X"}}),
                                        ("/api/settings/many", {"changes": {"alpha": {"maxTabs": 9}}, "expect": {"alpha": {"maxTabs": None}}}), ("/api/resume", {"who": "bravo"}),
                                        ("/api/control", {"action": "pause"}), ("/api/act", {"action": "open", "who": "alpha"}),
                                        ("/api/style", {"who": "alpha", "color": "#000000"}),
                                        ("/api/agent", {"name": "zulu", "label": "Z", "color": "#000000"})]]
check("demo: every POST is refused (403, its own words); nothing written or run",
      all(s == 403 and b.get("error") == "demo" for s, b in posts) and REG.read_bytes() == before and not ran
      and not (HOME / "absent.json").exists(), posts)
panel.DEMO = False; panel.bo.REGISTRY = REG
demo_txt = json.dumps([panel.demo_raw(), panel.demo_state(), panel.DEMO_HOLDS, panel.DEMO_DOCTOR])
check("demo: its data names no real place — .example hosts only, ~ paths only",
      "/Users/" not in demo_txt and "/home/" not in demo_txt
      and all(h.endswith(".example") or h.endswith(".example/") for h in __import__("re").findall(r"https?://([^\"/]+)", demo_txt)), demo_txt[:300])

# ── words: every key the window uses exists in English and Hebrew ──
tx = panel.texts()
missing = sorted(k for k in tx["en"] if k not in tx["he"] or not tx["he"][k])
check("texts: every panel word has an English and a Hebrew text", set(tx) >= {"en", "he"} and not missing, missing)
need = {f"f.{f['key']}" for f in rs.schema()}
check("texts: every field has a label in the catalog", need <= set(tx["en"]), sorted(need - set(tx["en"])))

# ── the menu bar: held agents first with their own Continue; sections; nothing in a label becomes an item ──
mb = load("rainbowomma-menubar.py")
evil = "x\n--allow | bash=/tmp/evil terminal=false"
ag = [{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True},
      {"agent": "bravo", "label": evil, "color": "#1E88E5", "status": "up", "up": True}]
txt = mb.menu(ag, False, [], None, {"bravo": {"state": "needs-permission", "why": evil}})
lines = txt.splitlines()
i_wait = next(i for i, ln in enumerate(lines) if ln.startswith(mb.clean(mb.t("mb.h_waiting"))))
i_br = next(i for i, ln in enumerate(lines) if ln.startswith(mb.clean(mb.t("mb.h_browsers"))))
i_you = next(i for i, ln in enumerate(lines) if ln.startswith(mb.clean(mb.t("mb.h_you"))))
i_cont = next(i for i, ln in enumerate(lines) if "param1=resume param2=bravo" in ln and not ln.startswith("--"))
check("menu bar: 'waiting for you' comes first, with a top-level Continue, then browsers, then your controls",
      i_wait < i_cont < i_br < i_you and "sfimage=hand.raised" in lines[i_wait], txt)
check("menu bar: a newline or | in a label or a reason never becomes a menu item of its own",
      all(ln.count("|") <= 1 for ln in lines) and "/tmp/evil" not in "".join(ln.split("|")[1] for ln in lines if "|" in ln), txt)
txt2 = mb.menu(ag[:1], False, [], None, {})
check("menu bar: no one waiting → no 'waiting' section", mb.t("mb.h_waiting") not in txt2 and mb.t("mb.h_browsers") in txt2, txt2)
txt3 = mb.menu([dict(ag[0], tabHealth={"pages": 2, "notAnswering": 2, "crashed": 1}), dict(ag[1], tabHealth={"pages": 3, "notAnswering": 0, "crashed": 0})], False, [], None, {})
check("menu bar: a browser whose tabs don't answer says how many", txt3.count("tabs don't answer") == 1 and "Alpha — up · ⚠ 2 of 2 tabs don't answer |" in txt3, txt3)
for lg in ("en", "he"):
    os.environ["RAINBOW_LANG"] = lg
    check(f"menu bar: the section titles exist in {lg}", all(mb.t(k) != k for k in ("mb.h_waiting", "mb.h_browsers", "mb.h_you", "mb.panel")))
os.environ["RAINBOW_LANG"] = "en"

# ── the server lives as long as its window; opening again brings that window forward (a fake osascript is the window) ──
import signal as _sg, time
W = Path(tempfile.mkdtemp(prefix="panel-window-")); (W / "bin").mkdir(); (W / "home").mkdir(); W_LOG = W / "windows"
(W / "bin" / "osascript").write_text(f"""#!/bin/bash
echo "$$" >> '{W_LOG}'
trap 'exit 0' TERM
while [ ! -e '{W}/close' ]; do [ -e '{W}/stuck' ] || rm -f "$6"; sleep 0.05; done
"""); (W / "bin" / "osascript").chmod(0o755)
_s = _so.socket(); _s.bind(("127.0.0.1", 0)); W_PORT = _s.getsockname()[1]; _s.close()
W_ENV = {**os.environ, "PATH": f"{W / 'bin'}:{os.environ['PATH']}", "RAINBOW_HOME": str(W / "home"), "RAINBOW_PANEL_PORT": str(W_PORT), "BROWSER_OWNER_REGISTRY": str(REG), "RAINBOW_LANG": "en"}
def w_open(): return subprocess.run(["bash", str(ROOT / "bin" / "rainbow-panel.sh")], env=W_ENV, capture_output=True, text=True, timeout=60)
def w_pid(): return int((W / "home" / "panel" / "pid").read_text())
def w_alive(p):
    try:
        os.kill(p, 0); return "Z" not in subprocess.run(["ps", "-o", "stat=", "-p", str(p)], capture_output=True, text=True).stdout
    except OSError:
        return False
def w_until(f, s=8):
    end = time.time() + s
    while time.time() < end:
        if f(): return True
        time.sleep(0.05)
    return False
def w_seen(): return [int(x) for x in W_LOG.read_text().split()] if W_LOG.exists() else []
r1 = w_open()
if r1.returncode: raise SystemExit(f"the panel did not start: {r1}")
p1 = w_pid(); w_until(lambda: w_seen()); r2 = w_open()
check("window: opening the panel again brings its window forward — one server, one window", r1.returncode == r2.returncode == 0 and w_pid() == p1 and len(w_seen()) == 1 and w_alive(p1), (r1, r2, w_seen()))
(W / "stuck").touch(); r3 = w_open(); p3 = w_pid(); w_until(lambda: len(w_seen()) == 2)
check("window: one that doesn't answer is replaced, and closed", r3.returncode == 0 and p3 != p1 and len(w_seen()) == 2 and w_until(lambda: not w_alive(p1) and not w_alive(w_seen()[0])), (r3, w_seen()))
(W / "close").touch()
check("window: it closes → its server ends at once", w_until(lambda: not w_alive(p3)))
(W / "close").unlink(); (W / "stuck").unlink()
long_ = subprocess.Popen([sys.executable, "-c", f"import importlib.util as u, sys; s = u.spec_from_file_location('p', {str(ROOT / 'bin' / 'rainbow-panel.py')!r}); m = u.module_from_spec(s); s.loader.exec_module(m); "
                          f"m.IDLE_EXIT, m.IDLE_LOOK_S = 0, 0.05; m.main(['--port', '{W_PORT}', '--window', '{W / 'home' / 'panel'}'])"], env=W_ENV, stdout=subprocess.PIPE, text=True)
long_.stdout.readline(); time.sleep(0.6); still = long_.poll() is None; r4 = w_open(); w_last = w_seen()[-1]
check("window: nothing asked for longer than the idle limit (hidden, asleep) → the server is still there", still and w_alive(w_last), r4)
long_.send_signal(_sg.SIGTERM); long_.wait(10)
if w_pid() != long_.pid: os.kill(w_pid(), _sg.SIGTERM)
check("window: its server is stopped → the window closes with it", w_until(lambda: not any(w_alive(p) for p in w_seen())), w_seen())
# two homes on one Mac: each opens, replaces and closes only its own; a stale number in the pid file is nobody's to close
(W / "stuck").touch()
A_, B_ = dict(W_ENV), {**W_ENV, "RAINBOW_HOME": str(W / "other home")}
_s = _so.socket(); _s.bind(("127.0.0.1", 0)); B_["RAINBOW_PANEL_PORT"] = str(_s.getsockname()[1]); _s.close()
def h_open(env): return subprocess.run(["bash", str(ROOT / "bin" / "rainbow-panel.sh")], env=env, capture_output=True, text=True, timeout=60)
def h_file(env): return Path(env["RAINBOW_HOME"]) / "panel" / "pid"
n0 = len(w_seen()); h_open(A_); a_srv = int(h_file(A_).read_text()); w_until(lambda: len(w_seen()) == n0 + 1); a_win = w_seen()[-1]
h_open(B_); b_srv = int(h_file(B_).read_text()); w_until(lambda: len(w_seen()) == n0 + 2); b_win = w_seen()[-1]
h_open(B_); b2_srv = int(h_file(B_).read_text()); w_until(lambda: len(w_seen()) == n0 + 3)
check("window: another home's panel is left alone when this one is replaced", b2_srv != b_srv and w_until(lambda: not w_alive(b_win)) and w_alive(a_srv) and w_alive(a_win), (a_srv, a_win, b_srv, b2_srv))
h_file(B_).write_text(f"{a_srv}\n"); os.kill(b2_srv, _sg.SIGTERM); w_until(lambda: not w_alive(b2_srv))
h_open(B_); b3_srv = int(h_file(B_).read_text())
check("window: a stale pid file that names another home's server closes nothing of it", b3_srv not in (a_srv, b2_srv) and w_alive(a_srv) and w_alive(a_win), (a_srv, b3_srv))
# a server from 0.6.1 doesn't name its home: only what it writes to does. Another home's, or one that can't be told, is left alone
def h_old(env, out):
    """0.6.1's launcher: the server without --window, its number in this home's pid file"""
    Path(env["RAINBOW_HOME"], "panel").mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([sys.executable, str(ROOT / "bin" / "rainbow-panel.py"), "--port", env["RAINBOW_PANEL_PORT"]], env=env, stdout=open(out, "w"), stderr=subprocess.DEVNULL)
    w_until(lambda: "url" in Path(out).read_text()); h_file(env).write_text(f"{p.pid}\n"); return p
_s = _so.socket(); _s.bind(("127.0.0.1", 0)); C_ = {**W_ENV, "RAINBOW_HOME": str(W / "home c"), "RAINBOW_PANEL_PORT": str(_s.getsockname()[1])}; _s.close(); D_ = {**C_, "RAINBOW_HOME": str(W / "home d")}
c_old = h_old(C_, W / "c-out"); r_c = h_open(C_)                                    # writes elsewhere: can't be told
check("window: an older version's server that nothing ties to this home is left running, and the person is told what to do",
      r_c.returncode == 1 and w_alive(c_old.pid) and str(c_old.pid) in r_c.stderr and "kill" in r_c.stderr, r_c)
c_old.terminate(); c_old.wait(10); c_old = h_old(C_, W / "home c" / "panel" / "out")
Path(D_["RAINBOW_HOME"], "panel").mkdir(parents=True); h_file(D_).write_text(f"{c_old.pid}\n"); r_d = h_open(D_)
check("window: …also when it is another home's, on the same port, and this home's pid file names it", r_d.returncode == 1 and w_alive(c_old.pid) and str(c_old.pid) in r_d.stderr, r_d)
r_c2 = h_open(C_); c_new = int(h_file(C_).read_text())
if shutil.which("lsof") or Path("/usr/sbin/lsof").exists():
    check("window: …and this home's own is replaced", r_c2.returncode == 0 and c_new != c_old.pid and c_old.wait(10) is not None and w_alive(c_new), r_c2)
if c_old.poll() is None: c_old.terminate(); c_old.wait(10)
if c_new != c_old.pid: os.kill(c_new, _sg.SIGTERM)
_cmds, _kill, killed = panel.commands, panel.os.kill, []
own_ = f"osascript -l JavaScript {ROOT / 'bin' / 'rainbow-panel.js'} http://127.0.0.1:1/#k RainbowOMMA {W / 'x' / 'raise'} s"
panel.commands = lambda *w: {21: own_, 22: own_, 23: own_.replace("/x/", "/y/"), 24: "vim " + own_} if w[0] == "-ax" else {int(w[1]): own_ if w[1] == "21" else "Mail"}
panel.os.kill = lambda pid, sig: killed.append(pid)
try:
    panel.close_windows(W / "x")
finally:
    panel.commands, panel.os.kill = _cmds, _kill
check("window: who it is is asked again right before it is closed (its number became another program's → left alone)", killed == [21], killed)
r_demo = subprocess.run([sys.executable, str(ROOT / "bin" / "rainbow-panel.py"), "--demo", "--window", str(W / "x")], capture_output=True, text=True, timeout=30)
check("window: --demo with --window is refused", r_demo.returncode == 2 and not (W / "x").exists(), r_demo)
for p_ in (a_srv, b3_srv): os.kill(p_, _sg.SIGTERM)
w_until(lambda: not any(w_alive(p) for p in w_seen()))

# ── optional: the page in a headless browser (demo; English and Hebrew) — skipped without node + playwright ──
node = shutil.which("node")
has_pw = node and subprocess.run([node, "-e", "require('playwright')"], capture_output=True).returncode == 0
if has_pw:
    out = Path(tempfile.mkdtemp(prefix="panel-shots-"))
    r = subprocess.run([node, str(ROOT / "tools" / "capture-panel-demo.js"), str(out)], capture_output=True, text=True, timeout=400)
    shots = sorted(p.name for p in out.glob("*.png"))
    check("page: the demo renders its six pages — English and Hebrew, light and dark, at the default and the smallest size", r.returncode == 0 and len(shots) == 48,
          (r.stderr[-400:], shots))
    REG.write_text(json.dumps({"agents": {n: {"label": n.title(), "port": 9222 + i, "profile": str(HOME / n), "color": "#1E88E5", **more}
                                          for i, (n, more) in enumerate([("alpha", {"idleMinutes": 30}), ("bravo", {}), ("charlie", {"maxTabs": 12, "futureKey": 7})])}}, indent=1))
    panel.RUN = lambda *argv, timeout=60: (0, {"status": "ok"})
    r = subprocess.run([node, str(ROOT / "tests" / "panel_page.js"), f"http://127.0.0.1:{PORT}/#{panel.KEY}", str(REG)], capture_output=True, text=True, timeout=240)
    for ln in r.stdout.splitlines():
        if ln.startswith(("ok ", "no ")):
            check("page: " + ln[3:], ln.startswith("ok "))
    check("page: its checks ran to the end", r.returncode == 0 and "done" in r.stdout, r.stderr[-600:])
else:
    print("⏭  page: node + playwright not installed — the headless check is skipped")

srv.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
os.environ.clear(); os.environ.update(ENV_BEFORE)     # another test file may run next in this process (unittest discover)
if __name__ == "__main__":
    sys.exit(0 if all(results) else 1)


class Checks(unittest.TestCase):       # `python3 -m unittest discover -s tests`: the checks above ran at import; this reports them
    def test_all(self):
        self.assertTrue(results and all(results), f"{results.count(False)} of {len(results)} checks failed (❌ above)")
