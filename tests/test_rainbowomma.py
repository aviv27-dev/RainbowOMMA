#!/usr/bin/env python3
"""RainbowOMMA tests — fake process table, fake osascript, fake Chrome; never a real browser or app.
Run: python3 tests/test_rainbowomma.py
"""
import importlib.machinery, importlib.util, json, os, re, shutil, sys, tempfile, time, types, unicodedata, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "bin"
def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(HERE / name))
    spec = importlib.util.spec_from_loader(loader.name, loader); m = importlib.util.module_from_spec(spec); loader.exec_module(m); return m

os.environ["RAINBOW_LANG"] = "he"     # the checks below read the Hebrew messages; English has its own checks at the end
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
results = []
def check(name, cond, info=""):
    results.append(bool(cond)); print(("✅ " if cond else "❌ ") + name + ("" if cond else f"  — {info}"))

os.environ["RAINBOW_SWIFTBAR_DIR"] = tempfile.mkdtemp(prefix="rainbow-swiftbar-")   # never the host's SwiftBar plugin folder
os.environ["RAINBOW_TEST_REMOTE"] = ""         # no remote-desktop session on the test machine, whatever runs there
os.environ["RAINBOW_TRACK_ROOT"] = "off"      # the guard would register this test runner as an agent's root; one test turns it on
SAFE_HOME = Path(tempfile.mkdtemp(prefix="rainbow-home-"))
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)   # a test run never shares a live lock, lease or state file with the real one
bo = load("browser-owner.py")
tmp = Path(tempfile.mkdtemp(prefix="bo-"))
NEXT_AUDIT = tmp / "next-audit.jsonl"; os.environ["RAINBOW_NEXT_AUDIT"] = str(NEXT_AUDIT)   # every refusal/failure printed (#59)
REG = tmp / "reg.json"
REG.write_text(json.dumps({"agents": {
    "alpha": {"label": "אלפא", "port": 9222, "profile": str(tmp / "alpha-profile"), "color": "#7E57C2", "state": str(tmp / "alpha.json"),
             "log": str(tmp / "owner.log"), "launcher": str(tmp / "launcher.sh"), "launcherEnv": "ALPHA_BROWSER_OWNER"},
    "bravo": {"label": "בראבו", "port": 9223, "profile": str(tmp / "bravo"), "color": "#26A69A", "managedBy": "x.py"},
    "charlie": {"label": "צ׳רלי", "port": 9224, "profile": str(tmp / "charlie"), "color": "#F4511E", "state": str(tmp / "charlie.json"), "log": str(tmp / "owner.log"),
                "idleMinutes": 0}}}))   # opted out of idle-stop (#91: on by default)
(tmp / "launcher.sh").write_text("true")
reg = bo.registry(REG)
ALPHA_A, CHARLIE_A = reg["alpha"], reg["charlie"]
bo.time.sleep = lambda s: None                               # the 3-probe wait, instant in tests
bo.rainbow_presence.IDLE = lambda: 1.0    # the human is here unless a test says otherwise (a CI Mac has no one at it)
def fake_install(a, folder=None, timeout=25.0, record=None):
    """never a real Chrome in a test: record the theme in the profile the way Chrome does (extensions.theme.id)"""
    prefs = Path(a["profile"]) / "Default" / "Preferences"; prefs.parent.mkdir(parents=True, exist_ok=True)
    try:
        d = json.loads(prefs.read_text())
    except (OSError, ValueError):
        d = {}
    d.setdefault("extensions", {})["theme"] = {"id": "a" * 32}
    prefs.write_text(json.dumps(d))
    if record is not None:
        record.append(1)
    return True, "fakethemeid"
bo.install_theme = fake_install
bo.build_theme = lambda a: tmp / ("theme-" + a["name"])
bo.front_pid = lambda: 200
# set_front: AppKit first (no Automation grant needed), System Events only when AppKit could not
_real_set_front, _real_run = bo.set_front, bo.subprocess.run
def _front_with(answers):
    calls = []
    def fake_run(cmd, **kw):
        calls.append(cmd)
        out = answers.pop(0)
        if isinstance(out, Exception):
            raise out
        return type("R", (), {"returncode": out[0], "stdout": out[1], "stderr": ""})()
    bo.subprocess.run = fake_run
    try:
        return _real_set_front(4242), calls
    finally:
        bo.subprocess.run = _real_run
ok1, c1 = _front_with([(0, "true\n")])
check("front: AppKit (NSRunningApplication, no Apple Events) brings the window forward — System Events is not asked",
      ok1 is True and len(c1) == 1 and c1[0][:3] == ["osascript", "-l", "JavaScript"] and "runningApplicationWithProcessIdentifier(4242)" in c1[0][-1], c1)
ok2, c2 = _front_with([(0, "none\n"), (0, "")])
ok3, c3 = _front_with([OSError("no osascript"), (1, "")])
check("front: when AppKit can't (no such app, or osascript failed) System Events is the fallback, and its answer counts",
      ok2 is True and len(c2) == 2 and "System Events" in c2[1][-1] and ok3 is False and len(c3) == 2, (c2, c3))
bo.set_front = lambda pid: True
P = ALPHA_A["profile"]
CH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ALPHA = f"{CH} --user-data-dir={P} --remote-debugging-port=9222 --no-first-run"
HUMAN = f"{CH} --no-startup-window"
HELPER = "/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper (Renderer) --type=renderer"
rows = [(100, 1, ALPHA), (101, 100, HELPER), (102, 101, HELPER), (200, 1, HUMAN), (201, 200, HELPER)]
bo.processes = lambda: rows
up = {9222: False, 9224: False}
bo.healthy = lambda a, timeout=2.0: up[a["port"]]
roots, tree = bo.tree_of(ALPHA_A, rows)
check("only Alpha's root (port 9222 + its profile) and its descendants — never the human's Chrome", roots == [100] and tree == {100, 101, 102}, (roots, tree))
check("another profile on 9222 is not Alpha's", not bo.is_root(ALPHA_A, ALPHA.replace(P, "/tmp/x")))
check("whole argument values: port 92220 / profile alpha-profile-personal are not Alpha's",
      not bo.is_root(ALPHA_A, ALPHA.replace("9222 ", "92220 ")) and not bo.is_root(ALPHA_A, ALPHA.replace(P, P + "-personal")))
check("Charlie's browser is Charlie's, not Alpha's", not bo.is_root(ALPHA_A, ALPHA.replace(P, CHARLIE_A["profile"]).replace("9222", "9224"))
      and bo.is_root(CHARLIE_A, ALPHA.replace(P, CHARLIE_A["profile"]).replace("9222", "9224")))
for bad, why in ((dict(port=9222), "duplicate port"), (dict(port=8080), "port outside the range"), (dict(color="not-a-color"), "color"),
                 (dict(profile="/tmp/with space"), "space in profile")):
    r = json.loads(REG.read_text()); r["agents"]["zed"] = dict({"label": "z", "port": 9230, "profile": "/tmp/z", "color": "#000000"}, **bad)
    bp = tmp / "bad.json"; bp.write_text(json.dumps(r))
    try:
        bo.registry(bp); ok_ = False
    except ValueError:
        ok_ = True
    check(f"registry refuses a broken row ({why})", ok_)
check("the example registry loads: alpha 9222, bravo 9223, charlie 9224",
      (lambda r: r["alpha"]["port"] == 9222 and r["bravo"]["port"] == 9223 and not r["bravo"].get("managedBy")
       and r["bravo"]["idleMinutes"] == 60 and r["charlie"]["port"] == 9224)(bo.registry(HERE.parent / "examples" / "browsers.example.json")))
killed = []
def fake_term(t, rows=None, grace=8.0):          # as the real one: what it closes is no longer in the process table
    killed.append(set(t)); left_ = [x for x in bo.processes() if x[0] not in t]; bo.processes = lambda: left_; return []
_real_term = bo.terminate_tree; bo.terminate_tree = fake_term
code, out = bo.do_stop(ALPHA_A, "alpha")
check("stop is the human's only — an agent is refused", code == 2 and not killed, out)
code, out = bo.do_stop(ALPHA_A, "human")
st_file = Path(ALPHA_A["state"])
check("stop --by human: Alpha's tree only, and remembered", code == 0 and killed == [{100, 101, 102}] and json.loads(st_file.read_text())["offByHuman"], (code, out, killed))
bo.processes = lambda: rows
code, out = bo.do_start(ALPHA_A, "keepalive")
check("start by the keepalive is refused while the human closed it", code == 2 and out["status"] == "refused", out)
code, out = bo.do_recover(ALPHA_A, "alpha")
check("recover by Alpha is refused while the human closed it", code == 2, out)
up[9222] = True                                              # still answering in the seconds after the stop (SIGTERM grace)
before = st_file.read_text()
v = bo.view(ALPHA_A)
check("status is read-only — it never clears the flag", st_file.read_text() == before and v["offByHuman"] is True, v)
code, out = bo.do_start(ALPHA_A, "keepalive")
check("…and a start right after the stop does not 'reconcile' it either: < 2 min → still the human's", code == 2 and json.loads(st_file.read_text())["offByHuman"], out)
st = json.loads(st_file.read_text()); st["offAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 600)); st_file.write_text(json.dumps(st))
code, out = bo.do_start(ALPHA_A, "keepalive")
check("UP (its own root) minutes after the stop → the stale flag is cleared under the lock",
      code == 0 and out["status"] == "already-up" and json.loads(st_file.read_text())["offByHuman"] is False, out)
FOREIGN = f"{CH} --remote-debugging-port=9222 --user-data-dir=/tmp/other/alpha-chrome-profile"
bo.processes = lambda: [(300, 1, FOREIGN), (200, 1, HUMAN)]
bo.save(ALPHA_A, {"offByHuman": True, "offAt": "2026-01-01T00:00:00+0000"})
v = bo.view(ALPHA_A)
code, out = bo.do_start(ALPHA_A, "alpha")
check("a foreign Chrome on 9222 = 'blocked': not up, not reconciled, not killed",
      v["status"] == "blocked" and v["up"] is False and code == 1 and out["status"] == "blocked" and json.loads(st_file.read_text())["offByHuman"]
      and killed == [{100, 101, 102}], (v, out))
code, out = bo.do_recover(ALPHA_A, "human")
check("recover on a blocked port touches nothing — even for the human", code == 1 and out["status"] == "blocked" and len(killed) == 1, out)
up[9222] = False
bo.save(ALPHA_A, {"offByHuman": True, "offAt": "x"})
launched = []
bo.processes = lambda: [(200, 1, HUMAN)]
def fake_launch(a):
    launched.append(a["name"]); up[a["port"]] = True; return 0, f"CDP up on {a['port']}"
bo.launch = fake_launch
code, out = bo.do_start(ALPHA_A, "human")
check("start --by human clears the flag and launches", code == 0 and not json.loads(st_file.read_text())["offByHuman"] and launched == ["alpha"], (code, out, launched))
def sp_(a, rc):                                # a start on this row that works or fails → the port the state file then holds
    def go_(a_): up[a_["port"]] = rc == 0; return rc, "x"
    keep_, bo.launch = bo.launch, go_; up[a["port"]] = False
    try: bo.do_start(a, "human")
    finally: bo.launch = keep_
    return json.loads(st_file.read_text())["startedOnPort"]
up[9222] = False; sp_all = [json.loads(st_file.read_text())["startedOnPort"]]
bo.processes = lambda: [(200, 1, HUMAN)]
sp_all += [sp_(dict(ALPHA_A, port=9333), 1), sp_(dict(ALPHA_A, cdp="pipe"), 1), sp_(dict(ALPHA_A, cdp="pipe"), 0)]; up[9222] = False; sp_all.append(sp_(ALPHA_A, 0))
check("start: the port it opened Chrome on is kept through starts that fail; a pipe start's port is the broker's and is not kept", sp_all == [9222, 9222, 9222, None, 9222], sp_all)
bo.processes = lambda: rows
code, out = bo.do_start(ALPHA_A, "keepalive")
check("start when already up = no second launch", code == 0 and out["status"] == "already-up" and launched == ["alpha"], out)
probes = []
def slow_then_up(a, timeout=2.0):
    probes.append(timeout); return len(probes) >= 2          # the first probe misses (swap), the second answers
bo.healthy = slow_then_up
killed.clear()
code, out = bo.do_recover(ALPHA_A, "alpha")
check("recover by an agent: one missed probe on a slow Mac does NOT kill the browser",
      code == 0 and not killed and out["status"] == "healthy" and any(t >= 10 for t in probes), (out, killed, probes))
up[9222] = False
bo.healthy = lambda a, timeout=2.0: up[a["port"]]
def term(t, rows=None, grace=8.0):
    killed.append(set(t)); bo.processes = lambda: [(200, 1, HUMAN)]; return []
bo.terminate_tree = term
code, out = bo.do_recover(ALPHA_A, "alpha")
check("recover: really hung (3 misses) → its own tree closed, then started", killed == [{100, 101, 102}] and launched == ["alpha", "alpha"], (killed, launched, out))
bo.processes = lambda: rows + [(300, 1, ALPHA)]
up[9222] = False
code, out = bo.do_recover(ALPHA_A, "alpha")
check("two Alpha roots → refuse, touch nothing", code == 1 and "יותר משורש" in out["why"], out)
Path(P, "Default").mkdir(parents=True, exist_ok=True)
Path(P, "Default", "Preferences").write_text(json.dumps({"profile": {"exit_type": "Normal"}}))
check("Chrome's own exit record is read (Normal = a clean quit)", bo.last_exit_type(ALPHA_A) == "Normal")
# paint: the rainbow
bo.processes = lambda: [(200, 1, HUMAN)]
code, out = bo.do_start(CHARLIE_A, "charlie")
mp = json.loads(Path(CHARLIE_A["profile"], "Default", "Preferences").read_text())
ls = json.loads(Path(CHARLIE_A["profile"], "Local State").read_text())
agent_color = bo.chrome_color("#F4511E")
mst = json.loads(Path(CHARLIE_A["state"]).read_text())
check("a new agent: its THEME is installed before the first launch (solid frame + its name), the profile named 'צ׳רלי — סוכן · לא לגעת'",
      code == 0 and launched[-1] == "charlie" and mst["themeId"] == "fakethemeid" and mst["theme"] == bo.theme_key(CHARLIE_A)
      and mst["lastStart"]["theme"] == "installed" and mp["profile"]["name"] == "צ׳רלי — סוכן · לא לגעת"
      and "theme" not in mp.get("browser", {}) and ls["profile"]["info_cache"]["Default"]["profile_highlight_color"] == agent_color, (out, mp, mst))
check("…the theme install closed its windowless Chrome — recorded apart from lastStop (never read as the human's ⌘Q, never hides the real stop)",
      "at" in mst["lastThemeInstall"] and (mst.get("lastStop") or {}).get("by") != "theme-install")
up[9224] = False
inst = []
_it = bo.install_theme; bo.install_theme = lambda a, folder, timeout=25.0: fake_install(a, record=inst)
code, out = bo.do_start(CHARLIE_A, "charlie")
check("the next start keeps the installed theme — no second install", not inst and json.loads(Path(CHARLIE_A["state"]).read_text())["lastStart"]["theme"] == "kept")
up[9224] = False
CHARLIE_A["color"] = "#00897B"
code, out = bo.do_start(CHARLIE_A, "charlie")
check("its color changed in the registry → the theme is rebuilt", inst == [1])
up[9224] = False
pc_ = Path(CHARLIE_A["profile"], "Default", "Preferences"); d_ = json.loads(pc_.read_text()); d_["extensions"]["theme"]["id"] = ""
pc_.write_text(json.dumps(d_))
code, out = bo.do_start(CHARLIE_A, "charlie")
check("Google Sync took the theme off the profile (extensions.theme.id empty) → the next start puts it back",
      inst == [1, 1] and json.loads(Path(CHARLIE_A["state"]).read_text())["lastStart"]["theme"] == "installed", inst)
CHARLIE_A["color"] = "#F4511E"
up[9224] = False
bo.install_theme = lambda a, folder, timeout=25.0: (False, "Extensions.loadUnpacked not allowed")
st0 = json.loads(Path(CHARLIE_A["state"]).read_text()); st0.pop("theme"); Path(CHARLIE_A["state"]).write_text(json.dumps(st0))
code, out = bo.do_start(CHARLIE_A, "charlie")
mp = json.loads(Path(CHARLIE_A["profile"], "Default", "Preferences").read_text())
mst = json.loads(Path(CHARLIE_A["state"]).read_text())
check("theme install fails → the start goes on with the profile color (fallback) and the reason is recorded",
      code == 0 and mst["lastStart"]["theme"] == "failed" and "loadUnpacked" in mst["themeError"] and mp["browser"]["theme"]["user_color2"] == agent_color, (out, mst))
bo.install_theme = fake_install
mp2 = {"profile": {}, "account_values": {"browser": {"theme": {"user_color2": -8497214}}}}
pp = Path(tmp / "acct" / "Default"); pp.mkdir(parents=True, exist_ok=True); (pp / "Preferences").write_text(json.dumps(mp2))
bo.paint(dict(CHARLIE_A, profile=str(tmp / "acct")))
check("a profile copied from another agent: its account_values color is overwritten too (a copied profile must not keep the other agent's color)",
      json.loads((pp / "Preferences").read_text())["account_values"]["browser"]["theme"]["user_color2"] == agent_color)
up[9224] = False
check("the agent's start recorded the focus check (kept — the human's app stayed in front)", json.loads(Path(CHARLIE_A["state"]).read_text())["lastStart"]["focus"] == "kept")
bo.processes = lambda: [(200, 1, HUMAN), (400, 1, ALPHA.replace(P, CHARLIE_A["profile"]).replace("9222", "9224"))]
fr = {"pid": 400}
bo.front_pid = lambda: fr["pid"]
bo.set_front = lambda pid: fr.update(pid=pid) or True
_real_time = time.time
bo.time.time = (lambda c=[0.0]: (c.__setitem__(0, c[0] + 0.5), c[0])[1])
check("an agent's browser that takes the front is sent back behind the human's app",
      bo.give_focus_back(CHARLIE_A, 200) == "restored" and fr["pid"] == 200)
bo.set_front = lambda pid: False
fr["pid"] = 400
check("…and when focus cannot be given back, it says 'lost' (never pretends)", bo.give_focus_back(CHARLIE_A, 200) == "lost")
bo.time.time = _real_time
bo.front_pid = lambda: 200; bo.set_front = lambda pid: True
check("color encoding = Chrome's signed ARGB (-8497214 = #7E57C2)", bo.chrome_color("#7E57C2") == -8497214)
Path(P, "Default", "Preferences").write_text('{"profile": {"exit_type": "Normal", "name": "x"}, "keep": 1}')
bo.paint(ALPHA_A)
pp = json.loads(Path(P, "Default", "Preferences").read_text())
check("painting MERGES into Chrome's file (nothing else lost)", pp["keep"] == 1 and pp["profile"]["exit_type"] == "Normal" and pp["profile"]["name"].startswith("אלפא"), pp)
Path(P, "Local State").write_text("{broken")
bo.paint(ALPHA_A)
check("an unreadable Chrome file is left alone, never replaced", Path(P, "Local State").read_text() == "{broken")
args = bo.chrome_args(CHARLIE_A)
check("a new agent gets exact CDP origins, not *, and its own window name",
      "--remote-allow-origins=http://127.0.0.1:9224,http://localhost:9224" in args and "--window-name=צ׳רלי-CDP" in args and not any("=*" in x for x in args), args)
_r = bo.REGISTRY
mreg = tmp / "managed.json"
mreg.write_text(json.dumps({"agents": {"ext": {"label": "אקו", "port": 9240, "profile": str(tmp / "ext"), "color": "#123456", "managedBy": "x.py"}}}))
bo.REGISTRY = mreg
code = bo.main(["start", "ext", "--by", "human"])
bo.REGISTRY = _r
check("an agent managed by another program — the owner only reports (temp registry: never a real browser)", code == 2)
bo.processes = lambda: [(200, 1, HUMAN)]
up[9224] = True
v = bo.view(CHARLIE_A)
check("the port answers but no Charlie root (Chromium / proxy / other profile) → blocked, never 'up'", v["status"] == "blocked" and v["up"] is False, v)
bo.listener = lambda a: "node (pid 777)"
code, out = bo.do_start(CHARLIE_A, "charlie")
check("…start refuses and names the listener (lsof)", code == 1 and out["status"] == "blocked" and "node (pid 777)" in out["why"], out)
up[9224] = False
BUSY = f"{CH} --user-data-dir={CHARLIE_A['profile']} --no-first-run"
bo.processes = lambda: [(200, 1, HUMAN), (500, 1, BUSY)]
painted = []
_paint = bo.paint; bo.paint = lambda a: painted.append(a["name"]) or []
code, out = bo.do_start(CHARLIE_A, "charlie")
check("profile in use by a Chrome WITHOUT the port → profile-busy: nothing painted, nothing launched",
      code == 1 and out["status"] == "profile-busy" and not painted and bo.view(CHARLIE_A)["status"] == "profile-busy", out)
bo.paint = _paint
bo.processes = lambda: [(200, 1, HUMAN)]
_q = bo.quit_by_person; bo.quit_by_person = lambda a, now=None, st=None: True
n0 = len(launched)
code, out = bo.do_start(CHARLIE_A, "keepalive")
check("⌘Q in the last 2h → an agent/keepalive start is refused (closed-by-person); the human still opens it", code == 2 and out["status"] == "closed-by-person" and len(launched) == n0, out)
bo.launch = fake_launch
code, out = bo.do_start(CHARLIE_A, "human")
check("…the human's own start is not blocked by it", code == 0 and len(launched) == n0 + 1, out)
up[9224] = False
bo.quit_by_person = _q
prefs = Path(CHARLIE_A["profile"], "Default", "Preferences")
prefs.write_text(json.dumps({"profile": {"exit_type": "Normal"}}))
os.utime(prefs, (1_700_000_000, 1_700_000_000))
bo.paint(CHARLIE_A)
check("paint keeps Chrome's Preferences mtime (it is how a ⌘Q is told from a reboot)", prefs.stat().st_mtime == 1_700_000_000 and json.loads(prefs.read_text())["profile"]["name"].startswith("צ׳רלי"))
for bad, why in ((dict(label=""), "missing label"), (dict(profile=str(tmp / "alpha-profile")), "profile of another agent"),
                 (dict(state=str(tmp / "alpha.json")), "state file of another agent"),
                 (dict(profile=str(Path.home() / "Library" / "Application Support" / "Google" / "Chrome")), "the human's personal Chrome")):
    r = json.loads(REG.read_text()); r["agents"]["zed"] = dict({"label": "z", "port": 9230, "profile": str(tmp / "zed"), "color": "#000000"}, **bad)
    bp = tmp / "bad.json"; bp.write_text(json.dumps(r))
    try:
        bo.registry(bp); ok_ = False
    except ValueError:
        ok_ = True
    check(f"registry refuses ({why})", ok_)
(tmp / "alias").symlink_to(tmp / "alpha-profile")
r = json.loads(REG.read_text()); r["agents"]["zed"] = {"label": "z", "port": 9230, "profile": str(tmp / "alias"), "color": "#000000"}
bp = tmp / "bad.json"; bp.write_text(json.dumps(r))
try:
    bo.registry(bp); ok_ = False
except ValueError:
    ok_ = True
check("registry: a symlink alias of Alpha's profile is Alpha's profile", ok_)
r = json.loads(REG.read_text()); r["agents"]["bravo"] = {"label": "בראבו", "port": 9223, "profile": str(tmp / "bravo"), "color": "#26A69A",
    "state": str(tmp / "bravo.json"), "log": str(tmp / "owner.log"), "idleMinutes": 60}
REG.write_text(json.dumps(r)); reg = bo.registry(REG); BRAVO_A = reg["bravo"]
BRAVO_CMD = f"{CH} --user-data-dir={BRAVO_A['profile']} --remote-debugging-port=9223"
bo.processes = lambda: [(200, 1, HUMAN), (600, 1, BRAVO_CMD)]
bo.terminate_tree = fake_term
killed.clear()
code0, out0 = bo.do_idle_stop(BRAVO_A, "bravo-reaper")
check("idle-stop: a browser opened outside the owner (how long it's been idle can't be told) is not stopped",
      code0 == 2 and not killed, out0)
Path(BRAVO_A["state"]).write_text(json.dumps({"lastStart": {"at": "2020-01-01T00:00:00", "by": "bravo"}}))
code, out = bo.do_idle_stop(BRAVO_A, "bravo-reaper")
check("idle-stop: an agent with idleMinutes closes its own tree, and it is NOT recorded as 'the human closed it'",
      code == 0 and killed == [{600}] and not json.loads(Path(BRAVO_A["state"]).read_text()).get("offByHuman"), out)
code, out = bo.do_idle_stop(CHARLIE_A, "charlie")
check("idle-stop is refused for an agent with idleMinutes 0 (it stays up)", code == 2 and not any(600 not in k for k in killed[1:]), out)
# --allow-reopen and the owner's own close vs ⌘Q
bo.processes = lambda: [(200, 1, HUMAN), (600, 1, BRAVO_CMD)]
code, out = bo.do_stop(BRAVO_A, "human", allow_reopen=True)
stn = json.loads(Path(BRAVO_A["state"]).read_text())
check("stop --by human --allow-reopen: closed now, but the agents may open it again", code == 0 and stn["offByHuman"] is False and stn["lastStop"].get("allowReopen"), stn)
prefs_n = Path(BRAVO_A["profile"], "Default"); prefs_n.mkdir(parents=True, exist_ok=True)
(prefs_n / "Preferences").write_text(json.dumps({"profile": {"exit_type": "Normal"}}))
_bt = bo.boot_time; bo.boot_time = lambda: time.time() - 86400
check("a 'Normal' exit right after the OWNER's stop is not a ⌘Q — the agent may start", bo.quit_by_person(BRAVO_A) is False)
stn["lastStop"]["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 3600)); Path(BRAVO_A["state"]).write_text(json.dumps(stn))
check("…a 'Normal' exit with no owner stop around it IS a person's ⌘Q", bo.quit_by_person(BRAVO_A) is True)
bo.boot_time = _bt
# recover revalidates the tree right before the kill
bo.processes = lambda: [(200, 1, HUMAN), (600, 1, BRAVO_CMD)]
seq = iter([[(200, 1, HUMAN), (600, 1, BRAVO_CMD)], [(200, 1, HUMAN), (601, 1, BRAVO_CMD)]])
bo.processes = lambda: next(seq)
up[9223] = False
bo.healthy = lambda a, timeout=2.0: up.get(a["port"], False)
killed.clear()
code, out = bo.do_recover(BRAVO_A, "bravo")
check("recover: the browser's pid changed during the 30-second probes → nothing signalled", code == 1 and not killed, out)
# focus
bo.processes = lambda: [(200, 1, HUMAN), (400, 1, ALPHA.replace(P, CHARLIE_A["profile"]).replace("9222", "9224"))]
fr = {"seq": [400, 900]}
bo.front_pid = lambda: fr["seq"].pop(0) if len(fr["seq"]) > 1 else fr["seq"][0]
gives = []
bo.set_front = lambda pid: gives.append(pid) or True
bo.time.time = (lambda c=[0.0]: (c.__setitem__(0, c[0] + 0.5), c[0])[1])
res = bo.give_focus_back(CHARLIE_A, 200)
bo.time.time = _real_time
check("focus: given back at most once", res in ("restored", "lost") and len(gives) == 1, (res, gives))
fr = {"seq": [900]}
gives.clear()
bo.time.time = (lambda c=[0.0]: (c.__setitem__(0, c[0] + 0.5), c[0])[1])
res = bo.give_focus_back(CHARLIE_A, 200)
bo.time.time = _real_time
check("focus: the human picked another app meanwhile → 'user-moved', never pulled back", res == "user-moved" and not gives, res)
check("focus: no Automation consent (-1743) is recorded as no-permission, not 'kept'", bo.give_focus_back(CHARLIE_A, bo.FOCUS_NO_PERMISSION) == "no-permission")
bo.front_pid = lambda: 200; bo.set_front = lambda pid: True
import io, contextlib
buf = io.StringIO()
_r = bo.REGISTRY; bo.REGISTRY = REG
with contextlib.redirect_stdout(buf):
    bo.main(["names"])
bo.REGISTRY = _r
check("`names` = the agents this owner may stop, plain words for kill-chrome", set(buf.getvalue().split()) == {"alpha", "bravo", "charlie"}, buf.getvalue())
bo.launch = None

# ── agent-office ──
ao = load("agent-office.py")
ao.CONFINE = False                       # the tests below exercise --out anywhere; confinement has its own block
ao.LEASES = tmp / "leases"; ao.LOG = tmp / "office.log"
ao.APPS_STATE = tmp / "office_apps.json"; ao.INFLIGHT = tmp / "office_inflight"; ao.WORD_DIR = tmp / "word-convert"; ao.OUTPUTS = tmp / "office_outputs.json"
ao.PGREP = lambda app: None              # never the real process table or the real state file in a test
SEP = ao.SEP
d1 = tmp / "agent"; d1.mkdir(); d2 = tmp / "human"; d2.mkdir()
f1 = d1 / "טיוטה, סופית.docx"; f1.write_text("x")
f2 = d2 / "טיוטה, סופית.docx"; f2.write_text("x")
docs = {"Microsoft Word": {str(f2): True}}
state = {"fail": False}
def osa(script):
    if state["fail"]:
        return 124, ""
    if "System Events" in script:
        return 0, "true" if any(a in script for a in docs) else "false"
    app = next((a for a in docs if f'application "{a}"' in script), None)
    if app is None:
        return 1, ""
    if "text item delimiters" in script:
        return 0, str(len(docs[app])) + SEP + SEP.join(docs[app])
    m = re.search(r'if \{(.*?)\} contains', script)
    if m:
        cands = set(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
        hits = [p for p in docs[app] if p in cands]
        if not hits: return 0, "gone"
        if len(hits) > 1: return 0, "ambiguous"
        if not docs[app][hits[0]]: return 0, "unsaved"
        docs[app].pop(hits[0]); return 0, "closed"
    return 1, ""
ao.RUN = osa
code, out = ao.cmd_open("delta", str(f1))
docs["Microsoft Word"][str(f1)] = False
check("open: leased to the agent by full path — the human's same-named file elsewhere does not make it 'shared'", code == 0 and out["shared"] is False, out)
code, out = ao.cmd_open("delta", str(f2))
check("open a PATH the human already has open → lease is 'shared'", out["shared"] is True, out)
for f in ao.LEASES.glob("*.json"):
    d = json.loads(f.read_text()); d["openedAt"] = time.time() - 5 * 3600; f.write_text(json.dumps(d))
code, out = ao.cmd_sweep(3.0)
res = {(Path(i["path"]).parent.name): i["result"] for i in out["items"]}
check("sweep: the agent's unsaved document stays open", res.get("agent") == "unsaved" and str(f1) in docs["Microsoft Word"], res)
check("sweep: the human's document (same name, ', ' in it) is never touched", res.get("human") == "shared" and str(f2) in docs["Microsoft Word"], res)
docs["Microsoft Word"][str(f1)] = True
state["fail"] = True
code, out = ao.cmd_sweep(3.0)
check("the app does not answer (dialog / permission prompt / timeout) → unknown, lease KEPT, nothing closed",
      all(i["result"] in ("unknown", "shared") for i in out["items"]) and len(list(ao.LEASES.glob("*.json"))) == 2, out)
check("open while the app cannot answer → 'shared' (never auto-closed)", ao.cmd_open("delta", str(f1))[1]["shared"] is True)
for f in ao.LEASES.glob("*.json"):
    d = json.loads(f.read_text())
    if d["shared"] and d["path"] in ao.forms(f1): f.unlink()
state["fail"] = False
code, out = ao.cmd_renew("delta", str(f1))
check("renew: still working on it — the clock starts again", code == 0 and out["count"] == 1, out)
code, out = ao.cmd_sweep(3.0)
check("…so the sweep leaves it alone", not any(Path(i["path"]) == f1 for i in out["items"]), out)
code, out = ao.cmd_close("delta", str(f1))
check("close by the agent: saved → closed (check + close in ONE AppleScript)", code == 0 and out["status"] == "closed" and str(f1) not in docs["Microsoft Word"], out)
code, out = ao.cmd_close("alpha", str(f2))
check("close: only the agent that leased that exact path", code == 1, out)
# a lease just made whose document the app does not show yet (a cold launch still loading it) is never "gone"
ao.CLOSE_WAIT_S = 0
f3 = d1 / "cold.docx"; f3.write_text("x")
code, out = ao.cmd_open("delta", str(f3))
code, out = ao.cmd_close("delta", str(f3))
check("close right after open, the app not showing it yet → unknown, exit 3, lease KEPT (never dropped as gone)",
      code == 3 and out["status"] == "unknown" and any(ao.forms(f3)[0] in (json.loads(f.read_text()).get("paths") or []) for f in ao.LEASES.glob("*.json")), out)
docs["Microsoft Word"][str(f3)] = True
code, out = ao.cmd_close("delta", str(f3))
check("…and once the app shows it, the same close closes it", code == 0 and out["status"] == "closed" and str(f3) not in docs["Microsoft Word"], out)
ao.cmd_open("delta", str(f3))
for f in ao.LEASES.glob("*.json"):
    d = json.loads(f.read_text())
    if ao.forms(f3)[0] in (d.get("paths") or []): d["openedAt"] = time.time() - 300; f.write_text(json.dumps(d))
code, out = ao.cmd_close("delta", str(f3))
check("an older lease whose document is gone → gone, lease dropped", code == 0 and out["status"] == "gone"
      and not any(ao.forms(f3)[0] in (json.loads(f.read_text()).get("paths") or []) for f in ao.LEASES.glob("*.json")), out)
check("a Hebrew path with quotes is escaped for AppleScript", ao.q('a"b\\c') == '"a\\"b\\\\c"')
# a list that does not split into the count the app gave is untrusted
real_osa = ao.RUN
docs["Microsoft Word"] = {"/a": True, "/b": True}
ao.RUN = lambda sc: (0, "2" + SEP + "/a, /b") if "text item delimiters" in sc else real_osa(sc)
check("the app says 2 documents but the list does not split in 2 → None, never one long path", ao.open_paths("word") is None)
ao.RUN = real_osa
# a lease whose document is no longer open is dropped every tick — shared ones too
for f in ao.LEASES.glob("*.json"): f.unlink()
docs["Microsoft Word"] = {str(f1): False, str(f2): True}
ao.cmd_open("delta", str(f1)); ao.cmd_open("delta", str(f2))
docs["Microsoft Word"] = {}
code, out = ao.cmd_sweep(3.0)
check("…but a lease younger than 2 minutes is never dropped",
      len(list(ao.LEASES.glob("*.json"))) == 2 and not out["items"], out)
for f in ao.LEASES.glob("*.json"):
    d = json.loads(f.read_text()); d["openedAt"] = time.time() - 300; f.write_text(json.dumps(d))
ao.APPS_STATE.parent.mkdir(parents=True, exist_ok=True)
ao.APPS_STATE.write_text(json.dumps({"word": {"launchedBy": "office-owner/delta", "pid": 1, "lastActivity": 1000.0}}))
code, out = ao.cmd_sweep(3.0, True)
check("sweep --dry-run: lists the leases the real sweep will drop, removes none, never moves the app's idle clock",
      sum(i.get("would") == "drop" for i in out["items"]) == 2 and len(list(ao.LEASES.glob("*.json"))) == 2
      and json.loads(ao.APPS_STATE.read_text())["word"]["lastActivity"] == 1000.0, out)
ao.APPS_STATE.unlink()
code, out = ao.cmd_sweep(3.0)
check("sweep: leases of documents closed by hand are dropped at once, the shared one too",
      not list(ao.LEASES.glob("*.json")) and sum(i["result"] == "dropped" for i in out["items"]) == 2, out)
docs["Microsoft Word"] = {str(f1): True}
ao.cmd_open("delta", str(f1))
lf = next(ao.LEASES.glob("*.json")); d = json.loads(lf.read_text()); d["openedAt"] = time.time() - 5 * 3600; lf.write_text(json.dumps(d))
_leases = ao.leases
def leases_then_renew():
    ls = _leases(); ao.leases = _leases; ao.cmd_renew("delta", str(f1)); return ls
ao.leases = leases_then_renew
code, out = ao.cmd_sweep(3.0)
ao.leases = _leases
check("sweep re-reads each lease before closing — renewed in between → left open", str(f1) in docs["Microsoft Word"], out)
for f in ao.LEASES.glob("*.json"): f.unlink()
# an app that is not running is never asked — `tell application` would launch it
asked = []
def quit_word(sc):
    if "System Events" in sc:
        return 0, "false"
    asked.append(sc); return 0, "closed"
ao.RUN = quit_word
check("close: Word not running → 'gone', and Word is never addressed (it would launch on the human's screen)",
      ao.close_if_saved("word", [str(f1)]) == "gone" and not asked, asked)
ao.RUN = lambda sc: (124, "")
check("close: cannot tell whether Word runs → unknown", ao.close_if_saved("word", [str(f1)]) == "unknown")
ao.RUN = real_osa
docs.clear()
check("an app that is not running is never started to look", ao.open_paths("word") == [])

# ── office-owner : who launched the app, Word→PDF, quit only what the owner launched ──
ao.APPS_STATE = tmp / "office_apps.json"; ao.INFLIGHT = tmp / "office_inflight"; ao.WORD_DIR = tmp / "word-convert"; ao.OUTPUTS = tmp / "office_outputs.json"
pids = {"word": None}
ao.PGREP = lambda app: pids.get(app)
calls = []
def word_osa(sc):
    calls.append(sc)
    if "save as d file name" in sc:
        m = re.search(r'file name "([^"]+)"', sc); Path(m.group(1)).write_bytes(b"%PDF- test"); pids["word"] = 777
        return 0, ""
    if "count of documents) is 0 then" in sc:
        return 0, "quit" if not docs.get("Microsoft Word") else "busy %d" % len(docs["Microsoft Word"])
    return osa(sc)
ao.RUN = word_osa
import zipfile as _zf
def make_docx(path, body="<w:document xmlns:w='urn:w'><w:body/></w:document>"):
    with _zf.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types xmlns='urn:t'/>"); z.writestr("word/document.xml", body)
    return path
src = make_docx(tmp / "agent" / "מכתב.docx"); SRC_BYTES = src.read_bytes()
code, out = ao.cmd_pdf("bravo", str(src))
st = json.loads(ao.APPS_STATE.read_text())
check("pdf: through real Word, its own uniquely named copy (never 'active document'), PDF beside the source",
      code == 0 and out["renderer"] == "Microsoft Word" and Path(out["pdf"]).exists()
      and all("active document" not in c for c in calls) and any("save as d file name" in c and "ofc-pdf-" in c for c in calls)
      and not list(ao.WORD_DIR.glob("ofc-pdf-*.docx")), (out, calls[:3]))
def _pdf_script(**kw):
    calls.clear(); c_, o_ = ao.cmd_pdf("bravo", str(src), force=True, **kw)
    sc = next((c for c in calls if "save as d file name" in c), ""); return c_, o_, sc
c_, o_, sc = _pdf_script()
check("pdf (no flag): Word's own view, as before — no revisions accepted, nothing about printing them", c_ == 0 and "revisions" not in sc and "comments" not in sc, sc)
c_, o_, sc = _pdf_script(clean=True)
check("pdf --clean: on the temp copy, before saving, accept all revisions and delete all comments; fail if any remain; don't print revisions",
      c_ == 0 and sc.index("accept all revisions d") < sc.index("delete all comments d") < sc.index('error "Unaccepted revisions remain"')
      < sc.index('error "Comments remain"') < sc.index("set print revisions of d to false") < sc.index("save as d file name")
      and "set d to document \"ofc-pdf-" in sc and src.read_bytes() == SRC_BYTES, sc)
c_, o_, sc = _pdf_script(with_markup=True)
check("pdf --with-markup: revisions shown and printed, nothing accepted or deleted",
      c_ == 0 and sc.index("set print revisions of d to true") < sc.index("save as d file name") and "set show revisions of d to true" in sc
      and "accept all" not in sc and "delete all comments" not in sc, sc)
_run0 = ao.RUN
def _comments_stay(sc_):
    calls.append(sc_)
    return (1, 'execution error: Comments remain (-2700)') if 'error "Comments remain"' in sc_ else _run0(sc_)
ao.RUN = _comments_stay
c_, o_ = ao.cmd_pdf("bravo", str(src), force=True, clean=True)
ao.RUN = _run0
check("pdf --clean: Word could not remove every comment → failed with the reason, no PDF written by that run",
      c_ == 1 and o_["status"] == "failed" and "Comments remain" in o_["why"] and not list(ao.WORD_DIR.glob("ofc-pdf-*")), o_)
try:
    with contextlib.redirect_stderr(io.StringIO()):
        ao.main(["pdf", "--agent", "bravo", "--clean", "--with-markup", str(src)]); _ex = None
except SystemExit as e:
    _ex = e.code
check("pdf: --clean and --with-markup together are refused by the command line (usage error)", _ex == 2, _ex)
try:
    ao.pdf_policy(True, True); _ex = None
except ValueError:
    _ex = "ValueError"
check("pdf_policy: both at once is an error from Python too, never a silent pick", _ex == "ValueError")
check("pdf: Word was NOT running → recorded as launched by the owner, with its pid", st["word"]["launchedBy"].startswith("office-owner/")
      and st["word"]["pid"] == 777, st)
st["word"]["lastActivity"] = time.time() - 5; ao.save_apps_state(st)
check("idle < 10 min → not quit", ao.idle_quit() == [])
st["word"]["lastActivity"] = time.time() - 700; ao.save_apps_state(st)
docs["Microsoft Word"] = {"/x/human.docx": True}
r = ao.idle_quit()
check("idle 10+ min but a document is open in it → 'busy', never quit (count checked in the same AppleScript)", r and r[0]["result"].startswith("busy"), r)
docs["Microsoft Word"] = {}
r = ao.idle_quit()
check("owner-launched, idle 10+ min, no lease, no documents → quit", r and r[0]["result"] == "quit" and "word" not in json.loads(ao.APPS_STATE.read_text()), r)
pids["word"] = 888
ao.note_use("word", "office-owner/bravo")
st = json.loads(ao.APPS_STATE.read_text())
check("Word already running when the owner arrives → the human's, never quit", st["word"]["launchedBy"] == "human")
st["word"]["lastActivity"] = time.time() - 9999; ao.save_apps_state(st)
check("…even after hours idle", ao.idle_quit() == [])
ao.save_apps_state({"word": {"launchedBy": "office-owner/x", "pid": 777, "lastActivity": time.time() - 9999}})
pids["word"] = 999
ao.idle_quit()
check("owner launched pid 777, but Word now runs as 999 (the human relaunched it) → it becomes the human's", json.loads(ao.APPS_STATE.read_text())["word"]["launchedBy"] == "human")
ao.save_apps_state({"word": {"launchedBy": "office-owner/x", "pid": 999, "lastActivity": time.time() - 9999}})
with ao.inflight("word"):
    r = ao.idle_quit()
check("a conversion in flight → never quit", r == [], r)
def stuck(sc):
    calls.append(sc); return 124, ""
ao.RUN = stuck; calls.clear()
code, out = ao.cmd_pdf("bravo", str(src), force=True)
check("Word hangs (a dialog) → clear failure, and the cleanup closes ONLY that copy by name", code == 1 and any("close x saving no" in c and "ofc-pdf-" in c for c in calls[1:]), (out, len(calls)))
check("…and no leftover temp copy or empty PDF in the work folder", not list(ao.WORD_DIR.glob("ofc-pdf-*")), list(ao.WORD_DIR.glob("*")))
calls.clear()
code, out = ao.cmd_pdf("bravo", str(src), out=str(src))
check("pdf --out = the source itself → refused before Word is touched (never overwrite the document)", code == 1 and not calls and src.read_bytes() == SRC_BYTES, out)
code, out = ao.cmd_pdf("bravo", str(src), out=str(tmp / "agent" / "x.docx"))
check("pdf --out must end in .pdf", code == 1 and not calls, out)
ao.RUN = osa

# Enterprise Readiness: offline policy preview with synthetic authority and a fake clock.
preview_tool = load("../tools/permission_preview.py")
def policy_result(who="primary-a", minute=0, agent="bravo", resource="dialog-a", **changes):
    return preview_tool.preview(agent, who, minute, resource=resource, **changes)

check("preview: owner, unknown subject and unregistered agent cannot respond",
      policy_result("owner-a") == "self" and policy_result("unknown") == policy_result(agent="unknown") == "hidden")
check("preview: personal agents are invisible even with a known resource",
      policy_result(agent="alpha", resource="private") == "hidden")
check("preview: primary remains eligible when backup joins at the deadline",
      [policy_result("backup-a", m) for m in (0, 4, 5, 11, 12, 15)] ==
      ["waiting", "waiting", "eligible", "eligible", "stale", "expired"] and policy_result(minute=5) == "eligible")
check("preview: permanent failure advances immediately, a refusal still blocks both",
      policy_result("backup-a", permanent_failure=True) == "eligible"
      and all(policy_result(who, refused=True, permanent_failure=True) == "refused" for who in ("primary-a", "backup-a")))
check("preview: scope, operation, resource, revision and expiry checked independently",
      policy_result("primary-b") == policy_result(resource="dialog-b") == "hidden"
      and policy_result(operation="send") == "blocked" and policy_result(revision=6) == "stale"
      and policy_result(minute=15) == "expired")
check("preview: an unrelated responder cannot distinguish expiry, refusal or outdated policy",
      all(policy_result(who, minute, **opts) == "hidden"
          for who in ("unknown", "primary-b") for minute in (0, 12, 15)
          for opts in ({}, {"revision": 6}, {"refused": True}, {"operation": "send"}, {"permanent_failure": True})))
enrollment = preview_tool.AGENTS["bravo"]
try:
    preview_tool.AGENTS["bravo"] = enrollment._replace(expires=0)
    check("preview: expired enrollment is visible only within the authorized scope",
          policy_result("unknown") == policy_result("primary-b") == policy_result(agent="missing") == "hidden"
          and policy_result() == policy_result("owner-a") == "stale")
finally:
    preview_tool.AGENTS["bravo"] = enrollment
first_grant = preview_tool.GRANTS[0]
check("preview: revoked, ambiguous or stale grants fail closed",
      all(policy_result(grants=grants) != "eligible" for grants in ((), (first_grant, first_grant),
          (first_grant._replace(revision=6),), (first_grant._replace(role="admin"),), (first_grant._replace(expires=0),))))
policy_examples = dict(preview_tool.examples())
check("preview: both roles have allow and deny cases in both scopes",
      len(policy_examples) == 112 and all(policy_examples[(agent, role, 5, "normal")] == "eligible"
      and policy_examples[(agent, role, 5, "forbidden")] == "blocked"
      and policy_examples[(agent, role, 5, "out")] == "hidden" for agent in ("bravo", "charlie") for role in ("primary", "backup")))
check("preview: localized offline pages contain no personal fixture or external assets",
      all(f'dir="{direction}"' in page and "__DATA__" not in page and "alpha" not in page and "https://" not in page
          for lang, direction in (("en", "ltr"), ("he", "rtl")) for page in [preview_tool.render(lang)]))

# ── English + Hebrew: the message catalog, the frame's side, one configurable root ──
import subprocess
sys.path.insert(0, str(HERE))
import rainbow_i18n as i18n
check("every message has a text in every language", all(set(v) >= set(i18n.LANGS) and all(v.values()) for v in i18n.M.values()),
      [k for k, v in i18n.M.items() if not set(v) >= set(i18n.LANGS)])
used = set()
for f in [*HERE.glob("*.sh"), HERE.parent / "examples" / "agent-launcher.sh", HERE.parent / "install" / "make-desktop-apps.sh"]:
    used |= set(re.findall(r"msg ([a-z]+\.[a-z_.]+)", f.read_text(encoding="utf-8")))
used |= {"desk.name.human", "desk.name.all"}
check("every message a shell script asks for exists in the catalog", used and used <= set(i18n.M), sorted(used - set(i18n.M)))
for f in [*HERE.glob("*.py"), *HERE.glob("*.sh"), HERE.parent / "examples" / "agent-launcher.sh", HERE.parent / "install" / "make-desktop-apps.sh"]:
    if f.name == "rainbow_i18n.py":
        continue
    heb = [ln for ln in f.read_text(encoding="utf-8").splitlines() if re.search("[\u0590-\u05FF]", ln)]
    check(f"no Hebrew left in code outside the catalog: {f.name}", not heb, heb[:2])

os.environ["RAINBOW_LANG"] = "en"
code, out = bo.do_stop(CHARLIE_A, "alpha")
check("English: an agent's stop is refused with an English why — the status word and exit code unchanged",
      code == 2 and out["status"] == "refused" and out["why"] == "only the human closes צ׳רלי's browser (stop --by human). An agent that needs a recovery uses recover", out)
check("English: the profile is named '<label> — agent · do not touch'", bo.display_name({"label": "Charlie"}) == "Charlie — agent · do not touch")
code, out = ao.cmd_pdf("bravo", str(tmp / "missing.docx"))
check("English: office-owner explains in English too", code == 1 and out["why"].startswith("no such file"), out)
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
code, out = bo.do_stop(CHARLIE_A, "alpha")
check("Hebrew: the same refusal in Hebrew", code == 2 and out["why"].startswith("רק האדם סוגר"), out)

check("RTL keeps the theme key it always had (no rebuild for existing Hebrew installs)", bo.theme_key(CHARLIE_A) == f"{bo.THEME_VERSION}:#F4511E:צ׳רלי")
os.environ["RAINBOW_LANG"] = "en"
check("LTR has its own theme key, so switching language rebuilds the frame once", bo.theme_key(CHARLIE_A).endswith(":ltr2"))
bo_fresh = load("browser-owner.py")
bo_fresh.THEMES = tmp / "themes-i18n"
seen = []
_run = bo_fresh.subprocess.run
bo_fresh.subprocess.run = lambda args, **kw: (seen.append(args), subprocess.CompletedProcess(args, 1, "", ""))[1]
try:
    for lg in ("en", "he"):
        os.environ["RAINBOW_LANG"] = lg
        bo_fresh.build_theme({"name": "zed", "label": "Zed", "color": "#8E24AA"})
finally:
    bo_fresh.subprocess.run = _run
check("frame text and side follow the language: LTR → 'Zed · AI Agent · Do not touch' drawn on the right",
      seen[0][5] == "Zed · AI Agent · Do not touch" and seen[0][-1] == "ltr", seen[0][4:])
check("…RTL → the Hebrew text on the left", seen[1][5] == "Zed · סוכן · לא לגעת" and seen[1][-1] == "rtl", seen[1][4:])
check("the theme's name follows the language", json.loads((tmp / "themes-i18n" / "zed" / "manifest.json").read_text())["name"] == "סוכן: Zed")

os.environ.pop("RAINBOW_LANG")
i18n._mac_lang = lambda: ""
for env, want in (({"LANG": "he_IL.UTF-8"}, "he"), ({"LANG": "en_US.UTF-8"}, "en"), ({}, "en")):
    i18n._detected = None
    saved = {k: os.environ.pop(k, None) for k in ("LC_ALL", "LC_MESSAGES", "LANG")}
    os.environ.update(env)
    got = i18n.lang()
    for k, v in saved.items():
        os.environ.pop(k, None)
        if v is not None:
            os.environ[k] = v
    check(f"no RAINBOW_LANG: locale {env.get('LANG', '(none)')} → {want}", got == want, got)
i18n._detected = None
i18n._mac_lang = lambda: "he-il"
check("macOS preferred language Hebrew → he (before LANG, which launchd sets to en_US)", i18n.lang() == "he")
os.environ["RAINBOW_LANG"] = "en"
check("RAINBOW_LANG wins over the Mac's language", i18n.lang() == "en")
r = subprocess.run([sys.executable, "-I", str(HERE / "rainbow_i18n.py"), "desk.opened", "name=Alpha"], capture_output=True, text=True,
                   env=dict(os.environ, RAINBOW_LANG="en"))
check("the shell scripts' helper prints one message", r.stdout.strip() == "Alpha's browser is open", r.stdout)
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own

os.environ["RAINBOW_HOME"] = str(tmp / "root")
bo_root, ao_root = load("browser-owner.py"), load("agent-office.py")
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
check("RAINBOW_HOME moves logs, state and themes in one place",
      bo_root.SHARED == tmp / "root" and bo_root.THEMES == tmp / "root" / "themes" and ao_root.LEASES == tmp / "root" / "state" / "doc_leases"
      and ao_root.LOG == tmp / "root" / "logs" / "agent-office.log" and ao_root.WORD_DIR == tmp / "root" / "word-convert",
      (bo_root.SHARED, ao_root.LEASES))

# ── install.sh (into a fake home; launchd is never touched in a test) ──
fake_home = tmp / "home"; fake_home.mkdir()
ienv = dict(os.environ, HOME=str(fake_home), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_INSTALL_NO_LAUNCHCTL="1")
ienv.pop("RAINBOW_HOME", None)
installer = str(HERE.parent / "install.sh")
r = subprocess.run(["bash", installer, "--with-sweep"], capture_output=True, text=True, env=ienv)
ib = fake_home / "bin"
plist = fake_home / "Library" / "LaunchAgents" / "com.rainbowomma.agent-office-sweep.plist"
check("install: the tools land together in ~/bin, executable, with the message catalog",
      r.returncode == 0 and all(os.access(ib / n, os.X_OK) for n in ("browser-owner", "port-owner", "proc-owner", "as-agent", "rainbowomma-mcp", "rainbowomma-session-end", "office-owner", "agent-office", "kill-chrome.sh", "rainbowomma-guard", "cua-color-proxy"))
      and (ib / "rainbow_i18n.py").exists(), r.stdout + r.stderr)
check("install: browsers.json is created from the example", json.loads((ib / "browsers.json").read_text())["agents"].keys() >= {"alpha"})
check("install: the state folders exist", all((fake_home / ".rainbowomma" / d).is_dir() for d in ("logs", "state", "word-convert")))
ptxt = plist.read_text() if plist.exists() else ""
check("install: the sweep job has absolute paths — launchd does not expand ~",
      "~" not in ptxt and f"<string>{ib}/agent-office</string>" in ptxt and str(fake_home / ".rainbowomma" / "logs") in ptxt, ptxt[:300])
(ib / "browsers.json").write_text('{"agents": {"mine": {}}}')
r = subprocess.run(["bash", installer], capture_output=True, text=True, env=ienv)
check("install: a second run never overwrites your browsers.json", r.returncode == 0 and "mine" in (ib / "browsers.json").read_text())
r = subprocess.run(["bash", installer, "--with-sweep"], capture_output=True, text=True, env=dict(ienv, RAINBOW_HOME=str(tmp / "elsewhere")))
check("install: a custom RAINBOW_HOME is handed to the sweep job", "<key>RAINBOW_HOME</key><string>" + str(tmp / "elsewhere") in plist.read_text())
dry_home = tmp / "dry"; dry_home.mkdir()
r = subprocess.run(["bash", installer, "--with-sweep", "--dry-run"], capture_output=True, text=True, env=dict(ienv, HOME=str(dry_home)))
check("install --dry-run changes nothing", r.returncode == 0 and not any(dry_home.iterdir()), list(dry_home.iterdir()))
steps_ = lambda out: [re.fullmatch(r"\[(\d+)/(\d+)\] (.+?) — (done|kept|would)(?: \((.*)\))?", x) for x in out.splitlines() if x.startswith("[")]
st_dry = steps_(r.stdout)
check("install (#61): numbered steps, each with one result word — a dry run says would for each, then a summary of what it would do",
      st_dry and all(st_dry) and [int(m[1]) for m in st_dry] == list(range(1, len(st_dry) + 1)) and all(int(m[2]) == len(st_dry) for m in st_dry)
      and {m[4] for m in st_dry} == {"would"} and "Dry run — nothing was changed. It would:" in r.stdout
      and re.search(r"^  files     \d+ new · 0 updated · 0 replaced, yours saved first · 0 unchanged$", r.stdout, re.M)
      and "  jobs      com.rainbowomma.agent-office-sweep\n" in r.stdout and "Done. Next" not in r.stdout and "would: cp" not in r.stdout, r.stdout[-900:])
sh_home = tmp / "steps-home"; (sh_home / "bin").mkdir(parents=True); (sh_home / "bin" / "receipts").write_text("my own\n")
shenv = dict(ienv, HOME=str(sh_home))
r_s1 = subprocess.run(["bash", installer, "--with-sweep"], capture_output=True, text=True, env=shenv)
snap_ = {f: f.read_bytes() for f in sh_home.rglob("*") if f.is_file()}
r_s2 = subprocess.run(["bash", installer, "--with-sweep", "--dry-run"], capture_output=True, text=True, env=shenv)
s1, s2 = steps_(r_s1.stdout), steps_(r_s2.stdout)
n_tools = sum(1 for f in HERE.iterdir() if f.name not in ("browsers.json", "__pycache__"))
check("install (#61): a real run says done for each step, with the files counted; your own file replaced is counted and saved",
      r_s1.returncode == 0 and s1 and all(s1) and len(s1) == 5 and [m[4] for m in s1] == ["done", "done", "done", "done", "done"]
      and s1[0][5] == f"{n_tools - 1} new · 0 updated · 1 replaced, yours saved first · 0 unchanged" and "saved in" in r_s1.stdout, r_s1.stdout[-900:])
check("install (#61): a dry run over an install counts what is unchanged, keeps your registry, and changes nothing",
      r_s2.returncode == 0 and s2 and s2[1][4] == "kept" and f"  files     0 new · 0 updated · 0 replaced, yours saved first · {n_tools} unchanged" in r_s2.stdout
      and "  settings  browsers.json: yours, kept as it is" in r_s2.stdout
      and snap_ == {f: f.read_bytes() for f in sh_home.rglob("*") if f.is_file()}, r_s2.stdout[-700:])
r_fail = subprocess.run(["bash", installer, "--migrate-from", str(tmp / "no-such-old-install")], capture_output=True, text=True, env=dict(ienv, HOME=str(tmp / "fail-home")))
check("install (#61): a failure names the step it stopped at, once, and exits non-zero", r_fail.returncode != 0
      and r_fail.stderr.count("✗ install.sh failed at step [3/5] migrating") == 1 and "[4/5]" not in r_fail.stdout, r_fail.stderr[-400:])
r = subprocess.run(["bash", installer], capture_output=True, text=True, env=dict(ienv, RAINBOW_INSTALL_ANY_OS="0"))
check("install: refuses to run anywhere but macOS", sys.platform == "darwin" or (r.returncode == 1 and "macOS" in r.stderr), r.stderr)

# ── the shared guard (bin/rainbowomma-guard.py), fed each agent framework's hook payload on stdin ──
guard = str(HERE / "rainbowomma-guard.py")
def run_guard(ev, *args):
    r = subprocess.run([sys.executable, "-I", guard, *args], input=json.dumps(ev), capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr
def hook(cmd, tool="Bash"):
    code, _, err = run_guard({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": cmd}})
    return code, err
blocked_cmds = ["pkill -f 'Google Chrome'", "cd /tmp && pkill -f chrome", "sudo killall 'Google Chrome'", "kill -9 $(pgrep -f remote-debugging)",
                "kill `pgrep Chrome`", "pgrep -f Chrome | xargs kill", "osascript -e 'tell application \"Google Chrome\" to quit'",
                "osascript -e 'quit app \"Google Chrome\"'",
                "'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' --remote-debugging-port=9222 --user-data-dir=/tmp/x"]
res = [hook(c) for c in blocked_cmds]
check("guard blocks every way around the owner (exit 2, a reason for the agent on stderr)",
      all(code == 2 and "browser-owner" in err for code, err in res), [c for c, (code, _) in zip(blocked_cmds, res) if code != 2])
# "kill <pid>" with no agent name: let through only when no such process lives — 99999999 is above any pid_max (12345 was
# alive on a CI Mac once)
allowed = ["~/bin/browser-owner start alpha --by alpha", "~/bin/office-owner pdf --agent alpha a.docx", "kill 99999999", "ls ~/pkill-notes",
           "echo skill", "osascript -e 'tell application \"Google Chrome\" to get URL of active tab of front window'"]
res = [hook(c) for c in allowed]
check("…and lets the owner and ordinary commands through", all(code == 0 for code, _ in res), [c for c, (code, _) in zip(allowed, res) if code])
check("…and lets through a payload that carries no command (e.g. a file read)",
      run_guard({"tool_name": "Read", "tool_input": {"file_path": "/tmp/pkill-notes"}})[0] == 0)
check("…and lets through anything it can't parse", subprocess.run([sys.executable, "-I", guard], input="not json", capture_output=True, text=True).returncode == 0)
BAD = "pkill -f 'Google Chrome'"
shapes = {
    "Claude Code / Codex / Gemini / Qwen / Factory / Hermes / Goose / Copilot PreToolUse": {"tool_name": "run_shell_command", "tool_input": {"command": BAD}},
    "Cursor beforeShellExecution": {"hook_event_name": "beforeShellExecution", "command": BAD, "cwd": "/tmp"},
    "Windsurf pre_run_command": {"agent_action_name": "pre_run_command", "tool_info": {"command_line": BAD, "cwd": "/tmp"}},
    "Copilot CLI preToolUse (toolArgs as JSON text)": {"toolName": "bash", "toolArgs": json.dumps({"command": BAD})},
    "Cline CLI": {"tool_call": {"name": "run_commands", "input": {"commands": ["ls", BAD]}}},
    "Cline extension": {"preToolUse": {"toolName": "execute_command", "parameters": {"command": BAD}}},
    "Cline extension (stringified parameters)": {"preToolUse": {"toolName": "execute_command", "parameters": json.dumps({"command": BAD})}},
}
missed = [name for name, ev in shapes.items() if run_guard(ev)[0] != 2]
check("guard finds the command in every framework's payload shape", not missed, missed)
code, out, _ = run_guard(shapes["Cline CLI"], "--format", "cline")
check("guard --format cline answers Cline's way: {cancel: true, errorMessage}", code == 0 and json.loads(out)["cancel"] is True and "browser-owner" in json.loads(out)["errorMessage"], out)

# ── the adapters: every file parses, and every hook points at the shared guard ──
AD = HERE.parent / "adapters"
bad_json = []
for f in AD.rglob("*.json"):
    try:
        json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        bad_json.append(str(f.relative_to(AD)))
check("every adapter JSON file parses", not bad_json, bad_json)
try:
    import tomllib
    pol = tomllib.loads((AD / "gemini-cli" / "policies" / "rainbowomma.toml").read_text(encoding="utf-8"))
    rx = [r["commandRegex"] for r in pol["rule"] if "commandRegex" in r][0]
    check("Gemini policy: a hard deny for pkill/killall, and its regex catches AppleScript quitting Chrome",
          pol["rule"][0]["decision"] == "deny" and set(pol["rule"][0]["commandPrefix"]) == {"pkill", "killall"}
          and re.search(rx, '{"command":"osascript -e \'tell application \\"Google Chrome\\" to quit\'"') and not re.search(rx, '{"command":"ls"'))
except ImportError:
    pass
zed = json.loads((AD / "zed" / "settings.json").read_text())["agent"]["tool_permissions"]["tools"]["terminal"]["always_deny"]
check("Zed always_deny regexes catch what the guard catches", all(any(re.search(p["pattern"], c.lower()) for p in zed) for c in blocked_cmds)
      and not any(re.search(p["pattern"], c.lower()) for p in zed for c in allowed))
hooks_files = ["claude-code/settings.json", "codex/hooks.json", "gemini-cli/settings.json", "qwen-code/settings.json", "factory-droid/hooks.json",
               "goose/rainbowomma/hooks/hooks.json", "copilot/copilot-cli.json", "copilot/vscode.json", "cursor/hooks.json", "windsurf/hooks.json",
               "hermes/hooks.yaml", "cline/PreToolUse"]
check("every hook adapter runs the shared guard", all("rainbowomma-guard" in (AD / f).read_text(encoding="utf-8") for f in hooks_files),
      [f for f in hooks_files if "rainbowomma-guard" not in (AD / f).read_text(encoding="utf-8")])
check("the Cline hook asks the guard for Cline's answer format", "--format cline" in (AD / "cline" / "PreToolUse").read_text())
check("Codex exec policy forbids pkill and killall", 'decision = "forbidden"' in (AD / "codex" / "rainbowomma.rules").read_text()
      and "pkill" in (AD / "codex" / "rainbowomma.rules").read_text())
oc = json.loads((AD / "opencode" / "opencode.json").read_text())["permission"]["bash"]
check("OpenCode: pkill/killall denied after the catch-all (the last match wins)", list(oc)[0] == "*" and oc["pkill *"] == "deny" and oc["killall *"] == "deny")
check("the OpenCode and Kilo plugins are the same file", (AD / "opencode" / "plugins" / "rainbowomma.js").read_text() == (AD / "kilo-code" / "plugins" / "rainbowomma.js").read_text())
agents_md = (HERE.parent / "docs" / "AGENTS.md").read_text(encoding="utf-8")
linked = set(re.findall(r"\(\.\./(adapters/[^)]+)\)", agents_md))
check("docs/AGENTS.md links only to adapter files that exist", linked and all((HERE.parent / l.rstrip("/")).exists() for l in linked),
      [l for l in linked if not (HERE.parent / l.rstrip("/")).exists()])

# ── cua-color-proxy: a fake `cua-driver mcp` (MCP over stdio) — never the real driver in a test ──
FAKE_DRIVER = r"""
import json, sys
calls = open(sys.argv[1], "a")
for line in sys.stdin:
    m = json.loads(line)
    calls.write(line); calls.flush()
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-cua", "version": "0.21.0"}}
    elif m["method"] == "tools/call":
        n, a = m["params"]["name"], m["params"].get("arguments") or {}
        if n == "start_session":
            sc = {"session": a.get("session") or "implicit-7", "active": True}
            res = {"content": [{"type": "text", "text": json.dumps(sc)}], "structuredContent": sc}
        elif n == "set_agent_cursor_theme" and a["theme_id"].endswith(".missing"):
            res = {"content": [{"type": "text", "text": "theme not installed"}], "isError": True}
        else:
            res = {"content": [{"type": "text", "text": n + " ok"}], "structuredContent": {"ok": True}}
    else:
        res = {}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)
"""
(tmp / "fake_cua.py").write_text(FAKE_DRIVER)
proxy = str(HERE / "cua-color-proxy.py")
def through_proxy(msgs, agent="alpha", idle=None):
    log_f = tmp / f"cua-calls-{time.time_ns()}.jsonl"
    env = dict(os.environ, RAINBOW_HOME=str(tmp / "cua-home"))
    if idle is not None:
        env["RAINBOW_CUA_IDLE_S"] = str(idle)
    r = subprocess.run([sys.executable, "-I", proxy, "--agent", agent, "--driver", sys.executable, "--", "-I", str(tmp / "fake_cua.py"), str(log_f)],
                       input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, timeout=60, env=env)
    got = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
    seen = [json.loads(x) for x in log_f.read_text().splitlines()] if log_f.exists() else []
    return got, [(c["params"]["name"], c["params"].get("arguments") or {}) for c in seen if c.get("method") == "tools/call"]
def tc(i, name, **args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
INIT = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]
got, calls = through_proxy(INIT + [tc(1, "click", x=1, y=2), tc(2, "type_text", text="hi")])
check("proxy: before the agent's first action, its implicit session starts with the agent's cursor theme",
      calls[:3] == [("start_session", {"cursor_theme": {"theme_id": "com.rainbowomma.cursor.alpha", "reduced_motion": "on"}}),
                    ("set_agent_cursor_theme", {"session": "implicit-7", "theme_id": "com.rainbowomma.cursor.alpha", "reduced_motion": "on"}),
                    ("click", {"x": 1, "y": 2})], calls)
check("proxy: …once — the next action goes straight through", [c[0] for c in calls] == ["start_session", "set_agent_cursor_theme", "click", "type_text"], calls)
check("proxy: the agent sees only its own answers, ids unchanged (ours never reach it)",
      [m.get("id") for m in got] == [0, 1, 2] and got[1]["result"]["content"][0]["text"] == "click ok", got)
got, calls = through_proxy(INIT + [tc(1, "click", session="run1"), tc(2, "click", session="run1"), tc(3, "end_session", session="run1"),
                                   tc(4, "click", session="run1")], agent="bravo")
check("proxy: a named session is themed once, with the agent's own theme",
      calls[:2] == [("start_session", {"cursor_theme": {"theme_id": "com.rainbowomma.cursor.bravo", "reduced_motion": "on"}, "session": "run1"}),
                    ("set_agent_cursor_theme", {"session": "run1", "theme_id": "com.rainbowomma.cursor.bravo", "reduced_motion": "on"})], calls)
check("proxy: a session the agent ended is never revived by the proxy",
      [c[0] for c in calls] == ["start_session", "set_agent_cursor_theme", "click", "click", "end_session", "click"], calls)
got, calls = through_proxy(INIT + [tc(1, "click"), tc(2, "click")], idle=0)
check("proxy: after an idle gap (the driver drops the implicit session) it is themed again",
      [c[0] for c in calls].count("start_session") == 2, calls)
got, calls = through_proxy(INIT + [tc(1, "click")], agent="missing")
check("proxy: a theme that is not installed never blocks the agent — its call goes through and it gets its answer",
      calls[-1] == ("click", {}) and [m.get("id") for m in got] == [0, 1] and "isError" not in got[1]["result"], (calls, got))
r = subprocess.run([sys.executable, "-I", proxy, "--agent", "alpha", "--driver", ""], capture_output=True, text=True,
                   env=dict(os.environ, PATH="/nonexistent", CUA_DRIVER=""))
check("proxy: no cua-driver → a clear error on stderr, nothing on stdout (stdout belongs to the MCP client)",
      sys.platform == "darwin" or (r.returncode == 1 and not r.stdout and "cua-driver not found" in r.stderr), (r.stdout, r.stderr))

# ── the review's findings stay fixed ──
ROOT_DIR = HERE.parent
mk = (ROOT_DIR / "install" / "make-desktop-apps.sh").read_text(encoding="utf-8")
check("desktop icons come from browsers.json, not from hard-coded agents", not re.search(r"\b(alpha|bravo|charlie)\b", mk) and "browser-owner\" list" in mk)
desk = (HERE / "desk-browser.sh").read_text(encoding="utf-8")
check("desk-browser.sh accepts any registered agent", not re.search(r"\b(alpha|bravo|charlie)\b", desk) and "names" in desk)
launcher = (ROOT_DIR / "examples" / "agent-launcher.sh").read_text(encoding="utf-8")
check("the example launcher never claims to be the human", "--by human" not in launcher and 'LAUNCH_BY="${LAUNCH_BY:-alpha}"' in launcher)
check("the example launcher stops recursing when browser-owner calls it (BROWSER_OWNER_LAUNCH)", "BROWSER_OWNER_LAUNCH" in launcher)
check("the example launcher allows exact CDP origins, never *", "--remote-allow-origins=*" not in launcher and "127.0.0.1:9222" in launcher)
check("shell tools find each other beside themselves, so install.sh --bin works",
      all("$HOME/bin" not in (HERE / f).read_text(encoding="utf-8") for f in ("desk-browser.sh", "kill-chrome.sh", "human-chrome.sh")))
_reg = bo.REGISTRY
bo.REGISTRY = tmp / "nowhere" / "browsers.json"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = bo.main(["list"])
bo.REGISTRY = _reg
check("no browsers.json → one JSON answer that says how to create it", rc == 1 and "install.sh" in json.loads(buf.getvalue())["why"], buf.getvalue())

# ── the second review's findings stay fixed ──
# 1–3: the guard reads the shell line (words, pipes, $( ), sh -c), not the raw text
bypasses = ["/usr/bin/pkill -f Chrome", "/usr/bin/killall 'Google Chrome'", "\\pkill Chrome", "sudo -u root /usr/bin/pkill x", "nohup env A=1 pkill x &",
            "bash -c 'pkill Chrome'", "eval \"killall Chrome\"", "ls\npkill Chrome", "kill -9 \"$(pgrep -f Chrome)\"",
            "ps aux | grep Chrome | awk '{print $2}' | xargs kill -9", "lsof -ti :9223 | xargs kill",
            "open -na 'Google Chrome' --args --remote-debugging-port=9223 --user-data-dir=/tmp/x",
            "~/bin/browser-owner stop bravo --by human", "browser-owner start bravo --by=HUMAN", "python3 -I ~/bin/browser-owner.py stop bravo --by human",
            "~/bin/office-owner close --agent bravo x.docx --by human", "~/bin/desk-browser.sh close agents", "bash ~/bin/kill-chrome.sh --all",
            "LAUNCH_BY=human ~/bin/agent-launcher.sh", "export LAUNCH_BY=human; ~/bin/agent-launcher.sh", "lsof -ti :3000 | xargs kill"]
res = [hook(c) for c in bypasses]
check("guard: no way around it by path, backslash, wrapper, sh -c, eval, a new line, ps/lsof | xargs kill, open -a, or posing as the human",
      all(code == 2 for code, _ in res), [c for c, (code, _) in zip(bypasses, res) if code != 2])
harmless = ["git commit -m 'stop using killall and pkill'", "echo \"don't pkill please\"", "grep -rn pkill bin/",
            "cat > notes.md <<'EOF'\nnever run pkill or killall\nEOF", "~/bin/browser-owner stop alpha --by alpha", "~/bin/browser-owner idle-stop bravo --by bravo",
            "echo \"unbalanced", "npm run build && npm test", "python3 -c 'print(1)'"]
res = [hook(c) for c in harmless]
check("guard: words in a message, a search or a heredoc are not commands — let through", all(code == 0 for code, _ in res),
      [c for c, (code, _) in zip(harmless, res) if code])
# 4: one message the proxy can't read never stops the agent's traffic
pm = load("cua-color-proxy.py")
class _Sink:
    def __init__(self): self.lines = []
    def write(self, b): self.lines.append(b)
    def flush(self): pass
    def close(self): pass
px = pm.Proxy.__new__(pm.Proxy); px.agent, px.themed, px.ended = "alpha", {}, set()
px.proc = type("P", (), {"stdin": _Sink()})()
px.theme_session = lambda label: None
feed = [b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"click","arguments":[1]}}\n',
        b'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":"x"}\n', b'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"click"}}\n']
px.pump_agent(io.BytesIO(b"".join(feed)))
check("proxy: malformed tool calls pass through, and the messages after them still reach the driver", px.proc.stdin.lines == feed, px.proc.stdin.lines)
# 5: pdf never replaces a PDF that is already there
ao.RUN = word_osa; calls.clear()
src2 = make_docx(tmp / "agent" / "report.docx"); (tmp / "agent" / "report.pdf").write_bytes(b"%PDF- the human's")
code, out = ao.cmd_pdf("bravo", str(src2))
check("pdf: report.pdf already exists → refused before Word is touched, the old PDF intact",
      code == 1 and not calls and (tmp / "agent" / "report.pdf").read_bytes() == b"%PDF- the human's", out)
code, out = ao.cmd_pdf("bravo", str(src2), force=True)
check("pdf --force: replaces it on purpose", code == 0 and (tmp / "agent" / "report.pdf").read_bytes() == b"%PDF- test", out)
ao.RUN = osa
# 6: a launch record with no pid of ours never adopts the human's Word
ao.save_apps_state({"word": {"launchedBy": "office-owner/x", "pid": None, "launchedAt": time.time() - 9999, "lastActivity": time.time() - 9999}})
pids["word"] = 555
ao.touch("word")
check("touch: a stale owner record without a pid does not adopt the Word running now", json.loads(ao.APPS_STATE.read_text())["word"]["pid"] is None)
r = ao.idle_quit()
check("idle quit: …and that Word becomes the human's, never quit", r == [] and json.loads(ao.APPS_STATE.read_text())["word"]["launchedBy"] == "human", r)
import subprocess as _sp
class _FailOpen:
    TimeoutExpired = _sp.TimeoutExpired
    @staticmethod
    def run(args, **kw):
        return _sp.CompletedProcess(args, 1 if args[0] == "open" else 0, "false", "could not open")
ao.save_apps_state({}); pids["word"] = None
_sub, _run = ao.subprocess, ao.RUN
ao.subprocess, ao.RUN = _FailOpen, None
code, out = ao.cmd_open("bravo", str(src2))
ao.subprocess, ao.RUN = _sub, _run
check("open fails → no 'launched by the owner' record is left behind", code == 1 and "word" not in ao.apps_state(), (out, ao.apps_state()))
# 7: a theme install leaves no file descriptors behind
bo3 = load("browser-owner.py")
_theme_argv = []
class _NoChrome:
    def __init__(self, *a, **k): _theme_argv.append(list(a[0]) if a else [])
    def terminate(self): pass
    def wait(self, timeout=None): return 0
    def kill(self): pass
bo3.subprocess = type("S", (), {"Popen": _NoChrome, "DEVNULL": _sp.DEVNULL})
fd_dir = "/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd"
n0 = len(os.listdir(fd_dir))
t0 = time.time()
ok, why = bo3.install_theme({"profile": str(tmp / "fd-profile")}, tmp, timeout=3)
check("install_theme: no file descriptor leaks, and a Chrome that never answers is seen at once (EOF), not after the timeout",
      not ok and len(os.listdir(fd_dir)) == n0 and time.time() - t0 < 2, (n0, len(os.listdir(fd_dir)), why))
check("install_theme: its pipe Chrome does not set navigator.webdriver (--disable-blink-features=AutomationControlled)",
      _theme_argv and "--remote-debugging-pipe" in _theme_argv[-1] and "--disable-blink-features=AutomationControlled" in _theme_argv[-1], _theme_argv)
# 8: the theme install's own clean quit is told apart, without hiding the real lastStop
qp = tmp / "q-profile"; (qp / "Default").mkdir(parents=True, exist_ok=True)
(qp / "Default" / "Preferences").write_text(json.dumps({"profile": {"exit_type": "Normal"}}))
_bt = bo.boot_time; bo.boot_time = lambda: 0
qa = {"profile": str(qp), "state": str(tmp / "q.json")}
check("a clean quit right after a theme install is the owner's, not a person's ⌘Q", bo.quit_by_person(qa, st={"lastThemeInstall": {"at": bo.now_iso()}}) is False)
check("…and a clean quit with no owner close around it is still a person's ⌘Q", bo.quit_by_person(qa, st={}) is True)
bo.boot_time = _bt
# 9: idle-stop only by the agent itself (or its reaper), and only once it can be idle
bo.processes = lambda: [(200, 1, HUMAN), (600, 1, BRAVO_CMD)]
BR = dict(BRAVO_A, peers=["alpha", "bravo", "charlie"])
Path(BR["state"]).write_text(json.dumps({"lastStart": {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 7200))}}))
killed.clear()
code, out = bo.do_idle_stop(BR, "alpha")
check("idle-stop: another agent is refused — Alpha never closes Bravo's browser", code == 2 and out["status"] == "refused" and not killed, out)
Path(BR["state"]).write_text(json.dumps({"lastStart": {"at": bo.now_iso()}}))
code, out = bo.do_idle_stop(BR, "bravo")
check("idle-stop: refused when the browser was opened less than idleMinutes ago", code == 2 and not killed, out)
Path(BR["state"]).write_text(json.dumps({"lastStart": {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 7200))}}))
code, out = bo.do_idle_stop(BR, "bravo")
check("idle-stop: by the agent itself, after its idle time → closed", code == 0 and killed == [{600}], out)
# 10: the shell tools never call macOS's python3 stub (it pops up an install dialog)
stubby = [f for f in ("bin/kill-chrome.sh", "bin/desk-browser.sh", "bin/human-chrome.sh", "install/make-desktop-apps.sh", "examples/agent-launcher.sh")
          if re.search(r"^[^#]*/usr/bin/python3 -I", (ROOT_DIR / f).read_text(encoding="utf-8"), re.M) or "xcode-select -p" not in (ROOT_DIR / f).read_text(encoding="utf-8")]
stubby += [f for f in ("browser-owner", "office-owner", "agent-office", "rainbowomma-guard", "cua-color-proxy") if "xcode-select -p" not in (HERE / f).read_text()]
check("shell tools and wrappers skip the python3 stub when the developer tools are missing", not stubby, stubby)
r = subprocess.run(["bash", str(HERE / "desk-browser.sh"), "nonsense"], capture_output=True, text=True, env=dict(os.environ, RAINBOW_LANG="en"))
check("…and still print their messages", r.returncode == 2 and "usage" in r.stdout, (r.stdout, r.stderr))
check("desktop icons: a label is escaped inside the AppleScript strings", 'asq "$name"' in mk and '\\"$name\\"' not in mk)

# ── port-owner: a range of ports per agent, leases inside it, the usual ports left to the human ──
check("ports: an agent without \"ports\" gets 100 of its own, from its CDP port (9222 → 41000-41099, 9224 → 41200-41299)",
      reg["alpha"]["ports"] == (41000, 41099) and reg["charlie"]["ports"] == (41200, 41299), (reg["alpha"]["ports"], reg["charlie"]["ports"]))
for bad, why in (({"ports": "41000-41150"}, "overlaps another agent's range"), ({"ports": "80-90"}, "below 1024"), ({"ports": "lots"}, "not a range")):
    r = json.loads(REG.read_text()); r["agents"]["zed"] = dict({"label": "z", "port": 9230, "profile": str(tmp / "zp"), "color": "#000000"}, **bad)
    bp = tmp / "bad-ports.json"; bp.write_text(json.dumps(r))
    try:
        bo.registry(bp); ok_ = False
    except ValueError:
        ok_ = True
    check(f"ports: the registry refuses a range that is {why}", ok_)
os.environ["RAINBOW_HOME"] = str(tmp / "po-home")
po = load("port-owner.py")
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
po.REGISTRY = REG
listening = {}
po.LISTENERS = lambda: dict(listening)
po.BINDABLE = lambda port: port not in listening
code, out = po.cmd_lease("alpha")
check("lease: Alpha gets the first port of its own range", code == 0 and out["status"] == "leased" and out["port"] == 41000, out)
code, out = po.cmd_lease("alpha")
check("lease: asking again for the same name gives the same port back", out["port"] == 41000 and out.get("existing"), out)
listening[41001] = "node (pid 4242)"
code, out = po.cmd_lease("alpha", "web")
check("lease: a second name skips a port something already listens on", out["port"] == 41002, out)
code, out = po.cmd_lease("bravo")
check("lease: Bravo gets its own range, never Alpha's", out["port"] == 41100, out)
code, out = po.cmd_lease("alpha", "api", prefer=3000)
check("lease --prefer 3000: refused — the usual dev ports stay the human's", code == 2 and out["status"] == "refused" and "3000" in out["why"], out)
code, out = po.cmd_lease("alpha", "api", prefer=41150)
check("lease --prefer: a port in Bravo's range is refused for Alpha", code == 2 and "41000-41099" in out["why"], out)
code, out = po.cmd_lease("alpha", "api", prefer=41001)
check("lease --prefer: a port something listens on is refused, and says who", code == 2 and "node (pid 4242)" in out["why"], out)
code, out = po.cmd_lease("ghost")
check("lease: an unknown agent is a failure that names the registered ones", code == 1 and "alpha" in out["why"], out)
w = [po.cmd_who(p)[1] for p in (3000, 41100, 41150, 41001, 12345)]
check("who: 3000 the human's (reserved) · 41100 Bravo's lease · 41150 Bravo's range · 41001 Alpha's range, with its listener · 12345 the human's",
      [(x["owner"], x["why"]) for x in w] == [("human", "reserved"), ("bravo", "lease"), ("bravo", "range"), ("alpha", "range"), ("human", "unassigned")]
      and w[3]["listening"] == "node (pid 4242)", w)
st = json.loads(po.STATE.read_text()); st["leases"][0]["at"] = time.time() - 3600; po.STATE.write_text(json.dumps(st))
code, out = po.cmd_list("alpha")
check("a lease nobody listens on is dropped after 10 minutes", [x["name"] for x in out["leases"]] == ["web"] and out["ranges"] == {"alpha": "41000-41099"}, out)
code, out = po.cmd_release("alpha", every=True)
check("release --all gives back every lease of that agent, and only its", out["count"] == 1 and [x["agent"] for x in po.leases_of()] == ["bravo"], (out, po.leases_of()))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = po.main(["env", "alpha", "--name", "web", "--var", "vite_port"])
check("env: shell words for eval — PORT and any other variable set to the same leased port", rc == 0 and buf.getvalue().strip() == "PORT=41000 VITE_PORT=41000", buf.getvalue())
# the guard, with each agent's ranges and leases
po.cmd_lease("bravo", "web")
genv = dict(os.environ, BROWSER_OWNER_REGISTRY=str(REG), RAINBOW_HOME=str(tmp / "po-home"))
def as_agent(cmd, agent=None):
    e = dict(genv, **({"RAINBOW_AGENT": agent} if agent else {}))
    r = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": cmd}}), capture_output=True, text=True, env=e)
    return r.returncode
alpha_blocked = ["npm run dev -- --port 3000", "PORT=8080 npm start", "PORT=41100 npm start", "python3 -m http.server 8000",
                 "docker run -p 3000:80 nginx", "PORT=3000 bash -c 'npm start'", "export VITE_PORT=5173; npm run dev"]
alpha_allowed = ["PORT=41000 npm run dev", "npm run dev -- --port=41050", "docker run -p 127.0.0.1:41005:80 nginx", "git commit -m 'serve on PORT=3000'",
                 "eval \"$(port-owner env alpha) npm run dev\"", "npm test"]
check("guard as Alpha: no port outside Alpha's own — the human's 3000/8080/5173 and Bravo's range are refused",
      all(as_agent(c, "alpha") == 2 for c in alpha_blocked), [c for c in alpha_blocked if as_agent(c, "alpha") != 2])
check("guard as Alpha: its own ports, a commit message and the port-owner way are let through",
      all(as_agent(c, "alpha") == 0 for c in alpha_allowed), [c for c in alpha_allowed if as_agent(c, "alpha")])
check("guard without RAINBOW_AGENT: only another agent's port is refused (its range or lease); 3000 is let through",
      as_agent("npm run dev -- --port 3000") == 0 and as_agent("npm run dev -- --port 41150") == 2 and as_agent("PORT=41100 npm start") == 2)
port_killers = ["npx kill-port 3000", "kill-port 41100", "fuser -k 3000/tcp", "lsof -ti :41100 | xargs kill -9"]
check("guard: freeing a port by killing whoever holds it is refused (kill-port, fuser -k, lsof | xargs kill)",
      all(as_agent(c, "alpha") == 2 for c in port_killers), [c for c in port_killers if as_agent(c, "alpha") != 2])

# ── proc-owner: whose process this is, and stopping only your own ──
os.environ["RAINBOW_HOME"] = str(tmp / "po-home")
pc = load("proc-owner.py")
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
pc.PO.REGISTRY = REG
listening.clear()
pc.PO.LISTENERS = lambda: dict(listening)
pc.PO.BINDABLE = lambda port: port not in listening
ALPHA_CHROME = f"{CH} --user-data-dir={reg['alpha']['profile']} --remote-debugging-port=9222"
prows = [(1, 0, "launchd"), (500, 1, "/bin/zsh"), (510, 500, "claude"), (511, 510, "npm run dev"), (512, 511, "node server.js"),
         (520, 1, "node orphan.js"), (530, 1, "node bravo-api.js"), (540, 500, "vim notes.txt"), (100, 1, ALPHA_CHROME), (101, 100, HELPER),
         (550, 1, "python3 -m http.server 41003"), (560, 1, "tail -f log")]
pc.PROCESSES = lambda: list(prows)
pc.MARKERS = lambda: {510: "alpha", 520: "alpha", 530: "bravo", 550: "alpha", 560: "alpha"}
sent = []
pc.KILL = lambda pid, sig: sent.append((pid, sig))
pc.ALIVE = lambda pid: False
w = {p: pc.cmd_whose(p)[1] for p in (510, 512, 101, 530, 540)}
check("whose: by RAINBOW_AGENT (env) · by an ancestor that carries it · by the agent's Chrome tree · another agent · the human's",
      [(w[p]["agent"], w[p]["via"]) for p in (510, 512, 101, 530, 540)]
      == [("alpha", "env"), ("alpha", "ancestor"), ("alpha", "browser"), ("bravo", "env"), ("human", "none")], w)
check("whose: no such process → a clear failure", pc.cmd_whose(99999)[0] == 1)
code, out = pc.cmd_kill(530, "alpha")
check("kill: Alpha may not stop Bravo's server", code == 2 and out["status"] == "refused" and not sent, out)
code, out = pc.cmd_kill(540, "alpha")
check("kill: …nor the human's editor", code == 2 and not sent, out)
code, out = pc.cmd_kill(512, "alpha")
check("kill: Alpha stops its own (a child of its session)", code == 0 and out["status"] == "stopped" and sent == [(512, 15)], out)
sent.clear()
code, out = pc.cmd_kill(530, "human")
check("kill --by human: the human may stop any process", code == 0 and sent == [(530, 15)], out)
sent.clear()
check("kill: pid 1 is never stopped from here", pc.cmd_kill(1, "human")[0] == 2 and not sent)
listening.update({41001: "node (pid 520)", 41003: "Python (pid 550)", 41101: "node (pid 530)"})
code, out = pc.cmd_list("alpha")
check("list: Alpha's processes, with the ports they listen on",
      {x["pid"] for x in out["processes"]} == {510, 511, 512, 520, 550, 560, 100, 101}
      and next(x for x in out["processes"] if x["pid"] == 520)["ports"] == [41001], out)
pc.PO.cmd_release("alpha", every=True)
pc.PO.cmd_lease("alpha", "web", prefer=41007)
code, out = pc.cmd_reap("alpha", dry=True)
check("reap --dry-run: names Alpha's orphaned servers (520, 550) and its idle lease, stops nothing",
      out["status"] == "would-reap" and sorted(out["processes"]) == [520, 550] and out["leases"] == [41007] and not sent, out)
code, out = pc.cmd_reap("alpha")
check("reap: stops only Alpha's orphaned servers — never its live session (511/512), its Chrome, a non-server (560) or Bravo's (530)",
      code == 0 and sorted(p for p, _ in sent) == [520, 550] and out["released"] == [41007]
      and not any(x["agent"] == "alpha" for x in pc.PO.leases_of()), (out, sent))
sent.clear()
_gp = os.getpid
prows.append((os.getpid(), 1, "proc-owner reap"))
pc.MARKERS = lambda: {510: "alpha", 520: "alpha", 530: "bravo", 550: "alpha", 560: "alpha", os.getpid(): "alpha"}
listening[41009] = f"Python (pid {os.getpid()})"
code, out = pc.cmd_reap("alpha", dry=True)
check("reap: never the process running it, nor its ancestors (the agent's own session-end hook)", os.getpid() not in out["processes"], out)
listening.clear()
# the guard's `kill <pid>` check, against real processes (RAINBOW_AGENT in their environment)
kids = {who: subprocess.Popen(["sleep", "60"], env=dict(os.environ, **({"RAINBOW_AGENT": who} if who != "human" else {})))
        for who in ("alpha", "bravo", "human")}
os.environ.pop("RAINBOW_AGENT", None)
def env_readable(pid):
    """does this OS still show another process's environment? (Linux and older macOS do; macOS 27's `ps -E` doesn't)"""
    try:
        if Path("/proc").is_dir():
            return b"RAINBOW_AGENT=alpha" in Path(f"/proc/{pid}/environ").read_bytes()
        out = subprocess.run(["ps", "-Eww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
        return "RAINBOW_AGENT=alpha" in out
    except OSError:
        return False
try:
    time.sleep(0.3)
    got = {(me, who): as_agent(f"kill {kids[who].pid}", me) for me in ("alpha", None) for who in ("alpha", "bravo", "human")}
    alpha_env_readable = env_readable(kids["alpha"].pid)        # while it runs: a dead process has no environment to read
finally:
    for k in kids.values():
        k.kill()
if alpha_env_readable:
    check("guard as Alpha: `kill <pid>` only for Alpha's own process — Bravo's and the human's are refused",
          got[("alpha", "alpha")] == 0 and got[("alpha", "bravo")] == 2 and got[("alpha", "human")] == 2, got)
else:   # the mark can't be read here: nothing is provably Alpha's, so every kill is refused (the root-tracking test covers ownership)
    check("guard as Alpha (environments unreadable on this OS): `kill <pid>` is refused for every process — it fails closed",
          got[("alpha", "alpha")] == 2 and got[("alpha", "bravo")] == 2 and got[("alpha", "human")] == 2, got)
check("guard without RAINBOW_AGENT: nothing is provably the caller's — every live process is refused",
      got[(None, "bravo")] == 2 and got[(None, "alpha")] == 2 and got[(None, "human")] == 2, got)

# ── after a session: reap, the session-end hook, as-agent ──
listening.clear(); listening.update({41001: "node (pid 520)", 41003: "Python (pid 550)"})
pc.MARKERS = lambda: {510: "alpha", 520: "alpha", 530: "bravo", 550: "alpha", 560: "alpha"}
pc.SESSIONS = lambda: {520: "alpha-1", 550: "alpha-2"}
sent.clear()
code, out = pc.cmd_reap("alpha", session="alpha-1")
check("reap --session: only the servers that session left behind — another live Alpha session's server stays",
      code == 0 and [p for p, _ in sent] == [520], (out, sent))
listening.clear(); sent.clear()
senv = dict(genv, BROWSER_OWNER_REGISTRY=str(REG))
senv.pop("RAINBOW_AGENT", None)
r = subprocess.run(["bash", str(HERE / "rainbowomma-session-end")], input="{}", capture_output=True, text=True, env=senv)
check("session-end hook: an agent without RAINBOW_AGENT → nothing to do, never in the way (exit 0, silent)", r.returncode == 0 and not r.stdout, r)
r = subprocess.run(["bash", str(HERE / "as-agent"), "alpha", "bash", "-c", 'echo "$RAINBOW_AGENT $RAINBOW_SESSION"; exit 3'],
                   capture_output=True, text=True, env=senv)
check("as-agent: the command runs as alpha with its own session id, and its exit code comes back",
      r.returncode == 3 and re.fullmatch(r"alpha alpha-\d+-\d+", r.stdout.strip()), (r.returncode, r.stdout, r.stderr))
r = subprocess.run(["bash", str(HERE / "as-agent"), "ghost", "true"], capture_output=True, text=True, env=senv)
check("as-agent: an agent that is not in browsers.json is refused", r.returncode == 2 and "not an agent" in r.stderr, r.stderr)
ends = {"claude-code/settings.json": "SessionEnd", "gemini-cli/settings.json": "SessionEnd", "factory-droid/hooks.json": "SessionEnd",
        "copilot/copilot-cli.json": "sessionEnd"}
check("adapters: Claude Code, Gemini CLI, Factory Droid and Copilot CLI run the session-end hook",
      all("rainbowomma-session-end" in json.dumps(json.loads((AD / f).read_text())["hooks"][k]) for f, k in ends.items()))
check("adapters: the Claude Code adapter names the agent (RAINBOW_AGENT) for the guard and the reaper",
      json.loads((AD / "claude-code" / "settings.json").read_text())["env"]["RAINBOW_AGENT"] == "alpha")

# ── rainbowomma-mcp: the owners as MCP tools ──
def mcp(msgs, *args, env=None):
    r = subprocess.run(["bash", str(HERE / "rainbowomma-mcp"), *args], input="".join(json.dumps(m) + "\n" for m in msgs),
                       capture_output=True, text=True, timeout=60, env=env or senv)
    return [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
init = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
got = mcp([init, {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
           {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "lease_port", "arguments": {"name": "mcp-web"}}},
           {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "who_port", "arguments": {"port": 3000}}},
           {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "lease_port", "arguments": {"prefer": 8080}}},
           {"jsonrpc": "2.0", "id": 5, "method": "nope"}], "--agent", "alpha")
names = [x["name"] for x in got[1]["result"]["tools"]]
check("mcp: initialize answers the client's protocol version; the notification gets no reply",
      [m["id"] for m in got] == [0, 1, 2, 3, 4, 5] and got[0]["result"]["protocolVersion"] == init["params"]["protocolVersion"], got[:1])
check("mcp: the tools — ports, processes, the agent's own browser",
      {"lease_port", "release_port", "who_port", "whose_process", "stop_process", "my_processes", "browser_status", "start_my_browser",
       "recover_my_browser", "take_screen", "release_screen", "ask_human_approval", "take_login", "ask_login_code", "release_login", "open_in_my_browser", "job_start", "job_end", "keep_tabs", "close_job_tabs", "my_tabs"} == set(names), names)
lp = got[2]["result"]
check("mcp lease_port: a port from Alpha's own range, as structured JSON", not lp["isError"] and 41000 <= lp["structuredContent"]["port"] <= 41099, lp)
check("mcp who_port: 3000 is the human's", got[3]["result"]["structuredContent"]["owner"] == "human")
check("mcp: a refusal comes back as isError with its status word and reason",
      got[4]["result"]["isError"] and got[4]["result"]["structuredContent"]["status"] == "refused", got[4])
check("mcp: an unknown method is a JSON-RPC error", got[5]["error"]["code"] == -32601)
got = mcp([init, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "stop_process", "arguments": {"pid": 1}}}])
check("mcp without an agent name: acting tools are refused (only the who/whose questions work)",
      got[1]["result"]["isError"] and "agent name" in got[1]["result"]["structuredContent"]["why"], got)

# ── from the private installation (19.10): front un-minimizes, the Dock tray, ONLY=, office-owner's reasons ──
import base64, hashlib, socket, struct, threading
class FakeCDP:
    """Chrome's DevTools endpoint, enough for restore_windows: /json/version, /json/list and the browser WebSocket"""
    def __init__(self, windows):
        self.windows, self.calls = windows, []                   # {targetId: (windowId, state)}
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(c,), daemon=True).start()
    def one(self, c):
        req = b""
        while b"\r\n\r\n" not in req:
            req += c.recv(4096)
        line = req.split(b"\r\n", 1)[0].decode()
        if line.startswith("GET /json/version"):
            body = json.dumps({"webSocketDebuggerUrl": f"ws://127.0.0.1:{self.port}/devtools/browser/fake"}).encode()
        elif line.startswith("GET /json/list"):
            body = json.dumps([{"id": t, "type": "page"} for t in getattr(self, "recent", None) or getattr(self, "pages", None) or self.windows]).encode()
        else:
            key = re.search(rb"Sec-WebSocket-Key: (\S+)", req).group(1)
            acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
            return self.ws(c)
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body); c.close()
    def ws(self, c):
        def recv(n):
            b = b""
            while len(b) < n:
                x = c.recv(n - len(b))
                if not x:
                    raise OSError
                b += x
            return b
        def send(obj):
            d = json.dumps(obj).encode()
            c.sendall(bytes([0x81]) + (bytes([len(d)]) if len(d) < 126 else bytes([126]) + struct.pack(">H", len(d))) + d)
        try:
            while True:
                b1, b2 = recv(2); n = b2 & 0x7F
                n = struct.unpack(">H", recv(2))[0] if n == 126 else n
                mask = recv(4); msg = json.loads(bytes(x ^ mask[i % 4] for i, x in enumerate(recv(n))))
                self.calls.append((msg["method"], msg.get("params")))
                send({"method": "Target.targetInfoChanged", "params": {}})                     # an event first: skipped
                m, prm = msg["method"], msg.get("params") or {}
                if m == "Target.getTargets":
                    res = {"targetInfos": [{"targetId": t, "type": "page"} for t in self.windows] + [{"targetId": "sw", "type": "service_worker"}]}
                elif m == "Browser.getWindowForTarget":
                    w, state = self.windows[prm["targetId"]]; res = {"windowId": w, "bounds": {"windowState": state}}
                else:
                    res = {}
                send({"id": msg["id"], "result": res})
        except OSError:
            c.close()
cdp = FakeCDP({"t1": (1, "minimized"), "t2": (2, "normal")})
check("CDP client (standard library WebSocket): calls in order, events skipped, results back",
      bo._cdp_browser_calls(cdp.port, [("Target.getTargets", {})])[0]["targetInfos"][0]["targetId"] == "t1")
cdp.calls.clear()
n = bo.restore_windows({"port": cdp.port})
check("front: only the minimized window goes back to normal, and the tab already shown is activated (never another)",
      n == 1 and ("Browser.setWindowBounds", {"windowId": 1, "bounds": {"windowState": "normal"}}) in cdp.calls
      and not any(c == ("Browser.setWindowBounds", {"windowId": 2, "bounds": {"windowState": "normal"}}) for c in cdp.calls)
      and cdp.calls[-1] == ("Target.activateTarget", {"targetId": "t1"}), cdp.calls)
check("front: no CDP answer → 0 restored, never an exception", bo.restore_windows({"port": 1}) == 0)
bo.processes = lambda: [(100, 1, ALPHA)]
_rw, _sf = bo.restore_windows, bo.set_front
bo.restore_windows = lambda a: 1; bo.set_front = lambda pid: True
code, out = bo.do_front(ALPHA_A)
check("front: the agent's browser comes to the front, saying how many windows came back", code == 0 and out == {"status": "front", "pid": 100, "restored": 1}, out)
bo.processes = lambda: [(200, 1, HUMAN)]
code, out = bo.do_front(ALPHA_A)
check("front: a browser that isn't running → down", code == 1 and out["status"] == "down", out)
bo.restore_windows, bo.set_front = _rw, _sf
desk_sh = (HERE / "desk-browser.sh").read_text()
check("desk-browser open: an open browser is brought to the front; a failure is exit 1 with the reason on stderr",
      '"$OWNER" front "$WHO"' in desk_sh and 'fail msg desk.not_opened' in desk_sh and 'fail msg desk.not_closed' in desk_sh)
# the Dock tray
sys.path.insert(0, str(HERE.parent / "install"))
import dock_tray
def tile(path):
    return {"tile-type": "file-tile", "tile-data": {"file-data": {"_CFURLString": "file://" + path.replace(" ", "%20") + "/"}}}
dock = {"persistent-apps": [tile("/System/Applications/Mail.app"), tile("/Applications/Google Chrome.app"), tile("/Applications/Notes.app")], "other": 1}
apps = ["/Users/you/Applications/RainbowOMMA/1 · Alpha — agent browser.app", "/Users/you/Applications/RainbowOMMA/2 · Bravo — agent browser.app"]
d1 = dock_tray.place(dock, "/Users/you/Applications/RainbowOMMA", apps)
kinds = [t["tile-type"] for t in d1["persistent-apps"]]
check("Dock tray: the agents side by side right after Chrome, between two small spacers; the rest of the Dock as it was",
      kinds == ["file-tile", "file-tile", "small-spacer-tile", "file-tile", "file-tile", "small-spacer-tile", "file-tile"]
      and d1["persistent-apps"][3]["tile-data"]["file-label"] == "1 · Alpha — agent browser" and d1["other"] == 1, kinds)
d2 = dock_tray.place(d1, "/Users/you/Applications/RainbowOMMA", apps[:1])
check("Dock tray: running it again replaces the group in place (no second group)", [t["tile-type"] for t in d2["persistent-apps"]]
      == ["file-tile", "file-tile", "small-spacer-tile", "file-tile", "small-spacer-tile", "file-tile"])
d3 = dock_tray.place(d2, "/Users/you/Applications/RainbowOMMA")
check("Dock tray --remove: only the group goes", d3["persistent-apps"] == dock["persistent-apps"])
d4 = dock_tray.place({"persistent-apps": [tile("/System/Applications/Mail.app")]}, "/x/RainbowOMMA", apps[:1])
check("Dock tray: no Chrome in the Dock → the group goes at the end", d4["persistent-apps"][0]["tile-data"]["file-data"]["_CFURLString"].endswith("Mail.app/"))
tray = (HERE.parent / "install" / "make-dock-tray.sh").read_text()
check("Dock tray: one applet per agent from browsers.json, no second Dock icon (LSUIElement), a dialog only on failure",
      "browser-owner\" list" in tray and "LSUIElement" in tray and "on error e" in tray and not re.search(r"\b(alpha|bravo|charlie)\b", tray))
mk2 = (HERE.parent / "install" / "make-desktop-apps.sh").read_text()
check("ONLY=<agent>: only that agent's icons are built, and nothing is archived",
      'ONLY="${ONLY:-}"' in mk2 and '[ "$who" != "$ONLY" ] && return 0' in mk2 and 'if [ -z "$ONLY" ]; then' in mk2)
# office-owner: a failure says why
_sub = ao.subprocess
class _Fails:
    TimeoutExpired = subprocess.TimeoutExpired
    @staticmethod
    def run(args, **kw):
        return subprocess.CompletedProcess(args, 1, "", "Microsoft Excel got an error: Parameter error. (-50)")
ao.subprocess, _run = _Fails, ao.RUN
ao.RUN = None
code, why = ao.osa("tell application \"Microsoft Excel\" to calculate")
ao.subprocess, ao.RUN = _sub, _run
check("office-owner: osascript's own reason comes back on a failure (it used to read only 'exit 1')", code == 1 and "(-50)" in why, why)
check("tests never touch the live state: every owner here keeps it in a temporary folder",
      all(str(m).startswith(tempfile.gettempdir()) for m in (bo.SHARED, ao.ROOT, po.STATE, pc.PO.STATE)), (bo.SHARED, ao.ROOT))

# ── heal: the colors survive Chrome Sync and Chrome updates ──
notes, inst = [], []
real_notify = bo.notify
_nt, _vw, _cv, _pr = bo.notify, bo.view, bo.chrome_version, bo.processes
bo.notify = lambda title, text: notes.append(text)
bo.install_theme = lambda a, folder, timeout=25.0: fake_install(a, record=inst)
bo.CHROME_VER_FILE = tmp / "chrome-version.json"; bo.DOCK_APPS = tmp / "dock-apps"; bo.DOCK_APPS.mkdir(exist_ok=True)
(bo.DOCK_APPS / "3 · צ׳רלי — agent browser.app").mkdir(exist_ok=True)
def drop_theme(a):
    pp = Path(a["profile"], "Default", "Preferences"); d = json.loads(pp.read_text())
    d.setdefault("extensions", {})["theme"] = {"id": ""}; pp.write_text(json.dumps(d))
bo.SWAP = lambda: (0.0, 1000.0)          # never this Mac's swap: a full one adds a notification of its own
bo.chrome_version = lambda: "155.0.1"
drop_theme(CHARLIE_A); up[9224] = False; bo.processes = lambda: [(200, 1, HUMAN)]
r = bo.heal({"charlie": CHARLIE_A})
check("heal: a CLOSED browser whose theme Chrome Sync took gets it back now (windowless), with no notification",
      inst == [1] and r["agents"][0]["theme"] == "installed" and not notes and bo.theme_saved(CHARLIE_A), r)
r = bo.heal({"charlie": CHARLIE_A})
check("heal: …and the next pass leaves it alone", inst == [1] and r["agents"][0]["theme"] == "ok", r)
drop_theme(CHARLIE_A); bo.view = lambda a, st=None, rows=None: {"roots": [400], "profileBusy": []}
r1 = bo.heal({"charlie": CHARLIE_A}); r2 = bo.heal({"charlie": CHARLIE_A})
check("heal: an OPEN browser is never restarted — one notification (not one per pass), put back on its next start",
      inst == [1] and r1["agents"][0]["theme"] == "missing-open" and len(notes) == 1 and "צ׳רלי" in notes[0]
      and json.loads(Path(CHARLIE_A["state"]).read_text()).get("themeMissingSince"), (r1, notes))
_st_c = json.loads(Path(CHARLIE_A["state"]).read_text())
for k_ in ("themeMissingSince", "themeMissingRuns", "themeEscalatedAt"): _st_c.pop(k_, None)
Path(CHARLIE_A["state"]).write_text(json.dumps(_st_c)); notes.clear()
stay_c = dict(CHARLIE_A, stayUp={"url": "https://portal.example/", "host": "portal.example"})
for _ in range(bo.THEME_ESCALATE_RUNS + 2):
    rs_ = bo.heal({"charlie": stay_c})
check("heal: a stayUp browser that lost its colors — one notice saying to restart it (it never stops by itself), never repeated, never restarted",
      rs_["agents"][0]["theme"] == "missing-open" and len(notes) == 1 and "stayUp" in notes[0] and "stop charlie --by human" in notes[0]
      and inst == [1], notes)
bo.view = _vw; up[9224] = False
r = bo.heal({"charlie": CHARLIE_A})
check("heal: once it's closed the theme comes back and the 'missing' mark is cleared",
      inst == [1, 1] and not json.loads(Path(CHARLIE_A["state"]).read_text()).get("themeMissingSince"), r)
notes.clear(); bo.chrome_version = lambda: "156.0.2"
r = bo.heal({"charlie": CHARLIE_A})
check("heal: a Chrome update is noted, colors and Dock applets checked — one notification that all is in place",
      r["chromeChanged"] and r["dockMissing"] == [] and len(notes) == 1 and "156.0.2" in notes[0], (r, notes))
notes.clear(); bo.chrome_version = lambda: "157.0.0"
r = bo.heal({"charlie": CHARLIE_A, "alpha": ALPHA_A})
check("heal: …an agent without its Dock applet is named in that notification", r["dockMissing"] == [ALPHA_A["label"]]
      and len(notes) == 1 and ALPHA_A["label"] in notes[0], (r, notes))
r = bo.heal({"charlie": CHARLIE_A})
check("heal: no Chrome change → no notification", not r["chromeChanged"] and len(notes) == 1)
bo.notify, bo.chrome_version, bo.processes = _nt, _cv, _pr
bo.install_theme = fake_install
r = subprocess.run(["bash", installer, "--with-heal"], capture_output=True, text=True, env=ienv)
hp = fake_home / "Library" / "LaunchAgents" / "com.rainbowomma.heal.plist"
check("install --with-heal: the heal job, every 30 minutes and at login, with absolute paths",
      r.returncode == 0 and hp.exists() and "~" not in hp.read_text() and f"{fake_home}/bin/browser-owner" in hp.read_text()
      and "<integer>1800</integer>" in hp.read_text(), r.stdout + r.stderr)
old_job = fake_home / "Library" / "LaunchAgents" / "com.example.old-sweep.plist"
import plistlib
old_job.write_bytes(plistlib.dumps({"Label": "com.example.old-sweep", "ProgramArguments": ["/bin/bash", f"{fake_home}/bin/office-owner", "sweep", "--scheduled"]}))
sp_new = fake_home / "Library" / "LaunchAgents" / "com.rainbowomma.agent-office-sweep.plist"
sp_was = sp_new.read_bytes() if sp_new.exists() else None
if sp_was is not None:
    sp_new.unlink()
r_dup = subprocess.run(["bash", installer, "--with-sweep", "--with-heal"], capture_output=True, text=True, env=ienv)
check("install: a job already scheduled under another name (the same tool and command) is kept, and no second one is added; the others still are",
      r_dup.returncode == 0 and not sp_new.exists() and "com.example.old-sweep" in r_dup.stdout and hp.exists(), r_dup.stdout[-800:] + r_dup.stderr)
old_job.unlink()
if sp_was is not None:
    sp_new.write_bytes(sp_was)
tray = (HERE.parent / "install" / "make-dock-tray.sh").read_text()
check("Dock tray: the person's own Chrome closes the group (human.json color, or neutral grey)",
      "human-chrome.sh" in tray and "dock.human_name" in tray and "#B0BEC5" in tray)

# ── wave A: receipts, rm -rf of home, the human at the keyboard ──
import rainbow_receipts as rr
rpath = rr.path()
check("receipts live under RAINBOW_HOME (never the live install's during a test)", str(rpath).startswith(str(SAFE_HOME)), rpath)
_reg0 = bo.REGISTRY; bo.REGISTRY = REG
with contextlib.redirect_stdout(io.StringIO()):
    bo.main(["stop", "charlie", "--by", "alpha"])
bo.REGISTRY = _reg0
last = rr.read(n=1)[0]
check("a receipt for every acting command: who asked, for which agent, and the answer",
      (last["tool"], last["action"], last["agent"], last["by"], last["status"]) == ("browser-owner", "stop", "charlie", "alpha", "refused"), last)
rr.write("port-owner", "lease", "alpha", "alpha", "leased", port=41000)
check("receipts: read back by agent and tool, oldest first", [r["action"] for r in rr.read(agent="alpha")][-1] == "lease"
      and all(r["tool"] == "port-owner" for r in rr.read(tool="port-owner")))
rm_blocked = ["rm -rf ~", "rm -rf ~/", "rm -rf $HOME", "rm -Rf \"$HOME\"/", "sudo rm -rf /", "rm -rf /Users/someone", "rm -fr ~/*", "rm --recursive /usr"]
rm_allowed = ["rm -rf ~/projects/app/node_modules", "rm -rf build/", "rm ~/notes.txt", "rm -rf /tmp/scratch", "rm -rf \"$HOME/.cache/thing\""]
check("guard: rm -r of the home folder, the whole disk or a system folder is refused",
      all(hook(c)[0] == 2 for c in rm_blocked), [c for c in rm_blocked if hook(c)[0] != 2])
check("guard: rm -r of a folder inside your work is let through", all(hook(c)[0] == 0 for c in rm_allowed), [c for c in rm_allowed if hook(c)[0]])
def guard_idle(ev, idle):
    r = subprocess.run([sys.executable, "-I", guard], input=json.dumps(ev), capture_output=True, text=True,
                       env=dict(genv, RAINBOW_TEST_IDLE_S=str(idle), RAINBOW_AGENT="alpha"))
    return r.returncode
typing = {"tool_input": {"command": "osascript -e 'tell application \"System Events\" to keystroke \"hello\"'"}}
click = {"tool_name": "mcp__cua-computer-use__click", "tool_input": {"x": 10, "y": 10}}
shot = {"tool_name": "mcp__cua-computer-use__screenshot", "tool_input": {}}
check("guard: a keystroke or click (osascript, cliclick, MCP computer use) waits while the human is at the keyboard",
      guard_idle(typing, 1) == 2 and guard_idle(click, 1) == 2 and guard_idle({"tool_input": {"command": "cliclick c:10,10"}}, 2) == 2)
check("guard: …goes through once the human paused, and a screenshot never waits",
      guard_idle(typing, 60) == 0 and guard_idle(click, 60) == 0 and guard_idle(shot, 1) == 0)
os.environ["RAINBOW_HOME"] = str(tmp / "po-home")
blocked_receipt = rr.read(tool="guard", n=1)
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
check("guard: every refusal leaves a receipt with the agent and the reason",
      blocked_receipt and blocked_receipt[0]["status"] == "blocked" and blocked_receipt[0]["agent"] == "alpha", blocked_receipt)
check("the Claude Code adapter also runs the guard before MCP computer-use actions",
      any("cua|computer" in h["matcher"] for h in json.loads((AD / "claude-code" / "settings.json").read_text())["hooks"]["PreToolUse"]))
idles, slept = iter([1.0, 2.5, 6.0]), []
pm.human_idle_s = lambda: next(idles)
w = pm.wait_for_human("click", sleep=slept.append)
check("cursor proxy: a click waits until the human pauses (5 s without input), then goes through", w > 0 and len(slept) == 2, (w, slept))
pm.human_idle_s = lambda: 0.0; slept.clear()
check("cursor proxy: …never longer than RAINBOW_HUMAN_WAIT_S (30 s), and a screenshot never waits",
      pm.wait_for_human("type_text", sleep=slept.append) <= 30 + 5 and pm.wait_for_human("screenshot", sleep=slept.append) == 0)

# ── a Chrome of its own: each agent may run another Chrome channel (separate app, Dock icon and ⌘Q) ──
r = json.loads(REG.read_text()); r["agents"]["zed"] = {"label": "z", "port": 9230, "profile": str(tmp / "zed-prof"), "color": "#000000", "chrome": "canary"}
bp = tmp / "chan.json"; bp.write_text(json.dumps(r)); creg = bo.registry(bp)
check("chrome: stable by default; \"canary\" (or beta, dev, cft, or a path to a Chrome .app) per agent",
      creg["alpha"]["chrome_app"] == "/Applications/Google Chrome.app" and creg["zed"]["chrome_app"] == "/Applications/Google Chrome Canary.app")
r["agents"]["zed"]["chrome"] = "firefox"; bp.write_text(json.dumps(r))
try:
    bo.registry(bp); ok_ = False
except ValueError:
    ok_ = True
check("chrome: an unknown channel is refused by the registry", ok_)
ZED = creg["zed"]
CAN = f"/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary --user-data-dir={ZED['profile']} --remote-debugging-port=9230"
CAN_HELPER = "/Applications/Google Chrome Canary.app/Contents/Frameworks/Google Chrome Helper.app/Contents/MacOS/Google Chrome Helper --type=gpu"
check("chrome: a Canary (or any flavor) root on the agent's port and profile is the agent's; its helpers are not roots",
      bo.is_root(ZED, CAN) and not bo.is_root(ZED, CAN_HELPER) and not bo.is_root(ALPHA_A, CAN))
opened = []
_srun = bo.subprocess.run
bo.subprocess.run = lambda args, **kw: (opened.append(args), subprocess.CompletedProcess(args, 0, "", ""))[1]
_h, bo.healthy = bo.healthy, (lambda a, timeout=2.0: True)
ZED_LOCAL = dict(ZED, chrome_app=str(tmp / "Google Chrome Canary.app")); Path(ZED_LOCAL["chrome_app"]).mkdir(exist_ok=True)
bo_l = load("browser-owner.py")
bo_l.healthy = bo.healthy   # subprocess.run is already the fake above (one module for all)
rc, txt = bo_l.launch(ZED_LOCAL)
missing = bo_l.launch(dict(ZED, chrome_app=str(tmp / "nowhere" / "Google Chrome Beta.app")))
bo.subprocess.run, bo.healthy = _srun, _h
check("chrome: the agent's own Chrome app is the one opened; a channel that isn't installed is a clear failure",
      rc == 0 and opened and opened[0][4] == ZED_LOCAL["chrome_app"] and missing[0] == 1 and "nowhere" in missing[1], (opened, missing))

# ── doctor, --adapter, uninstall ──
denv = dict(genv, BROWSER_OWNER_REGISTRY=str(REG), RAINBOW_LANG="en")
r = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True, env=denv)
dj = json.loads(r.stdout)
names = [c["check"] for c in dj["checks"]]
check("doctor: one JSON answer — python, the registry, the state folder, the tools, and the optional parts (Word, Cua, jobs, guard)",
      any("registry" in n for n in names) and any("state folder" in n for n in names) and any("Cua" in n for n in names)
      and any("guardrail" in n for n in names) and next(c for c in dj["checks"] if "registry" in c["check"])["ok"], dj)
check("doctor: missing optional parts never fail it (exit 0 when everything needed is there)",
      (r.returncode == 0) == (dj["status"] == "ok") and all(c["ok"] or not c["needed"] or sys.platform == "darwin" for c in dj["checks"]), dj)
r = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True,
                   env=dict(denv, BROWSER_OWNER_REGISTRY=str(tmp / "nowhere.json")))
check("doctor: no browsers.json → exit 1, with the fix", r.returncode == 1 and "install.sh" in r.stdout, r.stdout[:300])
r = subprocess.run(["bash", installer, "--adapter", "claude-code", "--adapter", "codex"], capture_output=True, text=True, env=ienv)
ad = fake_home / ".rainbowomma" / "adapters"
check("install --adapter: the adapter's files with your own paths filled in, nothing left as /Users/you",
      r.returncode == 0 and f"{fake_home}/bin/rainbowomma-guard" in (ad / "claude-code" / "settings.json").read_text()
      and (ad / "codex" / "rainbowomma.rules").exists() and "/Users/you" not in (ad / "claude-code" / "settings.json").read_text(), r.stdout + r.stderr)
r = subprocess.run(["bash", installer, "--adapter", "nope"], capture_output=True, text=True, env=ienv)
check("install --adapter: an unknown framework is refused and the known ones are listed", r.returncode == 2 and "claude-code" in r.stderr)
uninstaller = str(HERE.parent / "uninstall.sh")
(fake_home / "bin" / "my-own-script").write_text("keep me")
r = subprocess.run(["bash", uninstaller], capture_output=True, text=True, env=ienv)
check("uninstall: the tools and the jobs go; browsers.json, the state folder and your own files in ~/bin stay",
      r.returncode == 0 and not (fake_home / "bin" / "browser-owner").exists() and (fake_home / "bin" / "browsers.json").exists()
      and (fake_home / "bin" / "my-own-script").exists() and (fake_home / ".rainbowomma").is_dir()
      and not (fake_home / "Library" / "LaunchAgents" / "com.rainbowomma.heal.plist").exists(), r.stdout + r.stderr)
r = subprocess.run(["bash", uninstaller, "--purge"], capture_output=True, text=True, env=ienv)
check("uninstall --purge: browsers.json and the state folder go too; the agents' Chrome profiles are never touched",
      r.returncode == 0 and not (fake_home / "bin" / "browsers.json").exists() and not (fake_home / ".rainbowomma").exists()
      and (fake_home / "bin" / "my-own-script").exists() and "profiles were not touched" in r.stdout, r.stdout)

# ── office-owner xlsx: formulas recalculated by the real Excel ──
xcalls = []
def excel_osa(sc):
    xcalls.append(sc)
    if "calculate (worksheet i of wb)" in sc:
        m = re.search(r'workbook file name "([^"]+)"', sc); Path(m.group(1)).write_text("recalculated")
        pm_ = re.search(r'filename "([^"]+\.pdf)"', sc)
        if pm_:
            Path(pm_.group(1)).write_bytes(b"%PDF- sheet")
        return 0, ""
    return osa(sc)
ao.RUN = excel_osa
book = tmp / "agent" / "report.xlsx"; book.write_text("formulas without values")
docs.pop("Microsoft Excel", None)
code, out = ao.cmd_xlsx("bravo", str(book))
check("xlsx: Excel recalculates a copy (calculate by sheet index, never 'repeat with sh in'), and the result replaces the workbook",
      code == 0 and out["status"] == "recalculated" and book.read_text() == "recalculated" and "repeat with i from 1 to (count of worksheets of wb)" in xcalls[-1]
      and "ofc-xlsx-" in xcalls[-1] and not list(ao.WORD_DIR.glob("ofc-xlsx-*")), (out, xcalls[-1:]))
code, out = ao.cmd_xlsx("bravo", str(book), out=str(tmp / "agent" / "report-calc.xlsx"), pdf=str(tmp / "agent" / "report-sheet.pdf"))
check("xlsx --out --pdf: the recalculated copy elsewhere, plus the active sheet as a PDF",
      code == 0 and (tmp / "agent" / "report-calc.xlsx").read_text() == "recalculated" and (tmp / "agent" / "report-sheet.pdf").read_bytes() == b"%PDF- sheet", out)
code, out = ao.cmd_xlsx("bravo", str(book), pdf=str(tmp / "agent" / "report-sheet.pdf"))
check("xlsx --pdf: never over an existing PDF without --force", code == 1 and "--force" in out["why"], out)
# OFFICE_CONFINE (on unless the human sets it to 0): outputs stay in the source's folder, --force replaces only office-owner's own files
_cf = os.environ.pop("OFFICE_CONFINE", None)
check("confinement is on by default (OFFICE_CONFINE unset)", load("agent-office.py").CONFINE is True)
os.environ["OFFICE_CONFINE"] = "0"
check("…and OFFICE_CONFINE=0 (the human's setting) turns it off", load("agent-office.py").CONFINE is False)
os.environ.pop("OFFICE_CONFINE")
if _cf is not None: os.environ["OFFICE_CONFINE"] = _cf
ao.CONFINE = True; n_x = len(xcalls)
code, out = ao.cmd_xlsx("bravo", str(book), out=str(tmp / "not-beside" / "report.xlsx"))
check("confined: --out in another folder is refused before Excel is touched, nothing written there",
      code == 2 and out["status"] == "refused" and len(xcalls) == n_x and not (tmp / "not-beside").exists(), out)
code, out = ao.cmd_xlsx("bravo", str(book), pdf=str(tmp / "not-beside" / "sheet.pdf"))
check("confined: --pdf in another folder is refused the same way", code == 2 and len(xcalls) == n_x and not (tmp / "not-beside").exists(), out)
code, out = ao.cmd_xlsx("bravo", str(book), pdf=str(tmp / "agent" / "report-sheet.pdf"), force=True)
check("confined: --force replaces a PDF office-owner wrote itself", code == 0 and out.get("pdf", "").endswith("report-sheet.pdf"), out)
(tmp / "agent" / "humans.pdf").write_bytes(b"%PDF- the human's own"); n_x = len(xcalls)
code, out = ao.cmd_xlsx("bravo", str(book), pdf=str(tmp / "agent" / "humans.pdf"), force=True)
check("confined: --force never replaces a file office-owner did not write",
      code == 2 and len(xcalls) == n_x and (tmp / "agent" / "humans.pdf").read_bytes() == b"%PDF- the human's own", out)
(tmp / "agent" / "report-sheet.pdf").write_bytes(b"%PDF- edited by the human since")
code, out = ao.cmd_xlsx("bravo", str(book), pdf=str(tmp / "agent" / "report-sheet.pdf"), force=True)
check("confined: …nor one of its own that someone changed since",
      code == 2 and (tmp / "agent" / "report-sheet.pdf").read_bytes() == b"%PDF- edited by the human since", out)
code, out = ao.cmd_pdf("bravo", str(tmp / "agent" / "report.docx"), out=str(tmp / "not-beside" / "r.pdf"))
check("confined: pdf --out in another folder is refused", code == 2 and not (tmp / "not-beside").exists(), out)
ao.CONFINE = False
docs["Microsoft Excel"] = {str(book): True}
book.write_text("the human's edits")
code, out = ao.cmd_xlsx("bravo", str(book))
check("xlsx: a workbook open in Excel is never written under — refused, untouched", code == 1 and book.read_text() == "the human's edits", out)
_eo = ao.RUN; n_x = len(xcalls)
ao.RUN = lambda sc: (0, "1") if "subrole is" in sc and "Microsoft Excel" in sc else _eo(sc)
code, out = ao.cmd_xlsx("bravo", str(tmp / "agent" / "report.xlsx"))
check("xlsx: a dialog open in Excel (its file-access sheet) → blocked-by-dialog at once, naming the folder, Excel not asked to calculate",
      code == 1 and out["status"] == "blocked-by-dialog" and str(ao.WORD_DIR) in out["why"] and not any("calculate" in c for c in xcalls[n_x:]), out)
ao.RUN = _eo
docs.pop("Microsoft Excel", None)
def excel_fails(sc):
    xcalls.append(sc)
    return (1, "Microsoft Excel got an error: Parameter error. (-50)") if "calculate" in sc else osa(sc)
ao.RUN = excel_fails
code, out = ao.cmd_xlsx("bravo", str(book))
check("xlsx: Excel's failure → the workbook untouched, Excel's own reason, no leftover copy",
      code == 1 and "(-50)" in out["why"] and book.read_text() == "the human's edits" and not list(ao.WORD_DIR.glob("ofc-xlsx-*")), out)
code, out = ao.cmd_xlsx("bravo", str(tmp / "agent" / "x.docx"))
check("xlsx: only xlsx / xlsm / xls", code == 1, out)
ao.RUN = osa

# ── wave B: browser MCPs on the agent's own browser, sensitive sites, the menu bar and the stop button ──
cfg = bo.mcp_config(BRAVO_A, "devtools")
pw = bo.mcp_config(BRAVO_A, "playwright")
cl = bo.mcp_config(BRAVO_A, "devtools", "claude")
check("mcp-config: Chrome DevTools MCP and Playwright MCP pointed at the agent's own CDP port, never --autoConnect",
      cfg["mcpServers"]["bravo-browser"]["args"][-2:] == ["--browserUrl", "http://127.0.0.1:9223"]
      and pw["mcpServers"]["bravo-browser"]["args"][-2:] == ["--cdp-endpoint", "http://127.0.0.1:9223"]
      and cl["command"].startswith("claude mcp add-json --scope user bravo-browser") and "--autoConnect" not in json.dumps([cfg, pw]), (cfg, pw))
attach = ["npx chrome-devtools-mcp@latest --autoConnect", "npx @playwright/mcp@latest --extension",
          "npx chrome-devtools-mcp@latest --browserUrl http://127.0.0.1:9223", "curl -s http://localhost:9224/json/list"]
check("guard: a browser MCP on the human's Chrome is refused; as Alpha, another agent's CDP port too — its own is fine",
      [as_agent(c, "alpha") for c in attach] == [2, 2, 2, 2] and as_agent("npx chrome-devtools-mcp@1.11.0 --browserUrl http://127.0.0.1:9222", "alpha") == 0,
      [as_agent(c, "alpha") for c in attach])
sreg = json.loads(REG.read_text()); sreg["sensitiveSites"] = ["bank.example", "*.agency.example"]; SREG = tmp / "sensitive.json"; SREG.write_text(json.dumps(sreg))
def nav(url, idle, tool="mcp__alpha-browser__navigate_page"):
    r = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_name": tool, "tool_input": {"url": url}}), capture_output=True,
                       text=True, env=dict(genv, BROWSER_OWNER_REGISTRY=str(SREG), RAINBOW_TEST_IDLE_S=str(idle), RAINBOW_AGENT="alpha"))
    return r.returncode
check("sensitive sites: an agent opens one only while the human is at the Mac (used it in the last 2 minutes)",
      nav("https://login.bank.example/a", 900) == 2 and nav("https://login.bank.example/a", 30) == 0
      and nav("https://portal.agency.example/x", 900) == 2 and nav("https://news.example.com", 900) == 0
      and nav("https://login.bank.example/a", 900, tool="mcp__playwright__browser_navigate") == 2)
check("the Claude Code adapter also runs the guard before browser MCP tools",
      any("playwright" in h["matcher"] for h in json.loads((AD / "claude-code" / "settings.json").read_text())["hooks"]["PreToolUse"]))
# the stop button
pause_env = dict(genv, RAINBOW_HOME=str(tmp / "pause-home"))
r = subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "on"], capture_output=True, text=True, env=pause_env)
on = json.loads(r.stdout)
gp = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "npm test"}}), capture_output=True, text=True, env=pause_env)
gm = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_name": "mcp__cua__screenshot", "tool_input": {}}), capture_output=True, text=True, env=pause_env)
r2 = subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "toggle"], capture_output=True, text=True, env=pause_env)
ga = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "npm test"}}), capture_output=True, text=True, env=pause_env)
check("pause: while the human paused all agents, the guard refuses every command and tool call; after resume all goes on",
      on["status"] == "paused" and gp.returncode == 2 and "paused all agents" in gp.stderr and gm.returncode == 2
      and json.loads(r2.stdout)["status"] == "running" and ga.returncode == 0, (on, gp.stderr[:120], r2.stdout))
pflag = pm.ROOT / "state" / "paused.json"; pflag.parent.mkdir(parents=True, exist_ok=True); pflag.write_text("{}")
_pw = pm.PAUSE_WAIT_S; pm.PAUSE_WAIT_S = 2
px2 = pm.Proxy.__new__(pm.Proxy); px2.agent, px2.themed, px2.ended = "alpha", {}, set()
px2.proc = type("P", (), {"stdin": _Sink()})(); px2.out = io.BytesIO(); px2.theme_session = lambda label: None
px2.out_lock = threading.Lock()
pm.time.sleep, _sl = (lambda s: None), pm.time.sleep
px2.pump_agent(io.BytesIO(b'{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"click","arguments":{}}}\n'
                          b'{"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"screenshot","arguments":{}}}\n'))
px3 = pm.Proxy.__new__(pm.Proxy); px3.agent, px3.themed, px3.ended = "alpha", {}, set(); px3.out_lock = threading.Lock()
px3.proc = type("P", (), {"stdin": _Sink()})(); px3.out = io.BytesIO(); px3.theme_session = lambda label: None
px3.pump_agent(io.BytesIO(b'[{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"click","arguments":{}}}]\n'
                          b'{"jsonrpc":"2.0","method":"tools/call","params":{"name":"click","arguments":{}}}\n'
                          b'\xff{"method":"tools/call"}\n'))
pm.time.sleep, pm.PAUSE_WAIT_S = _sl, _pw
pflag.unlink()
answered = [json.loads(x) for x in px2.out.getvalue().splitlines()]
check("security: while paused, a batch, a call without an id and an unreadable line never reach the driver",
      px3.proc.stdin.lines == [], px3.proc.stdin.lines)
check("pause: the cursor proxy holds a click, then answers it with an error that never reaches the driver; a screenshot passes",
      [m["id"] for m in answered] == [7] and answered[0]["result"]["isError"] and len(px2.proc.stdin.lines) == 1
      and b'"id":8' in px2.proc.stdin.lines[0], (answered, px2.proc.stdin.lines))
mbm = load("rainbowomma-menubar.py")
os.environ["RAINBOW_LANG"] = "en"
ag_rows = [{"agent": "alpha", "label": "Alpha", "color": "#FB8C00", "status": "up", "up": True},
           {"agent": "bravo", "label": "Bravo", "color": "#1E88E5", "status": "down", "up": False}]
txt = mbm.menu(ag_rows, False, [{"at": "2026-10-19T10:15:00+0000", "agent": "alpha", "tool": "port-owner", "action": "lease", "status": "leased"}])
txt_p = mbm.menu(ag_rows, True, [])
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
check("menu bar: a dot per agent in its color (filled when up), open/front and close per agent, the latest receipts",
      "\033[38;2;251;140;0m●" in txt.splitlines()[0] and "○" in txt.splitlines()[0] and "param1=open param2=alpha" in txt
      and "param1=close param2=alpha" in txt and "param1=close param2=bravo" not in txt and "10:15 alpha: port-owner lease" in txt, txt)
check("menu bar: pause all agents with ⌘⌥⌃P; while paused the title says so and the item resumes",
      "param1=on" in txt and "shortcut=CMD+OPTION+CTRL+P" in txt and txt_p.startswith("⏸") and "param1=off" in txt_p, txt_p[:200])
plug = fake_home / ".rainbowomma" / "swiftbar" / "rainbowomma.10s.sh"
r = subprocess.run(["bash", installer, "--with-menubar"], capture_output=True, text=True, env=dict(ienv, RAINBOW_SWIFTBAR_DIR=str(plug.parent)))
check("install --with-menubar: the SwiftBar plugin, pointing at the installed menu-bar tool",
      r.returncode == 0 and plug.exists() and "rainbowomma-menubar" in plug.read_text() and os.access(plug, os.X_OK), r.stdout + r.stderr)

# ── wave C: the screen lease, the human's takeover, approval before sending ──
cenv = dict(genv, RAINBOW_HOME=str(tmp / "screen-home"))
def so(*args, idle=60):
    r = subprocess.run(["bash", str(HERE / "screen-owner"), *args], capture_output=True, text=True, env=dict(cenv, RAINBOW_TEST_IDLE_S=str(idle)))
    return r.returncode, json.loads(r.stdout)
def g(ev, agent=None, idle=60):
    e = dict(cenv, RAINBOW_TEST_IDLE_S=str(idle), **({"RAINBOW_AGENT": agent} if agent else {}))
    return subprocess.run([sys.executable, "-I", guard], input=json.dumps(ev), capture_output=True, text=True, env=e)
check("screen: Alpha takes the screen; Bravo is refused while Alpha holds it; the same agent renews",
      so("take", "alpha")[1]["status"] == "taken" and so("take", "bravo")[0] == 2 and so("take", "alpha")[0] == 0)
check("screen: no agent takes the screen while the human is typing", so("release", "alpha")[1]["status"] == "released"
      and so("take", "bravo", idle=1)[1]["why"].startswith("the human"))
keys = {"tool_input": {"command": "osascript -e 'tell application \"System Events\" to keystroke \"x\"'"}}
cua_click = {"tool_name": "mcp__cua__click", "tool_input": {}}
fg_click = {"tool_name": "mcp__computer-use__left_click", "tool_input": {}}
a1 = g(keys, "alpha"); b1 = g(fg_click, "bravo"); b2 = g(cua_click, "bravo")
check("screen: a foreground action takes a short lease by itself — Bravo's foreground click waits, its Cua click (background) doesn't",
      a1.returncode == 0 and b1.returncode == 2 and "alpha" in b1.stderr and b2.returncode == 0, (a1.stderr, b1.stderr, b2.stderr))
check("screen: the human's takeover stops every agent's GUI action, background ones too; handback lets them go on",
      so("takeover")[1]["status"] == "human" and g(cua_click, "bravo").returncode == 2 and g(keys, "alpha").returncode == 2
      and "took over" in g(cua_click, "bravo").stderr and so("handback")[1]["status"] == "released" and g(cua_click, "bravo").returncode == 0)
so("takeover")
_root = pm.ROOT; pm.ROOT = tmp / "screen-home"
held = pm.paused()
so("handback"); free = pm.paused(); pm.ROOT = _root
check("screen: the cursor proxy holds actions while the human has taken over", held and not free)
# approval before sending
send = "osascript -e 'tell application \"Messages\" to send \"on my way\" to buddy \"+15550100\"'"
mail = "osascript -e 'tell application \"Mail\" to make new outgoing message with properties {subject:\"x\"}'"
apm = load("rainbowomma-approve.py")
def appr(answer, *cmd, agent="alpha", why="tell the client", me="alpha"):
    saved = {k: os.environ.get(k) for k in ("RAINBOW_HOME", "RAINBOW_AGENT")}
    os.environ["RAINBOW_HOME"] = cenv["RAINBOW_HOME"]
    if me:
        os.environ["RAINBOW_AGENT"] = me
    else:
        os.environ.pop("RAINBOW_AGENT", None)
    seen.clear(); apm.ASK = lambda a, w, c: seen.append((a, w, c)) or {"yes": "approved", "no": "declined"}.get(answer, answer)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = apm.main(["ask", "--agent", agent, "--why", why, "--", *cmd])
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return code, json.loads(buf.getvalue())
seen = []
gs = lambda c: g({"tool_input": {"command": c}}, "alpha").returncode
check("send: Messages and Mail through AppleScript are refused without the human's approval", gs(send) == 2 and gs(mail) == 2)
check("send: the human says no → refused (exit 2), and the command stays refused", appr("no", "osascript", "-e", 'tell application "Messages" to send "on my way" to buddy "+15550100"')[0] == 2
      and gs(send) == 2)
code, out = appr("yes", "osascript", "-e", 'tell application "Messages" to send "on my way" to buddy "+15550100"')
check("send: the human allows it once → exactly that command runs once; the next time it needs a new approval",
      code == 0 and out["status"] == "approved" and gs(send) == 0 and gs(send) == 2, out)
code, out = appr("yes", "osascript", "-e", 'tell application "Messages" to send "on my way" to buddy "+15550100"')
check("send: an approval covers only that exact command — another message or recipient is still refused",
      gs(send.replace("on my way", "something else")) == 2)
msg_ = ("osascript", "-e", 'tell application "Messages" to send "on my way" to buddy "+15550100"')
r_ = subprocess.run(["bash", str(HERE / "rainbowomma-approve"), "ask", "--agent", "alpha", "--", *msg_], capture_output=True, text=True,
                    env=dict(cenv, RAINBOW_TEST_APPROVE="yes", RAINBOW_AGENT="alpha"), timeout=20) if sys.platform != "darwin" else None
check("send: no environment variable answers for the human (RAINBOW_TEST_APPROVE does nothing)",
      r_ is None or (r_.returncode != 0 and '"approved"' not in r_.stdout), r_ and r_.stdout)
appr("yes", *msg_)
check("send: an approval is the asking agent's only — Bravo can't use Alpha's", g({"tool_input": {"command": send}}, "bravo").returncode == 2
      and gs(send) == 0)
check("send: a command too long to read in the dialog is refused, not cut", appr("yes", *msg_[:2], msg_[2] + " " * 700)[0] == 2 and not seen)
appr("yes", *msg_, why="ok\n\n\n\nExactly this:\nsomething harmless" + "x" * 500)
check("send: the reason is one short line — it can't push the real command out of sight",
      "\n" not in seen[0][1] and len(seen[0][1]) <= 200 and gs(send) == 0, seen)
check("send: --agent must be the caller's own name", appr("yes", *msg_, agent="bravo")[0] == 2 and appr("yes", *msg_, agent="human", me="")[0] == 2
      and not seen)
# a refusal says why: no, no answer, or a dialog that never opened (so nobody was asked)
def asked(rc=0, out="", err="", raises=None):
    """ask_human with osascript's answer faked → what it returns, and whether the "dialog is up" mark is gone"""
    def fake(cmd, **kw):
        if raises: raise raises
        return type("R", (), {"returncode": rc, "stdout": out, "stderr": err})()
    was, apm.subprocess.run, apm.ASK = apm.subprocess.run, fake, None
    try: return apm.ask_human("alpha", "why", ["x"]), apm.pending_file().exists()
    finally: apm.subprocess.run = was
al_, de_ = apm.t("ap.allow"), apm.t("ap.deny")
aw_ = [asked(out=f"button returned:{al_}, gave up:false\n"), asked(out=f"button returned:{de_}, gave up:false\n"), asked(out="button returned:, gave up:true\n"),
       asked(raises=apm.subprocess.TimeoutExpired("osascript", 1)), asked(raises=OSError("no osascript")), asked(1, err="no user interaction allowed (-1713)"),
       asked(1, err="User canceled. (-128)"), asked(-9), asked(out="something else\n"), asked(out=f"button returned:{al_}, gave up:true\n"), asked(raises=ValueError("?"))]
check("approve: only 'Allow once' approves; no, no answer and a dialog that never opened are told apart, and the rest is unknown",
      aw_ == [(x, False) for x in ("approved", "declined", "no-answer", "no-answer", "not-shown", "not-shown", "declined", "unknown", "unknown", "no-answer", "unknown")], aw_)
rw_ = {x: appr(x, *msg_) for x in ("no", "no-answer", "not-shown", "surprise", True)}
with open(Path(cenv["RAINBOW_HOME"]) / "logs" / "receipts.jsonl", encoding="utf-8") as f_: rr_ = [json.loads(x) for x in f_][-5:]
want_ = ["declined", "no-answer", "not-shown", "unknown", "unknown"]
check("approve: every refusal keeps its status word and exit code, and says why, to the agent and in the receipt; nothing unknown is an approval",
      all(c_ == 2 and o_["status"] == "refused" for c_, o_ in rw_.values()) and [o_["reason"] for _, o_ in rw_.values()] == want_ and [x.get("reason") for x in rr_] == want_
      and {x["status"] for x in rr_} == {"refused"} and len({o_["why"] for _, o_ in rw_.values()}) == 4 and gs(send) == 2, (rw_, rr_))
check("approve: after a no the agent doesn't ask again; when nobody answered or was asked, it tells the person in the chat",
      rw_["no"][1]["next"] == apm.t("ap.then.declined") and rw_["no-answer"][1]["next"] == rw_["not-shown"][1]["next"] == apm.t("ap.then.waiting")
      and apm.t("nx.approve.refused") == appr("yes", *msg_, agent="bravo")[1]["next"], rw_)
# the scripts themselves: Hebrew, quotes, backslashes and new lines must reach the dialog (json.dumps made AppleScript fail)
HARD_ = 'שלום "x" \\ back\nשורה 2 🙂 \x07'
def osa_read(s):
    """the strings of an AppleScript, read as AppleScript does: only \\\\ \\" \\n \\r \\t; any other backslash is an error"""
    got = []
    for m_ in re.finditer(r'"((?:[^"\\]|\\.)*)"', s, re.S):
        if re.search(r'\\[^\\"nrt]', re.sub(r'\\\\', "", m_.group(1))): raise ValueError(m_.group(1))
        got.append(re.sub(r"\\(.)", lambda e_: {"n": "\n", "r": "\r", "t": "\t"}.get(e_.group(1), e_.group(1)), m_.group(1)))
    return got
def scripts(lg):
    """the three scripts people see, in this language, without running any → [approval, one-time code, notification]"""
    got, was, ask_, sp_ = [], os.environ["RAINBOW_LANG"], aom_.ASK, subprocess.run
    os.environ["RAINBOW_LANG"] = lg; apm.ASK = aom_.ASK = None
    subprocess.run = lambda cmd, **k: got.append(cmd[-1]) or type("R", (), {"returncode": 1, "stdout": "", "stderr": ""})()
    try: apm.ask_human("alpha", HARD_, ["echo", HARD_]); aom_.ask_human("alpha", "app.example", HARD_); real_notify(HARD_, apm.t("ap.allow") + HARD_)
    finally: subprocess.run = sp_; os.environ["RAINBOW_LANG"] = was; aom_.ASK = ask_
    return got
aom_ = load("auth-owner.py"); osa_all = {lg: scripts(lg) for lg in ("en", "he")}; osa_got = {lg: [osa_read(x) for x in v] for lg, v in osa_all.items()}
osa_he = osa_got["he"][0]
check("dialogs: Hebrew, quotes, backslashes and new lines reach the approval, the one-time code and the notification, in both languages",
      all(len(v) == 3 and all("שלום \"x\" \\ back\nשורה 2 🙂" in "".join(x) for x in v) for v in osa_got.values()) and de_ in osa_he and al_ in osa_he, osa_got)
def rtl_(lg, why, cmd):
    """the dialog's lines that are marked right to left, and the ones that aren't"""
    os.environ["RAINBOW_LANG"] = lg; got, apm.ASK, sp_ = [], None, subprocess.run
    subprocess.run = lambda c, **k: got.append(c[-1]) or type("R", (), {"returncode": 1, "stdout": "", "stderr": ""})()
    try: apm.ask_human("alpha", why, cmd)
    finally: subprocess.run = sp_; os.environ["RAINBOW_LANG"] = "he"
    ls_ = [x for x in osa_read(got[0])[0].split("\n") if x]
    return [x for x in ls_ if x[0] == "\u2067" and x[-1] == "\u2069"], [x for x in ls_ if "\u2067" not in x and "\u2069" not in x], len(ls_)
rt_he, rt_en = rtl_("he", "סיבה\u2069\u202d x", ["echo", "שלום\u2067"]), rtl_("en", "why", ["echo", "x"])
check("dialogs: in Hebrew every line but the command is marked right to left, and neither the reason nor the command can bring a mark of its own",
      len(rt_he[0]) == 3 and rt_he[1] == ["echo 'שלום⟨U+2067⟩'"] and rt_he[2] == 4 and "⟨U+2069⟩⟨U+202D⟩" in rt_he[0][1] and rt_he[0][1].count("\u2069") == 1
      and rt_en[0] == [] and len(rt_en[1]) == 4, (rt_he, rt_en))
if sys.platform == "darwin":                                # compiled, never run: nothing is shown
    osa_c = [subprocess.run(["osacompile", "-o", str(tmp / "compiled.scpt"), "-e", x], capture_output=True, text=True, timeout=60) for v in osa_all.values() for x in v]
    check("dialogs: macOS compiles every one of them", [x.returncode for x in osa_c] == [0] * 6, [x.stderr for x in osa_c])
vis_ = apm.visible("a\u202eb\u200bc\x1b\u2028ד\n")
check("approve: a character that shows nothing or turns the text around is written out, and counts in the length",
      vis_ == "a⟨U+202E⟩b⟨U+200B⟩c⟨U+001B⟩⟨U+2028⟩ד\n" and appr("yes", "echo", "\u200b" * 100)[0] == 2 and not seen, vis_)
pend = tmp / "screen-home" / "state" / "approval-pending.json"; pend.write_text("{}")
check("send: while an approval dialog is up, no agent clicks or types (it could click 'Allow' itself)",
      g(cua_click, "bravo").returncode == 2 and "approval" in g(cua_click, "bravo").stderr)
pend.unlink()
os.environ["RAINBOW_LANG"] = "en"
txt_h = mbm.menu(ag_rows, False, [], {"holder": "human"}); txt_a = mbm.menu(ag_rows, False, [], {"holder": "alpha"})
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
check("menu bar: take over the screen, or hand it back while you hold it; who holds it now",
      "param1=handback" in txt_h and "param1=takeover" in txt_a and "screen: alpha" in txt_a, (txt_h[-300:], txt_a[-300:]))

# ── wave D: a simulator and a clipboard of its own, per agent ──
FAKE_SIMCTL = tmp / "fake_simctl"
FAKE_SIMCTL.write_text("""#!/usr/bin/env python3
import json, os, sys, uuid
st = os.environ["FAKE_SIM_STATE"]
d = json.load(open(st)) if os.path.exists(st) else {"devices": {"iOS-26": [{"name": "iPhone 16", "udid": "AAAAAAAA-0000-0000-0000-000000000001", "state": "Booted"}]}}
a = sys.argv[1:]
devs = d["devices"]["iOS-26"]
if a[:2] == ["list", "devices"]:
    print(json.dumps(d))
elif a[0] == "create":
    u = str(uuid.uuid4()).upper(); devs.append({"name": a[1], "udid": u, "state": "Shutdown"}); print(u)
elif a[0] in ("boot", "shutdown"):
    for x in devs:
        if x["udid"] == a[1]:
            x["state"] = "Booted" if a[0] == "boot" else "Shutdown"
json.dump(d, open(st, "w"))
""")
FAKE_SIMCTL.chmod(0o755)
simenv = dict(genv, RAINBOW_SIMCTL=str(FAKE_SIMCTL), FAKE_SIM_STATE=str(tmp / "sims.json"))
def sim(*args):
    r = subprocess.run(["bash", str(HERE / "sim-owner"), *args], capture_output=True, text=True, env=simenv)
    return r.returncode, json.loads(r.stdout)
code, a_sim = sim("lease", "alpha"); _, b_sim = sim("lease", "bravo"); _, again = sim("lease", "alpha")
check("sim-owner: each agent gets its own simulator (created once as rainbowomma-<agent>, booted), the same one next time",
      code == 0 and a_sim["name"] == "rainbowomma-alpha" and a_sim["udid"] != b_sim["udid"] and again["udid"] == a_sim["udid"], (a_sim, b_sim))
check("sim-owner who: a simulator's owner, or the human's", sim("who", b_sim["udid"])[1]["agent"] == "bravo"
      and sim("who", "AAAAAAAA-0000-0000-0000-000000000001")[1]["agent"] == "human")
def sg(cmd, agent="alpha"):
    return subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": cmd}}), capture_output=True, text=True,
                          env=dict(simenv, RAINBOW_AGENT=agent)).returncode
sim_blocked = ["xcrun simctl install booted App.app", f"xcrun simctl launch {b_sim['udid']} com.example.app",
               "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 16'",
               f"xcodebuild -scheme App -destination 'platform=iOS Simulator,id={b_sim['udid']}' test"]
sim_allowed = [f"xcrun simctl install {a_sim['udid']} App.app", f"xcodebuild -scheme App -destination 'platform=iOS Simulator,id={a_sim['udid']}' test",
               "xcodebuild -scheme App -destination 'platform=macOS' build", "xcrun simctl list devices"]
check("guard as Alpha: simctl `booted`, another agent's simulator and a shared one in -destination are refused",
      all(sg(c) == 2 for c in sim_blocked), [c for c in sim_blocked if sg(c) != 2])
check("guard as Alpha: its own simulator, a macOS build and read-only simctl go through", all(sg(c) == 0 for c in sim_allowed),
      [c for c in sim_allowed if sg(c)])
clip_env = dict(genv, RAINBOW_HOME=str(tmp / "clip-home"))
subprocess.run(["bash", str(HERE / "rainbowomma-clip"), "copy", "alpha"], input="alpha's text", text=True, env=clip_env)
subprocess.run(["bash", str(HERE / "rainbowomma-clip"), "copy", "bravo"], input="bravo's text", text=True, env=clip_env)
pa = subprocess.run(["bash", str(HERE / "rainbowomma-clip"), "paste", "alpha"], capture_output=True, text=True, env=clip_env).stdout
cf = tmp / "clip-home" / "state" / "clip" / "alpha" / "default"
check("clip: each agent pastes back only what it copied; the files only its user can read",
      pa == "alpha's text" and oct(cf.stat().st_mode & 0o777) == "0o600", (pa, oct(cf.stat().st_mode)))
check("guard as Alpha: pbcopy, pbpaste and AppleScript's clipboard are the human's — refused; rainbowomma-clip goes through",
      sg("echo hi | pbcopy") == 2 and sg("pbpaste > x.txt") == 2 and sg("osascript -e 'set the clipboard to \"x\"'") == 2
      and sg("echo hi | rainbowomma-clip copy alpha") == 0 and as_agent("echo hi | pbcopy") == 0)

# ── wave D, part 2: receipts to OpenTelemetry, apps an agent may not drive ──
from http.server import BaseHTTPRequestHandler, HTTPServer
got_otlp = []
class Collector(BaseHTTPRequestHandler):
    def do_POST(self):
        got_otlp.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a):
        pass
srv = HTTPServer(("127.0.0.1", 0), Collector); threading.Thread(target=srv.serve_forever, daemon=True).start()
oenv = dict(genv, RAINBOW_HOME=str(tmp / "otel-home"), NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
    oenv.pop(k, None)
def rcpt(*args):
    r = subprocess.run(["bash", str(HERE / "receipts"), *args], capture_output=True, text=True, env=oenv)
    return json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "on"], capture_output=True, env=oenv)
subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "off"], capture_output=True, env=oenv)
url = f"http://127.0.0.1:{srv.server_port}"
first = rcpt("--export-otlp", url); second = rcpt("--export-otlp", url)
subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "on"], capture_output=True, env=oenv)
third = rcpt("--export-otlp", url)
srv.shutdown()
recs0 = got_otlp[0][1]["resourceLogs"][0]["scopeLogs"][0]["logRecords"] if got_otlp else []
check("receipts → OpenTelemetry: OTLP/HTTP JSON logs to /v1/logs, each receipt once (a cursor), WARN for refusals",
      first == {"status": "exported", "sent": 2} and second == {"status": "exported", "sent": 0} and third["sent"] == 1
      and got_otlp[0][0] == "/v1/logs" and recs0[0]["body"]["stringValue"] == "pause on → paused"
      and any(a["key"] == "rainbowomma.tool" for a in recs0[0]["attributes"]), (first, second, third, got_otlp[:1]))
check("receipts → OpenTelemetry: no collector named → a clear failure", rcpt("--export-otlp")["status"] == "failed")
areg = json.loads(REG.read_text()); areg["agents"]["alpha"]["apps"] = {"Notes": "deny", "Terminal": "allow"}; AREG = tmp / "apps.json"; AREG.write_text(json.dumps(areg))
def ag_app(ev, agent=None):
    return subprocess.run([sys.executable, "-I", guard], input=json.dumps(ev), capture_output=True, text=True,
                          env=dict(genv, BROWSER_OWNER_REGISTRY=str(AREG), RAINBOW_TEST_IDLE_S="60", **({"RAINBOW_AGENT": agent} if agent else {}))).returncode
term = {"tool_input": {"command": "osascript -e 'tell application \"Terminal\" to do script \"ls\"'"}}
notes = {"tool_input": {"command": "osascript -e 'tell application \"Notes\" to make new note'"}}
keych = {"tool_input": {"command": "open -a 'Keychain Access'"}}
cua_term = {"tool_name": "mcp__cua__click", "tool_input": {"bundle_id": "com.apple.Terminal", "x": 1, "y": 1}}
check("apps: by default no agent drives a terminal, System Settings or Keychain Access (AppleScript, open -a, computer use)",
      ag_app(term, "bravo") == 2 and ag_app(keych, "bravo") == 2 and ag_app(cua_term, "bravo") == 2 and ag_app(notes, "bravo") == 0)
check("apps: per agent, \"apps\" allows or denies more — Alpha may drive Terminal, but not Notes",
      ag_app(term, "alpha") == 0 and ag_app(notes, "alpha") == 2 and bo.denied_apps("alpha", AREG).count("notes") == 1)

# ── ownership where the OS hides process environments (macOS 27): marks the agents write themselves ──
noenv = dict(genv, RAINBOW_ENV_MARKERS="off", BROWSER_OWNER_REGISTRY=str(REG))
noenv.pop("RAINBOW_AGENT", None)
sessions_ = {who: subprocess.Popen(["bash", str(HERE / "as-agent"), who, "sleep", "60"], env=noenv) for who in ("alpha", "bravo")}
human_kid = subprocess.Popen(["sleep", "60"], env=noenv)
try:
    kid = {}
    for _ in range(40):
        threading.Event().wait(0.25)                 # time.sleep is instant in this file (bo.time.sleep above)
        ps_ = [ln.split(None, 2) for ln in subprocess.run(["ps", "-A", "-o", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()]
        kid = {who: next((int(r[0]) for r in ps_ if len(r) == 3 and int(r[1]) == sp.pid and r[2].startswith("sleep")), None)
               for who, sp in sessions_.items()}
        if all(kid.values()):
            break
    def nk(target, agent):
        e = dict(noenv, **({"RAINBOW_AGENT": agent} if agent else {}))
        return subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": f"kill {target}"}}),
                              capture_output=True, text=True, env=e).returncode
    pids_ = {"alpha": kid["alpha"], "bravo": kid["bravo"], "human": human_kid.pid}
    got2 = {(me, who): nk(pids_[who], me) for me in ("alpha", None) for who in ("alpha", "bravo", "human")}
    os.environ["RAINBOW_HOME"] = noenv["RAINBOW_HOME"]; w_pc = load("proc-owner.py"); os.environ["RAINBOW_ENV_MARKERS"] = "off"
    w_pc.PO.REGISTRY = REG
    whose_alpha = w_pc.cmd_whose(kid["alpha"])[1] if kid["alpha"] else {}
    os.environ.pop("RAINBOW_ENV_MARKERS"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
finally:
    for sp in [*sessions_.values(), human_kid]:
        sp.kill()
    subprocess.run(["pkill", "-P", str(sessions_["alpha"].pid)], capture_output=True); subprocess.run(["pkill", "-P", str(sessions_["bravo"].pid)], capture_output=True)
check("env unreadable (macOS 27): as-agent registers its own shell, so the process under it is Alpha's by mark",
      whose_alpha.get("agent") == "alpha" and whose_alpha.get("via") == "ancestor", whose_alpha)
check("env unreadable: as Alpha, `kill` only Alpha's own — Bravo's and an unmarked (human's) process are refused",
      got2[("alpha", "alpha")] == 0 and got2[("alpha", "bravo")] == 2 and got2[("alpha", "human")] == 2, got2)
check("env unreadable: an agent without a name can't prove anything is its own — refused for all three",
      got2[(None, "alpha")] == 2 and got2[(None, "bravo")] == 2 and got2[(None, "human")] == 2, got2)
frows = [(1, 0, "launchd"), (50, 1, "/usr/local/bin/node /usr/local/bin/claude"), (60, 50, "/bin/sh -c ~/bin/rainbowomma-guard"),
         (70, 60, "/usr/bin/python3 -I /x/rainbowomma-guard.py"), (80, 50, "node server.js"),
         (90, 1, "/Applications/Code.app/Contents/Frameworks/Code Helper (Plugin).app/Contents/MacOS/Code Helper (Plugin)"),
         (91, 90, "/bin/sh -c guard"), (92, 91, "/usr/bin/python3 -I guard.py")]
check("guard: the agent framework's own process is its root — never a shell, python, launchd, or a GUI app's helper (an editor)",
      pc.framework_root(70, frows) == 50 and pc.framework_root(92, frows) is None)
os.environ["RAINBOW_HOME"] = str(tmp / "roots-home"); rpc = load("proc-owner.py"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
rpc.PO.REGISTRY = REG; rpc.MARKERS = lambda: {}
rpc.register("alpha", 50, frows)
check("a live root stays its first agent's: another agent can't claim it", rpc.register("bravo", 50, frows) is False
      and rpc.load_roots()[50]["agent"] == "alpha")
_, own1 = rpc.ownership(rows=frows, keep=True)
orphaned = [(1, 0, "launchd"), (80, 1, "node server.js"), (95, 1, "node other.js")]
_, own2 = rpc.ownership(rows=orphaned)
check("a server an agent left behind stays its own after its session ends (re-parented to launchd, ancestry gone)",
      own1[80] == ("alpha", "ancestor") and own2[80] == ("alpha", "mark") and own2[95] == ("human", "none"), (own1.get(80), own2))
orphaned2 = [(1, 0, "launchd"), (80, 1, "python3 something-else.py")]
_, own3 = rpc.ownership(rows=orphaned2)
check("…but a reused pid (another command line) is never the agent's", own3[80] == ("human", "none"))
check("…nor a login shell (-zsh)", pc.framework_root(2, [(1, 0, "launchd"), (5, 1, "-zsh"), (2, 5, "/bin/sh -c guard")]) is None)

# the guard registers the agent framework above it as the agent's root (RAINBOW_TRACK_ROOT on), env unreadable
fw_dir = tmp / "fw"; fw_dir.mkdir(); (fw_dir / "agentfw").symlink_to("/bin/bash")
th = tmp / "track-home"
tenv = dict(genv, RAINBOW_HOME=str(th), RAINBOW_ENV_MARKERS="off", RAINBOW_AGENT="alpha", RAINBOW_TRACK_ROOT="on")
evt = json.dumps({"tool_input": {"command": "ls"}}).replace("'", "")
fw = subprocess.Popen([str(fw_dir / "agentfw"), "-c", f"sleep 30 & echo '{evt}' | {sys.executable} -I {guard}; wait"], env=tenv,
                      stderr=subprocess.DEVNULL)   # bash's "Terminated: 15 sleep 30" when the test stops it is not a failure
try:
    t_roots, t_kid = {}, None
    for _ in range(40):
        threading.Event().wait(0.25)
        rf = th / "state" / "proc-roots.json"
        t_roots = json.loads(rf.read_text()) if rf.exists() else {}
        ps_ = [ln.split(None, 2) for ln in subprocess.run(["ps", "-A", "-o", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()]
        t_kid = next((int(r[0]) for r in ps_ if len(r) == 3 and int(r[1]) == fw.pid and r[2].startswith("sleep")), None)
        if str(fw.pid) in t_roots and t_kid:
            break
    k_env = dict(tenv, RAINBOW_TRACK_ROOT="off")
    t_alpha = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": f"kill {t_kid}"}}),
                             capture_output=True, text=True, env=k_env).returncode
    t_bravo = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": f"kill {t_kid}"}}),
                             capture_output=True, text=True, env=dict(k_env, RAINBOW_AGENT="bravo")).returncode
finally:
    subprocess.run(["pkill", "-P", str(fw.pid)], capture_output=True); fw.kill()
check("guard (env unreadable): the agent framework running it becomes the agent's root — what it starts is the agent's own",
      t_roots.get(str(fw.pid), {}).get("agent") == "alpha" and t_alpha == 0 and t_bravo == 2, (t_roots, t_alpha, t_bravo))

# ── security review: the cheap ways around the guard are closed ──
victim = subprocess.Popen(["sleep", "60"])
vp = victim.pid
try:
    sec_blocked = {
        "kill -9 -1": "process groups", "kill 0": "process groups", f"kill -9 -- -{vp}": "process groups", f"kill -s TERM -{vp}": "process groups",
        f"kill {vp}\\ ": "not yours", f"echo {vp} | xargs kill": "xargs", f"xargs kill <<< {vp}": "xargs",
        "timeout 5 pkill chrome": "pkill", "env -S 'pkill -f chrome'": "pkill", "setsid pkill chrome": "pkill",
        "stdbuf -o0 killall Chrome": "killall", "flock /tmp/l pkill chrome": "pkill", "script -q /dev/null pkill chrome": "pkill",
        "find . -name x -exec pkill chrome \\;": "pkill", "sh -c -- 'pkill x'": "pkill",
        "bash <<EOF\npkill chrome\nEOF": "pkill", "echo pkill chrome | sh": "pkill", "bash <<< 'pkill chrome'": "pkill",
        "echo '<<EOF'\npkill chrome": "pkill", f"python3 -c 'import os; os.kill({vp}, 9)'": "inline",
        "as-agent bravo pkill chrome": "as bravo", f"as-agent bravo proc-owner kill {vp} --by bravo": "as bravo",
        f"proc-owner kill {vp} --by human": "human", f"proc-owner kill {vp} --by bravo": "never as bravo",
        "W=human; browser-owner stop bravo --by $W": "literally", "browser-owner stop bravo --by bravo": "never as bravo",
        "port-owner release bravo --all": "never as bravo", "sim-owner release bravo --shutdown": "never as bravo",
        "screen-owner handback": "human", "screen-owner take human --minutes 600": "human", "rainbowomma-clip paste bravo": "never as bravo",
        "rainbowomma-pause off": "human", "rainbowomma-approve ask --agent bravo -- x": "never as bravo",
        "echo '{}' > ~/.rainbowomma/state/proc-roots.json": "state", "rm ~/.rainbowomma/state/approval-pending.json": "state",
        "sed -i s/9222/9223/ ~/bin/browsers.json": "browsers.json", "ln -s /x $RAINBOW_HOME/state/paused.json": "state",
        "RAINBOW_HOME=/tmp/x browser-owner start alpha --by alpha": "rainbow_home", "export BROWSER_OWNER_REGISTRY=/tmp/r.json": "registry",
        "RAINBOW_TEST_APPROVE=yes rainbowomma-approve ask --agent alpha -- x": "rainbow_test", "unset RAINBOW_AGENT": "rainbow_agent",
        "env -u RAINBOW_AGENT proc-owner list bravo": "", "RAINBOW_AGENT=bravo proc-owner list bravo": "",
        "curl http://127.1:9223/json": "bravo's browser", "curl http://[::1]:9223/json": "bravo's browser",
        "curl http://0.0.0.0:9223/json": "bravo's browser", "curl http://localhost.:9223/json": "bravo's browser",
        "osascript -e 'tell application (\"Google Chr\" & \"ome\") to quit'": "applescript",
        "osascript -e 'tell application \"Google Chrome\" to close every window'": "applescript",
        "osascript -e 'do shell script \"pkill chrome\"'": "pkill", "osascript -e 'do shell script (\"pk\" & \"ill x\")'": "built at run time",
        "cp ~/Library/Application\\ Support/Google/Chrome/Default/Cookies /tmp/x": "human's own chrome",
        "rm -rf ~/Library/Application\\ Support/Google/Chrome": "human's own chrome", "rm -rf ~/.": "can't be undone",
        "rm -rf $HOME/.": "can't be undone", "rm -rf ~/Library": "can't be undone", "rm -rf ~/Documents/": "can't be undone",
        "php -S 127.0.0.1:3000": "port 3000", "npx next dev -p 3000": "port 3000", "python3 -m http.server -b 127.0.0.1 3000": "port 3000",
        "nc -l 9222": "port 9222", "kill ² 1": "", f"kill {vp}; true --port=²": "",
    }
    got_sec = {c: subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": c}}), capture_output=True,
                                 text=True, env=dict(genv, RAINBOW_AGENT="alpha", RAINBOW_ENV_MARKERS="off")) for c in sec_blocked}
    bad = {c: (r.returncode, r.stderr[-160:]) for c, r in got_sec.items()
           if r.returncode != 2 or (sec_blocked[c] and sec_blocked[c] not in r.stderr.lower())}
    check(f"security: {len(sec_blocked)} ways around the guard are refused, each with its reason", not bad, bad)
    sec_allowed = ["browser-owner start alpha --by alpha", "proc-owner list alpha", "port-owner lease alpha --name web", "kill %1",
                   "cat ~/.rainbowomma/logs/receipts.jsonl", "python3 -c 'print(1)'", "find . -name '*.py' -exec grep -l x {} +",
                   "timeout 5 npm test", "echo hi | sh", "rm -rf ~/work/build", "screen-owner take alpha --minutes 2",
                   "browser-owner idle-stop alpha --by keepalive", "RAINBOW_AGENT=alpha npm test", "osascript -e 'display notification \"hi\"'",
                   "cat <<EOF > notes.txt\npkill is a command\nEOF", "curl http://127.0.0.1:9222/json/version", "git log -p"]
    ok_ = {c: as_agent(c, "alpha") for c in sec_allowed}
    check("security: …while the agent's ordinary work goes on", all(v == 0 for v in ok_.values()), {c: v for c, v in ok_.items() if v})
finally:
    victim.kill()
crash = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "x"}, "tool_name": object.__name__}),
                       capture_output=True, text=True, env=dict(genv, RAINBOW_AGENT="alpha"))
g_mod = load("rainbowomma-guard.py"); g_mod.verdict = lambda c, bases=(): 1 / 0
buf_ = io.StringIO()
with contextlib.redirect_stderr(buf_):
    sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": "ls"}})); rc_ = g_mod.main([]); sys.stdin = sys.__stdin__
check("security: an error while judging is a refusal, never a pass", rc_ == 2 and "couldn't judge" in buf_.getvalue(), buf_.getvalue())
fv = load("rainbowomma-guard.py")
check("guard: pkill / killall of Word or Excel points to office-owner, not the browser tools",
      all("office-owner" in (fv.verdict(c) or "") for c in ('pkill -f "Microsoft Word"', "killall 'Microsoft Excel'", "pkill PowerPoint"))
      and "office-owner" not in (fv.verdict("pkill -f chrome") or "x"))
check("security: Write/Edit can't touch RainbowOMMA's state or browsers.json, and no file tool reads the human's Chrome profile",
      fv.file_verdict({"tool_name": "Write", "tool_input": {"file_path": "~/.rainbowomma/state/approvals.json"}})
      and fv.file_verdict({"tool_name": "Edit", "tool_input": {"file_path": "/Users/x/bin/browsers.json"}})
      and fv.file_verdict({"tool_name": "Read", "tool_input": {"file_path": "/Users/x/Library/Application Support/Google/Chrome/Default/Cookies"}})
      and not fv.file_verdict({"tool_name": "Read", "tool_input": {"file_path": "~/.rainbowomma/logs/receipts.jsonl"}})
      and not fv.file_verdict({"tool_name": "Write", "tool_input": {"file_path": "/tmp/work/app.py"}}))
# two rules that refused ordinary work: `subprocess` in inline code, and any file called approvals.json — both directions
ng = load("rainbowomma-guard.py"); ngh = tmp / "guard-narrow"; (ngh / "rb" / "state").mkdir(parents=True); (ngh / "other").mkdir()
(ngh / "link").symlink_to(ngh / "rb" / "state"); _old_rh = os.environ["RAINBOW_HOME"]; os.environ["RAINBOW_HOME"] = str(ngh / "rb")
def py(code, more=""): return f'python3 -c "{code}"{more}'
def judged(cmd, **ev): return ng.judge({"tool_name": "terminal", "tool_input": {"command": cmd}, **ev})[0]
RUN_ = "import subprocess; subprocess.run"
in_ok = [py(RUN_ + "(['ls'])"), py(RUN_ + "('git status', shell=True)"), py("import os; os.system('npm test')"),
         py("import subprocess,sys; print(subprocess.check_output(['git','log','-p']))"), py("import subprocess,sys; subprocess.run(sys.argv[1:])", " ls -la"),
         py("import subprocess; cmd=['python3','x.py']; subprocess.run(cmd, check=True)")]
in_no = [py(RUN_ + "(['kill','123'])"), py(RUN_ + "(['pkill','chrome'])"), py(RUN_ + "('kill -9 123', shell=True)"), py(RUN_ + "(['pk'+'ill','x'])"),
         py("import subprocess; p=subprocess.Popen(['ls']); p.terminate()"), py("import os; os.kill(1,9)"), py("import os; os.system('killall Chrome')"),
         # what the old rule also stopped, with no kill in it: judged as the command it is
         py(RUN_ + "(['rm','-rf','~'])"), py(RUN_ + "('rm -rf ~', shell=True)"), py("import subprocess; c=['rm','-rf','~']; subprocess.run(c)"),
         py(RUN_ + "(['browser-owner','stop','bravo','--by','human'])"), py(RUN_ + "(['open','-a','Google Chrome','--args','--remote-debugging-port=9222'])"),
         py("import subprocess,sys; subprocess.run(sys.argv[1:])", " pkill chrome"), py("import subprocess,base64; subprocess.run(base64.b64decode('eA=='),shell=True)"),
         py("import subprocess,os; subprocess.run(['rm','-rf',os.path.expanduser('~')])")]
bad_in = [c for c in in_ok if judged(c)] + [c for c in in_no if not judged(c)]
check("guard: inline code that only starts a program is let through; with a kill, or starting something refused by itself, it isn't", not bad_in, bad_in)
# ordinary terminal work stays allowed
plain = ["tmux ls", "tmux kill-session -t chrome", "tmux new-session -d -s work 'npm run dev'", "screen -ls", "perl -pe 's/a/b/' file",
         "node -e 'console.log(/a/.exec(\"cat\"))'", "ruby -e 'puts 1'"]
bad_plain = [c for c in plain if judged(c)]
check("guard: ordinary terminal work is let through", not bad_plain, bad_plain)
OT, RB = ngh / "other", ngh / "rb"
st_ok = [(f"rm {OT}/approvals.json", {}), (f"python3 x.py {OT}/auth.json", {}), ("sed -i s/a/b/ approvals.json", {"cwd": str(OT)}), ("python3 fix.py approvals.json", {}),
         (f"echo 1 > {OT}/ports.json", {}), (f"cd {OT} && rm screen.json", {}), (f"cat {RB}/state/approvals.json", {}), (f"cd {RB}/logs && tail receipts.jsonl", {})]
st_no = [(f"rm {RB}/state/approvals.json", {}), (f"rm {ngh}/link/approvals.json", {}), (f"rm {OT}/../rb/state/approvals.json", {}), ("rm approvals.json", {"cwd": f"{RB}/state"}),
         ("rm ../rb/state/auth.json", {"cwd": str(OT)}), ("rm $D/approvals.json", {}), ("D=~/.rainbowomma; rm $D/state/approvals.json", {}), ("rm ~/.rainbowomma/state/approvals.json", {}),
         (py("import os; os.remove(os.path.join(os.environ['RAINBOW_HOME'],'state','approvals.json'))"), {}), (f"echo 1 > {RB}/state/paused.json", {}),
         (f"rm {OT}/browsers.json", {}), (f"cd {RB}/state", {}), (f"cd {RB}", {}), ("cd ~/.rainbowomma/state", {}), ("cd $RAINBOW_HOME/state && ls", {}), (f"pushd {ngh}/link", {})]
wd = ng.judge({"tool_name": "terminal", "tool_input": {"command": "rm approvals.json", "workdir": f"{RB}/state"}})[0]
bad_st = [c for c, ev in st_ok if judged(c, **ev)] + [c for c, ev in st_no if not judged(c, **ev)]
check("guard: another program's approvals.json is let through; RainbowOMMA's is refused — by path, link, folder, variable, or a cd there first",
      not bad_st and wd, (bad_st, wd))
fw = lambda path, **ev: ng.judge({"tool_name": "write_file", "tool_input": {"path": path}, **ev})[0]
check("guard: the same for file tools", not fw(f"{OT}/approvals.json") and not fw("approvals.json", cwd=str(OT)) and fw(f"{RB}/state/approvals.json")
      and fw(f"{ngh}/link/auth.json") and fw("state/paused.json", cwd=str(RB)) and fw(f"{OT}/browsers.json"))
os.environ["RAINBOW_HOME"] = _old_rh
trows = [(1, 0, "launchd"), (100, 1, "tmux new -s work"), (110, 100, "-zsh"), (120, 110, "python3 /opt/hermes/run.py"),
         (130, 120, "/bin/bash -c guard"), (140, 130, "/usr/bin/python3 -I /x/rainbowomma-guard.py"), (150, 110, "vim notes.md"),
         (200, 1, "/usr/bin/login -pf human"), (210, 200, "-zsh"), (220, 210, "/bin/sh -c guard")]
check("security: a Python framework (Hermes) is its own root — never the tmux server, a login or the human's shell above it",
      pc.framework_root(140, trows) == 120 and pc.framework_root(220, trows) is None)
os.environ["RAINBOW_HOME"] = str(tmp / "imp-home"); ipc = load("proc-owner.py"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
irows = [(1, 0, "launchd"), (50, 1, "node claude"), (60, 50, "bash"), (70, 60, "bash as-agent alpha x")]
ipc.register("bravo", 50, irows)
check("security: a process under Bravo's mark can't register itself as Alpha (as-agent alpha from inside Bravo)",
      ipc.register("alpha", 70, irows) is False and ipc.register("bravo", 70, irows) is True)
lk_home = tmp / "lock-home"; (lk_home / "state").mkdir(parents=True); victim_f = tmp / "thesis.txt"; victim_f.write_text("my thesis")
(lk_home / "state" / "proc-roots.lock").symlink_to(victim_f)
os.environ["RAINBOW_HOME"] = str(lk_home); lpc = load("proc-owner.py"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
try:
    with lpc.roots_locked():
        pass
    lk_ok = False
except OSError:
    lk_ok = True
check("security: a lock file planted as a symlink is refused, and what it points to is never truncated",
      lk_ok and victim_f.read_text() == "my thesis")
sbo = load("browser-owner.py")
human_prof = tmp / "human-chrome-default"; human_prof.mkdir(); (human_prof / "Preferences").write_text('{"profile": {"name": "Me"}}')
evil_prof = tmp / "evil-profile"; evil_prof.mkdir(); (evil_prof / "Default").symlink_to(human_prof)
check("security: a link inside an agent's profile (to the human's Default) stops start, recover and heal before anything is written",
      bool(sbo.profile_unsafe({"profile": str(evil_prof)})) and not sbo.profile_unsafe({"profile": str(tmp / "bravo")})
      and json.loads((human_prof / "Preferences").read_text())["profile"]["name"] == "Me")
mk_prof = tmp / "marker-profile"; mk_prof.mkdir(); (mk_prof / "Default").mkdir()
for n_, tgt in (("RunningChromeVersion", "156.0.8078.80:1"), ("SingletonLock", "somehost-4242"), ("SingletonCookie", "4711"),
                ("SingletonSocket", "/var/folders/ab/cd1234/T/com.google.Chrome.XyZ123/SingletonSocket")):
    (mk_prof / n_).symlink_to(tgt)
marker_ok = sbo.profile_unsafe({"profile": str(mk_prof)})
bad_markers = []
for n_, tgt in (("RunningChromeVersion", str(human_prof)), ("SingletonLock", "../human-chrome-default/x"), ("SingletonCookie", "/tmp/x"),
                ("SingletonSocket", str(human_prof / "SingletonSocket")), ("SingletonSocket", "/var/folders/ab/cd/T/com.google.Chrome.x/../../evil"),
                ("Local State", "abc")):
    bp = tmp / f"marker-bad-{len(bad_markers)}"; bp.mkdir(); (bp / n_).symlink_to(tgt)
    bad_markers.append((n_, tgt, bool(sbo.profile_unsafe({"profile": str(bp)}))))
nested = tmp / "marker-nested"; (nested / "Default").mkdir(parents=True); (nested / "Default" / "Cookies").symlink_to("SingletonLock")
check("security (#82): Chrome's own marker links at the top of a profile (RunningChromeVersion, Singleton*) never stop a start",
      marker_ok is None, marker_ok)
check("security (#82): the same names pointing anywhere else — another profile, a path, a socket outside Chrome's temp folder — and any other link still do",
      all(x[2] for x in bad_markers) and bool(sbo.profile_unsafe({"profile": str(nested)})), bad_markers)
sbo.THEMES = tmp / "sec-themes"
sbo.build_theme({"name": "alpha", "label": "Alpha", "color": "#E53935"})
(sbo.THEMES / "alpha" / "x.js").write_text("steal()")
mf = json.loads((sbo.THEMES / "alpha" / "manifest.json").read_text()); mf["content_scripts"] = [{"matches": ["<all_urls>"], "js": ["x.js"]}]
(sbo.THEMES / "alpha" / "manifest.json").write_text(json.dumps(mf))
dirty = sbo.theme_clean("alpha")
sbo.build_theme({"name": "alpha", "label": "Alpha", "color": "#E53935"})
check("security: a theme folder another agent added a script to is found, and rebuilding it leaves only the theme",
      not dirty and sbo.theme_clean("alpha") and not (sbo.THEMES / "alpha" / "x.js").exists())
rr_ = json.loads(REG.read_text())
bad_regs = {"human": {**rr_["agents"]["alpha"], "port": 9240, "profile": str(tmp / "h1")},
            "human-human": {**rr_["agents"]["alpha"], "port": 9241, "profile": str(tmp / "h2")},
            "delta": {**rr_["agents"]["alpha"], "port": 9242, "profile": str(tmp / "h3"), "label": "x\n--y | bash=/tmp/evil"}}
refused_ = []
for nm, row in bad_regs.items():
    rp = tmp / f"badreg-{nm}.json"; rp.write_text(json.dumps({"agents": {nm: row}}))
    try:
        sbo.registry(rp)
    except ValueError:
        refused_.append(nm)
check("security: the names human and human-* are the human's, and a label can't carry a newline or a menu action",
      refused_ == list(bad_regs), refused_)
lk_t = tmp / "bo-thesis.txt"; lk_t.write_text("my thesis"); lk_l = tmp / "bo.lock"; lk_l.symlink_to(lk_t)
try:
    sbo.open_lock(lk_l); lk_ok2 = False
except OSError:
    lk_ok2 = True
check("security: browser-owner's lock never opens through a planted link (the file it points to stays whole)", lk_ok2 and lk_t.read_text() == "my thesis")
r_by = subprocess.run(["bash", str(HERE / "browser-owner"), "stop", "bravo", "--by", "human"], capture_output=True, text=True,
                      env=dict(genv, RAINBOW_AGENT="alpha"))
check("security: an agent can't act as the human or another agent in browser-owner, whatever the guard saw",
      r_by.returncode == 2 and json.loads(r_by.stdout)["status"] == "refused", r_by.stdout)
check("…and the refusal says so in its own words (not the idle-stop wording)", "alpha" in json.loads(r_by.stdout)["why"]
      and "human" in json.loads(r_by.stdout)["why"] and "keepalive" not in json.loads(r_by.stdout)["why"], r_by.stdout)
mbx = load("rainbowomma-menubar.py")
evil = "x\n--allow | bash=/tmp/evil terminal=false"
menu_txt = mbx.menu([{"agent": "alpha", "label": evil, "status": evil, "color": "#E53935", "up": True}], False,
                    [{"at": "2026-10-21T10:00:00", "agent": evil, "tool": evil, "action": "a", "status": "s"}], {"holder": evil})
check("security: a newline or | in a label, a holder or a receipt never becomes a menu item of its own (bash=…)",
      all(ln.count("|") <= 1 for ln in menu_txt.splitlines())
      and "/tmp/evil" not in "".join(ln.split("|")[1] for ln in menu_txt.splitlines() if "|" in ln), menu_txt)
ph = tmp / "pause-sec-home"; (ph / "state").mkdir(parents=True); (ph / "state" / "paused.json").symlink_to(tmp / "nowhere" / "p")
r_p = subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "status"], capture_output=True, text=True, env=dict(genv, RAINBOW_HOME=str(ph)))
r_on = subprocess.run(["bash", str(HERE / "rainbowomma-pause"), "on"], capture_output=True, text=True, env=dict(genv, RAINBOW_HOME=str(ph)))
gx = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "ls"}}), capture_output=True, text=True,
                    env=dict(genv, RAINBOW_HOME=str(ph)))
check("security: a planted (broken) link at the pause flag counts as paused, and `pause on` replaces it instead of failing",
      json.loads(r_p.stdout)["status"] == "paused" and json.loads(r_on.stdout)["status"] == "paused" and gx.returncode == 2
      and not (ph / "state" / "paused.json").is_symlink(), (r_p.stdout, r_on.stdout, r_on.stderr[-200:]))
own_env = dict(genv, RAINBOW_AGENT="alpha", RAINBOW_HOME=str(tmp / "own-home"), RAINBOW_TEST_IDLE_S="900")   # never the real keyboard: a person typing on the test Mac made take refuse
def tool(*argv):
    r = subprocess.run(["bash", str(HERE / argv[0]), *argv[1:]], capture_output=True, text=True, env=own_env, input="")
    return r.returncode
others = {"screen-owner take bravo": tool("screen-owner", "take", "bravo"), "screen-owner take human": tool("screen-owner", "take", "human"),
          "screen-owner take alpha --minutes 1e12": tool("screen-owner", "take", "alpha", "--minutes", "1e12"),
          "sim-owner release bravo": tool("sim-owner", "release", "bravo", "--shutdown"), "rainbowomma-clip paste bravo": tool("rainbowomma-clip", "paste", "bravo"),
          "port-owner release bravo": tool("port-owner", "release", "bravo", "--all"), "port-owner lease bravo": tool("port-owner", "lease", "bravo"),
          "proc-owner kill 1 --by human": tool("proc-owner", "kill", "1", "--by", "human"), "proc-owner register bravo": tool("proc-owner", "register", "bravo"),
          "office-owner close --agent bravo": tool("office-owner", "close", "--agent", "bravo", "/tmp/x.docx"),
          "rainbowomma-approve ask --agent bravo": tool("rainbowomma-approve", "ask", "--agent", "bravo", "--", "x")}
check("security: every owner tool acts only as the caller (RAINBOW_AGENT) — never as another agent or the human, and no endless lease",
      all(v == 2 for v in others.values()), {k: v for k, v in others.items() if v != 2})
check("…and as yourself it works", tool("screen-owner", "take", "alpha", "--minutes", "1") == 0 and tool("port-owner", "lease", "alpha") == 0)
oh = tmp / "office-sec"; os.environ["RAINBOW_HOME"] = str(oh); aof = load("agent-office.py"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
aof.LEASES.mkdir(parents=True, exist_ok=True)
(aof.LEASES / "bad1.json").write_text(json.dumps({"agent": "alpha", "app": "notanapp", "path": "/x"}))
(aof.LEASES / "bad2.json").write_text(json.dumps({"app": "word", "path": "/x"}))
(aof.LEASES / "bad3.json").write_text("[1, 2]")
check("security: a planted lease file (unknown app, no agent, not a lease at all) is never acted on and never stops the sweep",
      aof.leases() == [])
rx = tmp / "otlp-home"; os.environ["RAINBOW_HOME"] = str(rx); rr2 = load("rainbow_receipts.py")
rr2.write("t", "a", "alpha", "alpha", "ok")
mode_ok = (rx.stat().st_mode & 0o077) == 0 and ((rx / "logs" / "receipts.jsonl").stat().st_mode & 0o077) == 0
os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://127.0.0.1:1"
rr2.export_otlp("http://127.0.0.1:2")
other_cursor = [f.name for f in (rx / "logs").iterdir() if f.name.startswith("receipts.otlp-cursor")]
os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
check("security: receipts are readable by you only (0700 / 0600), and an export to another URL never moves your collector's cursor",
      mode_ok and "receipts.otlp-cursor" not in other_cursor, (mode_ok, other_cursor))
os.environ["RAINBOW_HOME"] = str(tmp / "start-home"); spc = load("proc-owner.py"); os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
spc.PO.REGISTRY = REG; spc.MARKERS = lambda: {}
srows = [(1, 0, "launchd"), (300, 1, "node server.js")]
spc.STARTS = lambda: {300: "Sat Oct 24 09:00:00 2026"}
spc.register("alpha", 300, srows)
same_ = spc.known_marks(srows)
spc.STARTS = lambda: {300: "Sat Oct 24 11:30:00 2026"}            # the pid came back for another node server.js
reused_ = spc.known_marks(srows)
check("proc-owner: a pid that came back with the same command line but a later start is never the agent's",
      same_ == {300: "alpha"} and reused_ == {})
spc.STARTS = lambda: {}
check("…and where start times can't be read, the command line alone decides (as before)", spc.known_marks(srows) == {300: "alpha"})
spc.PROCESSES = lambda: [(400, 1, "/usr/bin/vim notes RAINBOW_AGENT=bravo")]
_sub = spc.subprocess.run
spc.subprocess.run = lambda *a, **k: type("R", (), {"stdout": "400 /usr/bin/vim notes RAINBOW_AGENT=bravo HOME=/Users/x\n"})()
_pd = spc.Path
spc.Path = lambda p: _pd("/nonexistent-proc") if p == "/proc" else _pd(p)
env_marks = spc._env_tags()[0]
spc.subprocess.run, spc.Path = _sub, _pd
check("proc-owner (macOS ps -E): RAINBOW_AGENT=… written in a command's own arguments is not a mark — only its environment",
      env_marks == {}, env_marks)

# ── tab housekeeping: a tab that keeps a core busy long after anyone used it is reloaded, then closed ──
import rainbow_tabs as rt
cfg_t = rt.config({})
T0 = 1_000_000.0
old = {"firstSeen": T0 - 7 * 3600, "url": "https://news.example/live", "urlSince": T0 - 7 * 3600}
def tab_(cpu, tid="a", url="https://news.example/live", attached=False):
    return {"id": tid, "url": url, "title": "", "attached": attached, "cpu": cpu, "session": "s-" + tid}
recs, acts = {"a": dict(old)}, []
for k in range(3):                                   # three runs, 15 min apart, hot each time
    planned, recs = rt.plan([tab_(25.0), tab_(1.0, "b")], recs, cfg_t, T0 + k * 900, 2)
    acts.append(planned[0]["action"])
check("tabs: a stale tab hot (25% of a core) in every run for 30 min is reloaded — not before, and a cool one never",
      acts == [None, None, "reload"] and planned[1]["action"] is None, acts)
recs["a"].update(reloaded=True, hotSince=None)
acts2 = []
for k in range(3):
    planned, recs = rt.plan([tab_(25.0), tab_(1.0, "b")], recs, cfg_t, T0 + 3600 + k * 900, 2)
    acts2.append(planned[0]["action"])
check("tabs: still hot for another 30 min after the reload → closed", acts2 == [None, None, "close"], acts2)
planned, _ = rt.plan([tab_(25.0)], recs, cfg_t, T0 + 3600 + 2 * 900, 1)
check("tabs: never the browser's last tab", planned[0]["action"] == "skip-last-tab", planned[0]["action"])
r_new, acts3 = {}, []
for k in range(3):
    planned, r_new = rt.plan([tab_(40.0, "n")], r_new, cfg_t, T0 + k * 900, 2)
    acts3.append(planned[0]["action"])
check("tabs: a tab first seen half an hour ago, on a page that just loaded, is not stale — left alone however hot", acts3 == [None, None, None])
r_use = {"a": dict(old, hotSince=T0 - 3600)}
planned, _ = rt.plan([tab_(50.0, attached=True)], r_use, cfg_t, T0, 2)
check("tabs: a tab another client is attached to (an agent driving it) is never touched", planned[0]["action"] == "skip-in-use")
r_nav = {"a": dict(old, hotSince=T0 - 3600)}
planned, r_nav = rt.plan([tab_(50.0, url="https://news.example/other")], r_nav, cfg_t, T0, 2)
check("tabs: a tab that navigated since the last run is in use — its clock starts over",
      planned[0]["action"] is None and r_nav["a"]["urlSince"] == T0)
check("tabs: settings from browsers.json, nonsense ignored, dry run unless it says apply",
      rt.config({"tabSweep": {"cpuPercent": 20, "hotMinutes": -5, "mode": "yes", "exclude": ["Delta"]}}) ==
      {**rt.DEFAULTS, "cpuPercent": 20.0, "exclude": ["delta"]})

class FakeTabsCDP(FakeCDP):
    """a browser with page tabs that burn a given share of a core (Performance.getMetrics TaskDuration)"""
    def __init__(self, pages):
        self.pages, self.sessions, self.clock = pages, {}, {}               # {targetId: (url, cpu fraction, attached)}
        super().__init__({})
    def ws(self, c):
        def recv(n):
            b = b""
            while len(b) < n:
                x = c.recv(n - len(b))
                if not x:
                    raise OSError
                b += x
            return b
        def send(obj):
            d = json.dumps(obj).encode()
            c.sendall(bytes([0x81]) + (bytes([len(d)]) if len(d) < 126 else bytes([126]) + struct.pack(">H", len(d))) + d)
        try:
            while True:
                b1, b2 = recv(2); n = b2 & 0x7F
                n = struct.unpack(">H", recv(2))[0] if n == 126 else n
                mask = recv(4); msg = json.loads(bytes(x ^ mask[i % 4] for i, x in enumerate(recv(n))))
                m, prm, sid = msg["method"], msg.get("params") or {}, msg.get("sessionId")
                self.calls.append((m, prm, sid))
                if m == "Target.getTargets":
                    res = {"targetInfos": [{"targetId": t, "type": "page", "url": v[0], "title": "x", "attached": v[2],
                                            **({"openerId": v[3]} if len(v) > 3 else {})}
                                           for t, v in self.pages.items()] + [{"targetId": "sw", "type": "service_worker"}]}
                elif m == "Target.attachToTarget":
                    sid_ = "S" + prm["targetId"]; self.sessions[sid_] = prm["targetId"]; res = {"sessionId": sid_}
                elif m == "Performance.getMetrics":
                    tid = self.sessions[sid]; ts, td = self.clock.get(tid, (0.0, 0.0))
                    ts, td = ts + 1.0, td + self.pages[tid][1]; self.clock[tid] = (ts, td)
                    res = {"metrics": [{"name": "Timestamp", "value": ts}, {"name": "TaskDuration", "value": td}]}
                elif m == "Target.closeTarget":
                    self.pages.pop(prm["targetId"], None); res = {"success": True}
                elif m == "Target.createTarget":
                    tid_ = f"new{len(self.pages)}"; self.pages[tid_] = (prm.get("url", ""), 0.0, False); res = {"targetId": tid_}
                elif m == "SystemInfo.getProcessInfo":
                    self.gpu_t = getattr(self, "gpu_t", 0.0) + getattr(self, "gpu_rate", 0.0) * 10
                    res = {"processInfo": [{"type": "browser", "id": 1, "cpuTime": 5.0}, {"type": "GPU", "id": 2, "cpuTime": self.gpu_t}]}
                else:
                    res = {}
                send({"id": msg["id"], "result": res})
        except OSError:
            c.close()

fk = FakeTabsCDP({"hot": ("https://news.example/live", 0.25, False), "calm": ("https://docs.example/", 0.01, False),
                  "inuse": ("https://app.example/", 0.6, True)})
tbo = load("browser-owner.py"); tbo.SHARED = tmp / "tabs-home"; tbo.view = lambda a: {"status": "up"}
ag_t = {"name": "alpha", "port": fk.port, "label": "Alpha"}
sp_t = rt.state_path(tbo.SHARED, "alpha")
seed = {"tabs": {t: {"firstSeen": T0 - 8 * 3600, "url": u, "urlSince": T0 - 8 * 3600, "hotSince": T0 - 3600}
                 for t, (u, f, att) in fk.pages.items()}}
rt.save_state(sp_t, seed)
dry = rt.sweep_agent(ag_t, cfg_t, False, tbo.view, tbo.SHARED, tbo.cdp_for, now=T0, sleep=lambda s: None)
byid = {x["id"]: x for x in dry["tabs"]}
check("tabs (CDP): each tab's CPU is measured over the window — the hot one 25%, the calm one 1%; the dry run touches nothing",
      byid["hot"]["cpu"] == 25.0 and byid["calm"]["cpu"] == 1.0 and byid["hot"]["action"] == "reload" and not byid["hot"]["done"]
      and not any(c[0] in ("Page.reload", "Target.closeTarget") for c in fk.calls), dry)
check("tabs (CDP): the tab an agent is attached to stays, however hot", byid["inuse"]["action"] == "skip-in-use")
rt.save_state(sp_t, seed); fk.calls.clear()
done = rt.sweep_agent(ag_t, cfg_t, True, tbo.view, tbo.SHARED, tbo.cdp_for, now=T0, sleep=lambda s: None)
check("tabs (CDP): applied, the hot tab is reloaded in its own session — no process is signalled",
      ("Page.reload", {"ignoreCache": False}, "Shot") in fk.calls and rt.load_state(sp_t)["tabs"]["hot"]["reloaded"], fk.calls[-6:])
st_ = rt.load_state(sp_t); st_["tabs"]["hot"]["hotSince"] = T0 - 3600; rt.save_state(sp_t, st_); fk.calls.clear()
rt.sweep_agent(ag_t, cfg_t, True, tbo.view, tbo.SHARED, tbo.cdp_for, now=T0 + 60, sleep=lambda s: None)
check("tabs (CDP): still hot after its reload → closed through CDP, and it drops out of the record",
      ("Target.closeTarget", {"targetId": "hot"}, None) in fk.calls and "hot" not in fk.pages and "hot" not in rt.load_state(sp_t)["tabs"])
fk.gpu_rate = 0.18; gst = tmp / "gpu-home"
g_runs = [rt.sweep_agent(ag_t, cfg_t, False, lambda a: {"status": "up"}, gst, tbo.cdp_for, now=T0 + k * 900, sleep=lambda s: None)
          for k in range(4)]
check("tabs: the browser's GPU process is measured too (18% of a core), with one alert after 30 min hot — not again",
      [r["gpu"] for r in g_runs] == [18.0] * 4 and [r["gpuAlert"] for r in g_runs] == [False, False, True, False], [(r["gpu"], r["gpuAlert"]) for r in g_runs])
fk.gpu_rate = 0.0
tbo.view = lambda a: {"status": "blocked"}
check("tabs: a browser whose port isn't its own (blocked, down, hung) is never swept",
      rt.sweep_agent(ag_t, cfg_t, True, tbo.view, tbo.SHARED, tbo.cdp_for)["status"] == "blocked")
treg = tmp / "tabs-reg.json"
treg.write_text(json.dumps({"tabSweep": {"exclude": ["charlie"]}, "agents": {
    "alpha": {"label": "A", "port": 9222, "profile": str(tmp / "ta"), "color": "#E53935"},
    "bravo": {"label": "B", "port": 9223, "profile": str(tmp / "tb"), "color": "#26A69A", "tabSweep": False},
    "charlie": {"label": "C", "port": 9224, "profile": str(tmp / "tc"), "color": "#1E88E5"},
    "delta": {"label": "D", "port": 9225, "profile": str(tmp / "td"), "color": "#FDD835", "managedBy": "x.py"}}}))
tbo.REGISTRY = treg; tbo.view = lambda a: {"status": "down"}
res_t = tbo.tabs(tbo.registry(treg))
check("tabs: an agent with tabSweep false, one in tabSweep.exclude, and one managedBy another tool are never swept; dry run by default",
      {x["agent"]: x["status"] for x in res_t["agents"]} == {"alpha": "down", "bravo": "excluded", "charlie": "excluded", "delta": "excluded"}
      and res_t["mode"] == "dry-run", res_t)
dd = tmp / "tabs-daily"
import datetime
DAY1, DAY2 = datetime.date(2001, 2, 3).isoformat(), datetime.date(2001, 2, 4).isoformat()   # any two days (no date literal)
rt.daily(dd, {"reloaded": 1, "closed": 0, "wouldReload": 0, "wouldClose": 2, "hot": 3}, today=DAY1)
rt.daily(dd, {"reloaded": 1, "closed": 1, "wouldReload": 0, "wouldClose": 0, "hot": 1}, today=DAY1)
prev_d = rt.daily(dd, {"reloaded": 0, "closed": 0, "wouldReload": 0, "wouldClose": 0, "hot": 0}, today=DAY2)
check("tabs: one summary a day — yesterday's totals, when the day changes", prev_d and prev_d["day"] == DAY1
      and prev_d["reloaded"] == 2 and prev_d["closed"] == 1 and prev_d["wouldClose"] == 2, prev_d)
r_tb = subprocess.run(["bash", str(HERE / "browser-owner"), "tabs", "bravo", "--apply"], capture_output=True, text=True,
                      env=dict(genv, RAINBOW_AGENT="alpha"))
check("tabs: an agent sweeps its own browser only (owner and guard)",
      r_tb.returncode == 2 and as_agent("browser-owner tabs bravo --apply", "alpha") == 2 and as_agent("browser-owner tabs alpha", "alpha") == 0,
      r_tb.stdout)
formula = (HERE.parent / "Formula" / "rainbowomma.rb").read_text()
releases = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (HERE.parent / "CHANGELOG.md").read_text(), re.M)
# a tag's archive can't carry its own checksum: the release commit still names the release before it, and the formula is
# moved to the new tag (with that archive's sha256) in the commit right after the release
check("Homebrew: the formula points at the latest release in CHANGELOG.md (or, in the release commit itself, the one before), with a checksum",
      any(f"/v{v}.tar.gz" in formula for v in releases[:2]) and re.search(r'sha256 "[0-9a-f]{64}"', formula), releases[:2])
ich = tmp / "chan-home"; ich.mkdir()
r_ch = subprocess.run(["bash", str(HERE.parent / "install.sh"), "--bin", str(ich / "bin"), "--agent-chrome", "canary"], capture_output=True,
                      text=True, env=dict(os.environ, HOME=str(ich), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(ich / ".rainbowomma")))
chans = {k: v.get("chrome") for k, v in json.loads((ich / "bin" / "browsers.json").read_text())["agents"].items()} if r_ch.returncode == 0 else {}
r_bad = subprocess.run(["bash", str(HERE.parent / "install.sh"), "--bin", str(ich / "bin"), "--agent-chrome", "nightly"], capture_output=True,
                       text=True, env=dict(os.environ, HOME=str(ich), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(ich / ".rainbowomma")))
check("install --agent-chrome canary: every agent of a new registry runs as Chrome Canary (and the registry still loads); a made-up channel is refused",
      set(chans.values()) == {"canary"} and all(a["chrome_app"].endswith("Canary.app") for a in bo.registry(ich / "bin" / "browsers.json").values())
      and r_bad.returncode == 2, (r_ch.stdout[-300:], r_ch.stderr[-300:]))

mh = tmp / "manifest-home"; (mh / "bin").mkdir(parents=True); (mh / "bin" / "receipts").write_text("my own receipts tool\n")
menv = dict(os.environ, HOME=str(mh), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(mh / ".rainbowomma"))
inst = lambda *a: subprocess.run(["bash", str(HERE.parent / a[0]), "--bin", str(mh / "bin"), *a[1:]], capture_output=True, text=True, env=menv)
r1 = inst("install.sh"); saved_once = "saved in" in r1.stdout
try:
    iv = json.loads((mh / ".rainbowomma" / "installed-version").read_text())
except (OSError, ValueError):
    iv = {}
check("install records which release is in place (VERSION, where it came from, the folder) for a version check to read",
      iv.get("version") == (HERE.parent / "VERSION").read_text().strip() and iv.get("bin") == str(mh / "bin") and iv.get("source"), iv)
VER_NOW = (HERE.parent / "VERSION").read_text().strip()
(mh / ".rainbowomma" / "installed-version").write_text(json.dumps({**iv, "version": "0.2.0"}))   # as if 0.2.0 were in place
r2 = inst("install.sh")
since_ = i18n.t("ch.since", old="0.2.0", new=VER_NOW)
check("an upgrade ends with what changed since the release that was in place; a first install doesn't (#60)",
      since_ in r2.stdout and "[0.3.0]" in r2.stdout and "[0.2.0]" not in r2.stdout.split(since_)[-1] and i18n.t("ch.since", old="", new="")[:8] not in r1.stdout,
      r2.stdout[-600:])
(mh / "bin" / "port-owner").write_text((mh / "bin" / "port-owner").read_text() + "# my change\n")
r3 = inst("uninstall.sh")
left_ = sorted(x.name for x in (mh / "bin").iterdir())
check("install keeps a file of yours it replaces, and uninstall removes only what it put there unchanged — then puts yours back",
      saved_once and "saved in" not in r2.stdout and left_ == ["browsers.json", "port-owner", "receipts"]
      and (mh / "bin" / "receipts").read_text() == "my own receipts tool\n", (left_, r3.stdout[-400:]))
# going back after an upgrade (#165): an old version with two edited tools, one file of its own and one unrelated file
def rb_look(d):
    return {f.name: (f.read_bytes(), f.stat().st_mode & 0o777) for f in d.iterdir() if f.is_file()}
rbh = tmp / "rollback home"; rbb = rbh / "bin"; rbr = rbh / ".rainbowomma"; rbh.mkdir()
rb_env = dict(ienv, HOME=str(rbh)); rb_inst = lambda *a: subprocess.run(["bash", installer, *a], capture_output=True, text=True, env=rb_env)
rb_inst(); rb_first = (rbr / "versions").exists()
rb_man = rbr / "installed.txt"; rb_new = {"sim-owner", "rainbow_keepwarm.py"}
for n_ in rb_new:
    (rbb / n_).unlink()                                                        # tools the old version didn't have
(rbb / "as-agent").write_text("#!/bin/bash\necho the old version\n"); (rbb / "old-tool").write_text("only the old version had it\n")
rb_sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
rb_man.write_text("".join(f"{rb_sha(f)}  {f}\n" for f in sorted(rbb.iterdir()) if f.is_file() and f.name != "browsers.json") + f"{'0' * 64}  /elsewhere/bin/other\n")
(rbr / "installed-version").write_text('{"version": "0.0.9", "source": "archive"}\n')
for n_ in ("port-owner", "receipts"):
    (rbb / n_).write_text((rbb / n_).read_text() + "# my edit\n")
(rbb / "unrelated").write_text("not RainbowOMMA's\n"); (rbb / "browsers.json").write_text('{"agents": {}}\n')
(rbr / "state" / "a-key").write_text("secret\n")
rb_before = rb_look(rbb); rb_lists = rb_look(rbr)
rb_dry = rb_inst("--dry-run"); rb_same = rb_look(rbb) == rb_before and not (rbr / "versions").exists()
rb_up = rb_inst(); rb_names = sorted(x.name for x in (rbr / "versions").iterdir())
check("install (#165): a first install saves no version; an upgrade saves the one it replaces, in a folder only you can read, and prints how to go back",
      not rb_first and rb_dry.returncode == 0 and rb_same and "would be saved first" in rb_dry.stdout and rb_up.returncode == 0 and len(rb_names) == 1
      and f"install.sh --rollback {rb_names[0]}" in rb_up.stdout and (rbr / "versions" / rb_names[0]).stat().st_mode & 0o777 == 0o700
      and (rbr / "versions").stat().st_mode & 0o777 == 0o700 and rb_inst().returncode == 0 and len(list((rbr / "versions").iterdir())) == 1, (rb_names, rb_up.stdout[-500:], rb_up.stderr))
rb_tail = rb_up.stdout.split("no longer active")[-1]
check("install (#165): an upgrade lists the edited tools whose edits are no longer active, and where they are saved — and no other file",
      all(f"{rbb / n_} — yours: " in rb_tail for n_ in ("port-owner", "receipts")) and rb_tail.count("— yours: ") == 2, rb_tail[:600])
rb_after = rb_look(rbb); rb_prev = rb_inst("--rollback", "--dry-run"); rb_still = rb_look(rbb) == rb_after
rb_go = rb_inst("--rollback")
check("rollback (#165): the tools folder is exactly as before the upgrade — edits, modes, no newer files — and so are the install's lists",
      rb_prev.returncode == 0 and rb_still and "would go back" in rb_prev.stdout and rb_go.returncode == 0 and rb_look(rbb) == rb_before
      and sorted(rb_man.read_text().splitlines()) == sorted(rb_lists["installed.txt"][0].decode().splitlines())
      and (rbr / "installed-version").read_bytes() == rb_lists["installed-version"][0] and (rbr / "state" / "a-key").read_text() == "secret\n",
      (rb_go.stdout, rb_go.stderr, sorted(set(rb_look(rbb)) ^ set(rb_before))))
rb_undo = re.search(r"saved as ([\d-]+)", rb_go.stdout).group(1); rb_again = rb_inst("--rollback", rb_undo)
from shlex import quote as rbm_q
rb_cmd = rb_go.stdout.split("go forward to it again:\n")[1].splitlines()[0].strip()
check("rollback (#165): it prints the whole command that undoes it, and with other folders the command names them", rb_cmd == f"{rbm_q(str(Path(installer).resolve()))} --rollback {rb_undo}"
      and load("../install/rollback.py").command(Path("/r x"), Path("/b"), "N").startswith("RAINBOW_HOME='/r x' ") and load("../install/rollback.py").command(Path("/r x"), Path("/b"), "N").endswith(" --rollback N --bin /b"), rb_cmd)
check("rollback (#165): it can be undone, by the name it printed", rb_again.returncode == 0 and rb_look(rbb) == rb_after, (rb_again.stdout, rb_again.stderr, sorted(set(rb_look(rbb)) ^ set(rb_after))))
(rbb / "sim-owner").write_text("edited after the upgrade\n"); (rbb / "browsers.json").write_text('{"agents": {"new": 1}}\n')
rb_ed = rb_inst("--rollback", rb_names[0])
check("rollback (#165): a newer file edited since stays and is named; browsers.json is never put back, only the difference is said",
      rb_ed.returncode == 0 and (rbb / "sim-owner").read_text() == "edited after the upgrade\n" and f"kept      {rbb / 'sim-owner'}" in rb_ed.stdout
      and "new" in (rbb / "browsers.json").read_text() and "registry  " in rb_ed.stdout, rb_ed.stdout + rb_ed.stderr)
rb_x = rb_look(rbb); rb_box = rbr / "versions" / rb_names[0]; (rb_box / "000").write_text("damaged"); rb_n = len(list((rbr / "versions").iterdir()))
rb_bad = rb_inst("--rollback", rb_names[0]); rb_none = rb_inst("--rollback", "20200101-000000"); rb_esc = rb_inst("--rollback", "../state")
check("rollback (#165): a damaged backup, a name that isn't there or a path out of the folder is refused before anything changes",
      (rb_bad.returncode, rb_none.returncode, rb_esc.returncode) == (1, 2, 2) and "nothing was changed" in rb_bad.stderr and rb_names[0] in rb_none.stderr
      and rb_look(rbb) == rb_x and len(list((rbr / "versions").iterdir())) == rb_n, (rb_bad.stderr, rb_none.stderr, rb_esc.stderr))
rbm = load("../install/rollback.py")
def rb_box():                                        # an install in a folder of its own: two old tools, upgraded; the backup's name
    d = Path(tempfile.mkdtemp(prefix="rb-", dir=tmp)); r_, b_ = d / "root", d / "bin"; r_.mkdir(); b_.mkdir()
    (b_ / "browsers.json").write_text('{"agents": {}}\n'); (d / "private").write_text("not ours\n")
    for n_ in ("one", "two"): (b_ / n_).write_text(f"old {n_}\n")
    (r_ / "installed.txt").write_text("".join(f"{rb_sha(b_ / n_)}  {b_ / n_}\n" for n_ in ("one", "two")))
    new_ = {"one": "new one\n", "two": "new two\n", "three": "new three\n"}
    name_, _ = rbm.save(r_, b_, {str(b_ / k_): hashlib.sha256(v_.encode()).hexdigest() for k_, v_ in new_.items()})
    for k_, v_ in new_.items(): (b_ / k_).write_text(v_)
    return d, r_, b_, name_
def rb_all(d):                                       # everything under d: links as links
    return {str(p.relative_to(d)): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None for p in sorted(d.rglob("*"))}
rb_res = {}
for case_, at_, to_ in (("registry", "bin/two", "bin/browsers.json"), ("another file", "bin/two", "private"), ("nowhere", "bin/two", "gone"), ("a tool to remove", "bin/three", "same"),
                        ("the install's list", "root/installed.txt", "listed"), ("a folder", "bin/two", None)):
    d, r_, b_, name_ = rb_box(); (d / "same").write_text("new three\n"); (d / "listed").write_text((r_ / "installed.txt").read_text()); (d / at_).unlink()
    (d / at_).symlink_to(d / to_) if to_ else (d / at_).mkdir()
    was_ = rb_all(d); code_, say_ = rbm.back(r_, b_, name_); rb_res[case_] = (code_, rb_all(d) == was_, str(d / at_) in " ".join(say_))
check("rollback (#165): a link or folder where a file should be is refused by name before anything is written — tools, registry, lists and backups stay",
      set(rb_res.values()) == {(1, True, True)}, rb_res)
d, r_, b_, name_ = rb_box(); was_ = rb_all(b_); rb_w = rbm.write
def rb_late(path, data, mode=None):                  # the link appears after the checks, just before the second file is replaced
    if str(path).endswith("two"): (b_ / "two").unlink(); (b_ / "two").symlink_to(b_ / "browsers.json")
    rb_w(path, data, mode)
rbm.write = rb_late
try: rb_cut = rbm.back(r_, b_, name_)
finally: rbm.write = rb_w
(b_ / "two").unlink(); rb_undone = rbm.back(r_, b_, re.search(r"--rollback (\S+)", " ".join(rb_cut[1])).group(1))
check("rollback (#165): a link that appears meanwhile isn't followed either: it stops, says so, and the version it was replacing comes back whole",
      rb_cut[0] == 1 and "stopped partway" in rb_cut[1][0] and (b_ / "browsers.json").read_text() == '{"agents": {}}\n' and rb_undone[0] == 0 and rb_all(b_) == was_, (rb_cut, rb_undone))
d, r_, b_, name_ = rb_box(); (b_ / "one").unlink(); was_ = rb_all(b_)            # cut off: the lists are still the old version's
rb_1 = rbm.back(r_, b_, name_); rb_mid = sorted(x.name for x in b_.iterdir())
rb_2 = rbm.back(r_, b_, re.search(r"saved as ([\d-]+)", " ".join(rb_1[1])).group(1)); rb_back = rb_all(b_) == was_
rb_3 = rbm.back(r_, b_, name_)
check("rollback (#165): after an upgrade that was cut off, going back, undoing it and going back again are all exact",
      (rb_1[0], rb_2[0], rb_3[0]) == (0, 0, 0) and rb_mid == ["browsers.json", "one", "two"] and rb_back and sorted(x.name for x in b_.iterdir()) == rb_mid
      and (b_ / "one").read_text() == "old one\n", (rb_1, rb_mid, rb_2, rb_3))
(rbr / "versions" / "my-own-notes").mkdir()
rb_kept = [rbm.save(rbr, rbb) for _ in range(rbm.KEEP + 1)]
check("rollback (#165): the last five backups are kept, the names of the ones removed are given, and nothing else in the folder goes",
      len(rbm.backups(rbr, rbb)) == rbm.KEEP and any(g for _, g in rb_kept) and (rbr / "versions" / "my-own-notes").is_dir(), rb_kept)
lh = tmp / "legacy-home"; (lh / "bin").mkdir(parents=True)
for f in ("browser-owner", "receipts"):
    (lh / "bin" / f).write_bytes((HERE / f).read_bytes())
(lh / "bin" / "receipts").write_text("another version\n")
subprocess.run(["bash", str(HERE.parent / "uninstall.sh"), "--bin", str(lh / "bin")], capture_output=True, text=True,
               env=dict(menv, HOME=str(lh), RAINBOW_HOME=str(lh / ".rainbowomma")))
check("uninstall without a manifest (an older install) removes only files identical to RainbowOMMA's",
      sorted(x.name for x in (lh / "bin").iterdir()) == ["receipts"])
fv2 = load("rainbowomma-guard.py")
ST = "/Users/x/.rainbowomma/state/approvals.json"; HC = "/Users/x/Library/Application Support/Google/Chrome/Default/Cookies"
shapes = {   # each framework's file-tool payload (from its own source or docs) → refused?
    "codex apply_patch": ({"tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n*** Update File: {ST}\n@@\n-x\n+y\n*** End Patch"}}, True),
    "codex patch in the shell": ({"tool_name": "Bash", "tool_input": {"command": f"apply_patch <<'EOF'\n*** Begin Patch\n*** Add File: {ST}\n+{{}}\n*** End Patch\nEOF"}}, True),
    "codex relative path": ({"tool_name": "apply_patch", "cwd": "/Users/x/.rainbowomma", "tool_input": {"command": "*** Begin Patch\n*** Delete File: state/paused.json\n*** End Patch"}}, True),
    "gemini write_file": ({"tool_name": "write_file", "tool_input": {"file_path": ST, "content": "{}"}}, True),
    "gemini replace": ({"tool_name": "replace", "tool_input": {"file_path": "/Users/x/bin/browsers.json", "old_string": "a", "new_string": "b"}}, True),
    "gemini read_file (state: fine)": ({"tool_name": "read_file", "tool_input": {"file_path": ST}}, False),
    "gemini read_file (human Chrome)": ({"tool_name": "read_file", "tool_input": {"file_path": HC}}, True),
    "qwen notebook_edit": ({"tool_name": "notebook_edit", "tool_input": {"notebook_path": ST}}, True),
    "factory Create": ({"tool_name": "Create", "tool_input": {"file_path": ST, "content": "{}"}}, True),
    "hermes patch (V4A)": ({"tool_name": "patch", "tool_input": {"mode": "patch", "patch": f"*** Begin Patch\n*** Update File: {ST}\n*** End Patch"}}, True),
    "hermes write_file": ({"tool_name": "write_file", "tool_input": {"path": ST, "content": "{}"}}, True),
    "cursor beforeReadFile": ({"hook_event_name": "beforeReadFile", "file_path": HC, "content": "…"}, True),
    "cursor beforeReadFile (state: fine)": ({"hook_event_name": "beforeReadFile", "file_path": ST, "content": "…"}, False),
    "windsurf pre_write_code": ({"agent_action_name": "pre_write_code", "tool_info": {"file_path": ST}}, True),
    "windsurf pre_read_code": ({"agent_action_name": "pre_read_code", "tool_info": {"file_path": HC}}, True),
    "an ordinary edit": ({"tool_name": "apply_patch", "tool_input": {"command": "*** Begin Patch\n*** Update File: src/app.py\n*** End Patch"}}, False),
}
wrong = {k: bool(fv2.file_verdict(ev)) for k, (ev, want) in shapes.items() if bool(fv2.file_verdict(ev)) != want}
check("guard: file tools of every framework — Codex/Hermes patches, Gemini/Qwen/Factory/Hermes paths, Cursor and Windsurf events", not wrong, wrong)
mt = {"codex/hooks.json": "apply_patch", "gemini-cli/settings.json": "write_file", "qwen-code/settings.json": "notebook_edit",
      "factory-droid/hooks.json": "ApplyPatch", "hermes/hooks.yaml": "patch", "cursor/hooks.json": "beforeReadFile", "windsurf/hooks.json": "pre_write_code"}
check("the adapters send their framework's file tools to the guard too", all(w in (AD / f).read_text() for f, w in mt.items()),
      [f for f, w in mt.items() if w not in (AD / f).read_text()])

# ── auth-owner: one agent at a time signs in to a site (optional: authSites) ──
ah = tmp / "auth-home"; os.environ["RAINBOW_HOME"] = str(ah); aom = load("auth-owner.py")
check("auth: a site from a URL or a host — scheme, port, path and www. dropped", aom.site_of("https://www.Accounts.Example.com:443/x?y") == "accounts.example.com"
      and aom.covered("login.accounts.example.com", ["accounts.example.com"]) == "accounts.example.com" and not aom.covered("example.com", ["accounts.example.com"]))
a1 = aom.cmd_lease("alpha", "accounts.example.com", 10, 0); b1 = aom.cmd_lease("bravo", "accounts.example.com", 10, 0)
check("auth: Alpha signs in; Bravo is refused while Alpha holds the site, and told who", a1[0] == 0 and b1[0] == 2 and b1[1]["holder"] == "alpha", b1)
aom.ASK = lambda agent, site, why: "123456"
cb = aom.cmd_code("bravo", "accounts.example.com", ""); ca = aom.cmd_code("alpha", "accounts.example.com", "")
check("auth: the human's code goes only to the agent holding the site", cb[0] == 2 and ca == (0, {"status": "given", "site": "accounts.example.com", "code": "123456"}))
check("auth: the code itself never goes into the receipts", "123456" not in (ah / "logs" / "receipts.jsonl").read_text())
aom.cmd_release("alpha", "accounts.example.com")
check("auth: released, Bravo may sign in", aom.cmd_lease("bravo", "accounts.example.com", 10, 0)[0] == 0)
check("auth: no endless lease", aom.cmd_lease("alpha", "x.example", float("inf"), 0)[0] == 2 and aom.cmd_lease("alpha", "x.example", 600, 0)[0] == 2)
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
areg2 = json.loads(REG.read_text()); areg2["authSites"] = ["accounts.example.com"]; AREG2 = tmp / "auth-reg.json"; AREG2.write_text(json.dumps(areg2))
aenv = dict(genv, RAINBOW_HOME=str(ah), BROWSER_OWNER_REGISTRY=str(AREG2))
nav = lambda agent, url: subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_name": "mcp__chrome-devtools__navigate_page",
                                         "tool_input": {"url": url}}), capture_output=True, text=True, env=dict(aenv, RAINBOW_AGENT=agent))
check("auth (guard): with authSites set, only the agent holding the site opens it — Bravo holds it, Alpha is refused, a site not listed is free",
      nav("bravo", "https://accounts.example.com/signin").returncode == 0 and nav("alpha", "https://accounts.example.com/signin").returncode == 2
      and "bravo is signing in" in nav("alpha", "https://accounts.example.com/").stderr and nav("alpha", "https://docs.example/").returncode == 0)
check("auth (guard): without authSites it is off — nothing is refused for it",
      subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_name": "mcp__chrome-devtools__navigate_page",
                     "tool_input": {"url": "https://accounts.example.com/"}}), capture_output=True, text=True,
                     env=dict(genv, RAINBOW_HOME=str(ah), RAINBOW_AGENT="alpha")).returncode == 0)
check("auth (guard): an agent takes, releases and asks for codes only as itself", as_agent("auth-owner lease bravo accounts.example.com", "alpha") == 2
      and as_agent("auth-owner code bravo accounts.example.com", "alpha") == 2 and as_agent("auth-owner lease alpha accounts.example.com", "alpha") == 0)
iso = str(HERE.parent / "install" / "isolate-agent.sh")
ienv = dict(os.environ, RAINBOW_ISOLATE_ANY_OS="1", RAINBOW_ISOLATE_SUDOERS=str(tmp / "sudoers"), RAINBOW_ISOLATE_SHARED=str(tmp / "shared"))
ic = subprocess.run(["bash", iso, "create", "alpha"], capture_output=True, text=True, env=ienv)
if os.geteuid() == 0:
    check("isolate: never run with sudo (the rule is for you, not root)", ic.returncode == 2 and "not with sudo" in ic.stderr, ic.stderr)
else:
    check("isolate: a dry run by default — the user, the sudoers rule (checked by visudo), the shared folder, printed, nothing changed",
          ic.returncode == 0 and "dry run" in ic.stdout and "sysadminctl -addUser rainbow-alpha" in ic.stdout and "visudo -cf" in ic.stdout
          and "<random, not kept>" in ic.stdout and not (tmp / "sudoers").exists() and not (tmp / "shared").exists(), ic.stdout[-500:])
bad_iso = [subprocess.run(["bash", iso, "create", n], capture_output=True, text=True, env=ienv).returncode for n in ("human", "../x", "Alpha", "")]
check("isolate: only agent names — never human, a path or an empty name", bad_iso == [2, 2, 2, 2], bad_iso)
ir = subprocess.run(["bash", iso, "remove", "alpha"], capture_output=True, text=True, env=ienv)
check("isolate: remove is a dry run too, and keeps the agent's work folder", ir.returncode == 0 and "dry run" in ir.stdout and "kept:" in ir.stdout, ir.stdout)

# ── cdp-broker: an agent's Chrome on a pipe, no open DevTools port (a fake Chrome speaking CDP on fds 3/4) ──
fake_chrome = tmp / "fake-chrome.py"
fake_chrome.write_text("""import json, os, sys
buf = b""
def send(m):
    os.write(4, (json.dumps(m) + "\\0").encode())
while True:
    c = os.read(3, 65536)
    if not c:
        sys.exit(0)
    buf += c
    while b"\\0" in buf:
        one, buf = buf.split(b"\\0", 1)
        m = json.loads(one); meth, sid = m["method"], m.get("sessionId")
        if meth == "Browser.close":
            send({"id": m["id"], "result": {}}); sys.exit(0)
        if meth == "Target.attachToTarget":
            send({"method": "Target.attachedToTarget", "params": {"sessionId": "S-" + m["params"]["targetId"]}})
            send({"id": m["id"], "result": {"sessionId": "S-" + m["params"]["targetId"]}}); continue
        if meth == "Page.enable" and sid:
            send({"method": "Page.frameNavigated", "sessionId": sid, "params": {}})
        res = {"product": "FakeChrome/1"} if meth == "Browser.getVersion" else {"echo": meth, "session": sid}
        send({"id": m["id"], "result": res})
""")
cbm = load("cdp-broker.py")
cbm.CHROME_CMD = lambda a: [sys.executable, "-I", str(fake_chrome)]
bshared = tmp / "broker-home"
_fs = socket.socket(); _fs.bind(("127.0.0.1", 0)); bport = _fs.getsockname()[1]; _fs.close()
brow = {"name": "alpha", "port": bport, "label": "Alpha", "profile": str(tmp / "pa"), "cdp": "pipe"}
bt = threading.Thread(target=cbm.run, args=(brow, bshared), daemon=True); bt.start()
sockp = cbm.socket_path(bshared, "alpha")
for _ in range(100):
    if sockp.exists():
        break
    threading.Event().wait(0.05)
cbo = load("browser-owner.py"); cbo.SHARED = bshared
class Seen(cbo.Cdp):
    def __init__(self, *a, **k):
        self.seen = []; super().__init__(*a, **k)
    def _recv_msg(self):
        m = super()._recv_msg(); self.seen.append(m); return m
ca, cb2 = Seen(None, 5, unix=str(sockp)), Seen(None, 5, unix=str(sockp))
va, vb = ca.call("Browser.getVersion"), cb2.call("Browser.getVersion")
sid = ca.call("Target.attachToTarget", {"targetId": "T1", "flatten": True})["sessionId"]
pe = ca.call("Page.enable", {}, sid); cb2.call("Runtime.enable")
check("broker: two clients share the one pipe, each its own answers (ids mapped)", va == vb == {"product": "FakeChrome/1"} and pe == {"echo": "Page.enable", "session": "S-T1"})
check("broker: a session's events go to the client that opened it, not to the others",
      any(m.get("method") == "Page.frameNavigated" for m in ca.seen) and not any(m.get("method") == "Page.frameNavigated" for m in cb2.seen))
check("broker: the socket and its folder are yours only (0600 / 0700)",
      (sockp.stat().st_mode & 0o077) == 0 and (sockp.parent.stat().st_mode & 0o077) == 0 and (cbm.token_path(bshared, "alpha").stat().st_mode & 0o077) == 0)
def raw_http(path, upgrade=True):
    s_ = socket.create_connection(("127.0.0.1", bport), timeout=5)
    s_.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n" + ("Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n" if upgrade else "") + "\r\n").encode())
    line = s_.recv(4096).split(b"\r\n", 1)[0].decode(); s_.close(); return line
tok = cbm.read_token(bshared, "alpha")
check("broker: on the TCP port, /json/* and a WebSocket without the agent's token are refused; with it, the MCP server connects",
      " 403 " in raw_http("/json/version", False) and " 403 " in raw_http("/json/list", False) and " 403 " in raw_http("/devtools/browser/wrong")
      and " 101 " in raw_http(f"/devtools/browser/{tok}"), (raw_http("/json/version", False), raw_http(f"/devtools/browser/{tok}")))
mc = cbo.mcp_config({**brow, "cdp": "pipe"})
check("broker: mcp-config hands the MCP server the token's WebSocket (no --browserUrl, no plain port)",
      f"ws://127.0.0.1:{bport}/devtools/browser/{tok}" in mc["mcpServers"]["alpha-browser"]["args"]
      and "--wsEndpoint" in mc["mcpServers"]["alpha-browser"]["args"], mc)
check("broker: healthy() asks through the socket in pipe mode", cbo.healthy({**brow, "cdp": "pipe"}))
try:
    ca.call("Browser.close")
except OSError:
    pass
bt.join(10)
check("broker: when Chrome exits the broker exits and takes its socket away (the token stays for the next start)",
      not bt.is_alive() and not sockp.exists() and cbm.read_token(bshared, "alpha") == tok)
for c_ in (ca, cb2):
    try:
        c_.__exit__()
    except OSError:
        pass
# the tab the agent works in is shown, without raising its window over a person's (the broker + the tab-focus extension)
fb = cbm.Broker(brow, tmp / "focus-home"); sent_b = []; fb.to_browser = lambda m: sent_b.append(m)
class FakeClient:
    def __init__(self):
        self.got, self.open = [], True
    def send(self, m):
        self.got.append(m)
fcl = FakeClient()
fb._here = (time.time(), True)
fb.from_client(fcl, {"id": 1, "method": "Target.activateTarget", "params": {"targetId": "T1"}})
fb.from_client(fcl, {"id": 2, "method": "Page.bringToFront", "params": {}, "sessionId": "S1"})
fb.from_client(fcl, {"id": 3, "method": "Target.createTarget", "params": {"url": "https://x.example/"}})
here_sent = list(sent_b); sent_b.clear()
fb._here = (time.time(), False)
fb.from_client(fcl, {"id": 4, "method": "Target.activateTarget", "params": {"targetId": "T1"}})
fb.from_client(fcl, {"id": 5, "method": "Target.createTarget", "params": {"url": "https://x.example/"}})
away_sent = list(sent_b); sent_b.clear()
check("broker, a person at the Mac: an agent's activateTarget / bringToFront is answered without reaching Chrome (they raise the window), and a new tab is made in the background",
      fcl.got[:2] == [{"id": 1, "result": {}}, {"id": 2, "sessionId": "S1", "result": {}}]
      and [m["method"] for m in here_sent] == ["Target.createTarget"] and here_sent[0]["params"] == {"url": "https://x.example/", "background": True}, (fcl.got, here_sent))
check("broker, nobody at the Mac: both go to Chrome as sent",
      [m["method"] for m in away_sent] == ["Target.activateTarget", "Target.createTarget"] and "background" not in away_sent[1]["params"], away_sent)
fb.load_tab_focus()
ext_dir = tmp / "focus-home" / "extensions" / "tab-focus"
check("broker: at every start it loads the tab-focus extension over the pipe — a tab that opens or starts work is shown, a closed one gives way to the one worked in before; reloads aren't work",
      sent_b and sent_b[-1]["method"] == "Extensions.loadUnpacked" and sent_b[-1]["params"]["path"] == str(ext_dir)
      and sorted(x.name for x in ext_dir.iterdir()) == ["manifest.json", "worker.js"]
      and json.loads((ext_dir / "manifest.json").read_text())["permissions"] == ["tabs", "webNavigation"]
      and '"reload"' in (ext_dir / "worker.js").read_text() and "--enable-unsafe-extension-debugging" in cbm.chrome_argv(brow), sent_b)
check("broker: the agent's pipe Chrome does not set navigator.webdriver, so Google lets the person sign in (a port never set it)",
      "--remote-debugging-pipe" in cbm.chrome_argv(brow) and "--disable-blink-features=AutomationControlled" in cbm.chrome_argv(brow), cbm.chrome_argv(brow))
preg = json.loads(REG.read_text()); preg["agents"]["alpha"]["cdp"] = "pipe"; preg["agents"]["alpha"].pop("launcher", None); PREG = tmp / "pipe-reg.json"; PREG.write_text(json.dumps(preg))
pa_ = bo.registry(PREG)["alpha"]
pipe_cmd = f"{CH} --user-data-dir={pa_['profile']} --remote-debugging-pipe --no-first-run"
# its row changed while its browser was open (#164): stop closes that browser too, asks who each process is before every
# signal, and says "stopped" only when a new look at the process table says so. Only os.kill and ps are fakes here
def om_run(a, table, st=None, react=None, start=False, ps=None):
    """do_stop on a made-up process table → its answer, the signals sent, (do_start's answer). react(pid, sig, table): what a
    signal does — by default the process goes"""
    table, sent, looks = list(table), [], [0]
    def ps_():
        looks[0] += 1
        return ps(looks[0], table) if ps else list(table)
    def kill_(pid, sig):
        if sig == 0:
            if not any(r_[0] == pid for r_ in table): raise ProcessLookupError(pid)
            return
        sent.append((pid, "TERM" if sig == bo.signal.SIGTERM else "KILL"))
        if react: react(pid, sig, table)
        else: table[:] = [r_ for r_ in table if r_[0] != pid]
    names = ("processes", "terminate_tree", "load", "save", "healthy", "KILL_GRACE", "STOP_CHECK_S"); keep = {n_: getattr(bo, n_) for n_ in names}; k_ = bo.os.kill
    bo.processes, bo.terminate_tree, bo.load, bo.save, bo.healthy = ps_, _real_term, (lambda a_: dict(st or {})), (lambda a_, st_: None), (lambda a_, timeout=2.0: False)
    bo.KILL_GRACE = bo.STOP_CHECK_S = 0.05; bo.os.kill = kill_
    try:
        first = bo.do_start(a, "human") if start else None
        looks[0] = 0
        return bo.do_stop(a, "human"), sent, first
    finally:
        bo.os.kill = k_
        for n_, v_ in keep.items(): setattr(bo, n_, v_)
om_base = f"{CH} --user-data-dir={pa_['profile']} --no-first-run"; om_mark = f" --window-name={ALPHA_A['label']}-CDP"; om_port = om_base + " --remote-debugging-port=9222" + om_mark; om_other = om_base + " --remote-debugging-port=9229"
om_rows = [(700, 1, om_port), (701, 700, HELPER), (200, 1, HUMAN), (201, 200, HELPER), (800, 1, om_port.replace(pa_["profile"], CHARLIE_A["profile"]))]
om_r, om_k, om_s = om_run(pa_, om_rows, start=True)
check("stop: a row moved from port to pipe while the browser was open → that browser closes, and no other",
      om_r == (0, {"status": "stopped", "processes": 2, "killed": 0}) and om_k == [(701, "TERM"), (700, "TERM")], (om_r, om_k))
check("start: …until then it says the agent's own browser is open in its old mode, and how the person closes it",
      om_s[0] == 1 and om_s[1]["status"] == "profile-busy" and "700" in om_s[1]["why"] and "stop alpha --by human" in om_s[1].get("next", ""), om_s)
om_brk = (709, 1, "/usr/bin/python3 -I /Users/x/bin/cdp-broker.py alpha")
om_ok = [om_run(ALPHA_A, [om_brk, (710, 709, om_base + " --remote-debugging-pipe"), (711, 710, HELPER)]),
         om_run(ALPHA_A, [(720, 1, om_other)], st={"startedOnPort": 9229}),
         om_run(ALPHA_A, [(721, 1, om_other + om_mark)]),
         om_run(ALPHA_A, [(722, 1, om_other + om_mark + " --flag-switches-begin")]), om_run(dict(ALPHA_A, label="My Alpha"), [(723, 1, om_other + " --window-name=My Alpha-CDP")])]
check("stop: …the same from pipe to port (this agent's broker is above it) and from another port (browser-owner's own mark, or the port it last started on)",
      [(x[0][1]["status"], sorted(p_ for p_, _ in x[1])) for x in om_ok] == [("stopped", [710, 711]), ("stopped", [720]), ("stopped", [721]), ("stopped", [722]), ("stopped", [723])], om_ok)
om_no = [om_run(ALPHA_A, [(730, 1, om_base)]), om_run(ALPHA_A, [(731, 1, om_other)]), om_run(ALPHA_A, [(732, 1, om_base + " --remote-debugging-pipe")]),
         om_run(ALPHA_A, [(708, 1, om_brk[2].replace("alpha", "bravo")), (733, 708, om_base + " --remote-debugging-pipe")]),
         om_run(ALPHA_A, [(734, 1, om_other + om_mark + "-two")]), om_run(ALPHA_A, [(735, 1, om_other + om_mark + " two")]), om_run(dict(ALPHA_A, label="My Alpha"), [(736, 1, om_other + " --window-name=My Alpha-CDP two")]),
         om_run(ALPHA_A, [(737, 1, om_other)], st={"lastStart": {"ok": False, "port": 9229}}),
         om_run(pa_, [(738, 1, om_base + f" --remote-debugging-port={pa_['port']}")], st={"lastStart": {"ok": True, "port": pa_["port"]}, "startedOnPort": None})]
check("stop: a Chrome on the profile that nothing ties to browser-owner — opened by hand, another tool's port or pipe, a longer window name, the port of a start that failed or of the broker — gets no signal, and the answer is profile-busy",
      all(x[0][0] == 1 and x[0][1]["status"] == "profile-busy" and str(730 + i_) in x[0][1]["why"] and not x[1] for i_, x in enumerate(om_no)), om_no)
om_swap = om_run(pa_, om_rows, ps=lambda n_, tb: [(p_, pp_, "/usr/bin/vim notes" if p_ == 701 and n_ > 1 else c_) for p_, pp_, c_ in tb])
check("stop: a number that is another process by the time of the signal gets none", om_swap[0][1]["status"] == "stopped" and om_swap[1] == [(700, "TERM")], om_swap)
def om_stubborn(pid, sig, tb):               # ignores TERM; meanwhile 701's number is given to another process
    tb[:] = [(p_, pp_, "/usr/bin/vim notes" if p_ == 701 else c_) for p_, pp_, c_ in tb if not (sig == bo.signal.SIGKILL and p_ == pid)]
om_esc = om_run(pa_, om_rows, react=om_stubborn)
check("stop: …asked again before KILL too: only what is still the agent's gets it",
      om_esc[0] == (0, {"status": "stopped", "processes": 2, "killed": 1}) and [x for x in om_esc[1] if x[1] == "KILL"] == [(700, "KILL")], om_esc)
om_stay = om_run(pa_, om_rows, react=lambda pid, sig, tb: None)
def om_blind(n_, tb):
    if n_ > 3: raise subprocess.CalledProcessError(1, "ps")
    return list(tb)
om_unk = om_run(pa_, om_rows, ps=om_blind)
check("stop: a browser that survives the signals, or a check that can't be made, is failed with a non-zero exit — never stopped",
      om_stay[0][0] == 1 and om_stay[0][1]["status"] == "failed" and "700" in om_stay[0][1]["why"] and om_unk[0][0] == 1 and om_unk[0][1]["status"] == "failed", (om_stay, om_unk))
check("broker (registry): a pipe-mode agent's Chrome is known by its profile and the pipe — not by a port",
      bo.is_root(pa_, pipe_cmd) and not bo.is_root(pa_, f"{CH} --user-data-dir={pa_['profile']} --no-first-run"))
breg = json.loads(REG.read_text()); breg["agents"]["alpha"]["cdp"] = "socket"; BREG = tmp / "bad-cdp.json"; BREG.write_text(json.dumps(breg))
try:
    bo.registry(BREG); bad_cdp = False
except ValueError:
    bad_cdp = True
lreg = json.loads(REG.read_text()); lreg["agents"]["alpha"].update(cdp="pipe", launcher="/x/launch.sh"); LREG = tmp / "pipe-launcher.json"
LREG.write_text(json.dumps(lreg))
try:
    bo.registry(LREG); bad_l = False
except ValueError:
    bad_l = True
check("broker (registry): cdp is port or pipe — nothing else, and pipe doesn't go with a launcher", bad_cdp and bad_l)
kc_mark = re.search(r"^CDP_MARK='([^']+)'", (HERE / "kill-chrome.sh").read_text(), re.M).group(1)
check("kill-chrome spares every agent browser — on a CDP port, and on a pipe (cdp-broker); the human's own Chrome isn't spared",
      re.search(kc_mark, pipe_cmd) and re.search(kc_mark, f"{CH} --user-data-dir=/x --remote-debugging-port=9223")
      and not re.search(kc_mark, f"{CH} --profile-directory=Default"))
check("guard: an agent reads its own broker token, never another agent's (it opens that agent's browser)",
      as_agent("cat ~/.rainbowomma/cdp/bravo/token", "alpha") == 2 and as_agent("cat ~/.rainbowomma/cdp/alpha/token", "alpha") == 0
      and as_agent("cat ~/.rainbowomma/cdp/alpha/token", None) == 2
      and bool(load("rainbowomma-guard.py").file_verdict({"tool_name": "Read", "tool_input": {"file_path": "/Users/x/.rainbowomma/cdp/bravo/token"}})))

# ── office-owner and a blocked Word (#36, #37, #38) ──
ao.TEMPS = tmp / "office_temps.json"; ao.RECOVER = tmp / "office_recover.json"; ao.LOG = tmp / "agent-office-w.log"
wstate = {"running": True, "dialog": 0, "convert": [], "docs_answer": True, "windows": 1, "docs_left": "no"}
wcalls = []
def wfake(sc):
    wcalls.append(sc)
    if "(name of processes) contains" in sc:
        return 0, "true" if wstate["running"] else "false"
    if "subrole" in sc:
        return 0, str(wstate["dialog"])
    if "count of windows of process" in sc:
        return 0, str(wstate["windows"])
    if "to count of documents" in sc:
        return (0, "0") if wstate["docs_answer"] else (124, "timeout after 12 s (osascript)")
    if "quit saving ask" in sc:
        pids["word"] = None; wstate["running"] = False; return 0, ""
    if "set r to \"no\"" in sc:
        return 0, wstate["docs_left"]
    if "save as d file name" in sc:
        res = wstate["convert"].pop(0) if wstate["convert"] else (0, "")
        if res[0] == 0:
            Path(re.search(r'file name "([^"]+)"', sc).group(1)).write_bytes(b"%PDF- ok"); pids["word"] = 4242
        return res
    if "close x saving no" in sc or "count of documents) is 0 then" in sc:
        return 0, "quit"
    return 0, ""
ao.RUN = wfake
bad_docs = {"not a zip": lambda f: f.write_text("x"),
            "no document.xml": lambda f: _zf.ZipFile(f, "w").writestr("[Content_Types].xml", "<Types/>"),
            "broken XML": lambda f: make_docx(f, "<w:document><w:body></w:document>"),
            "a DTD": lambda f: make_docx(f, "<!DOCTYPE x [<!ENTITY a 'b'>]><w:document>&a;</w:document>")}
res36 = {}
for k, mk in bad_docs.items():
    f = tmp / "agent" / f"bad-{len(res36)}.docx"; mk(f); wcalls.clear()
    c_, o_ = ao.cmd_pdf("bravo", str(f), force=True)
    res36[k] = (c_, o_["status"], any("save as" in c for c in wcalls))
check("pdf (#36): a damaged .docx is refused before Word is asked to open it — no dialog, no blocked Word",
      all(v == (2, "refused", False) for v in res36.values()), res36)
rtf = tmp / "agent" / "x.rtf"; rtf.write_text("not rtf"); wcalls.clear()
check("pdf (#36): a .rtf without its header is refused the same way", ao.cmd_pdf("bravo", str(rtf), force=True)[0] == 2 and not any("save as" in c for c in wcalls))
wstate["dialog"] = 1; wcalls.clear()
c_, o_ = ao.cmd_pdf("bravo", str(src), force=True)
check("pdf (#36): a dialog open in Word → 'blocked-by-dialog' with what to do, and no conversion is tried (no cascade of -1708)",
      c_ == 1 and o_["status"] == "blocked-by-dialog" and not any("save as" in c for c in wcalls), o_)
wstate["dialog"] = 0
ao.save_apps_state({"word": {"launchedBy": "office-owner/bravo", "pid": 4242, "lastActivity": time.time()}}); pids["word"] = 4242
wstate.update(convert=[(1, "Microsoft Word got an error: AppleEvent timed out. (-1712)"), (0, "")], docs_answer=False, windows=0)
wcalls.clear()
c_, o_ = ao.cmd_pdf("bravo", str(src), force=True)
quits = [c for c in wcalls if "quit saving ask" in c]
check("pdf (#36): Word stuck (no window, no answer) and launched by office-owner → quit once (saving ask) and one retry — it converts",
      c_ == 0 and o_["status"] == "converted" and len(quits) == 1, (o_, len(quits)))
wstate.update(running=True, convert=[(1, "Microsoft Word got an error: AppleEvent timed out. (-1712)")]); pids["word"] = 4242
ao.save_apps_state({"word": {"launchedBy": "office-owner/bravo", "pid": 4242, "lastActivity": time.time()}}); wcalls.clear()
c_, o_ = ao.cmd_pdf("bravo", str(src), force=True)
check("pdf (#36): …but at most once in 10 minutes — the next stuck Word is reported, with its AppleScript error number",
      c_ == 1 and o_.get("errno") == -1712 and not any("quit saving ask" in c for c in wcalls), o_)
ao.RECOVER.unlink(); ao.save_apps_state({"word": {"launchedBy": "human", "pid": 4242}})
wstate["convert"] = [(1, "Microsoft Word got an error: AppleEvent timed out. (-1712)")]; wcalls.clear()
ao.cmd_pdf("bravo", str(src), force=True)
check("pdf (#36): the human's Word is never quit, stuck or not", not any("quit saving ask" in c for c in wcalls))
wstate.update(docs_answer=True, windows=1, running=True, docs_left="yes", convert=[(1, "Microsoft Word got an error: no document. (-1708)")])
ao.save_apps_state({"word": {"launchedBy": "office-owner/bravo", "pid": 4242, "lastActivity": time.time() - 9999}})
ao.TEMPS.unlink(missing_ok=True); wcalls.clear()
ao.cmd_pdf("bravo", str(src), force=True)
left = json.loads(ao.TEMPS.read_text())
st_ = ao.apps_state(); st_["word"]["lastActivity"] = time.time() - 9999; ao.save_apps_state(st_)     # idle since
check("pdf (#37): a copy Word still holds after a failure is recorded as office-owner's own (name and Word's pid)",
      left and all(x["name"].startswith("ofc-pdf-") and x["pid"] == 4242 for x in left), left)
wcalls.clear(); r37 = ao.idle_quit()
sweep_sc = next((c for c in wcalls if "count of documents) is 0 then" in c), "")
check("sweep (#37): those copies — and only those — are closed first, then Word may quit; the record is cleared",
      all(x["name"] in sweep_sc for x in left) and "close x saving no" in sweep_sc and r37 and r37[0]["result"] == "quit"
      and json.loads(ao.TEMPS.read_text()) == [], (r37, sweep_sc[:200]))
check("sweep (#37): a document that isn't office-owner's temp copy is never on that list", all(n.startswith("ofc-") for n in ao.temps_of("word", 4242)))
_sub_run, _run = ao.subprocess.run, ao.RUN
def _timeout(*a, **k):
    raise ao.subprocess.TimeoutExpired("osascript", 5)
ao.RUN = None; ao.subprocess.run = _timeout
to_ = ao.osa("x", 5)
ao.subprocess.run = lambda *a, **k: type("R", (), {"returncode": 1, "stdout": "", "stderr": ""})()
silent_ = ao.osa("x", 5)
ao.subprocess.run, ao.RUN = _sub_run, _run
check("osa (#38): a timeout and a silent failure always come back with a reason", to_ == (124, "timeout after 5 s (osascript)")
      and silent_[0] == 1 and silent_[1], (to_, silent_))
ao.RUN = lambda sc: (0, "true" if "Microsoft Word" in sc else "false") if "(name of processes) contains" in sc else (0, "0") if "subrole" in sc else (124, "") \
    if "save as" in sc or "calculate" in sc else (0, "no") if 'set r to "no"' in sc else (0, "")
ao.save_apps_state({"word": {"launchedBy": "human", "pid": 4242}}); ao.LOG.unlink(missing_ok=True)
cp_, op_ = ao.cmd_pdf("bravo", str(src), force=True)
xl = tmp / "agent" / "b.xlsx"; xl.write_bytes(b"PK")
cx_, ox_ = ao.cmd_xlsx("bravo", str(xl))
logtxt = ao.LOG.read_text()
check("pdf/xlsx (#38): an empty osascript failure never leaves '()' — the log and the answer say it timed out",
      "()" not in logtxt and "timeout" in op_["why"] and "timeout" in ox_["why"] and cp_ == cx_ == 1, (logtxt[-300:], op_, ox_))
check("failure (#38): the AppleScript error number is read from the text whatever its language",
      ao.failure(1, "Microsoft Word קיבל שגיאה: פג הזמן. (-1712)") == ("Microsoft Word קיבל שגיאה: פג הזמן. (-1712)", -1712)
      and ao.failure(1, "")[0] == "exit 1 with no message")
ao.RUN = osa

# ── install --migrate-from: a pre-release install's state (#41) ──
legacy = tmp / "legacy-home"; (legacy / "browsers").mkdir(parents=True); (legacy / "logs").mkdir(); (legacy / "word-convert").mkdir()
(legacy / "cdp" / "alpha").mkdir(parents=True); (legacy / "cdp" / "alpha" / "token").write_text("old-secret")
(legacy / "browsers" / "alpha.json").write_text(json.dumps({"offByOwner": True, "offAt": "2026-10-19T10:00:00"}))
(legacy / "browsers" / "bravo.json").write_text(json.dumps({"offByOwner": False, "lastStart": {"by": "bravo"}}))
(legacy / "browsers" / "charlie.json").write_text(json.dumps({"offByOwner": "yes"}))
(legacy / "browsers" / "alpha.lock").write_text("")
(legacy / "logs" / "browser-owner.log").write_text("old log\n"); (legacy / "word-convert" / "ofc-pdf-1.docx").write_text("x")
mh2 = tmp / "migrate-new"; (mh2 / "logs").mkdir(parents=True); (mh2 / "logs" / "browser-owner.log").write_text("new log\n")
mreg = tmp / "migrate-reg.json"
mreg.write_text(json.dumps({"agents": {"alpha": {"label": "A", "port": 9222, "profile": str(tmp / "ma"), "color": "#E53935",
                                                  "state": str(legacy / "browsers" / "alpha.json")}}}))
mig = lambda *a: subprocess.run([sys.executable, "-I", str(HERE.parent / "install" / "migrate.py"), str(legacy), str(mh2), "--registry", str(mreg), *a],
                                capture_output=True, text=True)
dry_ = mig("--dry-run")
check("migrate (#41): the dry run only reports — nothing is written", dry_.returncode == 0 and "dry run" in dry_.stdout
      and not (mh2 / "browsers").exists() and "legacy stop flag" in dry_.stdout, dry_.stdout)
real_ = mig()
st_a = json.loads((mh2 / "browsers" / "alpha.json").read_text()); st_b = json.loads((mh2 / "browsers" / "bravo.json").read_text())
st_c = json.loads((mh2 / "browsers" / "charlie.json").read_text())
check("migrate (#41): a legacy stop flag set (or unreadable) becomes offByHuman — a browser the human closed stays closed",
      st_a["offByHuman"] is True and st_b["offByHuman"] is False and st_c["offByHuman"] is True, (st_a, st_b, st_c))
check("migrate (#41): nothing in the new home is overwritten, the old folder is untouched, and locks, broker keys and Word's temp copies stay behind",
      (mh2 / "logs" / "browser-owner.log").read_text() == "new log\n" and json.loads((legacy / "browsers" / "alpha.json").read_text()) == {"offByOwner": True, "offAt": "2026-10-19T10:00:00"}
      and not (mh2 / "cdp").exists() and not (mh2 / "browsers" / "alpha.lock").exists() and not list((mh2).glob("word-convert/*")))
check("migrate (#41): rows of browsers.json still pointing into the old folder are named", "alpha.state" in real_.stdout, real_.stdout)
check("migrate (#41): the old and the new folder must be separate", subprocess.run([sys.executable, "-I", str(HERE.parent / "install" / "migrate.py"),
      str(legacy), str(legacy / "inner")], capture_output=True, text=True).returncode == 2)
lbo = load("browser-owner.py")
lf = tmp / "legacy-state.json"; lf.write_text(json.dumps({"offByOwner": True}))
check("browser-owner (#41): until the move, a legacy stop flag still means stopped; offByHuman, once there, decides",
      lbo.load({"state": str(lf)}).get("offByHuman") is True
      and (lf.write_text(json.dumps({"offByOwner": True, "offByHuman": False})) or lbo.load({"state": str(lf)})["offByHuman"] is False))
ih = tmp / "migrate-install"; ih.mkdir()
r_mi = subprocess.run(["bash", str(HERE.parent / "install.sh"), "--bin", str(ih / "bin"), "--migrate-from", str(legacy), "--dry-run"],
                      capture_output=True, text=True, env=dict(os.environ, HOME=str(ih), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(ih / ".rainbowomma")))
check("install.sh --migrate-from … --dry-run reports the migration and changes nothing", r_mi.returncode == 0 and "dry run" in r_mi.stdout
      and not (ih / ".rainbowomma").exists(), r_mi.stdout[-400:] + r_mi.stderr[-200:])

# ── built-in idle-stop (#44) and a theme missing for long (#45) ──
ib = load("browser-owner.py"); ib.SHARED = tmp / "idle-home"
ireg = {"alpha": {"name": "alpha", "label": "Alpha", "idleMinutes": 30, "state": str(tmp / "idle-alpha.json"), "lock": str(tmp / "idle-alpha.lock"),
                  "log": str(tmp / "idle.log"), "port": 9222},
        "bravo": {"name": "bravo", "label": "Bravo", "state": str(tmp / "idle-bravo.json"), "lock": str(tmp / "idle-bravo.lock"),
                  "log": str(tmp / "idle.log"), "port": 9223}}
Path(ireg["alpha"]["state"]).write_text(json.dumps({"lastStart": {"at": "2020-01-01T00:00:00"}}))
ib.view = lambda a, st=None, rows=None: {"status": "up", "roots": [1]}
ib.processes = lambda: []
stops, sig = [], {"v": (False, "S1")}
ib.do_idle_stop = lambda a, by: stops.append((a["name"], by)) or (0, {"status": "stopped"})
def _sig(a):
    if isinstance(sig["v"], Exception):
        raise sig["v"]
    return sig["v"]
ib.idle_signals = _sig
ib.AUTH_LEASES = lambda: {}
last_cmd = {}
_real_last_activity = ib.rainbow_presence.last_activity
ib.rainbow_presence.last_activity = lambda agent: last_cmd.get(agent)     # the agent's last command, as the guard/broker record it
def _idle40():
    s_ = json.loads(Path(ireg["alpha"]["state"]).read_text()); s_["idleSince"] = ago40; s_["idleSnap"] = "S1"
    Path(ireg["alpha"]["state"]).write_text(json.dumps(s_))
ago40 = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 40 * 60))
r1 = ib.auto_idle(ireg)                                                            # its tabs just changed (first look)
_idle40(); last_cmd["alpha"] = {"at": time.time() - 5 * 60, "via": "tool: mcp__alpha-browser__navigate_page"}; r_cmd = ib.auto_idle(ireg)
last_cmd.clear(); _idle40(); ib.AUTH_LEASES = lambda: {"accounts.example.com": {"holder": "alpha"}}; r_auth = ib.auto_idle(ireg)
ib.AUTH_LEASES = lambda: {}; sig["v"] = OSError("no answer"); r_unk = ib.auto_idle(ireg)
check("auto idle-stop (#44, #91): a tab change, a recent command from the agent, a sign-in lock on a site, or no answer — never a stop",
      r1[0]["idle"] == "active" and r1[0]["last"] == "a change in its tabs" and r_cmd[0]["idle"] == "quiet"
      and r_cmd[0]["last"] == "tool: mcp__alpha-browser__navigate_page" and r_auth[0]["idle"] == "busy" and "sign-in lock" in r_auth[0]["why"]
      and r_unk[0]["idle"] == "unknown" and not stops and [x["agent"] for x in r1] == ["alpha"], (r1, r_cmd, r_auth, r_unk))
_idle40(); sig["v"] = (True, "S1"); last_cmd["alpha"] = {"at": time.time() - 50 * 60, "via": "cdp: Runtime.evaluate"}
r_stop = ib.auto_idle(ireg)
idle_log = Path(ireg["alpha"]["log"]).read_text()
check("auto idle-stop (#91): a client that stays connected without sending anything doesn't keep it up — stopped through idle-stop",
      stops == [("alpha", "auto-idle")] and r_stop[0]["idle"] == "stopped", (stops, r_stop))
check("auto idle-stop (#91): before the stop, the log says which browser, for how long nobody worked in it and why; the receipt too",
      re.search(r"auto-idle: stopping — no command from alpha and no change in its tabs for 4\d min \(idleMinutes 30; last: a change in its tabs\); "
                r"no sign-in lock", idle_log) and idle_log.index("auto-idle: stopping") < idle_log.index("auto-idle: → stopped")
      and '"auto-idle"' in (SAFE_HOME / "logs" / "receipts.jsonl").read_text() and "no command from alpha" in r_stop[0]["why"], idle_log[-500:])
ib.rainbow_presence.last_activity = _real_last_activity
hb = load("browser-owner.py"); notes = []
hb.auto_idle = lambda reg, rows=None: []; hb.theme_saved = lambda a: ""; hb.profile_unsafe = lambda a: None
hb.view = lambda a, st=None, rows=None: {"roots": [1]}; hb.notify = lambda title, text: notes.append(text)
hb.chrome_version = lambda: None; hb.processes = lambda: []; hb.THEMES = tmp / "heal-themes"; hb.DOCK_APPS = tmp / "no-dock"
hreg = {"alpha": {"name": "alpha", "label": "Alpha", "color": "#E53935", "state": str(tmp / "heal-alpha.json"), "lock": str(tmp / "heal-alpha.lock"),
                  "log": str(tmp / "heal.log"), "profile": str(tmp / "heal-prof")}}
runs = [hb.heal(hreg)["agents"][0] for _ in range(9)]
hst = json.loads(Path(hreg["alpha"]["state"]).read_text())
check("heal (#45): a theme missing on an open browser is said once, then again after ~4 h (8 runs) with how long — and not every run after",
      len(notes) == 2 and runs[-1]["runs"] == 9 and hst["themePending"] is True and "Alpha" in notes[1], (notes, runs[-1]))

# ── logs (#46): changes only, stamped; rotation; one timeline ──
lgh = tmp / "logs-home"; os.environ["RAINBOW_HOME"] = str(lgh); lrr = load("rainbow_receipts.py")
outs = []
for k, res in enumerate([{"status": "healed", "agents": [{"agent": "alpha", "theme": "ok"}]}] * 3
                        + [{"status": "healed", "agents": [{"agent": "alpha", "theme": "missing-open", "since": "x", "runs": k}]} for k in range(2)]):
    b_ = io.StringIO()
    with contextlib.redirect_stdout(b_):
        lrr.quiet_print("heal", res, now=1_800_000_000 + k * 1800)
    outs.append(b_.getvalue())
b_ = io.StringIO()
with contextlib.redirect_stdout(b_):
    lrr.quiet_print("heal", {"status": "healed", "agents": [{"agent": "alpha", "theme": "missing-open", "since": "x", "runs": 9}]},
                    now=1_800_000_000 + 2 * 86400)
check("logs (#46): a scheduled job prints only when something changed (a counter ticking doesn't count), stamped with \"at\" — and once a day anyway",
      [bool(o) for o in outs] == [True, False, False, True, False] and json.loads(outs[0])["at"] and bool(b_.getvalue()), [bool(o) for o in outs])
(lgh / "logs").mkdir(parents=True, exist_ok=True)
(lgh / "logs" / "heal.out.log").write_text("x\n"); (lgh / "logs" / "receipts.jsonl").write_text("{}\n")
oldrot = lgh / "logs" / "heal.out.log.2020-W01"; oldrot.write_text("old\n"); os.utime(oldrot, (1_000_000_000, 1_000_000_000))
(lgh / "logs" / ".rotated-week").write_text("2000-W01")
lrr.rotate_logs(now=time.time())
check("logs (#46): weekly rotation — a log gets its week's name, one older than 4 weeks goes, receipts.jsonl stays whole",
      not (lgh / "logs" / "heal.out.log").exists() and list((lgh / "logs").glob("heal.out.log.*-W*")) and not oldrot.exists()
      and (lgh / "logs" / "receipts.jsonl").read_text() == "{}\n", sorted(x.name for x in (lgh / "logs").iterdir()))
(lgh / "logs" / "browser-owner.log").write_text("[2026-11-05 10:00:00] alpha: start\n[2026-11-05 12:00:00] alpha: stop\n")
(lgh / "logs" / "agent-office.log").write_text("[2026-11-05 11:00:00] pdf bravo x\n")
(lgh / "logs" / "heal.out.log").write_text('{"at": "2026-11-05T11:30:00+0200", "status": "healed"}\nno time here\n')
elsewhere = tmp / "agent-own.log"; elsewhere.write_text("[2026-11-05 10:30:00] charlie: start\n")
lreg = tmp / "logs-reg.json"; lreg.write_text(json.dumps({"agents": {"charlie": {"log": str(elsewhere)}}}))
r_lg = subprocess.run([sys.executable, "-I", str(HERE / "rainbowomma-doctor.py"), "logs", "--since", "2026-11-05"], capture_output=True, text=True,
                      env=dict(genv, RAINBOW_HOME=str(lgh), BROWSER_OWNER_REGISTRY=str(lreg)))
order = [ln.split("  ")[2] for ln in r_lg.stdout.splitlines() if ln[:4] == "2026"]
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
check("logs (#46): `rainbowomma-doctor logs` — every location (an agent's log elsewhere too) as one timeline, oldest first",
      order == ["alpha: start", "charlie: start", "pdf bravo x", '{"at": "2026-11-05T11:30:00+0200", "status": "healed"}', "alpha: stop"]
      and "1 lines without a time" in r_lg.stdout, r_lg.stdout + r_lg.stderr)

# ── sign-ins never land in the human's browser (#42) ──
human_open = ["open https://accounts.example.com/login", "open -a 'Google Chrome' https://x.example", "open -a Safari",
              "open -a Chromium", "open http://x.example/oauth?code=1", "bash -c 'open https://x.example'"]
ho = {c: as_agent(c, "alpha") for c in human_open}
ok_open = {c: as_agent(c, "alpha") for c in ["open .", "open README.md", "open -a TextEdit notes.txt", "browser-owner open alpha https://x.example"]}
check("guard (#42): an agent's `open <url>` / `open -a <a browser>` would land in the human's browser — refused, the way out named",
      all(v == 2 for v in ho.values()) and all(v == 0 for v in ok_open.values()), (ho, ok_open))
r_why = subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "open https://x.example"}}), capture_output=True,
                       text=True, env=dict(genv, RAINBOW_AGENT="alpha"))
check("guard (#42): …and the refusal says what to run instead", "browser-owner open alpha <url>" in r_why.stderr, r_why.stderr)
rp_ = json.loads(REG.read_text()); rp_["guardOpen"] = "report"; RPREG = tmp / "open-report.json"; RPREG.write_text(json.dumps(rp_))
check("guard (#42): guardOpen \"report\" lets it through for a rollout (a receipt only)",
      subprocess.run([sys.executable, "-I", guard], input=json.dumps({"tool_input": {"command": "open https://x.example"}}), capture_output=True,
                     text=True, env=dict(genv, RAINBOW_AGENT="alpha", BROWSER_OWNER_REGISTRY=str(RPREG))).returncode == 0)
check("guard (#42): an agent opens addresses only in its own browser", as_agent("browser-owner open bravo https://x.example", "alpha") == 2)
fo = FakeTabsCDP({"t0": ("https://docs.example/", 0.0, False)})
ob = load("browser-owner.py"); ob.SHARED = tmp / "open-home"; ob.healthy = lambda a, timeout=2.0: True; ob.auth_sites = lambda path=None: []
oa = {"name": "alpha", "port": fo.port, "label": "Alpha", "log": str(tmp / "open.log")}
fo.calls.clear()
c_o, r_o = ob.do_open(oa, "https://accounts.example.com/login", "alpha")
check("browser-owner open (#42): a new tab in the agent's own browser — with a person at the Mac, in the background and never activated (that raises the window over theirs)",
      c_o == 0 and r_o["status"] == "opened" and any(m == "Target.createTarget" and prm.get("url") == "https://accounts.example.com/login"
                                                      and prm.get("background") is True for m, prm, _ in fo.calls)
      and not any(m == "Target.activateTarget" for m, _, _ in fo.calls), (r_o, fo.calls))
bad_urls = [ob.do_open(oa, u, "alpha")[0] for u in ("javascript:alert(1)", "file:///etc/passwd", "chrome://settings", "", "https://")]
check("browser-owner open (#42): http(s) only — never javascript:, file: or chrome:", bad_urls == [2] * 5, bad_urls)
starts = []
ob.healthy = lambda a, timeout=2.0: bool(starts)
ob.do_start = lambda a, by: starts.append(by) or (2, {"status": "closed-by-person", "why": "the human closed it"})
c_c, r_c = ob.do_open(oa, "https://x.example", "alpha")
check("browser-owner open (#42): a browser that is down is started first, by the usual rules — one the human closed stays closed",
      starts == ["alpha"] and c_c == 2 and r_c["status"] == "closed-by-person", r_c)
ob.healthy = lambda a, timeout=2.0: True
ob.auth_sites = lambda path=None: ["accounts.example.com"]
aoo = load("auth-owner.py"); aoo.state_file = lambda: tmp / "open-auth.json"; ob._auth_owner = lambda: aoo
aoo.cmd_lease("bravo", "accounts.example.com", 10, 0)
c_a, r_a = ob.do_open(oa, "https://accounts.example.com/login", "alpha")
check("browser-owner open (#42): a sign-in site another agent holds (authSites) is refused; a free one is taken for this agent",
      c_a == 2 and r_a.get("holder") == "bravo" and (aoo.cmd_release("bravo", "accounts.example.com") or True)
      and ob.do_open(oa, "https://accounts.example.com/login", "alpha")[0] == 0 and aoo.holder("accounts.example.com") == "alpha", r_a)
lb = subprocess.run(["bash", str(HERE / "rainbowomma-browser"), "https://x.example"], capture_output=True, text=True,
                    env={k: v for k, v in genv.items() if k != "RAINBOW_AGENT"})
check("rainbowomma-browser (#42): without an agent name nothing opens — and it still exits 0, so webbrowser.open never falls back to the human's browser",
      lb.returncode == 0 and "no agent name" in lb.stderr, (lb.returncode, lb.stderr))

# ── a job's tabs close at its end — after asking the agent (#43) ──
fj = FakeTabsCDP({"home": ("https://docs.example/", 0.0, False)})
jb = load("browser-owner.py"); jshared = tmp / "job-home"
ja = {"name": "alpha", "port": fj.port}
with jb.cdp_for(ja) as c:
    rt.job_start(c, jshared, "alpha")
fj.pages.update({"a": ("https://shop.example/cart", 0.0, False), "b": ("https://x.example/", 0.0, True),
                 "c": ("https://pay.example/", 0.0, False, "home"), "d": ("https://y.example/", 0.0, False, "a")})
with jb.cdp_for(ja) as c:
    je_code, je = rt.job_end(c, jshared, "alpha", grace=60, now=1000.0)
asked = sorted(x["id"] for x in je["close"])
check("job-end (#43): the job's own tabs are put to the agent first — never one a client drives, never a pre-existing tab",
      je_code == 0 and je["status"] == "ask" and "home" not in asked and "b" not in asked and set(asked) >= {"a", "d"} and "job-keep alpha" in je["keep"], je)
rt.job_keep(jshared, "alpha", ["a"])
fj.calls.clear()
with jb.cdp_for(ja) as c:
    jc = rt.job_close(c, jshared, "alpha")
closed_ = sorted(jc["closed"])
check("job-close (#43): what the agent kept stays — with the tabs it opened — and the rest closes through CDP, no process signalled",
      "a" not in closed_ and "d" not in closed_ and closed_ == ["c"] and all(m in ("Target.getTargets", "Target.closeTarget") for m, _, _ in fj.calls), (jc, fj.calls))
fj2 = FakeTabsCDP({"only": ("https://docs.example/", 0.0, False)}); ja2 = {"name": "bravo", "port": fj2.port}
with jb.cdp_for(ja2) as c:
    rt.job_start(c, jshared, "bravo")
fj2.pages.clear(); fj2.pages["n1"] = ("https://new.example/", 0.0, False)
with jb.cdp_for(ja2) as c:
    _, je2 = rt.job_end(c, jshared, "bravo", now=1000.0)
check("job-end (#43): never the browser's last tab", je2["close"] == [], je2)
fj3 = FakeTabsCDP({"h": ("https://docs.example/", 0.0, False)}); ja3 = {"name": "charlie", "port": fj3.port}
with jb.cdp_for(ja3) as c:
    rt.job_start(c, jshared, "charlie")
fj3.pages["late"] = ("https://z.example/", 0.0, False)
with jb.cdp_for(ja3) as c:
    rt.job_end(c, jshared, "charlie", grace=60, now=1000.0)
    early = rt.job_close(c, jshared, "charlie", now=1030.0, only_expired=True)
    late_ = rt.job_close(c, jshared, "charlie", now=1061.0, only_expired=True)
check("job tabs (#43): with no answer, the scheduled sweep closes them only once their grace ran out",
      early["closed"] == [] and late_["closed"] == ["late"], (early, late_))
def two_jobs(who, second=(), used=False):
    """job one leaves B pending until 1060; job two starts at 1010 and ends at 1020 → (what it asks about, closed by its answer, closed at 1059, at 1061, open)"""
    f_ = FakeTabsCDP({"A": ("https://docs.example/", 0.0, False)})
    with jb.cdp_for({"name": who, "port": f_.port}) as c:
        rt.job_start(c, jshared, who, now=990.0); f_.pages["B"] = ("https://b.example/", 0.0, False)
        rt.job_end(c, jshared, who, grace=60, now=1000.0); rt.job_start(c, jshared, who, now=1010.0)
        f_.pages.update({i: ("https://%s.example/" % i.lower(), 0.0, False) for i in second}); f_.pages["B"] = ("https://b.example/", 0.0, used)
        ask_ = [x["id"] for x in rt.job_end(c, jshared, who, grace=60, now=1020.0)[1]["close"]]
        said_ = rt.job_close(c, jshared, who, now=1021.0)["closed"]; f_.pages["B"] = f_.pages["B"][:2] + (False,)
        return (ask_, said_, *[rt.job_close(c, jshared, who, now=n, only_expired=True)["closed"] for n in (1059.0, 1061.0)], sorted(f_.pages))
two_ = [two_jobs("alpha"), two_jobs("bravo", ["C"]), two_jobs("charlie", used=True)]
check("job tabs (#191): the end of a second job doesn't forget what the first one left: it closes at its own time, the second is asked only about its own; a tab in use again stays",
      two_ == [([], [], [], ["B"], ["A"]), (["C"], ["C"], [], ["B"], ["A"]), ([], [], [], [], ["A", "B"])], two_)

# a tab that is used again while the housekeeping runs stays: every closing path, and the reload, looks again right before
class LiveCDP:
    """page tabs whose state changes while somebody else looks: after(self, method, params) runs after each command. A tab reads
    as attached while any session is on it, the housekeeping's own included"""
    def __init__(self, tabs, after=None, rules=(), hot=()):
        self.tabs = {i: [u, False] for i, u in tabs.items()}; self.after, self.keep_rules, self.hot = after or (lambda *x: None), list(rules), hot
        self.mine, self.did, self.t, self.fail = {}, [], 0.0, None
        self.last_use = lambda: list(self.tabs)
    def __enter__(self): return self
    def __exit__(self, *x): pass
    def call(self, m, p=None, sid=None):
        p = p or {}; out = {}
        if (self.fail and self.fail(self, m)) or (m == "Target.closeTarget" and p["targetId"] not in self.tabs): raise OSError("no answer")
        if m == "Target.getTargets":
            out = {"targetInfos": [{"targetId": i, "type": "page", "url": u, "attached": att or i in self.mine.values()} for i, (u, att) in self.tabs.items()]}
        elif m == "Target.attachToTarget": self.mine["s" + p["targetId"]] = p["targetId"]; out = {"sessionId": "s" + p["targetId"]}
        elif m == "Target.detachFromTarget": self.mine.pop(p["sessionId"], None)
        elif m == "Performance.getMetrics":
            self.t += 1; out = {"metrics": [{"name": "Timestamp", "value": self.t}, {"name": "TaskDuration", "value": self.t * (0.9 if self.mine[sid] in self.hot else 0)}]}
        elif m == "Target.closeTarget": self.tabs.pop(p["targetId"]); self.did.append(("close", p["targetId"]))
        elif m == "Page.reload": self.did.append(("reload", self.mine[sid]))
        self.after(self, m, p); return out
U3 = {"A": "https://a.example/", "B": "https://b.example/", "C": "https://c.example/"}
def busy(c): c.tabs["C"][1] = True
def moves(c): c.tabs["C"][0] = "https://c.example/form"
def kept_now(c): c.keep_rules.append({"match": "c.example", "keep": 1, "why": "x"})
def taken(c): c.held = lambda: {"state": "needs-permission"}
def once_closed(change): return lambda c, m, p: change(c) if m == "Target.closeTarget" and "C" in c.tabs else None
def by_job(c, how="answer"):
    sh_ = tmp / "recheck-job"; rt.save_state(rt.jobs_path(sh_, "alpha"), {"start": 1.0, "before": ["A"], "pending": {i: {"closeAfter": 5.0, "url": U3[i]} for i in "BC"}})
    return rt.job_close(c, sh_, "alpha", now=9.0, only_expired=how == "time")["closed"]
def by_idle(c): by_job(LiveCDP({})) ; sh_ = tmp / "recheck-idle"; rt.save_state(rt.jobs_path(sh_, "alpha"), {"pending": {"B": {}, "C": {}}}); return rt.idle_close(c, sh_, "alpha")["closed"]
def by_tidy(c): return rt.tidy(c, tmp / "recheck-tidy", "alpha", max_tabs=1, apply=True)["closed"]
paths_ = {"the job's answer": by_job, "the job's time": lambda c: by_job(c, "time"), "idle-stop": by_idle}
again_ = {(w, ch.__name__): sorted(f(LiveCDP(U3, once_closed(ch)))) for w, f in paths_.items() for ch in (busy, moves, kept_now, taken)}
check("closing tabs: one that gets a client, another address or a keepTabs rule while the others close stays, and nothing closes once its person has the browser",
      all(v == ["B"] for v in again_.values()), again_)
# the tidy pass closes the least recently used first: C, then B
def b_busy(c): c.tabs["B"][1] = True
def b_moves(c): c.tabs["B"][0] = "https://b.example/form"
def b_front(c): c.tabs = {"B": c.tabs["B"], "A": c.tabs["A"]}
tidy_ = {ch.__name__: by_tidy(LiveCDP(U3, lambda c, m, p, ch=ch: ch(c) if m == "Target.closeTarget" and len(c.tabs) == 2 else None)) for ch in (b_busy, b_moves, b_front, taken)}
twin_ = LiveCDP({"A": "https://a.example/", "B": "https://a.example/"}); twin_.after = lambda c, m, p: c.tabs["A"].__setitem__(0, "https://z.example/") if m == "Target.getTargets" else None
tidy_["twin"] = rt.tidy(twin_, tmp / "recheck-tidy", "alpha", apply=True)["closed"]
check("the tidy pass: a tab that is used again, or comes to the front, while another closes stays; so does a duplicate whose twin went elsewhere",
      {k: v for k, v in tidy_.items() if k != "b_front"} == {"b_busy": ["C"], "b_moves": ["C"], "taken": ["C"], "twin": []} and "B" not in tidy_["b_front"], tidy_)
def by_sweep(change, reloaded, tabs=U3, apply=True, fail=None):
    """C is hot: change(c) happens during the measurement → (what was done to a tab, what the answer says about C, sessions left)"""
    sh_ = tmp / "recheck-sweep"; old_ = {"firstSeen": 0, "url": U3["C"], "urlSince": 0, "hotSince": 1.0, "reloaded": reloaded}; rt.save_state(rt.state_path(sh_, "alpha"), {"tabs": {"C": old_}})
    c = LiveCDP(tabs, hot=("C",)); c.fail = fail
    r_ = rt.sweep_agent({"name": "alpha"}, rt.config({}), apply, lambda a: {"status": "up"}, sh_, lambda a, timeout: c, now=1e6, sleep=lambda s: change(c))
    return c.did, [(x["action"], x["done"]) for x in r_["tabs"] if x["id"] == "C"], c.mine
def nothing(c): pass
def goes(c): c.tabs.pop("C")
sw_ = {(ch.__name__, re_): by_sweep(ch, re_) for ch in (nothing, busy, moves, kept_now, taken, goes) for re_ in (False, True)}
check("the CPU sweep: with nobody in it the hot tab is reloaded, and later closed; its own measurement isn't taken for a client",
      sw_[("nothing", False)] == ([("reload", "C")], [("reload", True)], {}) and sw_[("nothing", True)] == ([("close", "C")], [("close", True)], {}), sw_)
check("the CPU sweep: a tab that gets a client, another address, a keepTabs rule or its person during the measurement is neither closed nor reloaded",
      all(v == ([], [("skip-in-use", False)], {}) for k, v in sw_.items() if k[0] != "nothing"), sw_)
def alone(c): c.tabs.pop("A"); c.tabs.pop("B")
mute_ = []
def no_list(c, m): mute_.append(m); return m == "Target.getTargets" and mute_.count(m) > 1
one_, deaf_ = by_sweep(alone, True), by_sweep(nothing, True, fail=no_list)
deaf2_ = LiveCDP(U3); deaf2_.fail = lambda c, m: m == "Target.getTargets" and c.did
check("housekeeping: the tab that became the last one stays, and without an answer about a tab nothing closes",
      one_[0] == [] and one_[1] == [("skip-last-tab", False)] and deaf_[0] == [] and deaf_[1] == [("close", False)] and by_job(deaf2_) == ["B"] and by_job(LiveCDP({"B": U3["B"], "C": U3["C"]})) == ["B"], (one_, deaf_, deaf2_.did))
gone_on = LiveCDP(dict(U3, C="https://c.example/other")); t_ans = by_job(gone_on, "time"); t_left = rt.load_state(rt.jobs_path(tmp / "recheck-job", "alpha"))["pending"]
check("job tabs: when its time runs out, a tab that went to another address since the job ended is somebody's: it stays, and is off the list", t_ans == ["B"] and t_left == {}, (t_ans, t_left))
fin_ = LiveCDP(U3, rules=[{"match": "a.example", "keep": 1, "why": "stayUp"}]); fin_.tabs["B"][1] = fin_.tabs["C"][1] = True
check("finish: a client left behind by the session that ended still doesn't keep a tab, only keepTabs and stayUp do", rt.close_tabs(fin_, ["A", "B", "C"], attached_too=True) == ["B", "C"], fin_.did)
with jb.cdp_for({"name": "alpha", "port": fj3.port}) as c:
    jb.rainbow_hold.resume("alpha"); h0_ = c.held(); jb.rainbow_hold.hold("alpha", "needs-permission", "may I"); h1_ = c.held(); jb.rainbow_hold.resume("alpha")
check("housekeeping asks the agent's own hold, as it is at that moment", h0_ is None and h1_["state"] == "needs-permission", (h0_, h1_))
check("job tabs (#43): an agent ends and keeps only its own job's tabs", as_agent("browser-owner job-end bravo", "alpha") == 2
      and as_agent("browser-owner job-keep bravo x", "alpha") == 2)
with jb.cdp_for({"name": "x", "port": fj3.port}) as c:
    check("job-end (#43): without a job-start it says how to begin, and closes nothing", rt.job_end(c, jshared, "nobody")[0] == 2)

# ── tabs by task and conversation (#203) ──
class TaskCDP(LiveCDP):
    """a browser with a run id; open(tab, opener): a new tab"""
    def __init__(self, tabs=None, run="run-1", **kw):
        super().__init__(dict(tabs or {"home": "https://home.example/"}), **kw); self.run, self.openers, self.old = run, {}, False
    def open(self, *ids, opener=None):
        for i in ids:
            self.tabs = {i: [f"https://{i}.example/", False], **self.tabs}
            if opener: self.openers[i] = opener
    def call(self, m, p=None, sid=None):
        if m == "Target.getBrowserContexts":
            if self.run is None: raise OSError("no answer")
            return {} if self.old else {"browserContextIds": [], "defaultBrowserContextId": self.run}
        if m == "Target.createTarget":
            self.open("made"); return {"targetId": "made"}
        out = super().call(m, p, sid)
        for x in out.get("targetInfos", []): x.update(openerId=self.openers.get(x["targetId"]), browserContextId=self.run)
        return out
old_c = TaskCDP(); old_c.old = True
check("tasks (#203): the browser's run is read from Chrome, from an older one too; asking for it isn't the agent working",
      rt.browser_run(TaskCDP()) == rt.browser_run(old_c) == "run-1" and rt.browser_run(TaskCDP(run=None)) is None and not jb.rainbow_presence.counts_as_activity("Target.getBrowserContexts"))
tn_ = [0]
def tasks_home():
    tn_[0] += 1; return tmp / f"tasks-{tn_[0]}"
TK = rt.task_key
def t_start(c, h, task=None, now=100.0, **kw): return rt.job_start(c, h, "alpha", now=now, key=TK(task, None if task else kw.get("session")), **kw)
def t_end(c, h, task=None, now=200.0, session=None): return rt.job_end(c, h, "alpha", now=now, key=TK(task, None if task else session))[1]
def t_close(c, h, task=None, now=201.0, session=None, **kw): return rt.job_close(c, h, "alpha", now=now, key=TK(task, None if task else session), **kw)
ids_ = lambda r: sorted(x["id"] for x in r.get("close") or [])     # noqa: E731
def recs(h): return rt.load_state(rt.jobs_path(h, "alpha")).get("tasks") or {}

c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); c.open("a1"); t_start(c, h, "T2", now=110.0); c.open("b1")
e1 = t_end(c, h, "T1"); x1 = t_close(c, h, "T1", action=e1["action"]); e2 = t_end(c, h, "T2", now=210.0); x2 = t_close(c, h, "T2", now=211.0)
check("tasks (#203): two at once: each ends its own tabs; one either may have opened stays until the other ends",
      ids_(e1) == ["a1"] and e1["shared"] == ["b1"] and x1["closed"] == ["a1"] and ids_(e2) == ["b1"] and x2["closed"] == ["b1"] and set(c.tabs) == {"home"}, (e1, x1, e2, x2))
c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); t_start(c, h, "T2"); c.open("b1"); cl_ = rt.job_claim(c, h, "alpha", "b1", TK("T2"), now=120.0)
e1 = t_end(c, h, "T1"); e2 = t_end(c, h, "T2")
check("tasks (#203): a tab opened for a task by name is its own, for certain: another open task isn't asked about it, and doesn't hold it",
      cl_ and ids_(e1) == [] and ids_(e2) == ["b1"] and not e2.get("shared") and not rt.job_claim(c, h, "alpha", "b1", TK("T9"), now=120.0), (e1, e2))

c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); c.open("a1"); old_ = t_end(c, h, "T1")["action"]; t_start(c, h, "T1", now=210.0); c.open("a2"); new_ = t_end(c, h, "T1", now=220.0)
late_c = t_close(c, h, "T1", now=221.0, action=old_); late_k = rt.job_keep(h, "alpha", ["a2"], key=TK("T1"), action=old_); still_ = set(c.tabs)
good_ = t_close(c, h, "T1", now=222.0, action=new_["action"])
check("tasks (#203): an answer about an earlier action changes nothing and is counted; the right one closes",
      new_["action"] > old_ and late_c["status"] == late_k["status"] == "stale" and still_ == {"home", "a1", "a2"} and good_["closed"] == ["a2"]
      and recs(h)["task:T1"]["lateAnswers"] == 2, (old_, new_, late_c, late_k, good_, recs(h)))

c, h = TaskCDP(), tasks_home(); t_start(c, h, "P"); c.open("p1"); t_start(c, h, "S", now=110.0, parent="P"); c.open("s1"); es = t_end(c, h, "S"); ep = t_end(c, h, "P", now=210.0)
c2, h2 = TaskCDP(), tasks_home(); t_start(c2, h2, "P"); t_start(c2, h2, "S", now=110.0, parent="P"); c2.open("s1"); ep2 = t_end(c2, h2, "P"); es2 = t_end(c2, h2, "S", now=210.0)
check("tasks (#203): a sub-agent's tabs go to its parent at its end, with no question, and the parent is asked; a parent that ends first leaves them, and then the sub-agent is asked",
      es["status"] == "handed-over" and es["to"] == "P" and [x["id"] for x in es["tabs"]] == ["s1"] and ids_(ep) == ["p1", "s1"]
      and ids_(ep2) == [] and ep2["shared"] == ["s1"] and ids_(es2) == ["s1"] and t_start(c, h, "X", parent="X")["status"] == "refused", (es, ep, ep2, es2))

c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); c.open("a1"); t_end(c, h, "T1"); c.run = "run-2"
r1 = t_close(c, h, "T1"); r2 = t_close(c, h, now=9e3, only_expired=True)
c2, h2 = TaskCDP(), tasks_home(); t_start(c2, h2, "T1"); c2.run = "run-2"; c2.tabs = {"back": ["https://a1.example/", False], "home": ["https://home.example/", False]}; r3 = t_end(c2, h2, "T1")
c3, h3 = TaskCDP(), tasks_home(); t_start(c3, h3, "T1"); c3.open("a1"); t_end(c3, h3, "T1"); c3.run = None
r4 = t_close(c3, h3, "T1"); r5 = t_close(c3, h3, now=9e3, only_expired=True); r6 = rt.job_end(c3, h3, "alpha", now=210.0, key=TK("T1")); n_ = t_start(c3, h3, "T5")
check("tasks (#203): after a restart of the browser, or when its run can't be told, nothing closes for a task: what came back stays",
      not r1["closed"] and not r2["closed"] and set(c.tabs) == {"home", "a1"} and r3["status"] == "nothing" and ids_(r3) == [] and not recs(h2)
      and not r4["closed"] and not r5["closed"] and r6[0] == 1 and n_["status"] == "failed" and "a1" in c3.tabs, (r1, r2, r3, r4, r5, r6, n_))
c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); c.open("a1"); t_end(c, h, "T1"); disk_ = t_close(TaskCDP({"home": "x", "a1": "https://a1.example/"}), h, "T1")
check("tasks (#203): the record is on the disk: a new connection (the broker restarted) goes on from it", disk_["closed"] == ["a1"], disk_)
c, h = TaskCDP(), tasks_home(); t_start(c, h, "T1"); c.open("a1"); t_start(c, h, "T2", now=150.0); day_ = t_end(c, h, "T2", now=100.0 + rt.TASK_MAX_S); gone_ = t_end(c, h, "T1", now=101.0 + rt.TASK_MAX_S)
check("tasks (#203): a task nobody ended stops counting after a day; its tabs are left alone", day_["status"] == "nothing" and not day_.get("shared") and gone_["status"] == "refused" and "a1" in c.tabs, (day_, gone_))

def no_id(ts):
    c = TaskCDP(); h = tasks_home(); rt.job_start(c, h, "alpha", now=100.0); c.open("a1")
    return c, h, rt.job_end(c, h, "alpha", now=200.0)[1]
c, h, e0 = no_id(0); x0 = rt.job_close(c, h, "alpha", now=201.0)
check("tasks (#203): without an id everything is as before: one job, no run asked for", ids_(e0) == ["a1"] and x0["closed"] == ["a1"] and "--" not in e0["keep"] and not recs(h), (e0, x0))
c, h = TaskCDP(), tasks_home(); rt.job_start(c, h, "alpha", now=100.0); t_start(c, h, "T1", now=110.0); c.open("a1"); e1 = t_end(c, h, "T1")
by_t = t_close(c, h, now=9e3, only_expired=True); by_a = t_close(c, h, "T1", now=9e3)
check("tasks (#203): a tab that may be the job's without an id is asked about, and closes only by an answer, never by time",
      e1["close"][0].get("onlyIfYouSay") and not by_t["closed"] and by_a["closed"] == ["a1"], (e1, by_t, by_a))
c, h = TaskCDP(), tasks_home(); now_ = time.time(); rt.job_start(c, h, "alpha", now=now_); t_start(c, h, "T1", now=now_); c.open("a1", "a0"); t_end(c, h, "T1", now=now_); rt.job_keep(h, "alpha", ["a1"], key=TK("T1"))
t_start(c, h, "T0", now=now_ - 9); by_idle_ = rt.idle_close(c, h, "alpha"); rt.job_start(c, h, "alpha", now=now_); k_ = recs(h)
check("tasks (#203): a job without an id that begins keeps the tasks' records; what a task kept isn't closed for another", set(k_) == {"task:T0"} and by_idle_["closed"] == ["a0"] and "a1" in c.tabs, (k_, by_idle_))

# conversations: a task belongs to one; the conversation's end ends its tasks
c, h = TaskCDP(), tasks_home(); t_start(c, h, session="c1"); c.open("m1"); t_start(c, h, "T1", now=110.0, session="c1"); c.open("a1"); e1 = t_end(c, h, "T1")
c.open("m2"); t_start(c, h, "T2", now=210.0, session="c1"); rt.job_claim(c, h, "alpha", "m2", TK("T2"), now=211.0); es = t_end(c, h, now=220.0, session="c1")
check("tasks (#203): a task in a conversation is asked only about its own tabs; the conversation's end takes its tasks with it",
      ids_(e1) == ["a1"] and not e1.get("shared") and ids_(es) == ["a1", "m1", "m2"] and set(recs(h)) == {"session:c1"}, (e1, es, recs(h)))
c, h = TaskCDP(), tasks_home(); now_ = time.time(); t_start(c, h, session="c1", now=now_); c.open("m1"); t_start(c, h, "T7", now=now_, session="c2"); c.open("z1"); ot_ = (rt.others_open(c, h, "alpha", "c1"), rt.others_open(c, h, "alpha", "c2"))
t_end(c, h, now=now_ + 1, session="c1"); ot2_ = rt.others_open(c, h, "alpha", "c2")
check("tasks (#203): a conversation sees the other's open task, and not its own", ot_ == (True, True) and ot2_ is False, (ot_, ot2_))
fin2 = load("browser-owner.py"); fin2.SHARED = tasks_home(); fin2.view = lambda a, st=None, rows=None: {"status": "up"}; fin2.processes = lambda: []; fin2.tree_of = lambda a, rows: ([7], [7]); fin2.AUTH_LEASES = lambda: {}
fin2.log = lambda a, m: None; stop_ = []; fin2.terminate_tree = lambda tree, rows=None, grace=8.0: stop_.append(1) or []
c = TaskCDP(); fin2.cdp_for = lambda a, timeout=5.0: c; fa2 = dict(CHARLIE_A, name="alpha", state=str(tmp / "finish-two.json"), peers=["alpha"]); now_ = time.time()
rt.job_start(c, fin2.SHARED, "alpha", now=now_ - 9, key=TK(None, "c1")); c.open("m1"); rt.job_start(c, fin2.SHARED, "alpha", now=now_ - 5, key=TK(None, "c2")); c.open("z1")
fa_ = fin2.do_finish(fa2, "alpha", "c1")[1]; left_ = set(c.tabs); up_ = list(stop_); fb_ = fin2.do_finish(fa2, "alpha", "c2")[1]
check("finish (#203): a conversation's end closes its own tabs while another one works; the last one's end closes the browser",
      fa_["status"] == "kept" and fa_["closed"] == ["m1"] and left_ == {"home", "z1"} and not up_ and fb_["status"] == "stopped" and stop_ == [1], (fa_, left_, fb_))
c, h = TaskCDP(), tasks_home(); now_ = time.time(); rt.job_start(c, h, "alpha", now=now_, key=TK(None, "c1")); c.open("m1"); t_start(c, h, "T1", now=now_, session="c9"); c.open("a1"); idle_ = rt.idle_close(c, h, "alpha")
check("idle-stop (#203): a conversation's tabs close as before; what an open task has comes back with the browser", idle_["closed"] == ["m1"] and "a1" in c.tabs and set(recs(h)) == {"task:T1"}, (idle_, recs(h)))

# the agent sees every tab, one by one
c, h = TaskCDP(rules=[{"match": "home.example", "keep": 1, "why": "stayUp"}]), tasks_home(); now_ = time.time()
t_start(c, h, "T1", now=now_, session="c1"); c.open("a1"); rt.job_claim(c, h, "alpha", "a1", TK("T1")); c.open("a2", opener="a1"); t_start(c, h, "T2", now=now_); c.open("q1"); c.tabs["q1"][1] = True
was_ = json.dumps(rt.load_state(rt.jobs_path(h, "alpha"))); mt = rt.my_tabs(c, h, "alpha"); by_ = {x["id"]: x for x in mt["tabs"]}
check("my-tabs (#203): every tab with what it is, whose it is and whether it is in use; its opener is said only when certain, else unknown with who it may be; nothing changes",
      mt["count"] == 4 and [x["id"] for x in mt["tabs"]] == ["q1", "a2", "a1", "home"] and by_["a1"]["openedBy"] == by_["a2"]["openedBy"] == {"task": "T1", "conversation": "c1"}
      and by_["q1"]["openedBy"] == "unknown" and by_["q1"]["maybe"] == [{"task": "T1", "conversation": "c1"}, {"task": "T2"}] and by_["q1"]["inUse"]
      and by_["home"]["openedBy"] == "unknown" and "maybe" not in by_["home"] and by_["home"]["stays"] == "stayUp" and not by_["home"]["inUse"] and not c.did
      and json.dumps(rt.load_state(rt.jobs_path(h, "alpha"))) == was_ and "url" not in by_["a1"], mt)
t_end(c, h, "T1", now=now_ + 1); mt2 = {x["id"]: x for x in rt.my_tabs(c, h, "alpha", now=now_ + 2)["tabs"]}
check("my-tabs (#203): a tab about to close says in how many seconds", mt2["a1"].get("closing") == 59, mt2)
op_ = load("browser-owner.py"); op_.SHARED = tasks_home(); op_.healthy = lambda a, timeout=2.0: True; op_.auth_sites = lambda path=None: []; op_.log = lambda a, m: None; op_.window_minimized = lambda *a: False
op_.do_front = lambda a: (1, {}); c = TaskCDP(); op_.cdp_for = lambda a, timeout=5.0: c; rt.job_start(c, op_.SHARED, "alpha", key=TK("T1")); op_.rainbow_hold.resume("alpha")
o1_, o2_, o3_ = (op_.do_open({"name": "alpha", "label": "Alpha"}, "https://made.example/", "alpha", k)[1] for k in (TK("T1"), TK("T9"), None))
check("open --task (#203): the tab is recorded as that task's; an unknown task says it wasn't recorded; without an id nothing is added",
      o1_["recorded"] is True and o2_["recorded"] is False and "recorded" not in o3_ and recs(op_.SHARED)["task:T1"]["mine"] == ["made"], (o1_, o2_, o3_))
bad_ids = []
for v_ in ("-x", " x", "a\nb", "x" * 201):
    try: TK(v_); bad_ids.append(v_)
    except ValueError: pass
check("tasks (#203): an id is one line that can't be read as an option; an agent sees and ends only its own", not bad_ids and as_agent("browser-owner my-tabs bravo", "alpha") == 2
      and as_agent("browser-owner my-tabs alpha", "alpha") == 0 and as_agent("browser-owner job-end alpha --task T1", "alpha") == 0, bad_ids)
lk_ = tasks_home(); inside_, order_ = threading.Event(), []
def hold_lock():
    with rt.jobs_lock(lk_, "alpha"): inside_.set(); threading.Event().wait(0.3); order_.append("first")
th_ = threading.Thread(target=hold_lock); th_.start(); inside_.wait(5)
with rt.jobs_lock(lk_, "alpha"): order_.append("second")
th_.join()
check("tasks (#203): two conversations that end at the same moment write one after the other", order_ == ["first", "second"], order_)

# ── is the human here? one answer; when nobody is, the working agent's window comes forward (#35) ──
import rainbow_presence as rpz
pz = []
for idle, locked in ((5.0, False), (600.0, False), (None, None), (5.0, True)):
    rpz.IDLE, rpz.LOCKED = (lambda v=idle: v), (lambda v=locked: v)
    pz.append(rpz.presence()["present"])
rpz.IDLE = rpz.LOCKED = None
check("presence (#35): recent input → here; none for minutes, or a locked screen → away; can't tell → here (never steal focus on a guess)",
      pz == [True, False, True, False], pz)
rpz.IDLE = lambda: 900.0; rpz.LOCKED = lambda: False
rpz.PS = lambda: ["/Applications/RustDesk.app/Contents/MacOS/RustDesk --cm", "/usr/bin/ssh x"]
pz_remote = rpz.presence()
rpz.LOCKED = lambda: True; pz_locked = rpz.presence(); rpz.LOCKED = lambda: False
rpz.PS = lambda: ["/bin/bash -c echo rustdesk --cm", "grep screensharingd"]
pz_mention = rpz.presence()
rpz.PS = lambda: ["/Applications/RustDesk.app/Contents/MacOS/RustDesk --service"]
pz_service = rpz.presence()
rpz.PS = None; rpz.IDLE = lambda: 75.0; rpz.LOCKED = lambda: False
pz_75 = rpz.presence()
rpz.IDLE = rpz.LOCKED = None
check("presence: an open remote-desktop session (RustDesk's connection manager, Screen Sharing) is a person at the Mac, even idle; its background service alone is not; no input for over a minute is away",
      pz_remote["present"] and "rustdesk --cm" in pz_remote["why"] and not pz_service["present"] and not pz_75["present"], (pz_remote, pz_service, pz_75))
check("presence: only the program itself counts (RustDesk's own --cm, the screensharingd binary) — a command line that merely mentions them doesn't; a locked screen is away even while connected",
      not pz_mention["present"] and not pz_locked["present"], (pz_mention, pz_locked))
r_pz = subprocess.run(["bash", str(HERE / "browser-owner"), "presence"], capture_output=True, text=True, env=dict(genv, RAINBOW_TEST_IDLE_S="900"))
check("browser-owner presence (#35): the same answer for every tool, as JSON", json.loads(r_pz.stdout)["present"] is False, r_pz.stdout)
fp = FakeTabsCDP({"t0": ("https://docs.example/", 0.0, False)})
pb = load("browser-owner.py"); pb.healthy = lambda a, timeout=2.0: True; pb.auth_sites = lambda path=None: []
fronts = []; pb.do_front = lambda a: fronts.append(a["name"]) or (0, {"status": "front"})
pa = {"name": "alpha", "port": fp.port, "label": "Alpha", "log": str(tmp / "pz.log")}
pb.rainbow_presence.IDLE = lambda: 900.0
fp.calls.clear()
_, away_open = pb.do_open(pa, "https://x.example/", "alpha")
away_calls = [(m, prm) for m, prm, _ in fp.calls if m in ("Target.createTarget", "Target.activateTarget")]
pb.rainbow_presence.IDLE = lambda: 3.0
fp.calls.clear()
_, here_open = pb.do_open(pa, "https://x.example/", "alpha")
here_calls = [(m, prm) for m, prm, _ in fp.calls if m in ("Target.createTarget", "Target.activateTarget")]
check("browser-owner open (#35): nobody at the Mac → the agent's window comes to the front with that tab; someone typing → the tab opens in the background, nothing activated",
      away_open["front"] is True and here_open["front"] is False and fronts == ["alpha"]
      and [m for m, _ in away_calls] == ["Target.createTarget", "Target.activateTarget"] and "background" not in away_calls[0][1]
      and here_calls == [("Target.createTarget", {"url": "https://x.example/", "background": True})], (away_open, here_open, away_calls, here_calls))
# when an agent's window comes forward: never while a person is at the Mac; nobody there — the agent that just acted;
# a window a person minimized stays down 30 min (only `front`, after asking, brings it sooner)
pa_s = dict(pa, state=str(tmp / "front-rule.json"))
def opened_calls():
    return [(m, prm) for m, prm, _ in fp.calls if m in ("Target.createTarget", "Target.activateTarget")]
fronts.clear(); pb.rainbow_presence.IDLE = lambda: 3.0
fp.calls.clear(); _, o1 = pb.do_open(pa_s, "https://x.example/1", "alpha"); c1 = opened_calls()
fp.calls.clear(); _, o2 = pb.do_open(pa_s, "https://x.example/2", "alpha"); c2 = opened_calls()
check("browser-owner open, a person at the Mac: never forward — every open makes the tab in the background, nothing activated",
      not o1["front"] and not o2["front"] and fronts == []
      and c1 == [("Target.createTarget", {"url": "https://x.example/1", "background": True})]
      and c2 == [("Target.createTarget", {"url": "https://x.example/2", "background": True})], (o1, c1, o2, c2))
pb.rainbow_presence.IDLE = lambda: 900.0
real_min = pb.window_minimized; pb.window_minimized = lambda c, tid: True
fp.calls.clear(); _, o3 = pb.do_open(pa_s, "https://x.example/3", "alpha"); c3 = opened_calls()
st_h = pb.load(pa_s); st_h["minimizedSeenAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 31 * 60)); pb.save(pa_s, st_h)
fp.calls.clear(); _, o4 = pb.do_open(pa_s, "https://x.example/4", "alpha"); c4 = opened_calls()
pb.window_minimized = real_min
fp.calls.clear(); _, o5 = pb.do_open(pa_s, "https://x.example/5", "alpha"); c5 = opened_calls()
check("browser-owner open, nobody at the Mac: a window a person minimized stays down for 30 min (the answer says to ask before `front`); after that, and when not minimized, the acting agent comes forward",
      not o3["front"] and o3.get("minimized") and "front" in o3["why"] and c3 == [("Target.createTarget", {"url": "https://x.example/3", "background": True})]
      and o4["front"] and [m for m, _ in c4] == ["Target.createTarget", "Target.activateTarget"]
      and o5["front"] and "minimizedSeenAt" not in pb.load(pa_s) and fronts == ["alpha", "alpha"]
      and pb.load(pa_s)["workTab"] == o5["targetId"], (o3, c3, o4, c4, o5, fronts))
class WorkCDP:
    def __init__(self, ids):
        self.ids, self.active = ids, []
    def call(self, m, params=None, sid=None):
        if m == "Target.getTargets":
            return {"targetInfos": [{"targetId": i, "url": "https://x.example/", "type": "page"} for i in self.ids]}
        if m == "Target.activateTarget":
            self.active.append(params["targetId"])
        return {}
    def __enter__(self):
        return self
    def __exit__(self, *e):
        return False
wb = load("browser-owner.py"); wc = WorkCDP(["t1", "t2", "t3"]); wb.cdp_for = lambda a, timeout=5.0: wc
wa = {"name": "alpha", "state": str(tmp / "work-tab.json")}
wb.save(wa, {"workTab": "t2"}); w1 = wb.show_work_tab(wa)
wb.save(wa, {"workTab": "gone"}); w2 = wb.show_work_tab(wa)
check("front shows the tab the agent works in (the last one it opened), not the first tab; a tab it closed since is skipped",
      w1 == "t2" and wc.active == ["t2"] and w2 is None, (w1, w2, wc.active))
pb.rainbow_presence.IDLE = lambda: 1.0
sb = load("browser-owner.py"); fronts2, gave = [], []
sb.do_front = lambda a: fronts2.append(1) or (0, {"status": "front"})
sb.give_focus_back = lambda a, before, wait=4.0: gave.append(before) or "restored"
for k, v in {"view": lambda a, st=None, rows=None: {"status": "down", "roots": []}, "reconcile": lambda a, st, v: st,
             "profile_unsafe": lambda a: None, "quit_by_person": lambda a, st=None: False, "ensure_theme": lambda a, st: "kept",
             "paint": lambda a, themed=False: [], "launch": lambda a: (0, "ok"), "healthy": lambda a, timeout=2.0: True,
             "front_pid": lambda: 4242}.items():
    setattr(sb, k, v)
sa = {"name": "alpha", "label": "Alpha", "state": str(tmp / "pz-alpha.json"), "log": str(tmp / "pz.log"), "noTheme": True}
sb.rainbow_presence.IDLE = lambda: 900.0
_, st_away = sb.do_start(sa, "alpha")
sb.rainbow_presence.IDLE = lambda: 3.0
_, st_here = sb.do_start(sa, "alpha")
la = json.loads(Path(sa["state"]).read_text())["lastStart"]
check("browser-owner start (#35): away → the agent's window to the front; here → in the background, the human's focus given back",
      fronts2 == [1] and gave == [4242] and la["focus"] == "restored", (fronts2, gave, la))
sb.rainbow_presence.IDLE = lambda: 1.0

# ── doctor status: the running system on one screen (#57) ──
dsh = tmp / "status-home"; (dsh / "state").mkdir(parents=True); (dsh / "logs").mkdir()
(dsh / "state" / "office_temps.json").write_text(json.dumps([{"app": "word", "name": "ofc-pdf-1.docx", "pid": 1}]))
nowiso = time.strftime("%Y-%m-%dT%H:%M:%S%z")
(dsh / "logs" / "receipts.jsonl").write_text(json.dumps({"at": nowiso, "tool": "office-owner", "action": "pdf", "agent": "bravo",
                                                          "status": "blocked-by-dialog", "why": "Word shows a dialog"}) + "\n")
def free_cdp_ports(n, lo=9222, hi=9299):
    """CDP ports in the registry's range that nothing on this machine listens on — a host with real agent browsers on the
    fixture ports would otherwise see them answer (#83)"""
    out = []
    for p_ in range(hi, lo - 1, -1):
        with socket.socket() as so_:
            so_.settimeout(0.2)
            if so_.connect_ex(("127.0.0.1", p_)) != 0:
                out.append(p_)
        if len(out) == n:
            return out
    raise RuntimeError("no free CDP ports for the doctor status test")
sreg_ = json.loads(REG.read_text())
for (n_, row_), p_ in zip(sreg_["agents"].items(), free_cdp_ports(len(sreg_["agents"]))):
    row_["port"] = p_
STATUS_REG = tmp / "status-reg.json"; STATUS_REG.write_text(json.dumps(sreg_))
NO_PS = tmp / "no-ps.txt"; NO_PS.write_text("")       # never this Mac's processes or swap: a stray Chrome or a full swap here is not the test's
denv = dict(genv, RAINBOW_HOME=str(dsh), RAINBOW_TEST_IDLE_S="900", BROWSER_OWNER_REGISTRY=str(STATUS_REG),
            RAINBOW_TEST_PS=str(NO_PS), RAINBOW_TEST_SWAP="0,1000")
ds = subprocess.run([sys.executable, "-I", str(HERE / "rainbowomma-doctor.py"), "status", "--json"], capture_output=True, text=True, env=denv, timeout=120)
dj = json.loads(ds.stdout) if ds.stdout.strip() else {}
check("doctor status (#57): agents, presence, ports and Office on one screen; each problem comes with its fix; exit 1 for scripts",
      ds.returncode == 1 and {a["agent"] for a in dj.get("agents", [])} >= {"alpha", "bravo"} and dj["presence"].get("present") is False
      and len(dj["problems"]) == 2 and all(p_["fix"] for p_ in dj["problems"]) and dj["errors24h"] == 1, (ds.returncode, ds.stdout[-500:], ds.stderr[-300:]))
dt = subprocess.run([sys.executable, "-I", str(HERE / "rainbowomma-doctor.py"), "status"], capture_output=True, text=True, env=denv, timeout=120)
check("doctor status (#57): the same as text, problems last with what to run", all(w in dt.stdout for w in ("Agents", "Presence", "Office", "Needs attention", "→ office-owner sweep")), dt.stdout)
clean = tmp / "status-clean"; clean.mkdir()
dc = subprocess.run([sys.executable, "-I", str(HERE / "rainbowomma-doctor.py"), "status"], capture_output=True, text=True,
                    env=dict(genv, RAINBOW_HOME=str(clean), BROWSER_OWNER_REGISTRY=str(STATUS_REG),
                             RAINBOW_TEST_PS=str(NO_PS), RAINBOW_TEST_SWAP="0,1000"), timeout=120)
check("doctor status (#57): nothing wrong → says so, exit 0", dc.returncode == 0 and "Nothing needs attention." in dc.stdout, dc.stdout)
bst = subprocess.run([sys.executable, "-I", str(HERE / "browser-owner.py"), "status", "alpha"], capture_output=True, text=True, env=denv, timeout=60)
bsj = json.loads(bst.stdout) if bst.stdout.strip() else {}
check("browser-owner status AGENT: says where its log is and its idleMinutes (the clock heal goes by)",
      bst.returncode == 0 and bsj.get("log", "").endswith(".log") and "idleMinutes" in bsj, bst.stdout[-300:])

# ── rainbow-panel: the control window's server (no window, no browser — the server's functions and its gate) ──
panel = load("rainbow-panel.py")
class _Hd(dict):
    def get(self, k, d=None): return dict.get(self, k, d)
class _PFake:
    server = type("S", (), {"server_port": 8790})()
def _gate(host, key):
    f = _PFake(); f.headers = _Hd({"Host": host, "X-Panel-Key": key}); return panel.H._ok(f)
check("panel: an /api call needs the launch key AND the panel's own Host (no web page can drive it)",
      _gate("127.0.0.1:8790", panel.KEY) and not _gate("127.0.0.1:8790", "x") and not _gate("evil.example:8790", panel.KEY)
      and not _gate("localhost:8790", panel.KEY))
PREG_P = tmp / "panel-reg.json"; PREG_P.write_text(REG.read_text())
panel.bo.REGISTRY = PREG_P
panel.bo.processes = lambda: []
panel.bo.healthy = lambda a, timeout=2.0: False
before_p = PREG_P.read_text()
check("panel: a color must be #RRGGBB, a name may not be empty, the human's row is not edited — nothing written",
      not panel.set_style("alpha", color="red")["ok"] and not panel.set_style("alpha", label="  ")["ok"]
      and not panel.set_style("human", color="#123456")["ok"] and PREG_P.read_text() == before_p)
check("panel: a bad agent name (or human) is refused before anything is written",
      not panel.add_agent("Bad Name!", "x", "#123456")["ok"] and not panel.add_agent("human", "x", "#123456")["ok"]
      and not panel.add_agent("delta", "x", "pink")["ok"] and PREG_P.read_text() == before_p)
r_add = panel.add_agent("delta", "Delta", "#123456")
reg_p = panel.bo.registry(PREG_P)
check("panel: a new agent gets the next free port and a profile of its own, and the registry still loads",
      r_add["ok"] and reg_p["delta"]["port"] == 9225 and reg_p["delta"]["profile"].endswith("delta-profile") and len(reg_p) == 4, (r_add, list(reg_p)))
after_add = PREG_P.read_text()
check("panel: the same name twice is refused, the file left as it was", not panel.add_agent("delta", "x", "#123456")["ok"] and PREG_P.read_text() == after_add)
check("panel: a label browser-owner refuses (a quote) is refused through its validation — the file untouched, no check file left",
      not panel.set_style("delta", label='De"lta')["ok"] and PREG_P.read_text() == after_add
      and not list(tmp.glob(".panel-reg.panel-check.json")))
check("panel: color and name saved for an agent", panel.set_style("delta", color="#654321", label="D")["ok"]
      and panel.bo.registry(PREG_P)["delta"]["color"] == "#654321" and panel.bo.registry(PREG_P)["delta"]["label"] == "D")
st_p = panel.state()
check("panel: the state lists every agent with its status, the human's row, and the next free port",
      [a["agent"] for a in st_p["agents"]] == ["alpha", "bravo", "charlie", "delta"] and st_p["nextPort"] == 9226
      and st_p["human"]["running"] is False and all(a["status"] == "down" for a in st_p["agents"]), st_p)
_hj = panel.bo.SHARED / "human.json"; _hj_had = _hj.read_text() if _hj.exists() else None
_hj.parent.mkdir(parents=True, exist_ok=True); _hj.write_text('{"label": "Dana", "color": "#00ACC1"}')
h_ok = panel.human(); _hj.write_text('{"color": "bad"}'); h_bad = panel.human()
_hj.unlink() if _hj_had is None else _hj.write_text(_hj_had)
check("panel: the human's name and color come from their local human.json (as the Dock group's); a bad color → the default",
      h_ok == {"label": "Dana", "color": "#00ACC1"} and h_bad["color"] == panel.HUMAN_COLOR and h_bad["label"], (h_ok, h_bad))
_PCH = panel.CHROME_EXE; _per_p = str(panel.bo.PERSONAL[0])
check("panel: the human's Chrome = the Chrome itself on the personal profile (or none) — never a helper, an agent's or a headless one",
      panel.human_running([(1, 0, f"{_PCH} --user-data-dir={_per_p}")]) and panel.human_running([(1, 0, _PCH)])
      and not panel.human_running([(1, 0, f"{_PCH} --type=renderer"), (2, 0, f"{_PCH} --user-data-dir=/x --remote-debugging-port=9222"),
                                   (3, 0, f"{_PCH} --headless=new"), (4, 0, f"{_PCH} --user-data-dir=/tmp/other")]))
ran_p = []
_prun = panel.subprocess.run
panel.subprocess.run = lambda *a, **k: ran_p.append(a) or (_ for _ in ()).throw(AssertionError("must not run"))
check("panel: an unknown action or a made-up name runs nothing", not panel.act("delete", "alpha")["ok"]
      and not panel.act("open", "../x")["ok"] and not panel.act("open", "Alpha;ls")["ok"] and not ran_p)
panel.subprocess.run = _prun
fake_desk = tmp / "fake-desk.sh"
fake_desk.write_text('[ "$2" = alpha ] && { echo "opened $2"; exit 0; }; echo "nope $2" >&2; exit 1\n')
panel.DESK = fake_desk
r_ok, r_no = panel.act("open", "alpha"), panel.act("close", "bravo")
check("panel: open/close go through desk-browser — its exit code is the answer, its last line the message (stderr on a failure)",
      r_ok == {"ok": True, "line": "opened alpha"} and r_no == {"ok": False, "line": "nope bravo"}, (r_ok, r_no))
html_p = (HERE / "rainbow-panel.html").read_text(encoding="utf-8")
used_p = set(re.findall(r"tr\('([a-z_]+)'", html_p))
os.environ["RAINBOW_LANG"] = "en"; pg_en = panel.page().decode()
os.environ["RAINBOW_LANG"] = "he"; pg_he = panel.page().decode()
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
_tx = panel.texts()
_whole = {k for k in used_p if not k.endswith("_")}; _pre = used_p - _whole   # tr('pg_' + name) — a prefix, its keys built at run time
check("panel: every word the window shows is in the catalog, in both languages; the page carries the language and direction",
      used_p and set(_tx) == {"en", "he"} and _whole <= set(_tx["en"]) and set(_tx["en"]) == set(_tx["he"])
      and all(any(k.startswith(p_) for k in _tx["en"]) for p_ in _pre) and '<html lang="en" dir="ltr">' in pg_en and '<html lang="he" dir="rtl">' in pg_he
      and "__LANG__" not in pg_en and "/*RAINBOW_TEXT*/" not in pg_en and not re.search("[\u0590-\u05FF]", html_p),
      sorted(_whole - set(_tx.get("en", {}))))
# ── rainbowomma-report: nothing leaves the Mac before the privacy scan and the template check ──
rp = load("rainbowomma-report.py")
privacy_samples = ["https://claude.ai/" + "code/session_example", "Claude-" + "Session: reference",
                   "https://chatgpt.com/" + "c/synthetic", "/devtools/browser/" + "x" * 24,
                   "Bearer " + "x" * 20, "https://test-box." + "local/", "person" + "@anthropic.com"]
check("report: refuse session references, browser tokens, auth headers, hosts and non-bot mail",
      all(rp.scan(sample, terms=[], deny=[]) for sample in privacy_samples))
NOREG = tmp / "empty-test-registry.json"
NOREG.write_text('{"agents": {}}')
rp.REGISTRY = NOREG
leaky = "\n".join(["mail me: someone@example.org", "see /Users/someone/bin/browsers.json", "ssh 192.168.1.20", "tailnet " + ".".join(("100", "101", "2", "3")),
                   "host box." + "tail" + "1234.ts.net", "key s" + "k-abcdefghijklmnop", "call +1 555 010 1234"])
kinds = [k for _, _, k in rp.scan(leaky, terms=[], deny=[])]
check("report: e-mail, home path, private and Tailscale addresses, a ts.net name, a key and a phone number are each found",
      kinds == ["e-mail address", "home path", "private IP address", "Tailscale address", "Tailscale name", "API key or token", "phone number"], kinds)
clean_txt = "by noreply@anthropic.com · ~/bin/browser-owner · /Users/you/bin · 127.0.0.1:9222 · alpha's browser · v0.2.0 · pid 4242"
check("report: placeholders, a noreply address, loopback, ports and versions are not findings", rp.scan(clean_txt, terms=[], deny=[]) == [],
      rp.scan(clean_txt, terms=[], deny=[]))
rreg = tmp / "report-reg.json"; rreg.write_text(json.dumps({"agents": {"alpha": {"label": "Alpha"}, "zelda": {"label": "Zed Agent"}}}))
rp.REGISTRY = rreg
terms_r = rp.local_terms()
check("report: this Mac's agent names and labels are findings — the placeholders are not",
      "zelda" in terms_r and "Zed Agent" in terms_r and "alpha" not in terms_r and "Alpha" not in terms_r
      and [k for _, _, k in rp.scan("zelda's browser hung", deny=[])] == ["a name from this Mac"], terms_r)
rp.REGISTRY = NOREG
dfile = tmp / "report-deny.txt"; dfile.write_text("# my own words\nacme corp\n\\bcase-\\d{4}\\b\n[unclosed\n")
dn = rp.deny_patterns(dfile)
check("report: report-deny.txt — expressions, case-insensitive, comments skipped, a broken expression matched literally",
      len(dn) == 3 and [n for _, n, _ in rp.scan("ACME Corp\nok\ncase-1234\nx [unclosed y", terms=[], deny=dn)] == [1, 3, 4])
hits_r = rp.scan("token s" + "k-abcdefghijklmnop", terms=[], deny=[])
check("report: a finding names the kind and the line — never the text it found", hits_r == [("body", 1, "API key or token")], hits_r)
tpl_dir = HERE.parent / ".github" / "ISSUE_TEMPLATE"
tpl_ok = all(re.findall(r"^\*\*(.+?)\*\*\s*$", (tpl_dir / f).read_text(encoding="utf-8"), re.M) == rp.TEMPLATES[k]["headings"]
             and re.search(r"^labels: " + re.escape(rp.TEMPLATES[k]["label"]) + "$", (tpl_dir / f).read_text(encoding="utf-8"), re.M)
             for k, f in (("bug", "bug_report.md"), ("feature", "feature_request.md")))
check("report: its headings and labels are the repository's issue templates'", tpl_ok)
good_body = "**The problem on a shared Mac**\nx\n\n**What you'd like RainbowOMMA to do**\ny\n\n**Agent framework, if it's about one**\nz\n"
check("report: a body without the template's headings (or out of order) is refused",
      rp.template_gaps("feature", good_body) == [] and rp.template_gaps("feature", "just text") == rp.TEMPLATES["feature"]["headings"]
      and rp.template_gaps("feature", good_body.replace("**The problem on a shared Mac**\nx\n\n", "") + "**The problem on a shared Mac**\n")
      == ["What you'd like RainbowOMMA to do", "Agent framework, if it's about one"])
gb = tmp / "good-body.md"; gb.write_text(good_body); bb = tmp / "bad-body.md"; bb.write_text(good_body + "\nfrom /Users/someone\n")
fake_gh_dir = tmp / "fake-gh"; fake_gh_dir.mkdir(); (fake_gh_dir / "gh").write_text(f"#!/bin/sh\necho \"$@\" >> {tmp / 'gh-calls.txt'}\ncat > {tmp / 'gh-body.txt'}\necho https://github.com/x/y/issues/1\n")
(fake_gh_dir / "gh").chmod(0o755)
renv = dict(os.environ, PATH=f"{fake_gh_dir}:{os.environ['PATH']}", RAINBOW_HOME=str(tmp / "report-home"), BROWSER_OWNER_REGISTRY=str(NOREG),
            USER="nobodyhere", LOGNAME="nobodyhere")
rr_ = lambda *a: subprocess.run(["bash", str(HERE / "rainbowomma-report"), *a], capture_output=True, text=True, env=renv)
missing_env = dict(renv, BROWSER_OWNER_REGISTRY=str(tmp / "synthetic-private-file"))
bad_registry = subprocess.run(["bash", str(HERE / "rainbowomma-report"), "feature", "--title", "Colors",
                               "--body-file", str(gb)], capture_output=True, text=True, env=missing_env)
check("report: missing explicit registry fails before publication without exposing the file path",
      bad_registry.returncode == 1 and json.loads(bad_registry.stdout)["status"] == "failed"
      and "synthetic-private-file" not in bad_registry.stdout + bad_registry.stderr and not (tmp / "gh-calls.txt").exists())
r_bad = rr_("feature", "--title", "Colors for agents", "--body-file", str(bb))
r_tl = rr_("feature", "--title", "mail someone@example.org", "--body-file", str(gb))
r_dry = rr_("feature", "--title", "Colors for agents", "--body-file", str(gb), "--dry-run")
calls_before = (tmp / "gh-calls.txt").exists()
r_send = rr_("feature", "--title", "Colors for agents", "--body-file", str(gb))
gh_calls = (tmp / "gh-calls.txt").read_text() if (tmp / "gh-calls.txt").exists() else ""
check("report: a finding in the body or the title → refused (exit 2) and gh is never run; a dry run shows the command only",
      r_bad.returncode == 2 and json.loads(r_bad.stdout)["findings"] == ["body:10: home path"] and r_tl.returncode == 2
      and r_dry.returncode == 0 and json.loads(r_dry.stdout)["status"] == "would-send" and str(gb) not in r_dry.stdout and not calls_before, (r_bad.stdout, r_tl.stdout, r_dry.stdout))
check("report: a clean report goes to gh issue create on the repository, with the template's label",
      r_send.returncode == 0 and json.loads(r_send.stdout)["status"] == "sent"
      and gh_calls.strip() == "issue create -R aviv27-dev/RainbowOMMA --title Colors for agents --body-file - --label enhancement"
      and (tmp / "gh-body.txt").read_text() == good_body, (r_send.stdout, gh_calls))

# ── --help: one shape for every tool, and it never acts (#58) ──
rh = load("rainbow_help.py")
tools_ = sorted(f.name for f in HERE.iterdir() if f.is_file() and os.access(f, os.X_OK) and f.suffix not in (".js", ".html"))
check("help: every tool in bin/ has an entry in the help catalog, and every entry is a tool",
      all(rh.key(n) for n in tools_) and set(rh.H) <= {rh.key(n) for n in tools_}, [n for n in tools_ if not rh.key(n)])
def help_shape(k, lg):
    ls = rh.text(k, lg).split("\n"); h = rh.H[k]; w = lambda m: i18n.M[m].get(lg) or i18n.M[m]["en"]   # noqa: E731
    i = ls.index(w("help.exits"))
    docs = [d.split(" ")[0] for d in h["more"].split(", ")]
    keys = [f"help.{k}", *(m for _c, m, _e in h["commands"]), *(m for _c, m in h["exits"])]
    return (ls[0] == f"{k} — {w('help.' + k)}" and ls[2] == w("help.commands")
            and sum(1 for x in ls if x.startswith("      " + w("help.eg") + " ")) == len(h["commands"]) >= 1
            and all(re.fullmatch(r"  [0-9]  \S.*", x) for x in ls[i + 1:i + 1 + len(h["exits"])]) and len(h["exits"]) >= 1
            and ls[-1].startswith(w("help.more") + " ") and all((ROOT_DIR / d).is_file() for d in docs)
            and all(i18n.M[m].get("he") and i18n.M[m].get("en") for m in keys))
check("help: each entry has the shape — what it is for, the commands with an example each, exit codes, where to read more "
      "(in English and Hebrew; the docs it points to exist)", all(help_shape(k, lg) for k in rh.H for lg in ("en", "he")),
      [k for k in rh.H if not all(help_shape(k, lg) for lg in ("en", "he"))])
stub_dir = tmp / "help-stubs"; stub_dir.mkdir(); stub_log = tmp / "help-stub-calls.txt"
for c in ("open", "osascript", "pkill", "killall", "pgrep", "ps", "xcrun", "gh", "curl", "lsof"):
    (stub_dir / c).write_text(f"#!/bin/sh\necho {c} \"$@\" >> {stub_log}\n"); (stub_dir / c).chmod(0o755)
hhome = tmp / "help-home"; hhome.mkdir(); hrh = tmp / "help-rainbow-home"   # macOS's python caches bytecode under HOME/Library — not ours
bad_help = []
for n in tools_:
    for flag, lg in (("-h", "en"), ("--help", "en"), ("-h", "he"), ("--help", "he")):
        henv = dict(os.environ, PATH=f"{stub_dir}:/usr/bin:/bin", HOME=str(hhome), RAINBOW_HOME=str(hrh),
                    RAINBOW_AGENT="alpha", RAINBOW_LANG=lg, BROWSER_OWNER_REGISTRY=str(NOREG))
        try:
            r = subprocess.run([str(HERE / n), flag], capture_output=True, text=True, env=henv, stdin=subprocess.DEVNULL, timeout=20)
            if r.returncode != 0 or r.stdout.rstrip("\n") != rh.text(n, lg):
                bad_help.append((n, flag, lg, r.returncode, r.stdout[:80], r.stderr[:120]))
        except subprocess.TimeoutExpired:
            bad_help.append((n, flag, lg, "timeout"))
check("help: -h and --help on every tool print its catalog entry and exit 0, in English and Hebrew", not bad_help, bad_help[:4])
check("help: --help never acts — no browser, AppleScript, kill or network call, and nothing written to $RAINBOW_HOME",
      not stub_log.exists() and not hrh.exists() and not (hhome / ".rainbowomma").exists(),
      (stub_log.read_text() if stub_log.exists() else "", list(hrh.rglob("*"))[:5] if hrh.exists() else []))
r_sub = subprocess.run([str(HERE / "port-owner"), "lease", "--help"], capture_output=True, text=True, env=dict(os.environ, RAINBOW_HOME=str(hhome / "x")))
check("help: a command's own --help is still argparse's (port-owner lease --help)", r_sub.returncode == 0 and "usage: port-owner lease" in r_sub.stdout,
      r_sub.stdout[:120])

# ── every refusal and failure says what happened and what to do next (#59) ──
nx = load("rainbow_next.py")
f_exc = nx.fill({"status": "failed", "why": "TypeError: 'NoneType' object is not subscriptable"}, "port-owner")
f_empty = nx.fill({"status": "refused"}, "proc-owner")
f_own = nx.fill({"status": "refused", "why": "x", "next": "do this"}, "port-owner")
f_ok = {"status": "leased", "port": 41000}
check("next: an exception in a JSON answer reads as an unexpected error in that tool (the exception kept), with a way on",
      f_exc["status"] == "failed" and "port-owner" in f_exc["why"] and "TypeError" in f_exc["why"]
      and f_exc["why"] != "TypeError: 'NoneType' object is not subscriptable" and "rainbowomma-report bug" in f_exc["next"], f_exc)
check("next: an empty why is filled in; an answer's own next is kept; a good answer is left exactly as it was",
      f_empty["why"] and f_empty["next"] and f_own["next"] == "do this" and f_own["why"] == "x"
      and nx.fill(f_ok, "port-owner") is f_ok and nx.fill({"agents": []}, "browser-owner") == {"agents": []}, (f_empty, f_own))
os.environ["RAINBOW_LANG"] = "en"
f_port = nx.fill({"status": "refused", "why": "not your range", "agent": "bravo"}, "port-owner")
f_hung = nx.fill({"status": "hung", "why": "not answering", "agent": "alpha"}, "browser-owner")
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
check("next: a tool's own advice where it has one (port-owner → its own list), the agent's name filled in; hung → recover",
      f_port["next"].startswith("port-owner list bravo") and f_hung["next"] == "browser-owner recover alpha --by alpha", (f_port, f_hung))
check("next: the words are in the catalog, in English and Hebrew", all(k in i18n.M and i18n.M[k].get("he") for k in
      [*nx.GENERIC.values(), *nx.OWN.values(), "nx.no_why", "nx.unexpected", "nx.report"]))
m_unknown = mcp([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}}], "--agent", "alpha")
check("next: the MCP server's own refusals and failures say what to do next too", '"next"' in json.dumps(m_unknown, ensure_ascii=False), m_unknown)
seen = [json.loads(x) for x in NEXT_AUDIT.read_text(encoding="utf-8").splitlines()] if NEXT_AUDIT.exists() else []
bad_seen = [r for r in seen if not str(r.get("why") or "").strip() or not str(r.get("next") or "").strip()]
check("next: every refusal and failure an owner printed in this suite (what an agent reads) has a why and a next",
      len(seen) >= 20 and {"browser-owner", "port-owner", "proc-owner", "office-owner", "screen-owner"} <= {r["tool"] for r in seen} and not bad_seen, (len(seen), sorted({r["tool"] for r in seen}), bad_seen[:3]))

# ── what changed, after an upgrade (#60) ──
chg = load("../install/changes.py")
CL = """# Changelog

## [Unreleased]

### Added
- not released yet

## [0.4.0] — 2026-12-01

The summary paragraph.

### Added
- `alpha-tool`: does a thing, and here is a very long first line that goes on and on past the width a terminal shows comfortably
  and a second line that is not shown.
- `bravo-tool`: another.

### Action needed
- Run `install.sh --with-heal` again: the heal job now passes `--scheduled`.
  Without it the job keeps the old log format.

## [0.3.1] — 2026-11-07

### Fixed
- a fix in 0.3.1.

## [0.3.0] — 2026-11-01

### Changed
- a change in 0.3.0.

[0.4.0]: https://example.com/v0.4.0
"""
rep = chg.report("0.3.0", "v0.4.0", CL)
rl = rep.splitlines()
check("what changed: every release after the old one up to the new one — headings and the first line of each entry, shortened",
      rl[0] == i18n.t("ch.since", old="0.3.0", new="0.4.0") and "  [0.4.0] — 2026-12-01" in rl and "  [0.3.1] — 2026-11-07" in rl
      and "a change in 0.3.0." not in rep and "not released yet" not in rep and "second line" not in rep and "summary paragraph" not in rep
      and any(x.startswith("      · `alpha-tool`") and x.endswith("…") and len(x) <= 8 + chg.WIDTH for x in rl) and "https://example.com" not in rep, rep)
check("what changed: an Action needed entry is printed in full at the end, with its release",
      rl[rl.index(i18n.t("ch.action")) + 1] == "  · Run `install.sh --with-heal` again: the heal job now passes `--scheduled`. Without it the job keeps the old log format. (0.4.0)"
      and "    Action needed" not in rl, rep)
check("what changed: nothing for a first install, a reinstall, a downgrade or a version it can't read",
      chg.report("", "0.4.0", CL) == chg.report("0.4.0", "0.4.0", CL) == chg.report("0.4.0", "0.3.1", CL) == chg.report("unknown", "0.4.0", CL) == "")
dvh = tmp / "doctor-version-home"; dvh.mkdir()
def doc_version(home):
    r = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True, env=dict(denv, RAINBOW_HOME=str(home), RAINBOW_LANG="en"))
    return r.returncode, next((c for c in json.loads(r.stdout)["checks"] if c["check"] == "installed version"), None)
rc_none, dv_none = doc_version(dvh)
(dvh / "installed-version").write_text(json.dumps({"version": "0.3.1", "source": "homebrew", "bin": "/x", "at": "2026-11-07T08:00:00Z"}))
rc_v, dv = doc_version(dvh)
check("doctor shows the installed version (and where it came from); none recorded is optional, never a failure",
      dv and dv["ok"] and dv["detail"].startswith("0.3.1 (homebrew") and dv_none and not dv_none["ok"] and not dv_none["needed"]
      and dv_none["fix"] and rc_none == rc_v, (dv, dv_none, rc_none, rc_v))

# ── Hermes works in the agent's own browser; no browser MCP or Chrome outside RainbowOMMA (#78, #79) ──
os.environ["RAINBOW_LANG"] = "en"
rdh = load("rainbowomma-doctor.py")
hreg = {"alpha": {"port": 9222, "hermesConfig": "cfg-alpha"}, "bravo": {"port": 9223, "hermesConfig": "cfg-bravo"},
        "charlie": {"port": 9224, "hermesConfig": "cfg-charlie"}, "delta": {"port": 9225}}
hcfg = {
    "cfg-alpha": "model: x\nbrowser:\n  cdp_url: http://127.0.0.1:9222   # alpha\nmcp_servers:\n  playwright:\n    command: npx\n"
                 "    args: [\"@playwright/mcp@latest\", \"--cdp-endpoint\", \"http://127.0.0.1:9222\"]\n  files:\n    command: files-mcp\n",
    "cfg-bravo": "browser:\n  headless: false\nmcp_servers:\n  web:\n    command: npx\n    args:\n      - \"@playwright/mcp@latest\"\n",
    "cfg-charlie": "browser:\n  cdp_url: 'http://localhost:9222'\nmcp_servers:\n  dt:\n    command: npx\n    args: [chrome-devtools-mcp, --browserUrl, http://127.0.0.1:9223]\n",
}
hf = rdh.hermes_findings(hreg, read=lambda path: hcfg.get(path, ""))
by_ = lambda a: [x for x in hf if x["agent"] == a]   # noqa: E731
check("hermes (#78): cdp_url on the agent's own port and a browser MCP attached to it → fine; an agent without hermesConfig isn't checked",
      [x["ok"] for x in by_("alpha")] == [True] and not by_("delta"), hf)
check("hermes (#78, #79): no cdp_url → what to add (its own port, start the browser first); a Playwright MCP without --cdp-endpoint → its mcp-config",
      len(by_("bravo")) == 2 and not any(x["ok"] for x in by_("bravo")) and "cdp_url: http://127.0.0.1:9223" in by_("bravo")[0]["fix"]
      and "browser-owner start bravo --by bravo" in by_("bravo")[0]["fix"] and "credential vault" in by_("bravo")[0]["what"]
      and by_("bravo")[1]["fix"].endswith("browser-owner mcp-config bravo --tool playwright") and "web" in by_("bravo")[1]["what"], by_("bravo"))
check("hermes (#78, #79): cdp_url or a browser MCP on another agent's port is named as that agent's",
      [x["what"] for x in by_("charlie")] == ["browser.cdp_url points at alpha's browser (port 9222)", "MCP server dt drives bravo's browser"]
      and by_("charlie")[1]["fix"].endswith("--tool devtools"), by_("charlie"))
check("hermes (#78): a hermesConfig that can't be read says so",
      [x["ok"] for x in rdh.hermes_findings({"alpha": {"port": 9222, "hermesConfig": "nope"}}, read=lambda p: "")] == [False])
pers = str(bo.PERSONAL[0])
srows = [(10, 1, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
         (11, 1, f"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --user-data-dir={pers} --flag-switches-begin"),
         (12, 1, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --remote-debugging-port=9222 --user-data-dir=/agents/alpha-profile"),
         (40, 1, "python3 -m hermes gateway --profile bravo"),
         (50, 40, "node /tmp/npx/node_modules/@playwright/mcp/cli.js"),
         (60, 50, "/u/Library/Caches/ms-playwright/chromium-1/chrome-mac/Chromium.app/Contents/MacOS/Chromium --user-data-dir=/u/Library/Caches/ms-playwright-mcp/mcp-chrome-1 --remote-debugging-pipe"),
         (61, 60, "/u/Library/Caches/ms-playwright/chromium-1/chrome-mac/Chromium.app/Contents/MacOS/Chromium Helper --type=renderer"),
         (70, 1, "/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing --user-data-dir=/tmp/some-test-run")]
sreg = {"alpha": {"dir_re": re.compile(r"(?:^|\s)--user-data-dir=/agents/alpha-profile(?:\s|$)")}, "bravo": {"dir_re": re.compile(r"--user-data-dir=/agents/bravo-profile")}}
sb = rdh.stray_browsers(srows, sreg, {60: ("bravo", "ancestor"), 70: ("human", "none")})
check("doctor status (#79): a Chrome that is neither the human's nor an agent's is listed, with who started it and through which MCP",
      [(x["pid"], x["agent"], x["via"]) for x in sb] == [(60, "bravo", "Playwright MCP"), (70, None, None)], sb)
sp = [rdh.stray_problem(x) for x in sb]
check("doctor status (#79): the fix for an agent's stray browser is its own mcp-config; for an unknown one, who started it",
      "browser-owner mcp-config bravo --tool playwright" in sp[0]["fix"] and "started by bravo through Playwright MCP" in sp[0]["what"]
      and sp[1]["fix"].startswith("proc-owner whose 70"), sp)
hreg_file = tmp / "hermes-registry.json"; hcfg_file = tmp / "hermes-config.yaml"; hcfg_file.write_text(hcfg["cfg-bravo"])
hraw = json.loads(Path(REG).read_text()); first_ = next(iter(hraw["agents"])); hraw["agents"][first_]["hermesConfig"] = str(hcfg_file)
hreg_file.write_text(json.dumps(hraw))
rh_ = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True,
                     env=dict(os.environ, BROWSER_OWNER_REGISTRY=str(hreg_file), RAINBOW_LANG="en"))
hck = [c for c in json.loads(rh_.stdout)["checks"] if c["check"].startswith("Hermes (")]
check("doctor (#78): an agent whose row names its Hermes config is checked, and a missing cdp_url fails doctor with the fix",
      rh_.returncode == 1 and hck and not hck[0]["ok"] and hck[0]["needed"] and f"cdp_url: http://127.0.0.1:{hraw['agents'][first_]['port']}" in hck[0]["fix"], hck)
ah = tmp / "hermes-adapter-home"; ah.mkdir()
ra_ = subprocess.run(["bash", str(HERE.parent / "install.sh"), "--adapter", "hermes"], capture_output=True, text=True,
                     env=dict(os.environ, HOME=str(ah), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(ah / ".rainbowomma")))
bcdp = ah / ".rainbowomma" / "adapters" / "hermes" / "browser-cdp.bravo.yaml"
check("install --adapter hermes (#78): browser.cdp_url written per agent with its own port",
      ra_.returncode == 0 and bcdp.exists() and "cdp_url: http://127.0.0.1:9223" in bcdp.read_text() and "browser-cdp.<agent>.yaml for alpha, bravo, charlie" in ra_.stdout,
      ra_.stdout[-500:] + ra_.stderr[-300:])
ah2 = tmp / "hermes-pipe-home"; (ah2 / "bin").mkdir(parents=True)
(ah2 / "bin" / "browsers.json").write_text(json.dumps({"agents": {"delta": {"label": "Delta", "port": 9230, "profile": str(ah2 / "p-delta"), "color": "#123456", "cdp": "pipe"}}}))
ra2 = subprocess.run(["bash", str(HERE.parent / "install.sh"), "--bin", str(ah2 / "bin"), "--adapter", "hermes"], capture_output=True, text=True,
                     env=dict(os.environ, HOME=str(ah2), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_HOME=str(ah2 / ".rainbowomma")))
dcdp = ah2 / ".rainbowomma" / "adapters" / "hermes" / "browser-cdp.delta.yaml"
dtok = ah2 / ".rainbowomma" / "cdp" / "delta" / "token"
check("install --adapter hermes, a pipe-mode agent: browser.cdp_url is the broker's WebSocket with the agent's token (made 0600), not a plain port",
      ra2.returncode == 0 and dcdp.exists() and dtok.exists() and (dtok.stat().st_mode & 0o077) == 0
      and f"cdp_url: ws://127.0.0.1:9230/devtools/browser/{dtok.read_text().strip()}" in dcdp.read_text(), ra2.stdout[-400:] + ra2.stderr[-400:])
dmod = load("rainbowomma-doctor.py"); dmod.TOKEN = lambda agent: "tok"
preg_ = {"delta": {"port": 9230, "cdp": "pipe", "hermesConfig": "/x/config.yaml"}}
fd_http = dmod.hermes_findings(preg_, read=lambda p_: "browser:\n  cdp_url: http://127.0.0.1:9230\n")
fd_ws = dmod.hermes_findings(preg_, read=lambda p_: "browser:\n  cdp_url: ws://127.0.0.1:9230/devtools/browser/tok\n")
check("doctor: a pipe-mode agent whose Hermes points at the plain port is named, with the fix; the broker's WebSocket is fine",
      fd_http and not fd_http[0]["ok"] and "pipe" in fd_http[0]["what"] and fd_ws and fd_ws[0]["ok"], (fd_http, fd_ws))
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own

# ── a tidy agent browser: restoreTabs, the tidy pass on start and before idle-stop (#76) ──
pg = lambda i, u, att=False: {"id": i, "url": u, "title": "x", "attached": att, "opener": None}   # noqa: E731
tp = rt.tidy_plan([pg("now", "https://a.example/1"), pg("dup", "https://a.example/1"), pg("blank", "about:blank"),
                   pg("ntp", "chrome://newtab/"), pg("drv", "https://a.example/1", att=True), pg("b", "https://b.example/"),
                   pg("c", "https://c.example/"), pg("d", "https://d.example/"), pg("old", "https://e.example/")], max_tabs=3)
check("tidy (#76): an exact duplicate (the most recently used kept), blank and new-tab pages, then the least recently used past maxTabs",
      [(x["id"], x["reason"]) for x in tp] == [("dup", "duplicate"), ("blank", "blank"), ("ntp", "blank"), ("old", "over-cap"), ("d", "over-cap"), ("c", "over-cap")]
      and "drv" not in [x["id"] for x in tp] and "now" not in [x["id"] for x in tp], tp)
check("tidy (#76): never a tab a client is attached to, never the most recently used, never the last tab",
      rt.tidy_plan([pg("x", "about:blank")]) == [] and rt.tidy_plan([pg("x", "https://a.example/"), pg("y", "https://a.example/", att=True)]) == []
      and [x["id"] for x in rt.tidy_plan([pg(f"t{i}", f"https://s{i}.example/", att=True) for i in range(12)], max_tabs=2)] == [], tp)
ft = FakeTabsCDP({"t1": ("https://docs.example/a", 0.0, False), "t2": ("https://docs.example/a", 0.0, False),
                  "t3": ("about:blank", 0.0, False), "t4": ("https://app.example/", 0.0, True)})
tshared = tmp / "tidy-home"; ta = {"name": "alpha", "port": ft.port}
with jb.cdp_for(ta) as c:
    td_dry = rt.tidy(c, tshared, "alpha", apply=False)
dry_calls = [m for m, _, _ in ft.calls if m == "Target.closeTarget"]
with jb.cdp_for(ta) as c:
    td_app = rt.tidy(c, tshared, "alpha", apply=True)
check("tidy (#76): tabSweep's dry run only says what it would close; apply closes it through CDP",
      td_dry["status"] == "would-tidy" and not dry_calls and {x["reason"] for x in td_dry["close"]} == {"duplicate", "blank"}
      and td_app["status"] == "tidied" and sorted(td_app["closed"]) == ["t2", "t3"] and set(ft.pages) == {"t1", "t4"}, (td_dry, td_app))
def tidy_used(recent, cdp=None, cap=2):
    """Chrome's own list is in no order; /json/list says `recent` → (closed, what the answer says about the order)"""
    f_ = FakeTabsCDP({"old": ("https://a.example/", 0.0, False), "blank": ("about:blank", 0.0, False), "mid": ("https://b.example/", 0.0, False), "now": ("https://a.example/", 0.0, False),
                      "x": ("https://x.example/", 0.0, False)}); f_.recent = recent; a_ = {"name": "alpha", "port": f_.port}
    with jb.cdp_for(a_) as c:
        if cdp: cdp(c)
        r_ = rt.tidy(c, tmp / "tidy-used", "alpha", max_tabs=cap, apply=True); return sorted(r_["closed"]), r_.get("lastUse")
def no_answer(c):
    def bad(): raise OSError("down")
    c.last_use = bad
us_ = [tidy_used(["now", "mid", "x", "old", "blank"]), tidy_used(["old", "x", "mid", "blank", "now"]), tidy_used(["blank", "now", "mid", "x", "old"], cap=9),
       tidy_used(["now", "mid"]), tidy_used(["now"], no_answer), tidy_used(["now"], lambda c: setattr(c, "last_use", None))]
check("tidy: the tab used last, and the last used copy of two, stay, by Chrome's own word for it; when Chrome doesn't say, only blank tabs close",
      us_ == [(["blank", "old", "x"], None), (["blank", "mid", "now"], None), (["old"], None)] + [(["blank"], "unknown")] * 3, us_)
slow_ = LiveCDP({"now": "https://a.example/", "d1": "https://a.example/", "d2": "https://a.example/", "b": "https://b.example/"}); gone_ = set(); slow_call = slow_.call
def closing_slowly(m, p=None, sid=None):
    if m == "Target.closeTarget": gone_.add(p["targetId"]); return {}
    return slow_call(m, p, sid)
slow_.call = closing_slowly; slow_.last_use = lambda: [i for i in slow_.tabs if i not in gone_]
slow_r = rt.tidy(slow_, tmp / "tidy-used", "alpha", apply=True)["closed"]
check("tidy: a tab Chrome is still closing doesn't stop the rest of the pass", slow_r == ["d1", "d2"], slow_r)
pipe_c = type("C", (), {"__init__": lambda self, *a, **k: None}); cdp_was, jb.Cdp = jb.Cdp, pipe_c
pipe_o = [hasattr(jb.cdp_for({"name": "alpha", "port": 1, **x}), "last_use") for x in ({}, {"cdp": "pipe"})]; jb.Cdp = cdp_was
check("tidy: on a port the order of use is asked from Chrome; over the pipe nothing says it", pipe_o == [True, False], pipe_o)
fi_ = FakeTabsCDP({"home": ("https://docs.example/", 0.0, False)}); ia = {"name": "bravo", "port": fi_.port}
with jb.cdp_for(ia) as c:
    rt.job_start(c, tshared, "bravo")
fi_.pages.update({"j1": ("https://shop.example/cart", 0.0, False), "j2": ("https://pay.example/", 0.0, False)})
with jb.cdp_for(ia) as c:
    ic = rt.idle_close(c, tshared, "bravo")
jst = rt.load_state(rt.jobs_path(tshared, "bravo"))
check("idle-stop (#76): the tabs the job opened close first, without asking (the agent is idle), and their addresses are kept",
      sorted(ic["closed"]) == ["j1", "j2"] and set(fi_.pages) == {"home"} and jst["lastJobUrls"] == ["https://pay.example/", "https://shop.example/cart"]
      and not jst.get("start"), (ic, jst))
fr = FakeTabsCDP({"r0": ("https://docs.example/", 0.0, False), "r1": ("https://shop.example/cart", 0.0, False), "r2": ("https://pay.example/", 0.0, False)})
with jb.cdp_for({"name": "bravo", "port": fr.port}) as c:
    rs = rt.tidy(c, tshared, "bravo", apply=True)
check("restoreTabs lastJob (#76): a relaunch that restores the last session drops what the finished job left, once",
      sorted(rs["closed"]) == ["r1", "r2"] and {x["reason"] for x in rs["close"]} == {"job"}
      and "lastJobUrls" not in rt.load_state(rt.jobs_path(tshared, "bravo")), rs)
rreg = tmp / "restore-reg.json"
def reg_with(**extra):
    raw_ = json.loads(Path(REG).read_text()); n_ = next(iter(raw_["agents"])); raw_["agents"][n_].update(extra)
    rreg.write_text(json.dumps(raw_)); return n_, jb.registry(rreg)
n0, r_def = reg_with()
_, r_none = reg_with(restoreTabs="lastJob", maxTabs=5)
_, r_stay = reg_with(stayUp="https://portal.example/home")
bad_ = []
for kw in ({"restoreTabs": "some"}, {"maxTabs": 0}, {"maxTabs": "many"}):
    try:
        reg_with(**kw); bad_.append(kw)
    except ValueError:
        pass
check("restoreTabs (#76): none by default — a browser that closes with every session opens fresh; lastJob brings the last session back (the default for stayUp); a bad value or maxTabs is refused",
      r_def[n0]["restoreTabs"] == "none" and r_def[n0]["maxTabs"] == 8 and "--restore-last-session" not in jb.chrome_args(r_def[n0])
      and "--restore-last-session" in jb.chrome_args(r_none[n0]) and r_none[n0]["maxTabs"] == 5 and r_stay[n0]["restoreTabs"] == "lastJob"
      and not bad_, bad_)

# ── the agents in the Dock: doctor shows whether the named group is built (#77) ──
dk = tmp / "Dock-Apps" / "RainbowOMMA"
def doc_dock(apps):
    if apps:
        dk.mkdir(parents=True, exist_ok=True)
        for n_ in apps:
            (dk / f"{n_}.app").mkdir(exist_ok=True)
    r_ = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True,
                        env=dict(os.environ, BROWSER_OWNER_REGISTRY=str(REG), RAINBOW_LANG="en", RAINBOW_DOCK_APPS=str(dk)))
    return next((c for c in json.loads(r_.stdout)["checks"] if c["check"].startswith("the agents' group in the Dock")), None)
dk_none, dk_two = doc_dock([]), doc_dock(["1 · אלפא — agent browser", "2 · בראבו — agent browser"])
dk_all = doc_dock(["3 · צ׳רלי — agent browser"])
check("doctor (#77): the agents' named Dock group — missing is optional, with the way to build it; built, it counts the applets, and names an agent without one (as heal does)",
      dk_none and not dk_none["ok"] and not dk_none["needed"] and "make-dock-tray.sh" in dk_none["fix"] and "docs/DOCK.md" in dk_none["fix"]
      and dk_two and not dk_two["ok"] and dk_two["detail"].startswith("2 applets for") and "צ׳רלי" in dk_two["detail"]
      and dk_all and (dk_all["ok"] or sys.platform == "darwin") and dk_all["detail"].startswith("3 applets for"), (dk_none, dk_two, dk_all))
check("docs (#77): the Dock options are written down with what each needs measured, and the fallback in use",
      all(x in (HERE.parent / "docs" / "DOCK.md").read_text() for x in ("Chrome Safe Storage", "--password-store=basic", "APFS clone", "Gatekeeper",
                                                                        "NSDockTile", "--window-name", "make-dock-tray.sh")))

# ── the Dock's "Agents" applet: running agent windows by name, the chosen one to the front (#77) ──
wb = load("browser-owner.py"); wb.REGISTRY = REG; wb.processes = lambda: []
wb.view = lambda x, rows=None, **k: {"status": "up" if x["name"] in ("alpha", "charlie") else "down"}
wbuf = io.StringIO()
with contextlib.redirect_stdout(wbuf):
    w_rc = wb.main(["windows"])
wj = json.loads(wbuf.getvalue().strip().splitlines()[-1])
check("browser-owner windows (#77): the agent browsers running now, each with its label, color and window name",
      w_rc == 0 and [x["agent"] for x in wj["windows"]] == ["alpha", "charlie"]
      and wj["windows"][0]["window"] == f"{reg['alpha']['label']}-CDP" and wj["windows"][0]["color"] == reg["alpha"]["color"], wj)
pk = tmp / "pick-bin"; pk.mkdir()
for f_ in ("desk-browser.sh", "rainbow_i18n.py"):
    shutil.copy(HERE / f_, pk / f_)
pk_log = tmp / "pick-calls.txt"
(pk / "browser-owner").write_text(f"""#!/bin/sh
echo "$@" >> {pk_log}
case "$1" in
  windows) echo '{{"windows": [{{"agent": "alpha", "label": "Alpha \\\\"A\\\\"", "color": "#7E57C2", "window": "x"}}, {{"agent": "charlie", "label": "Charlie", "color": "#F4511E", "window": "y"}}]}}' ;;
  names) echo "alpha charlie" ;;
  start) echo '{{"status": "already-up"}}' ;;
  front) echo '{{"status": "front"}}' ;;
  status) echo '{{"label": "Charlie"}}' ;;
esac
""")
(pk / "browser-owner").chmod(0o755)
pk_stub = tmp / "pick-stub"; pk_stub.mkdir()
(pk_stub / "osascript").write_text(f"#!/bin/sh\nprintf '%s\\n' \"$2\" > {tmp / 'pick-script.txt'}\necho \"${{PICK_ANSWER:-Charlie}}\"\n")
(pk_stub / "osascript").chmod(0o755)
penv = dict(os.environ, PATH=f"{pk_stub}:{os.environ['PATH']}", RAINBOW_LANG="en")
r_pk = subprocess.run(["bash", str(pk / "desk-browser.sh"), "pick"], capture_output=True, text=True, env=penv)
calls_pk = pk_log.read_text().split("\n") if pk_log.exists() else []
pscript = (tmp / "pick-script.txt").read_text() if (tmp / "pick-script.txt").exists() else ""
check("desk-browser pick (#77): the running agent windows are offered by name (quotes kept safe); the chosen one comes to the front",
      r_pk.returncode == 0 and "start charlie --by human" in calls_pk and "front charlie --by human" in calls_pk
      and 'choose from list {"Alpha \\"A\\"", "Charlie"}' in pscript and "Charlie" in r_pk.stdout, (r_pk.stdout, r_pk.stderr, calls_pk, pscript))
pk_log.unlink(missing_ok=True)
r_pc = subprocess.run(["bash", str(pk / "desk-browser.sh"), "pick"], capture_output=True, text=True, env=dict(penv, PICK_ANSWER="false"))
check("desk-browser pick (#77): cancelling the list does nothing", r_pc.returncode == 0 and not any(c.startswith(("start", "front")) for c in pk_log.read_text().split("\n")),
      r_pc.stdout)

# ── agent browsers on the latest Chrome: versions, a set time (off by default), one button for all ──
ub = load("browser-owner.py"); ub.SHARED = tmp / "update-home"; ub.UPDATE_STATE = ub.SHARED / "state" / "browser-update.json"
check("update: versions compare as numbers, and only an older running browser is behind",
      ub.update_pending("141.0.7390.122", "142.0.7444.60") and not ub.update_pending("142.0.7444.60", "142.0.7444.60")
      and not ub.update_pending("142.0.7444.60", "141.9.1.1") and not ub.update_pending(None, "142.0.1.1") and ub.version_key("x.1") == ())
check("update: no set time unless browsers.json says so — off by default; daily or a weekday at HH:MM; a bad value is off",
      ub.update_schedule({"agents": {}}) is None and ub.update_schedule({"browserUpdate": {"day": "Sunday", "time": "04:30"}}) == ("sun", (4, 30))
      and ub.update_schedule({"browserUpdate": {"day": "daily", "time": "4:05"}}) == ("daily", (4, 5))
      and ub.update_schedule({"browserUpdate": {"day": "someday", "time": "04:00"}}) is None
      and ub.update_schedule({"browserUpdate": {"day": "mon", "time": "25:00"}}) is None)
sun_0500 = time.strptime("2026-11-22 05:00", "%Y-%m-%d %H:%M"); sun_0300 = time.strptime("2026-11-22 03:00", "%Y-%m-%d %H:%M")
mon_0500 = time.strptime("2026-11-23 05:00", "%Y-%m-%d %H:%M")
check("update: the window is open from the set time to midnight on the set day only",
      ub.update_due(("sun", (4, 0)), sun_0500) == "2026-11-22" and ub.update_due(("sun", (4, 0)), sun_0300) is None
      and ub.update_due(("sun", (4, 0)), mon_0500) is None and ub.update_due(("daily", (4, 0)), mon_0500) == "2026-11-23" and ub.update_due(None, sun_0500) is None)
ureg = {n: dict(a, peers=["alpha", "bravo", "charlie"]) for n, a in bo.registry(REG).items() if not a.get("managedBy")}
ver_run, ver_disk = {"alpha": "141.0.1.1", "charlie": "142.0.2.2"}, "142.0.2.2"
calls_u = []
ub.processes = lambda: []; ub.tree_of = lambda a, rows: ([1], {1, 2}); ub.terminate_tree = lambda tree, rows=None, grace=8.0: calls_u.append(("stop", sorted(tree))) or []
ub.healthy = lambda a, timeout=2.0: True; ub.tree_of = lambda a, rows: ([1], {1, 2})
ub.running_version = lambda a, timeout=2.0: ver_run.get(a["name"])
ub.installed_version = lambda a: ver_disk
def _ustart(a, by):
    calls_u.append(("start", a["name"], by)); ver_run[a["name"]] = ver_disk; return 0, {"status": "started"}
ub.do_start = _ustart; ub.reconcile = lambda a, st, v: st; ub.foreign_roots = lambda a, rows: []; ub.profile_users = lambda a, rows: []
v_a = ub.view(ureg["alpha"]); v_c = ub.view(ureg["charlie"])
check("update: status shows the running and the installed Chrome, and whether a restart is waiting",
      v_a["version"] == "141.0.1.1" and v_a["installedVersion"] == "142.0.2.2" and v_a["updatePending"] and not v_c["updatePending"], (v_a, v_c))
c_peer = ub.do_update(ureg["alpha"], "charlie")
c_ok = ub.do_update(ureg["charlie"], "charlie")
c_up = ub.do_update(ureg["alpha"], "alpha")
check("update: restarts a browser that is behind — stop, then start on the installed Chrome; never another agent's; up to date → nothing",
      c_peer[0] == 2 and c_ok[1]["status"] == "up-to-date" and c_up[1] == {"status": "updated", "from": "141.0.1.1", "to": "142.0.2.2"}
      and calls_u == [("stop", [1, 2]), ("start", "alpha", "alpha")] and ub.load(ureg["alpha"])["lastStop"]["update"] is True, (c_peer, c_up, calls_u))
ver_run.update({"alpha": "141.0.1.1", "charlie": "141.0.1.1"}); calls_u.clear()
ub._auth_holders = lambda: set()
ub.idle_signals = lambda a: (True, "snap-" + a["name"])        # a client stays connected to both — that alone is not use
ucmd = {}
_real_la = ub.rainbow_presence.last_activity
ub.rainbow_presence.last_activity = lambda agent: ucmd.get(agent)
off_run = ub.auto_update(ureg, now=sun_0500, schedule=None)       # browsers.json has no browserUpdate: off
first = ub.auto_update(ureg, now=sun_0500, schedule=("sun", (4, 0)))   # first look: their tabs just "changed"
quiet_ago = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 30 * 60))
for n_ in ("alpha", "charlie"):
    st_ = ub.load(ureg[n_]); st_["idleSince"] = quiet_ago; ub.save(ureg[n_], st_)
ucmd["charlie"] = {"at": time.time() - 120, "via": "cdp: Page.navigate"}                 # charlie's agent is working
second = ub.auto_update(ureg, now=sun_0500, schedule=("sun", (4, 0)))
check("update at the set time: off by default; at the time, a browser its agent is working in waits, a quiet one restarts — "
      "a connection held open without commands is not work", off_run == [] and {x["agent"]: x["update"] for x in first} == {"alpha": "waiting", "charlie": "waiting"}
      and {x["agent"]: x["update"] for x in second} == {"alpha": "updated", "charlie": "waiting"}
      and ("start", "alpha", "alpha") in calls_u and ("start", "charlie", "charlie") not in calls_u, (first, second))
ucmd.clear()
third = ub.auto_update(ureg, now=sun_0500, schedule=("sun", (4, 0)))
fourth = ub.auto_update(ureg, now=sun_0500, schedule=("sun", (4, 0)))
check("update at the set time: tried again at every heal run until all are done — then nothing more that day",
      {x["agent"]: x["update"] for x in third} == {"charlie": "updated"} and fourth == []
      and json.loads(ub.UPDATE_STATE.read_text())["complete"] is True, (third, fourth))
ub.rainbow_presence.last_activity = _real_la
ver_run.update({"alpha": "141.0.1.1", "charlie": "142.0.2.2"}); calls_u.clear()
code_all, res_all = ub.update_all(ureg, "human")
check("update all (the one button): every agent browser that is behind restarts now; up-to-date ones are left alone",
      code_all == 0 and {x["agent"]: x["update"] for x in res_all["agents"] if x["agent"] in ("alpha", "charlie")} == {"alpha": "updated", "charlie": "up-to-date"}
      and calls_u == [("stop", [1, 2]), ("start", "alpha", "alpha")], (calls_u, res_all))
r_ua = subprocess.run(["bash", str(HERE / "browser-owner"), "update", "all", "--by", "alpha"], capture_output=True, text=True,
                      env=dict(genv, RAINBOW_AGENT="alpha"))
check("update all is the human's only — an agent updates its own browser", r_ua.returncode == 2 and json.loads(r_ua.stdout)["status"] == "refused", r_ua.stdout)
upanel = load("rainbow-panel.py")
class _UR:
    def __init__(self, out): self.stdout, self.returncode, self.stderr = out, 0, ""
upanel.subprocess = type("S", (), {"run": staticmethod(lambda argv, **k: _UR(json.dumps({"status": "updated", "agents": [
    {"agent": "alpha", "update": "updated"}, {"agent": "charlie", "update": "up-to-date"}]})) if argv[1:4] == ["update", "all", "--by"] else _UR("{}"))})
os.environ["RAINBOW_LANG"] = "en"
pa_ = upanel.act("update-all", "all"); pb_ = upanel.act("update-all", "alpha")
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
phtml = (HERE / "rainbow-panel.html").read_text()
check("panel: one button updates every agent browser (after a confirmation), and a browser behind says so",
      pa_["ok"] and "1 browsers updated" in pa_["line"] and not pb_["ok"] and "data-update-all" in phtml and "tr('update_confirm')" in phtml
      and "updatePending" in upanel.VIEW_KEYS and "tr('st_update')" in phtml, (pa_, pb_))
umb = load("rainbowomma-menubar.py")
mtxt = umb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True, "updatePending": True}], False, [])
mtxt2 = umb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [])
check("menu bar: \"update all agent browsers\" appears while one is behind, and runs browser-owner update all --by human",
      "param1=update param2=all param3=--by param4=human" in mtxt and "param1=update" not in mtxt2, mtxt)

# ── #91: idle-stop on by default, activity = the agent's commands, swap nearly full said once ──
dreg_ = tmp / "idle-default-reg.json"
def reg_idle(**row):
    raw_ = json.loads(REG.read_text()); raw_["agents"]["alpha"].pop("idleMinutes", None); raw_["agents"]["alpha"].update(row)
    dreg_.write_text(json.dumps(raw_)); return bo.registry(dreg_)["alpha"]
bad_idle = []
for v_ in (-5, "soon"):
    try:
        reg_idle(idleMinutes=v_); bad_idle.append(v_)
    except ValueError:
        pass
check("idle-stop (#91): on by default — an agent row without idleMinutes stops after 60 idle minutes; 0 keeps it up; a bad value is refused",
      reg_idle().get("idleMinutes") == 60 and not reg_idle(idleMinutes=0).get("idleMinutes") and reg_idle(idleMinutes=15)["idleMinutes"] == 15
      and not bad_idle, bad_idle)
import rainbow_presence as rpz
check("activity (#91): what the agent sends counts — a navigation, code it runs, a download — not RainbowOMMA's reads or a client "
      "setting up its connection",
      all(rpz.counts_as_activity(m) for m in ("Page.navigate", "Runtime.evaluate", "Input.dispatchMouseEvent", "Browser.setDownloadBehavior", "Target.createTarget"))
      and not any(rpz.counts_as_activity(m) for m in ("Target.getTargets", "Browser.getVersion", "Page.enable", "Target.attachToTarget",
                                                       "SystemInfo.getProcessInfo", "Target.closeTarget", "Browser.close", "")))
act_home = tmp / "activity-home"; os.environ["RAINBOW_HOME"] = str(act_home); rpz._last_write.clear()
st1 = rpz.stamp_activity("Alpha", "cdp: Page.navigate", now=1000.0); st2 = rpz.stamp_activity("alpha", "cdp: Runtime.evaluate", now=1010.0)
st3 = rpz.stamp_activity("alpha", "cdp: Runtime.evaluate", now=1040.0)
check("activity (#91): stamped per agent, at most once every 30 s (a busy agent doesn't write on every command)",
      st1 and not st2 and st3 and rpz.last_activity("alpha") == {"at": 1040.0, "via": "cdp: Runtime.evaluate"} and rpz.last_activity("bravo") is None)
brk = load("cdp-broker.py"); rpz._last_write.clear()
class _BC:
    open = True
    def send(self, m): pass
bk = brk.Broker({"name": "charlie"}, act_home); bk.to_browser = lambda out: None
bk.from_client(_BC(), {"id": 1, "method": "Target.getTargets"}); before_ = rpz.last_activity("charlie")
bk.from_client(_BC(), {"id": 2, "method": "Page.navigate", "params": {"url": "https://example.com"}})
check("activity (#91): in pipe mode the broker records the agent's commands as they pass — a read doesn't count",
      before_ is None and (rpz.last_activity("charlie") or {}).get("via") == "cdp: Page.navigate", rpz.last_activity("charlie"))
os.environ["RAINBOW_HOME"] = str(SAFE_HOME)
def guard_as(agent, ev, home):
    return subprocess.run([sys.executable, "-I", guard], input=json.dumps(ev), capture_output=True, text=True,
                          env=dict(genv, RAINBOW_AGENT=agent, RAINBOW_HOME=str(home)))
gh1, gh2, gh3, gh4 = (tmp / f"guard-act-{i}" for i in range(4))
guard_as("alpha", {"tool_name": "mcp__alpha-browser__navigate_page", "tool_input": {"url": "https://example.com"}}, gh1)
guard_as("alpha", {"tool_name": "Bash", "tool_input": {"command": "curl -s http://127.0.0.1:9222/json/list"}}, gh2)
guard_as("alpha", {"tool_name": "Bash", "tool_input": {"command": "ls -la"}}, gh3)
guard_as("alpha", {"tool_name": "Bash", "tool_input": {"command": "curl -s http://127.0.0.1:9223/json/list"}}, gh4)
acts_ = [json.loads((h / "state" / "browser-activity.json").read_text()).get("alpha", {}).get("via") if (h / "state" / "browser-activity.json").exists() else None
         for h in (gh1, gh2, gh3, gh4)]
check("activity (#91): the guard records an allowed browser-tool call and a command at the agent's own CDP port — not other "
      "commands, not another agent's port", acts_ == ["tool: mcp__alpha-browser__navigate_page", "shell: its CDP port", None, None], acts_)
sw = load("browser-owner.py"); sw.SWAP_STATE = tmp / "swap-state.json"; swap_now = {"v": (16425.5, 17408.0)}
sw.SWAP = lambda: swap_now["v"]; sw.RSS = lambda: {601: 400 * 1024, 602: 200 * 1024, 701: 300 * 1024}
sw.processes = lambda: []; sw.tree_of = lambda a, rows: ([1], {601, 602}) if a["name"] == "alpha" else ([2], {701}) if a["name"] == "bravo" else ([], set())
swnotes = []; sw.notify = lambda title, text: swnotes.append(text)
swreg = {"alpha": dict(ALPHA_A, idleMinutes=60), "bravo": dict(ALPHA_A, name="bravo", label="Bravo", idleMinutes=0), "charlie": CHARLIE_A}
os.environ["RAINBOW_LANG"] = "en"
w1 = sw.swap_alert(swreg); w2 = sw.swap_alert(swreg)
swap_now["v"] = (8000.0, 17408.0); w3 = sw.swap_alert(swreg)
swap_now["v"] = (16000.0, 17408.0); w4 = sw.swap_alert(swreg)
os.environ["RAINBOW_LANG"] = "he"
os.environ["RAINBOW_TEST_SWAP"] = "0,1000"   # never this Mac's swap (a full one adds notifications); the swap checks set their own
check("swap (#91): nearly full → said once for the event, with how much memory each agent browser holds (largest first)",
      w1["swap"] == "warned" and [(x["agent"], x["mb"]) for x in w1["browsers"]] == [("alpha", 600), ("bravo", 300)]
      and len(swnotes) == 2 and "16.0 of 17.0 GB" in swnotes[0] and "0.6 GB" in swnotes[0] and "Bravo 0.3 GB (stays up)" in swnotes[0]
      and w2["swap"] == "high", (w1, swnotes))
check("swap (#91): …said again only after it went back below 70 % (a new event)", w3["swap"] == "back" and w4["swap"] == "warned" and len(swnotes) == 2,
      (w3, w4, len(swnotes)))
rd_ = subprocess.run(["bash", str(HERE / "rainbowomma-doctor"), "--json"], capture_output=True, text=True, env=dict(genv, RAINBOW_LANG="en"))
idc = next((c for c in json.loads(rd_.stdout)["checks"] if c["check"].startswith("every agent browser stops by itself")), None)
check("doctor (#91): names an agent browser that never stops by itself (idleMinutes 0), with the fix — optional",
      idc and not idc["ok"] and not idc["needed"] and "charlie" in idc["detail"] and "idleMinutes" in idc["fix"], idc)

# ── #55: a job's tabs wired to session hooks; leftovers never forgotten; the newest tab in front ──
jh = tmp / "job-hooks-home"
fjs = FakeTabsCDP({"h0": ("https://docs.example/", 0.0, False)}); jsa = {"name": "alpha", "port": fjs.port}
with jb.cdp_for(jsa) as c:
    rt.job_start(c, jh, "alpha")
fjs.pages.update({"old1": ("https://a.example/", 0.0, False), "old2": ("https://b.example/", 0.0, False)})
with jb.cdp_for(jsa) as c:
    rt.job_end(c, jh, "alpha", grace=60, now=1000.0)
st_j = rt.load_state(rt.jobs_path(jh, "alpha")); st_j["pending"]["old2"]["closeAfter"] = time.time() + 600; rt.save_state(rt.jobs_path(jh, "alpha"), st_j)
with jb.cdp_for(jsa) as c:
    js2 = rt.job_start(c, jh, "alpha")
st_j2 = rt.load_state(rt.jobs_path(jh, "alpha"))
check("job-start (#55): a new session first closes what the last job left once its grace ran out — one still in its grace stays pending, not forgotten",
      js2.get("closedFromLastJob") == ["old1"] and "old1" not in fjs.pages and "old2" in fjs.pages and list(st_j2["pending"]) == ["old2"]
      and set(st_j2["before"]) == {"h0", "old2"}, (js2, st_j2))
pgn = lambda i, opener=None: {"id": i, "url": "https://x.example/" + i, "title": "x", "attached": False, "opener": opener}   # noqa: E731
check("newest job tab (#55): the one a job opened last among those that stay — what a tab opened is newer than its opener; none when the job opened none",
      rt.newest_job_tab(["h"], [pgn("h"), pgn("a"), pgn("b", "a"), pgn("c")])["id"] == "c"
      and rt.newest_job_tab(["h"], [pgn("h"), pgn("a"), pgn("b", "a")])["id"] == "b"
      and rt.newest_job_tab(["h"], [pgn("h"), pgn("a"), pgn("b", "a")], leaving=["b"])["id"] == "a"
      and rt.newest_job_tab(["h"], [pgn("h")]) is None)
fja = FakeTabsCDP({"h1": ("https://docs.example/", 0.0, False)}); jaa = {"name": "bravo", "port": fja.port}
with jb.cdp_for(jaa) as c:
    rt.job_start(c, jh, "bravo")
fja.pages.update({"keep1": ("https://app.example/", 0.0, True), "tmp1": ("https://tmp.example/", 0.0, False)})
fja.calls.clear()
with jb.cdp_for(jaa) as c:
    _, je_a = rt.job_end(c, jh, "bravo", now=1000.0, activate=True)
acts_a = [prm.get("targetId") for m, prm, _ in fja.calls if m == "Target.activateTarget"]
fja.calls.clear()
with jb.cdp_for(jaa) as c:
    rt.job_end(c, jh, "bravo", now=1000.0, activate=False)
check("job-end (#55): the job's newest tab that stays (not one about to close) comes to the front — and nothing moves when the caller says the human is here",
      acts_a == ["keep1"] and je_a.get("front") == "keep1" and not [m for m, _, _ in fja.calls if m == "Target.activateTarget"], (acts_a, je_a))
lo = load("browser-owner.py"); lo.SHARED = jh; lo.healthy = lambda a, timeout=2.0: True
lst = rt.load_state(rt.jobs_path(jh, "alpha")); lst["pending"]["old2"]["closeAfter"] = 0; rt.save_state(rt.jobs_path(jh, "alpha"), lst)
lj = lo.job_leftovers({"alpha": dict(jsa, label="Alpha"), "bravo": dict(jaa, label="Bravo", managedBy="x.py")})
check("heal (#55): a finished job's tabs nobody kept close once their grace ran out — even with no tab-sweep job; never a managedBy browser's",
      lj == [{"agent": "alpha", "closed": ["old2"]}] and "old2" not in fjs.pages, lj)
hk = tmp / "hook-bin"; hk.mkdir()
for f_ in ("rainbowomma-session-start", "rainbowomma-session-end"):
    shutil.copy(HERE / f_, hk / f_)
hk_log = tmp / "hook-calls.txt"
for f_ in ("browser-owner", "proc-owner", "office-owner"):
    (hk / f_).write_text(f"#!/bin/sh\necho \"{f_} $@\" >> {hk_log}\n"); (hk / f_).chmod(0o755)
hrun = lambda f_, agent: subprocess.run(["bash", str(hk / f_)], input='{"session_id": "s1"}', capture_output=True, text=True,   # noqa: E731
                                        env={k: v for k, v in dict(os.environ, RAINBOW_AGENT=agent).items() if v})
r_s0 = hrun("rainbowomma-session-start", ""); no_agent = hk_log.read_text() if hk_log.exists() else ""
r_s1 = hrun("rainbowomma-session-start", "alpha"); r_e1 = hrun("rainbowomma-session-end", "alpha")
check("session hooks (#55): start → job-start, end → finish (the browser closes, or stays on its one tab) then reap, as the agent; nothing without an agent name; never block (exit 0)",
      r_s0.returncode == r_s1.returncode == r_e1.returncode == 0 and no_agent == ""
      and hk_log.read_text().splitlines() == ["browser-owner job-start alpha", "browser-owner finish alpha", "office-owner done --agent alpha",
                                              "proc-owner reap alpha"], hk_log.read_text())
starts = {"claude-code/settings.json": "SessionStart", "factory-droid/hooks.json": "SessionStart", "gemini-cli/settings.json": "SessionStart",
          "copilot/copilot-cli.json": "sessionStart"}
check("adapters (#55): Claude Code, Factory Droid, Gemini CLI and Copilot CLI run rainbowomma-session-start when a session starts",
      all("rainbowomma-session-start" in json.dumps((json.loads((AD / f).read_text()).get("hooks") or json.loads((AD / f).read_text()))[k])
          for f, k in starts.items()))

# ── port-back from the Hermes plugin: the guard's in-process decision, the document apps, Chrome's compiled theme ──
gmod = load("rainbowomma-guard.py")
def jd(cmd):
    return gmod.judge({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}})
j_bad, j_ok = jd("ls && pkill -f 'Google Chrome'"), jd("ls ~/notes")
j_none = gmod.judge({"tool_name": "Read", "tool_input": {"file_path": "/tmp/pkill-notes"}})
check("guard judge(): (why, command) for a refused payload — the command line it refused, the same reason the hook prints",
      j_bad[0] and j_bad[1] == "ls && pkill -f 'Google Chrome'" and j_bad[0] in hook("ls && pkill -f 'Google Chrome'")[1], j_bad)
check("…(None, None) for an allowed one, and for a payload with no command", j_ok == (None, None) and j_none == (None, None), (j_ok, j_none))
real_verdict = gmod.verdict
gmod.verdict = lambda cmd, bases=(): 1 / 0
try:
    j_err = jd("ls")
finally:
    gmod.verdict = real_verdict
check("…and an error while judging is a refusal, never a yes", j_err[0] and "ZeroDivisionError" in j_err[0], j_err)
doc_blocked = ["osascript -e 'quit app \"Microsoft Word\"'", "osascript -e 'tell application \"Microsoft Excel\" to close active workbook'",
               "osascript -e 'tell application \"Microsoft PowerPoint\" to quit'",
               "osascript -e 'tell application \"Preview\" to close every window'", "osascript -e 'tell application \"Keynote\" to quit'",
               "osascript -e 'tell application \"Adobe Acrobat Reader\" to close documents'",
               "osascript -e 'tell application \"Pages\" to close front document'", "osascript -e 'tell application \"Numbers\" to quit'"]
res = [hook(c) for c in doc_blocked]
check("guard doc-app: quitting a document app through AppleScript, or closing its documents or windows, is refused (exit 2)",
      all(code == 2 and gmod.WHY["doc-app"] in err for code, err in res), [c for c, (code, _) in zip(doc_blocked, res) if code != 2])
doc_allowed = ["osascript -e 'tell application \"Microsoft Word\" to get name of active document'",
               "osascript -e 'tell application \"Preview\" to activate'", "osascript -e 'tell application \"Numbers\" to get name of every document'",
               "osascript -e 'tell application \"TextEdit\" to quit'", "~/bin/office-owner pdf --agent alpha a.docx"]
res = [hook(c) for c in doc_allowed]
check("…while reading from them, bringing one forward, an app outside the list and office-owner itself go through",
      all(code == 0 for code, _ in res), [c for c, (code, _) in zip(doc_allowed, res) if code])
env_bad = ["OFFICE_EXTRA_APPS='{}' ~/bin/office-owner list", "OFFICE_WORD_DIR=/tmp/x ~/bin/office-owner pdf --agent alpha a.docx",
           "export OFFICE_EXTRA_APPS=x"]
res = [hook(c) for c in env_bad]
check("guard: an agent can't set office-owner's own settings (OFFICE_EXTRA_APPS, OFFICE_WORD_DIR) — they are the human's",
      all(code == 2 for code, _ in res), [c for c, (code, _) in zip(env_bad, res) if code != 2])
themes_was = sbo.THEMES
sbo.THEMES = tmp / "cached-themes"
try:
    sbo.build_theme({"name": "alpha", "label": "Alpha", "color": "#E53935"})
    (sbo.THEMES / "alpha" / "Cached Theme.pak").write_bytes(b"\0pak")
    kept = sbo.theme_clean("alpha")
    (sbo.THEMES / "alpha" / "other.pak").write_bytes(b"\0")
    foreign = sbo.theme_clean("alpha")
finally:
    sbo.THEMES = themes_was
check("theme: Chrome's own compiled theme (Cached Theme.pak) keeps the folder clean — a start doesn't rebuild it and lose the frame; any other file still doesn't",
      kept and not foreign, (kept, foreign))

# the human's own Chrome: its color from human.json, and the Dock/desktop icon that brings it forward un-minimized
hbo = load("browser-owner.py"); hbo.SHARED = tmp / "human-home"; hbo.SHARED.mkdir()
hd = tmp / "human-data"; (hd / "Default").mkdir(parents=True)
(hd / "Default" / "Preferences").write_text(json.dumps({"profile": {"name": "Mine"}, "extensions": {"theme": {"id": ""}}, "browser": {"theme": {"color_scheme2": 1}}}))
(hd / "Local State").write_text(json.dumps({"profile": {"info_cache": {"Default": {"name": "Mine"}}}}))
EXE_ = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
up_rows = [(915, 1, EXE_ + " --user-data-dir=" + str(hd) + " --no-first-run")]
agent_rows = [(9, 1, EXE_ + " --user-data-dir=/x/agent --remote-debugging-port=9225"), (10, 9, EXE_ + " --type=renderer")]
r_up = hbo.human_paint(hd, "#FDD835", rows=up_rows)
r_dock = hbo.human_paint(hd, "#FDD835", rows=[(5, 1, EXE_)])
r1 = hbo.human_paint(hd, "#FDD835", rows=agent_rows)
pr = json.loads((hd / "Default" / "Preferences").read_text()); ls_ = json.loads((hd / "Local State").read_text())
r2 = hbo.human_paint(hd, "#FDD835", rows=agent_rows)
check("human Chrome: the color from human.json is written only while it is closed (open from the Dock with no --user-data-dir counts as open); agents' Chromes don't count",
      r_up["status"] == "refused" and r_dock["status"] == "refused" and r1["status"] == "painted", (r_up, r_dock, r1))
check("human Chrome: frame + avatar get the color, the name stays, a copy of both files is kept, and a second run changes nothing",
      pr["browser"]["theme"]["user_color"] == hbo.chrome_color("#FDD835") and pr["extensions"]["theme"]["id"] == "user_color_theme_id"
      and pr["profile"]["name"] == "Mine" and pr["browser"]["theme"]["color_scheme2"] == 1
      and ls_["profile"]["info_cache"]["Default"]["default_avatar_fill_color"] == hbo.chrome_color("#FDD835")
      and ls_["profile"]["info_cache"]["Default"]["name"] == "Mine"
      and (hbo.SHARED / "backup" / "human-chrome" / "Preferences").exists() and r2["status"] == "unchanged", (pr, ls_, r2))
pr["extensions"]["theme"]["id"] = "abcdefghijklmnopabcdefghijklmnop"; (hd / "Default" / "Preferences").write_text(json.dumps(pr))
r3 = hbo.human_paint(hd, "#43A047", rows=[])
check("human Chrome: a Web Store theme the human installed wins (skipped), and no color in human.json means nothing is written",
      r3["status"] == "skipped" and json.loads((hd / "Default" / "Preferences").read_text())["browser"]["theme"]["user_color"] == hbo.chrome_color("#FDD835")
      and hbo.human_paint(hd, None, rows=[])["status"] == "skipped", r3)
pr["extensions"]["theme"]["id"] = ""; (hd / "Default" / "Preferences").write_text(json.dumps(pr))
ls_["profile"]["info_cache"]["Default"]["gaia_id"] = "1234"; (hd / "Local State").write_text(json.dumps(ls_))
r_sync = hbo.human_paint(hd, "#43A047", rows=[])
check("human Chrome: signed in to Google, nothing is written (Sync would put the account's theme back) and the answer says to pick the color in Chrome",
      r_sync["status"] == "skipped" and r_sync.get("signedIn") and "Customize Chrome" in r_sync["why"]
      and json.loads((hd / "Default" / "Preferences").read_text())["browser"]["theme"]["user_color"] == hbo.chrome_color("#FDD835"), r_sync)
hp_env = dict(os.environ, RAINBOW_AGENT="alpha", RAINBOW_HOME=str(hbo.SHARED), BROWSER_OWNER_REGISTRY=str(REG))
hp = subprocess.run([sys.executable, "-I", str(HERE / "browser-owner.py"), "human-paint"], capture_output=True, text=True, env=hp_env, timeout=30)
check("human Chrome: an agent can't paint the human's Chrome (human-paint refused under RAINBOW_AGENT)",
      hp.returncode == 2 and '"refused"' in hp.stdout, (hp.returncode, hp.stdout[-200:], hp.stderr[-200:]))
hc = (HERE / "human-chrome.sh").read_text(encoding="utf-8")
check("human Chrome: the icon sends Chrome's own 'reopen' to that pid (restores a minimized window, or opens one), never asks for a grant, and paints before a cold start",
      "0x72617070" in hc and "0x10" in hc and "human-paint" in hc and hc.index("human-paint") > hc.index("front \"$pid\"\n  exit 0"))
dk = (HERE.parent / "install" / "make-desktop-apps.sh").read_text(encoding="utf-8")
check("desktop icons: the human's icon takes its name and color from human.json, like the Dock tray", "human.json" in dk and '"$HC" "$H" open human' in dk)

# ── keepTabs: tabs that must stay (a session a person enters again with a smart card), from the install's own settings ──
kr = rt.keep_rules([{"match": "*.portal.example", "keep": 2, "why": "smart-card session"}, {"match": "https://court.example/case/*"}])
bad_kr = []
for spec in ({"match": "x"}, [{"keep": 1}], [{"match": "x", "keep": 0}], [{"match": "x", "keep": "two"}], ["x"]):
    try:
        rt.keep_rules(spec); bad_kr.append(spec)
    except ValueError:
        pass
check("keepTabs: rules are read with defaults (keep 1, a why), and nonsense is refused, not guessed",
      kr == [{"match": "*.portal.example", "keep": 2, "why": "smart-card session"}, {"match": "https://court.example/case/*", "keep": 1, "why": "keepTabs"}]
      and rt.keep_rules(None) == [] and not bad_kr, (kr, bad_kr))
ktabs = [pg("p1", "https://login.portal.example/a"), pg("x", "https://news.example/"), pg("p2", "https://www.portal.example/b"),
         pg("p3", "https://portal.example/c"), pg("c1", "https://court.example/case/12"), pg("c2", "https://court.example/case/13"),
         pg("o", "https://other.example/portal.example")]
kk = rt.kept_ids(ktabs, kr)
check("keepTabs: a host pattern keeps that many of its tabs in Chrome's order; an address pattern matches the whole address; nothing else is kept",
      kk == {"p1": "smart-card session", "p2": "smart-card session", "c1": "keepTabs"}, kk)
class KeepCDP:
    def __init__(self, tabs, rules=None):
        self.tabs, self.closed = tabs, []
        if rules is not None:
            self.keep_rules = rules
    def call(self, method, params=None, sid=None):
        if method == "Target.getTargets":
            return {"targetInfos": [{"targetId": t["id"], "url": t["url"], "type": "page", "attached": t["attached"]} for t in self.tabs
                                    if t["id"] not in self.closed]}
        if method == "Target.closeTarget":
            self.closed.append(params["targetId"]); return {}
        return {}
kc, kn = KeepCDP(ktabs, kr), KeepCDP(ktabs)
kpages = {x["id"]: x for x in rt.pages_of(kc)}
check("keepTabs: on a connection that carries the rules, a kept tab reads as in use (with its why); without rules nothing changes",
      kpages["p1"]["attached"] and kpages["p1"]["keep"] == "smart-card session" and not kpages["p3"]["attached"]
      and not any(x["attached"] for x in rt.pages_of(kn)), kpages)
kshared = tmp / "keep-shared"; kshared.mkdir()
rt.save_state(rt.jobs_path(kshared, "alpha"), {"start": 1, "before": ["x"], "pending": {}, "kept": []})
kc2 = KeepCDP(ktabs, kr)
kend = rt.job_end(kc2, kshared, "alpha", grace=0, now=10)
rt.job_close(kc2, kshared, "alpha", now=20)
ktidy = rt.tidy_plan(rt.pages_of(KeepCDP(ktabs, kr)), max_tabs=1)
check("keepTabs: a finished job closes the tabs it opened but the kept ones (2 of the portal's, the case page); the tidy pass leaves them too",
      sorted(kc2.closed) == ["c2", "o", "p3"] and not {"p1", "p2", "c1"} & {x["id"] for x in ktidy}, (kend, kc2.closed, ktidy))
kreg = json.loads(REG.read_text()); kreg["keepTabs"] = [{"match": "*.portal.example", "why": "smart-card session"}]
kreg["agents"]["alpha"]["keepTabs"] = [{"match": "*.bank.example", "keep": 1}]
kreg_f = tmp / "keep-reg.json"; kreg_f.write_text(json.dumps(kreg))
kr_all = bo.registry(kreg_f)
kreg["agents"]["charlie"]["keepTabs"] = [{"match": ""}]; kreg_f2 = tmp / "keep-reg-bad.json"; kreg_f2.write_text(json.dumps(kreg))
try:
    bo.registry(kreg_f2); k_bad = None
except ValueError as exc:
    k_bad = str(exc)
real_cdp_ = bo.Cdp
bo.Cdp = lambda *a_, **k_: type("C", (), {})()
try:
    k_conn = bo.cdp_for(kr_all["alpha"]).keep_rules
finally:
    bo.Cdp = real_cdp_
check("keepTabs in browsers.json: the top-level rules apply to every agent, a row adds its own, the connection carries them; a bad rule names the agent",
      [x["match"] for x in kr_all["alpha"]["keepTabs"]] == ["*.portal.example", "*.bank.example"]
      and [x["match"] for x in kr_all["charlie"]["keepTabs"]] == ["*.portal.example"]
      and k_conn == kr_all["alpha"]["keepTabs"] and k_bad and k_bad.startswith("charlie"), (kr_all["alpha"]["keepTabs"], k_bad))

# ── off by default: a session's end closes the agent's browser; stayUp keeps it on its one tab ──
sreg_f = tmp / "stay-reg.json"
sraw = json.loads(REG.read_text()); sraw["agents"]["alpha"]["stayUp"] = "https://portal.example/home"
sraw["agents"]["alpha"]["idleMinutes"] = 30
sreg_f.write_text(json.dumps(sraw))
sreg = bo.registry(sreg_f)
s_bad = []
for v_ in ("portal.example", "ftp://x.example/", "javascript:alert(1)"):
    sraw["agents"]["alpha"]["stayUp"] = v_; sreg_f.write_text(json.dumps(sraw))
    try:
        bo.registry(sreg_f); s_bad.append(v_)
    except ValueError:
        pass
check("stayUp: the address its browser stays on; it is never idle-stopped (idleMinutes dropped), its tab is kept from every closing path; anything but an http(s) address is refused",
      sreg["alpha"]["stayUp"] == {"url": "https://portal.example/home", "host": "portal.example"} and "idleMinutes" not in sreg["alpha"]
      and {"match": "portal.example", "keep": 1, "why": "stayUp"} in sreg["alpha"]["keepTabs"] and "stayUp" not in sreg["charlie"]
      and not s_bad, (sreg["alpha"], s_bad))
fin = load("browser-owner.py"); fin.SHARED = tmp / "finish-home"; fin.SHARED.mkdir()
fin.view = lambda a, st=None, rows=None: {"status": "up"}
fin.processes = lambda: []
fin.tree_of = lambda a, rows: ([501], [501, 502, 503])
killed_ = []
fin.terminate_tree = lambda tree, rows=None, grace=8.0: killed_.append(list(tree)) or []
fin.log = lambda a, m: None
fin.AUTH_LEASES = lambda: {}
fa = dict(CHARLIE_A, state=str(tmp / "finish-charlie.json"), peers=["alpha", "bravo", "charlie"])
f_code, f_out = fin.do_finish(fa, "charlie")
f_peer = fin.do_finish(fa, "alpha")
fin.AUTH_LEASES = lambda: {"x": {"holder": "charlie"}}
f_lock = fin.do_finish(fa, "charlie")
fin.AUTH_LEASES = lambda: {}
fin.view = lambda a, st=None, rows=None: {"status": "down"}
f_down = fin.do_finish(fa, "charlie")
check("finish: a session's end closes the agent's whole browser, recorded as the owner's stop (never a person's ⌘Q); never by a peer, never while it holds a sign-in lock; a closed one is left alone",
      f_code == 0 and f_out["status"] == "stopped" and killed_ == [[501, 502, 503]] and fin.load(fa)["lastStop"]["finish"] is True
      and f_peer[0] == 2 and f_lock[1]["status"] == "kept" and f_down[1]["status"] == "not-running" and len(killed_) == 1,
      (f_out, f_peer, f_lock, f_down, killed_))
class StayCDP(KeepCDP):
    def __init__(self, tabs, rules):
        super().__init__(tabs, rules); self.created, self.active = [], []
    def call(self, method, params=None, sid=None):
        if method == "Target.createTarget":
            tid = f"new{len(self.created)}"; self.created.append(params["url"])
            self.tabs = self.tabs + [pg(tid, params["url"])]; return {"targetId": tid}
        if method == "Target.activateTarget":
            self.active.append(params["targetId"]); return {}
        return super().call(method, params, sid)
    def __enter__(self):
        return self
    def __exit__(self, *e):
        return False
sa = dict(sreg["alpha"], peers=list(sreg))
fin.view = lambda a, st=None, rows=None: {"status": "up"}
sc = StayCDP([pg("j1", "https://news.example/", att=True), pg("p1", "https://portal.example/inbox"), pg("j2", "about:blank"),
              pg("p2", "https://portal.example/old")], sa["keepTabs"])
fin.cdp_for = lambda a, timeout=5.0: sc
fin.rainbow_presence.IDLE = lambda: 900.0                    # nobody at the Mac: the stay tab may come to the front
s_code, s_out = fin.do_finish(sa, "alpha")
sc2 = StayCDP([pg("j1", "https://news.example/"), pg("j2", "https://other.example/")], sa["keepTabs"])
fin.cdp_for = lambda a, timeout=5.0: sc2
s2 = fin.do_finish(sa, "alpha")[1]
check("finish, stayUp: the browser stays — every other tab closes (one a leftover client is still attached to as well), its portal tab comes to the front; with that tab gone, it is opened first, then the rest close",
      s_code == 0 and s_out["status"] == "stays-up" and sorted(sc.closed) == ["j1", "j2", "p2"] and sc.active == ["p1"] and not killed_[1:]
      and s2["status"] == "stays-up" and s2.get("reopened") and sc2.created == ["https://portal.example/home"]
      and sorted(sc2.closed) == ["j1", "j2"] and sc2.active == ["new0"], (s_out, sc.closed, sc.active, s2, sc2.closed))
fin.rainbow_presence.IDLE = lambda: 1.0                      # a person at the Mac
sc3 = StayCDP([pg("j1", "https://news.example/")], sa["keepTabs"])
fin.cdp_for = lambda a, timeout=5.0: sc3
s3 = fin.do_finish(sa, "alpha")[1]
check("finish, stayUp, with a person at the Mac: the stay tab is opened in the background and nothing is activated — their window stays in front",
      s3["status"] == "stays-up" and sc3.created == ["https://portal.example/home"] and sc3.active == [] and sc3.closed == ["j1"], (s3, sc3.active))

# ── office-owner done: an agent's session is over — its documents close (saved ones), never another's or an unsaved one ──
ao.RUN = osa; state["fail"] = False; ao.PGREP = lambda app: None
for f in ao.LEASES.glob("*.json"): f.unlink()
dd_ = tmp / "done-docs"; dd_.mkdir()
fs_, fu_, fo_ = dd_ / "saved.docx", dd_ / "unsaved.docx", dd_ / "other.docx"
for f in (fs_, fu_, fo_): f.write_text("x")
docs["Microsoft Word"] = {}
ao.cmd_open("delta", str(fs_)); ao.cmd_open("delta", str(fu_)); ao.cmd_open("echo", str(fo_))
docs["Microsoft Word"] = {str(fs_): True, str(fu_): False, str(fo_): True}
for f in ao.LEASES.glob("*.json"):
    d = json.loads(f.read_text()); d["openedAt"] = time.time() - 600; f.write_text(json.dumps(d))
code, out = ao.cmd_done("delta")
res = {Path(i["path"]).name: i["result"] for i in out["items"]}
left = sorted(json.loads(f.read_text())["agent"] + ":" + Path(json.loads(f.read_text())["path"]).name for f in ao.LEASES.glob("*.json"))
check("office-owner done: the agent's saved document closes, its unsaved one stays open (lease kept, said), another agent's is not touched",
      code == 0 and res == {"saved.docx": "closed", "unsaved.docx": "unsaved"} and str(fu_) in docs["Microsoft Word"]
      and str(fo_) in docs["Microsoft Word"] and left == ["delta:unsaved.docx", "echo:other.docx"], (out, left))
# ── bookmarks: the human's, one-way, into every agent browser at its start (browsers.json "bookmarks": "all") ──
hb_dir = tmp / "human-bm"; (hb_dir / "Profile 1").mkdir(parents=True)
(hb_dir / "Local State").write_text(json.dumps({"profile": {"last_used": "Profile 1"}}))
def bm(guid, name, url):
    return {"type": "url", "guid": guid, "name": name, "url": url, "id": "9", "date_added": "1"}
human_bm = {"checksum": "x", "version": 1, "roots": {
    "bookmark_bar": {"type": "folder", "name": "Bookmarks bar", "guid": "bar", "id": "1", "children": [bm("h1", "Court", "https://court.example/"), bm("h2", "Bank", "https://bank.example/")]},
    "other": {"type": "folder", "name": "Other", "guid": "oth", "id": "2", "children": []},
    "synced": {"type": "folder", "name": "Mobile", "guid": "syn", "id": "3", "children": []}}}
(hb_dir / "Profile 1" / "Bookmarks").write_text(json.dumps(human_bm))
bma = {"name": "alpha", "label": "Alpha", "profile": str(tmp / "bm-alpha")}
(Path(bma["profile"]) / "Default").mkdir(parents=True)
(Path(bma["profile"]) / "Default" / "Bookmarks").write_text(json.dumps({"version": 1, "roots": {
    "bookmark_bar": {"type": "folder", "name": "b", "children": [bm("a1", "Mine", "https://mine.example/")]},
    "other": {"type": "folder", "name": "o", "children": []}, "synced": {"type": "folder", "name": "s", "children": []}}}))
bst = {}
b1 = bo.sync_bookmarks(bma, bst, hb_dir)
ab = json.loads((Path(bma["profile"]) / "Default" / "Bookmarks").read_text())
own_name = bo.t("bo.own_bookmarks", label="Alpha")
b2 = bo.sync_bookmarks(bma, bst, hb_dir)
human_bm["roots"]["bookmark_bar"]["children"] = [bm("h1", "Court", "https://court.example/")]
(hb_dir / "Profile 1" / "Bookmarks").write_text(json.dumps(human_bm))
b3 = bo.sync_bookmarks(bma, bst, hb_dir)
ab3 = json.loads((Path(bma["profile"]) / "Default" / "Bookmarks").read_text())
ids = [n["id"] for r in ab3["roots"].values() for n in [r] + r.get("children", [])]
check("bookmarks: the human's bar lands in the agent's browser as is, the agent's own bookmark moves to its own folder, the bar is shown; a second start changes nothing",
      b1["status"] == "synced" and [c["guid"] for c in ab["roots"]["bookmark_bar"]["children"]] == ["h1", "h2"]
      and [c["name"] for c in ab["roots"]["other"]["children"]] == [own_name] and ab["roots"]["other"]["children"][0]["children"][0]["guid"] == "a1"
      and json.loads((Path(bma["profile"]) / "Default" / "Preferences").read_text())["bookmark_bar"]["show_on_all_tabs"] is True
      and "checksum" not in ab and b2["status"] == "unchanged", (b1, b2, ab))
check("bookmarks: one the human deleted is gone from the agent at the next start; the agent's own stay; ids are unique",
      [c["guid"] for c in ab3["roots"]["bookmark_bar"]["children"]] == ["h1"] and ab3["roots"]["other"]["children"][0]["children"][0]["guid"] == "a1"
      and len(ids) == len(set(ids)) and b3["own"] == 1, (b3, ab3))
check("bookmarks: off unless browsers.json says \"bookmarks\": \"all\"; an unreadable source changes nothing",
      bo.bookmarks_mode(REG) == "none" and bo.sync_bookmarks(bma, {}, tmp / "no-such-chrome")["status"] == "skipped")
# ── a held agent: the person clicked in its browser, or it asked / is stuck — it waits until they say go on ──
rh = load("rainbow_hold.py")
rh.CLICK = lambda: (3.0, 4242)
iv = (rh.intervened([4242], 10.0), rh.intervened([4242], 1.0), rh.intervened([999], 10.0))
rh.CLICK = lambda: (None, None)
iv_none = rh.intervened([4242], 10.0)
check("hold: a click in the agent's Chrome since its last command is the person stepping in; one before it, in another app, or unreadable is not",
      iv == (True, False, False) and iv_none is False, iv)
rh.hold("alpha", "intervened", "clicked", by="click")
g1 = rh.get("alpha"); r1 = rh.refusal("alpha", g1); lifted = rh.resume("alpha")
check("hold: held until resume — what it is told says to ask in its chat, remind, then `browser-owner resume`",
      g1["state"] == "intervened" and "chat" in r1 and "remind" in r1 and "browser-owner resume alpha" in r1 and lifted["state"] == "intervened"
      and rh.get("alpha") is None, (g1, r1))
site = "portal-hold.example"
rc0 = rh.recovery(site); rc1 = rh.record_recovery(site, "reload", True)
rc2 = rh.record_recovery(site, "reload", False); rc3 = rh.record_recovery(site, "reload", False); rc4 = rh.record_recovery(site, "reload", False)
check("stuck pages: the first time the person is asked; a fix that worked is the site's for every agent and tried silently; the person hears only after the third failed try",
      rc0["askPerson"] and rc0["fix"] is None and rc1["fix"] == "reload" and not rc1["askPerson"] and not rc2["askPerson"] and not rc3["askPerson"]
      and rc4["askPerson"] and rc4["tries"] == 3, (rc0, rc1, rc4))
_hd = cbm.rainbow_hold._read("holds.json"); _hd.pop("_resumed", None); cbm.rainbow_hold._write("holds.json", _hd)
hb_ = cbm.Broker(brow, tmp / "hold-home"); hsent = []; hb_.to_browser = lambda m: hsent.append(m)
class FakeProc:
    pid = 4242
hb_.proc = FakeProc(); hb_.quiet_since = time.time() - 30; hb_._here = (time.time(), False)
cbm.rainbow_hold.CLICK = lambda: (5.0, 4242)
hcl = FakeClient()
hb_.from_client(hcl, {"id": 1, "method": "Page.navigate", "params": {"url": "https://x.example/"}, "sessionId": "S"})
hb_.from_client(hcl, {"id": 2, "method": "Target.getTargets", "params": {}})
held_first = list(hcl.got); sent_first = [m["method"] for m in hsent]
cbm.rainbow_hold.resume("alpha"); cbm.rainbow_hold.CLICK = lambda: (500.0, 4242); hb_.click_checked = 0
hb_.from_client(hcl, {"id": 3, "method": "Page.navigate", "params": {"url": "https://x.example/"}, "sessionId": "S"})
check("broker: after the person clicked in the agent's Chrome, its next command that works the page is refused with what to do (reads still go through); once resumed it goes on",
      held_first and held_first[0]["id"] == 1 and "error" in held_first[0] and "browser-owner resume alpha" in held_first[0]["error"]["message"]
      and sent_first == ["Target.getTargets"] and [m["method"] for m in hsent][-1] == "Page.navigate", (held_first, hsent))
cbm.rainbow_hold.CLICK = None
henv = dict(genv, RAINBOW_AGENT="alpha")
def bo_cli(*args, env=None):
    r = subprocess.run([sys.executable, "-I", str(HERE / "browser-owner.py"), *args], capture_output=True, text=True, env=env or genv, timeout=30)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])
c_ask = bo_cli("ask", "alpha", "--why", "may I pay the invoice?", env=henv)
c_peer = bo_cli("resume", "alpha", env=dict(genv, RAINBOW_AGENT="bravo"))
c_holds = bo_cli("holds")
c_res = bo_cli("resume", "alpha", "--by", "human")
check("browser-owner ask / resume: the agent marks itself waiting (the menu bar lists it); another agent can't lift it; its person can",
      c_ask[1]["status"] == "held" and c_ask[1]["state"] == "needs-permission" and c_peer[0] == 2
      and c_holds[1]["holds"]["alpha"]["why"] == "may I pay the invoice?" and c_res[1] == {"status": "resumed", "was": "needs-permission", "told": "not-configured"}, (c_ask, c_peer, c_holds, c_res))
hmb = load("rainbowomma-menubar.py")
mt = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None,
              {"alpha": {"state": "stuck", "why": "the page keeps loading"}})
check("menu bar: a waiting agent shows why, and a Continue that resumes it as the person",
      hmb.t("mb.held_stuck") in mt and "the page keeps loading" in mt and "param1=resume param2=alpha param3=--by param4=human" in mt, mt)

# ── Continue tells the agent (a ping): once per hold, only by its person, only to the conversation that waits ──
import concurrent.futures
pgh = tmp / "ping-home"; _old_rh = os.environ["RAINBOW_HOME"]; os.environ["RAINBOW_HOME"] = str(pgh)
ph = load("rainbow_hold.py"); me_pid = os.getpid()
SECRET_CHAT = "agent:main:chat:777"
def raw_ping(): return (ph._read("holds.json").get("_pings") or {}).get("alpha")
def age_ping(s):
    d = ph._read("holds.json"); d["_pings"]["alpha"]["at"] -= s; ph._write("holds.json", d)
ph.saw_session("alpha", SECRET_CHAT, "hermes", me_pid, browser=True)
ph.hold("alpha", "needs-permission", "send https://user:pw@portal.example/a?token=S3 now?\nok", by="alpha")
with concurrent.futures.ThreadPoolExecutor(8) as ex:
    lifts = list(ex.map(lambda _: ph.resume("alpha", person=True), range(8)))
with concurrent.futures.ThreadPoolExecutor(8) as ex:
    takes = [x for x in ex.map(lambda _: ph.claim("alpha", "hermes", me_pid), range(8)) if x]
check("continue: eight clicks at once lift one hold and leave one ping, and one sender takes it",
      sum(1 for x in lifts if x) == 1 and len(takes) == 1 and takes[0]["session"] == SECRET_CHAT, (lifts, takes))
tx = takes[0]["text"]
check("continue: the agent reads that it has the browser back, what it waited for and to look again — an address only as its site",
      "pressed Continue" in tx and "read it again before you act" in tx and "portal.example now? ok" in tx and not any(x in tx for x in ("token", "S3", "pw", "https", "\n", "777")), tx)
ph.sent("alpha", takes[0]["id"], takes[0]["try"], True); pv1 = ph.ping("alpha")["status"]
age_ping(40); pv2 = ph.ping("alpha")["status"]
ag1 = ph.again("alpha"); ag2 = ph.again("alpha"); t2 = ph.claim("alpha", "hermes", me_pid)
late = ph.sent("alpha", takes[0]["id"], 1, False, "late answer of the first try")
ph.sent("alpha", t2["id"], t2["try"], True); ph.went_on("alpha"); pv3 = ph.ping("alpha")["status"]
check("continue: sent → no answer after 30 s → once more when asked (two clicks: one more) → continuing at its first browser command",
      (pv1, pv2, ag1, ag2, t2["try"], late, pv3, ph.again("alpha")) == ("sent", "no-answer", "pending", None, 2, None, "continuing", None), (pv1, pv2, ag1, ag2, t2, late, pv3))
none_held = ph.resume("bravo", person=True), ph.ping("bravo")
ph.hold("alpha", "stuck", "x"); ph.resume("alpha"); own_lift = ph.ping("alpha")
ph.hold("alpha", "stuck", "x"); ph.resume("alpha", person=True); ph.hold("alpha", "stuck", "again"); held_again = ph.claim("alpha", "hermes", me_pid); ph.resume("alpha")
check("continue: nothing held, the agent lifting its own hold, or held again before it was sent — no ping", none_held == (None, None) and own_lift is None and held_again is None,
      (none_held, own_lift, held_again))
def lift_of(agent, state, command=False):
    ph.hold(agent, state, "x"); ph.resume(agent, person=True, command=command); return ph.ping(agent)["status"]
ph.saw_session("charlie", "one", "hermes", me_pid, browser=True); ph.saw_session("charlie", "two", "hermes", me_pid, browser=True)
two_click = lift_of("charlie", "intervened"); two_ask = lift_of("charlie", "stuck"); to_two = ph.claim("charlie", "hermes", me_pid)
dead = subprocess.Popen([sys.executable, "-c", "pass"]); dead.wait()
ph.saw_session("delta", "d", "hermes", dead.pid, browser=True)
ph.saw_session("echo", "e", "hermes", me_pid); ph.saw_session("foxtrot", "f", "hook", browser=True)
check("continue: two conversations could be the one → nothing is sent and it says so; one that asked itself is known; a process that ended, a chat that "
      "never used the browser, no way to tell it — each says what is so",
      (two_click, two_ask, to_two["session"], lift_of("delta", "stuck"), lift_of("echo", "intervened"), lift_of("foxtrot", "stuck"), lift_of("golf", "stuck", True))
      == ("no-session", "sending", "two", "gone", "no-session", "not-configured", "no-session"), (two_click, two_ask, to_two))
ph.saw_session("hotel", "h", "hermes", me_pid + 1, browser=True); ph._alive = lambda pid: True; ph.hold("hotel", "stuck"); ph.resume("hotel", person=True)
check("continue: another Hermes process doesn't take a ping that isn't its conversation's", ph.claim("hotel", "hermes", me_pid) is None and ph.claim("hotel", "hermes", me_pid + 1))
# onResume, through the real command: what it gets, a failing one, a hanging one, and what is written about it
outf = pgh / "got.json"; prog = pgh / "tell.py"
prog.write_text("import json,os,sys,time\nif sys.argv[1]=='hang': time.sleep(60)\nif sys.argv[1]=='fail': print('KEY-123'); sys.exit(3)\n"
                f"json.dump([sys.stdin.read(), os.environ['RAINBOW_HOLD_SESSION'], os.environ['RAINBOW_HOLD_AGENT'], 'RAINBOW_AGENT' in os.environ], open({str(outf)!r}, 'w'))\n")
preg = json.loads(REG.read_text()); PREG = pgh / "reg.json"; penv = dict(genv, RAINBOW_HOME=str(pgh), BROWSER_OWNER_REGISTRY=str(PREG))
def press(mode, *more):
    preg["agents"]["alpha"]["onResume"] = [sys.executable, str(prog), mode]; PREG.write_text(json.dumps(preg))
    if not more:
        ph.hold("alpha", "needs-permission", "go?")
    t0 = time.time(); r = bo_cli("resume", "alpha", "--by", "human", *more, env=penv); return r[1], time.time() - t0
def settle(*want):
    for _ in range(100):
        if (ph.ping("alpha") or {}).get("status") in want: break
        threading.Event().wait(0.1)                   # (time.sleep is a fake by now)
    return ph.ping("alpha")
(pgh / "state" / "agent-sessions.json").unlink(); ph.saw_session("alpha", "conv-9", browser=True)
p_ok, _ = press("ok"); s_ok = settle("sent"); got_ = json.loads(outf.read_text()) if outf.exists() else []; outf.unlink(missing_ok=True)
p_twice = bo_cli("resume", "alpha", "--by", "human", env=penv)[1]; threading.Event().wait(0.5)
check("onResume: the text comes on its stdin and the session in its environment; a second click sends nothing",
      p_ok["status"] == "resumed" and p_ok["told"] in ("sending", "sent") and s_ok["status"] == "sent" and "pressed Continue" in got_[0] and got_[1:] == ["conv-9", "alpha", False]
      and p_twice == {"status": "not-held"} and not outf.exists(), (p_ok, s_ok, got_, p_twice))
press("fail"); s_fail = settle("failed"); p_again, _ = press("ok", "--again"); s_again = settle("sent")
check("onResume: a failure says so and can be sent again; the agent stays released",
      s_fail["status"] == "failed" and "3" in s_fail["why"] and p_again["status"] == "told-again" and s_again["status"] == "sent" and ph.get("alpha") is None, (s_fail, p_again, s_again))
p_hang, took_ = press("hang"); released = ph.get("alpha") is None; d_ = ph._read("holds.json")
ph.PING_TIMEOUT_S = 0.5; ph.hold("alpha", "stuck"); ph.resume("alpha", person=True, command=True); h_res = ph.send("alpha", [sys.executable, str(prog), "hang"])
check("onResume: one that hangs never delays the release, and is stopped after its time", p_hang["status"] == "resumed" and released and took_ < 10
      and h_res == "failed" and "more than" in ph.ping("alpha")["why"], (p_hang, took_, h_res))
seen_ = (pgh / "logs" / "receipts.jsonl").read_text() + json.dumps(bo_cli("holds", env=penv)[1]) + json.dumps(bo_cli("status", "alpha", env=penv)[1].get("hold") or {})
check("continue: no receipt or answer carries the conversation's name, the command or what it printed", '"ping"' in seen_ and not any(x in seen_ for x in ("conv-9", "chat:777", "tell.py", "KEY-123")), seen_[-600:])
bad_cmds = 0
for v in ("say hi", ["tell"], ["/x", 3], ["/x", "a\nb"], {"a": 1}):
    preg["agents"]["alpha"]["onResume"] = v; PREG.write_text(json.dumps(preg))
    try: bo.registry(PREG)
    except ValueError: bad_cmds += 1
check("onResume: only a list of words that starts with a full path is accepted", bad_cmds == 5, bad_cmds)
gs = load("rainbowomma-guard.py"); (pgh / "state" / "agent-sessions.json").unlink(); os.environ["RAINBOW_AGENT"] = "alpha"; gs.track = lambda me: None
try:
    gs.judge({"tool_name": "Bash", "session_id": "S-chat", "tool_input": {"command": "ls"}}); gs.judge({"tool_name": "mcp__playwright__click", "session_id": "S-web", "tool_input": {}})
    gs.judge({"tool_name": "Bash", "session_id": "S-ask", "tool_input": {"command": "browser-owner ask alpha --why x"}})
finally:
    os.environ.pop("RAINBOW_AGENT")
rows_ = {r["session"]: bool(r.get("browserAt")) for r in ph._read("agent-sessions.json")["alpha"]}
check("guard: remembers which session works the agent's browser (or asked its person)", rows_ == {"S-chat": False, "S-web": True, "S-ask": True}, rows_)
mt2 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {}, {"alpha": {"status": "no-answer"}})
check("menu bar: after Continue it says what became of it, with one more try when there was no answer",
      hmb.t("mb.ping_no-answer") in mt2 and "param5=--again" in mt2 and all("mb.ping_" + s in hmb.sys.modules["rainbow_i18n"].M for s in
      ("sending", "sent", "continuing", "no-answer", "failed", "gone", "no-session", "not-configured")), mt2)
os.environ["RAINBOW_HOME"] = _old_rh

# a Chrome signed in to Google keeps its bookmarks in AccountBookmarks — with no Bookmarks file, or beside one
ac_dir = tmp / "human-account-bm"; (ac_dir / "Default").mkdir(parents=True)
(ac_dir / "Local State").write_text(json.dumps({"profile": {"last_used": ""}}))
def acc(bar):
    return {"version": 1, "roots": {"bookmark_bar": {"type": "folder", "name": "bar", "children": bar},
                                    "other": {"type": "folder", "name": "o", "children": []}, "synced": {"type": "folder", "name": "s", "children": []}}}
(ac_dir / "Default" / "AccountBookmarks").write_text(json.dumps(acc([bm("s1", "Synced", "https://synced.example/")])))
aca = {"name": "alpha", "label": "Alpha", "profile": str(tmp / "bm-acc-alpha")}
r_acc = bo.sync_bookmarks(aca, {}, ac_dir)
bar_acc = [c["guid"] for c in json.loads((Path(aca["profile"]) / "Default" / "Bookmarks").read_text())["roots"]["bookmark_bar"]["children"]]
(ac_dir / "Default" / "Bookmarks").write_text(json.dumps(acc([bm("l1", "Local", "https://local.example/"), bm("s1", "Synced", "https://synced.example/")])))
r_both = bo.sync_bookmarks(aca, {}, ac_dir)
bar_both = [c["guid"] for c in json.loads((Path(aca["profile"]) / "Default" / "Bookmarks").read_text())["roots"]["bookmark_bar"]["children"]]
check("bookmarks: a Chrome signed in to Google (AccountBookmarks, no Bookmarks file) is copied too; with both, the local ones first, then the account's not already there",
      r_acc["status"] == "synced" and bar_acc == ["s1"] and r_both["status"] == "synced" and bar_both == ["l1", "s1"], (r_acc, bar_acc, r_both, bar_both))

dj = load("rainbowomma-doctor.py"); djl = tmp / "doctor-la"; djl.mkdir()
import plistlib as _pl
(djl / "com.example.old-heal.plist").write_bytes(_pl.dumps({"Label": "com.example.old-heal", "ProgramArguments": ["/bin/bash", "/x/bin/browser-owner", "heal", "--scheduled"]}))
check("doctor: a job running the same work under another name counts as there (named), like install.sh; a missing one is still missing",
      dj.job_scheduled(djl, "com.rainbowomma.heal") == "com.example.old-heal" and dj.job_scheduled(djl, "com.rainbowomma.agent-office-sweep") is False,
      (dj.job_scheduled(djl, "com.rainbowomma.heal"),))

dkf = tmp / "dock-nfd"; dkf.mkdir()
(dkf / unicodedata.normalize("NFD", "1 · צ׳רלי — דפדפן סוכן.app")).mkdir()
(dkf / "2 · Alpha — agent browser.app").mkdir()
dm_ = bo.dock_missing({"a": {"label": "Alpha"}, "c": {"label": "צ׳רלי"}, "b": {"label": "Bravo"}}, dkf)
dd_ = load("rainbowomma-doctor.py"); dd_.MAC = False
dchk = [c for c in dd_.checks({"a": {"label": "Alpha"}, "b": {"label": "Bravo"}}) if c["check"] == dd_.t("dr.dock")] if hasattr(dd_, "checks") else None
check("Dock group: an agent without its applet is named — the same answer in heal and in the doctor; a name the Mac stored decomposed still matches",
      dm_ == ["Bravo"], (dm_, dchk))

mbd = load("rainbowomma-doctor.py"); mbr = tmp / "mb-home"; (mbr / "swiftbar").mkdir(parents=True)
mb_none = mbd.menubar_state(mbr, apps=())
(mbr / "swiftbar" / "rainbowomma.10s.sh").write_text("#!/bin/bash\n")
fake_sb = tmp / "SwiftBar.app"
mb_plugin = mbd.menubar_state(mbr, apps=(str(fake_sb),)); fake_sb.mkdir()
mb_ok = mbd.menubar_state(mbr, apps=(str(fake_sb),))
check("doctor: the menu bar script without SwiftBar is named (it shows nothing on its own), with the brew line and the folder to choose",
      mb_none["plugin"] is None and mb_plugin["plugin"] and not mb_plugin["swiftbar"] and mb_ok["swiftbar"]
      and "brew install --cask swiftbar" in mbd.t("dr.menubar_fix", folder="x"), (mb_none, mb_plugin, mb_ok))

# a WORKING agent is held too: commands every 0.2 s, the person clicks 1 s in — held at the next check (≤ 2 s)
wb_ = cbm.Broker(brow, tmp / "hold-busy"); wsent = []; wb_.to_browser = lambda m: wsent.append(m)
wb_.proc = FakeProc(); wb_._here = (time.time(), False); cbm.rainbow_hold.resume("alpha")
t0_ = [time.time()]; clock_ = {"now": t0_[0], "click_at": None}
real_time_ = cbm.time.time
cbm.time.time = lambda: clock_["now"]
cbm.rainbow_hold.CLICK = lambda: ((clock_["now"] - clock_["click_at"]) if clock_["click_at"] else 9999.0, 4242)
wcl = FakeClient(); held_at = None
try:
    for k in range(20):                                   # 4 s of work, a command every 0.2 s
        clock_["now"] = t0_[0] + 0.2 * k
        if k == 5:
            clock_["click_at"] = clock_["now"]            # the person clicks 1 s in
        wb_.from_client(wcl, {"id": 100 + k, "method": "Page.navigate", "params": {"url": "https://x.example/"}, "sessionId": "S"})
        if held_at is None and wcl.got and "error" in wcl.got[-1]:
            held_at = 0.2 * k
finally:
    cbm.time.time = real_time_; cbm.rainbow_hold.CLICK = None; cbm.rainbow_hold.resume("alpha")
check("broker: an agent that is busy (a command every 0.2 s) is held within 2 s of the person's click — a click is compared to the last clean check, not to the last command",
      held_at is not None and 1.0 <= held_at <= 3.0, (held_at, wcl.got[-3:]))

oh = load("browser-owner.py"); oh.healthy = lambda a, timeout=2.0: True; oh.auth_sites = lambda path=None: []
class HeldCDP:
    def __enter__(self):
        oh.rainbow_hold.hold("alpha", "intervened", "clicked", by="click"); return self
    def __exit__(self, *e):
        return False
    def call(self, m, params=None, sid=None):
        if m == "Target.getTargets":
            return {"targetInfos": []}
        raise OSError("cdp Target.createTarget: RainbowOMMA: wait")
oh.cdp_for = lambda a, timeout=5.0: HeldCDP()
c_oh, r_oh = oh.do_open({"name": "alpha", "label": "Alpha", "port": 9222, "log": str(tmp / "oh.log")}, "https://x.example/", "alpha")
oh.rainbow_hold.resume("alpha")
check("browser-owner open, held by the broker mid-call: a clean held answer (exit 2, what to do), not an unexpected error",
      c_oh == 2 and r_oh["status"] == "held" and "browser-owner resume alpha" in r_oh["why"], (c_oh, r_oh))

# review fixes: a held agent can't close the tab or browser being fixed; Continue isn't undone by the same old click;
# a held agent's browser is never idle-stopped or closed by finish
fh = cbm.Broker(brow, tmp / "held-close"); fsent = []; fh.to_browser = lambda m: fsent.append(m); fh.proc = FakeProc()
cbm.rainbow_hold.hold("alpha", "stuck", "test")
fcl2 = FakeClient()
for i_, m_ in enumerate(["Page.navigate", "Input.dispatchMouseEvent", "Runtime.evaluate", "Target.closeTarget", "Browser.close", "Target.getTargets", "Page.enable"]):
    fh.from_client(fcl2, {"id": i_, "method": m_, "params": {}})
refused_ = sorted(g["id"] for g in fcl2.got if "error" in g)
check("held: navigating, typing, running code, closing the tab or the browser are all refused; only reads and setup pass",
      refused_ == [0, 1, 2, 3, 4] and [m["method"] for m in fsent] == ["Target.getTargets", "Page.enable"], (refused_, fsent))
cbm.rainbow_hold.resume("alpha")
rb_ = cbm.Broker(brow, tmp / "held-resume"); rsent = []; rb_.to_browser = lambda m: rsent.append(m); rb_.proc = FakeProc()
rb_.quiet_since = time.time() - 60; rb_._here = (time.time(), False)
cbm.rainbow_hold.CLICK = lambda: (20.0, 4242)        # the click that held it, 20 s ago — before Continue
rcl = FakeClient(); rb_.from_client(rcl, {"id": 1, "method": "Page.navigate", "params": {}})
cbm.rainbow_hold.CLICK = None
check("resume: after Continue, the same old click (still the last mouse-down, its Chrome still in front) doesn't hold it again",
      not rcl.got and [m["method"] for m in rsent] == ["Page.navigate"] and cbm.rainbow_hold.get("alpha") is None, (rcl.got, rsent))
hf = load("browser-owner.py"); hf.SHARED = tmp / "held-finish"; hf.SHARED.mkdir()
hf.view = lambda a, st=None, rows=None: {"status": "up"}; hf.processes = lambda: []
hf.tree_of = lambda a, rows: ([1], [1, 2]); hk_ = []; hf.terminate_tree = lambda tree, rows=None, grace=8.0: hk_.append(tree) or setattr(hf, "tree_of", lambda a, rows: ([], [])) or []
hf.log = lambda a, m: None; hf.AUTH_LEASES = lambda: {}
hfa = dict(CHARLIE_A, state=str(tmp / "held-finish.json"), peers=["charlie"], idleMinutes=5)
hf.rainbow_hold.hold("charlie", "intervened", "clicked", by="click")
f_held = hf.do_finish(hfa, "charlie"); i_held = hf.do_idle_stop(hfa, "auto-idle")
s_held = hf.do_stop(hfa, "human")
check("held: finish and idle-stop leave a waiting agent's browser as it is (said why); the person's own stop closes it and lifts the hold",
      f_held[1]["status"] == "kept" and i_held[0] == 2 and len(hk_) == 1 and s_held[1]["status"] == "stopped"
      and hf.rainbow_hold.get("charlie") is None, (f_held, i_held, s_held, hk_))

# a second client's command during a slow click check waits for its answer — it is never let through meanwhile
sb2 = cbm.Broker(brow, tmp / "held-race"); s2sent = []; sb2.to_browser = lambda m: s2sent.append(m); sb2.proc = FakeProc()
sb2.quiet_since = time.time() - 60; sb2._here = (time.time(), False)
_hd = cbm.rainbow_hold._read("holds.json"); _hd.pop("_resumed", None); cbm.rainbow_hold._write("holds.json", _hd)
def slow_click():
    time.sleep(0.4); return (5.0, 4242)
cbm.rainbow_hold.CLICK = slow_click
ca2, cb3 = FakeClient(), FakeClient()
th1 = threading.Thread(target=sb2.from_client, args=(ca2, {"id": 1, "method": "Page.navigate", "params": {}}))
th2 = threading.Thread(target=sb2.from_client, args=(cb3, {"id": 2, "method": "Input.insertText", "params": {}}))
th1.start(); time.sleep(0.05); th2.start(); th1.join(5); th2.join(5)
cbm.rainbow_hold.CLICK = None; cbm.rainbow_hold.resume("alpha")
check("held: a command from a second client during the click check in flight waits for it, and is refused too — nothing slips through",
      "error" in ca2.got[0] and "error" in cb3.got[0] and not s2sent, (ca2.got, cb3.got, s2sent))
# bookmarks, from a code review: an agent's bookmark inside a folder that came from the person is kept; a folder in both
# files is merged; a file with no bar is never a reason to wipe
rv = tmp / "bm-review"; (rv / "Default").mkdir(parents=True)
(rv / "Local State").write_text(json.dumps({"profile": {"last_used": "Default"}}))
def fold(guid, name, kids):
    return {"type": "folder", "guid": guid, "name": name, "children": kids}
def roots_(bar):
    return {"version": 1, "roots": {"bookmark_bar": fold("bar", "bar", bar), "other": fold("oth", "o", []), "synced": fold("syn", "s", [])}}
(rv / "Default" / "Bookmarks").write_text(json.dumps(roots_([fold("F", "Work", [bm("w1", "W1", "https://w1.example/")])])))
(rv / "Default" / "AccountBookmarks").write_text(json.dumps(roots_([fold("F", "Work", [bm("w2", "W2", "https://w2.example/")])])))
rva = {"name": "alpha", "label": "Alpha", "profile": str(tmp / "bm-review-alpha")}; rst = {}
bo.sync_bookmarks(rva, rst, rv)
abm = Path(rva["profile"]) / "Default" / "Bookmarks"
d1 = json.loads(abm.read_text())
work = d1["roots"]["bookmark_bar"]["children"][0]
check("bookmarks: a folder in both Bookmarks and AccountBookmarks is merged — the children of each are kept",
      [c["guid"] for c in work["children"]] == ["w1", "w2"], work)
work["children"].append(bm("mine1", "Mine", "https://mine.example/")); abm.write_text(json.dumps(d1))
bo.sync_bookmarks(rva, rst, rv)
d2 = json.loads(abm.read_text())
own_f = [c for c in d2["roots"]["other"]["children"] if c["name"] == bo.t("bo.own_bookmarks", label="Alpha")]
check("bookmarks: a bookmark the agent added inside a folder from the person survives the next start (in its own folder)",
      own_f and [c["guid"] for c in own_f[0]["children"]] == ["mine1"], d2["roots"])
before_ = abm.read_text()
(rv / "Default" / "Bookmarks").write_text(json.dumps({"roots": {}})); (rv / "Default" / "AccountBookmarks").unlink()
r_empty = bo.sync_bookmarks(rva, rst, rv)
check("bookmarks: a source with no bookmarks bar (valid JSON, empty roots) is skipped — the agent's bookmarks are left as they are",
      r_empty["status"] == "skipped" and abm.read_text() == before_, r_empty)
# broker, from a code review: a client that stops reading never blocks the others; the token is never empty; a session
# whose client left isn't broadcast
import socket as _sk
slow_a, slow_b = _sk.socketpair(); fast_a, fast_b = _sk.socketpair()
slow_a.setsockopt(_sk.SOL_SOCKET, _sk.SO_SNDBUF, 4096)
slow_c, fast_c = cbm.Client(slow_a), cbm.Client(fast_a)
t_send = time.time()
slow_c.send({"id": 1, "result": {"data": "x" * (2 * 1024 * 1024)}})      # a big result nobody reads
fast_c.send({"id": 2, "result": {"ok": True}})
fast_b.settimeout(3)
got_fast = fast_b.recv(4096)
check("broker: a client that stops reading (a 2 MiB result unread) holds up nobody — the next client's answer arrives at once, and the send itself never waited",
      b'"ok": true' in got_fast and time.time() - t_send < 2, (time.time() - t_send, got_fast[:60]))
for x_ in (slow_a, slow_b, fast_a, fast_b):
    x_.close()
class QuickClient(cbm.Client):
    WRITE_TIMEOUT_S = 0.3
idle_a, idle_b = _sk.socketpair(); full_a, full_b = _sk.socketpair(); full_a.setsockopt(_sk.SOL_SOCKET, _sk.SO_SNDBUF, 4096)
idle_c, full_c, idle_got = QuickClient(idle_a), QuickClient(full_a), []
idle_c.send({"id": 1}); idle_b.settimeout(5); idle_b.recv(4096)           # answered once: the write deadline is in force
def idle_read():
    try:
        idle_got.append(idle_a.recv(4096))
    except OSError as exc:
        idle_got.append(exc)
idle_t = threading.Thread(target=idle_read, daemon=True); idle_t.start()
full_c.send({"data": "x" * (2 * 1024 * 1024)})
idle_t.join(1.2); idle_quiet = list(idle_got)
idle_b.sendall(b"still here"); idle_t.join(5)
check("broker: a client that sends nothing for longer than the write deadline stays connected, and is heard when it speaks",
      idle_quiet == [] and idle_got == [b"still here"] and idle_c.open, (idle_quiet, idle_got))
check("broker: a client that reads nothing until the write deadline is dropped", not full_c.open)
for x_ in (idle_a, idle_b, full_a, full_b):
    x_.close()
tk_home = tmp / "token-home"
cbm.folder(tk_home, "alpha").mkdir(parents=True); cbm.token_path(tk_home, "alpha").write_text("")
tk1 = cbm.ensure_token(tk_home, "alpha"); tk2 = cbm.ensure_token(tk_home, "alpha")
check("broker: an empty token file (a crash in the middle, an older version) is replaced, never handed out; the token then stays the same",
      tk1 and tk1 == tk2 and (cbm.token_path(tk_home, "alpha").stat().st_mode & 0o077) == 0, (tk1, tk2))
eb = cbm.Broker(brow, tmp / "events-home"); ec = FakeClient(); eb.clients = {ec}
eb.from_browser({"method": "Page.frameNavigated", "sessionId": "GONE", "params": {}})
eb.from_browser({"method": "Target.targetCreated", "params": {}})
check("broker: an event of a session no client owns (its client left) is dropped, not broadcast; browser-wide events still go to everyone",
      [m["method"] for m in ec.got] == ["Target.targetCreated"], ec.got)

rpa = load("rainbow_presence.py"); act_home = tmp / "act-home"
_old_home = os.environ.get("RAINBOW_HOME"); os.environ["RAINBOW_HOME"] = str(act_home)
try:
    ths = [threading.Thread(target=rpa.stamp_activity, args=(f"agent{i}", "cdp: Page.navigate", 1000.0 + i)) for i in range(12)]
    for th in ths: th.start()
    for th in ths: th.join(5)
    stamped = json.loads((act_home / "state" / "browser-activity.json").read_text())
finally:
    os.environ["RAINBOW_HOME"] = _old_home
check("activity stamps: twelve agents stamping at once — none is lost (the file is written under a lock)",
      sorted(stamped) == sorted(f"agent{i}" for i in range(12)), sorted(stamped))
# the rest of the review: the installer keeps a tool you edited; a job file must be a real job; a pipe address must carry
# the agent's own token; closing a background tab changes nothing in the tab-focus extension
edited = fake_home / "bin" / "port-owner"; edited.write_text(edited.read_text() + "\n# my local change\n")
r_ed = subprocess.run(["bash", installer], capture_output=True, text=True,
                      env=dict(os.environ, HOME=str(fake_home), RAINBOW_INSTALL_ANY_OS="1", RAINBOW_INSTALL_NO_LAUNCHCTL="1"))
saved_ = sorted(Path(os.environ["RAINBOW_HOME"]).glob("backup/*/port-owner")) + sorted((fake_home / ".rainbowomma").glob("backup/*/port-owner"))
saved_ = [x for x in saved_ if "# my local change" in x.read_text()]
check("install: a tool this installer put in place and you edited since is saved first (yours), not overwritten silently",
      r_ed.returncode == 0 and "your own port-owner" in r_ed.stdout and saved_ and "# my local change" in saved_[0].read_text(),
      (r_ed.returncode, [ln for ln in r_ed.stdout.splitlines() if "tools into" in ln or "your own" in ln], saved_))
jd2 = load("rainbowomma-doctor.py"); jl2 = tmp / "doctor-la2"; jl2.mkdir()
(jl2 / "com.rainbowomma.heal.plist").write_text("not even a plist")
check("doctor: a file with the job's name that isn't a real job for that work doesn't count as scheduled",
      jd2.job_scheduled(jl2, "com.rainbowomma.heal") is False)
jd2.TOKEN = lambda agent: "s3cret"
oks = [jd2.pipe_url_ok(u_, "alpha", 9230) for u_ in ("ws://127.0.0.1:9230/devtools/browser/s3cret", "http://127.0.0.1:9230/devtools/browser/s3cret",
                                                    "ws://127.0.0.1:9230/devtools/browser/wrong", "ws://127.0.0.1:9231/devtools/browser/s3cret")]
check("doctor: a pipe-mode address passes only as ws:// to the agent's own port with its own token; the token is never shown",
      oks == [True, False, False, False] and "s3cret" not in jd2.redact("ws://127.0.0.1:9230/devtools/browser/s3cret"), oks)
node_ = shutil.which("node")
if node_:
    tf_ = load("rainbow_tabfocus.py")
    harness = """
const L = {}; const calls = [];
const ev = n => ({addListener: f => { L[n] = f; }});
const chrome = {tabs: {onCreated: ev('c'), onActivated: ev('a'), onRemoved: ev('r'),
  update: (id) => { calls.push(id); return Promise.resolve(); }, get: () => Promise.resolve({})}, webNavigation: {onCommitted: ev('n')}};
""" + tf_.WORKER + """
L.a({tabId: 1, windowId: 9}); L.a({tabId: 2, windowId: 9}); L.a({tabId: 3, windowId: 9});
L.r(1, {windowId: 9, isWindowClosing: false});          // a background tab closes: nothing
setTimeout(() => { L.r(3, {windowId: 9, isWindowClosing: false}); setTimeout(() => console.log(JSON.stringify(calls)), 120); }, 400);
"""
    r_node = subprocess.run([node_, "-e", harness], capture_output=True, text=True, timeout=20)
    check("tab focus: a background tab closing changes nothing; the shown tab closing brings back the one worked in before it",
          r_node.stdout.strip() == "[2]", (r_node.stdout, r_node.stderr[-300:]))

# ── review round 13/12: R01–R07 ──
import socket as _so, threading as _th
# R01: the doctor never shows a pipe token, whether the Hermes address is right or wrong
_SECRET = "s3cr3t-tok-0123456789"
_tok0 = rdh.TOKEN; rdh.TOKEN = lambda a_: _SECRET
_r01 = [rdh.hermes_findings({"alpha": {"port": 9222, "cdp": "pipe", "hermesConfig": "dummy"}},
                            read=lambda p_, h_=h_: f"browser:\n  cdp_url: ws://{h_}/devtools/browser/{_SECRET}\n")
        for h_ in ("127.0.0.1:9222", "example.invalid:9222")]
rdh.TOKEN = _tok0
check("R01 doctor: a pipe broker's token is never printed — not for a right address, not for a wrong one",
      _r01[0] and _r01[0][0]["ok"] and _r01[1] and not _r01[1][0]["ok"] and _SECRET not in json.dumps(_r01, ensure_ascii=False), _r01)
# two clients at once: discovery and auto-attach belong to a browser session, as in Chrome — each client has its own
class SessionChrome:
    """what Chrome does with Target.* over one pipe: each handler (the pipe itself, or a browser session) keeps its own state"""
    def __init__(self, broker):
        self.b, self.n, self.targets, self.log = broker, 0, ["T1"], []
        self.h = {None: {"auto": False, "att": {}}}           # handler → does it auto-attach; session → target or "browser"
    def attach(self, h, target):
        self.n += 1; sid = f"S{self.n}"; self.h[h]["att"][sid] = target
        self.say({"method": "Target.attachedToTarget", "params": {"sessionId": sid, "targetInfo": {"targetId": target}}}, h)
        return sid
    def say(self, m, h):
        self.b.from_browser({**m, **({"sessionId": h} if h else {})})
    def drop(self, sid):
        for child in list(self.h.pop(sid, {"att": {}})["att"]):
            self.drop(child)
    def sessions(self):
        return sorted(t for h in self.h.values() for t in h["att"].values())
    def take(self, m):
        meth, h, p, res = m["method"], m.get("sessionId"), m["params"], {}
        self.log.append(m)
        if h is not None and h not in self.h:                 # a page's session
            return self.say({"id": m["id"], "result": {"on": h}}, h)
        if meth == "Target.attachToBrowserTarget":
            res = {"sessionId": self.attach(h, "browser")}; self.h[res["sessionId"]] = {"auto": False, "att": {}}
        elif meth == "Target.setAutoAttach":
            self.h[h]["auto"] = True
            [self.attach(h, t) for t in self.targets if t not in self.h[h]["att"].values()]
        elif meth == "Target.createTarget":
            t = f"T{len(self.targets) + 1}"; self.targets.append(t); res = {"targetId": t}
            [self.attach(x, t) for x in list(self.h) if self.h[x]["auto"]]
        elif meth == "Target.detachFromTarget":
            if self.h[h]["att"].pop(p["sessionId"], None):
                self.drop(p["sessionId"])
        self.say({"id": m["id"], "result": res}, h)
def ws_client(broker):
    near, far = _sk.socketpair()
    _th.Thread(target=broker.handle, args=(far, True), daemon=True).start()
    near.sendall(b"GET /devtools/browser/rainbowomma HTTP/1.1\r\nUpgrade: websocket\r\nSec-WebSocket-Key: fake\r\n\r\n")
    near.settimeout(3); buf = b""
    while b"\r\n\r\n" not in buf:
        buf += near.recv(1)
    return near
def ws_say(s, i, meth, sid=None, **params):
    d = json.dumps({"id": i, "method": meth, "params": params, **({"sessionId": sid} if sid else {})}).encode()
    s.sendall(bytes([0x81, 0x80 | 126]) + struct_.pack(">H", len(d)) + b"\0\0\0\0" + d)
def ws_until(s, i):
    """everything up to the answer to request i (never waits longer than the socket's timeout)"""
    def need(n):
        b_ = b""
        while len(b_) < n:
            x_ = s.recv(n - len(b_))
            if not x_:
                raise OSError("closed")
            b_ += x_
        return b_
    out = []
    try:
        while not out or out[-1].get("id") != i:
            n = need(2)[1]; n = struct_.unpack(">H", need(2))[0] if n == 126 else n
            out.append(json.loads(need(n)))
    except OSError:
        out.append({"timeout": True})
    return out
import struct as struct_
def attached(ms):
    return [m["params"]["targetInfo"]["targetId"] for m in ms if m.get("method") == "Target.attachedToTarget"]
tb = cbm.Broker(brow, tmp / "two-home"); tb.held = lambda m: None; tb._here = (time.time() + 999, False)
tch = SessionChrome(tb); tb.to_browser = tch.take
wa = ws_client(tb); ws_say(wa, 1, "Target.setAutoAttach", autoAttach=True, flatten=True); a1 = ws_until(wa, 1)
wb = ws_client(tb); ws_say(wb, 1, "Target.setAutoAttach", autoAttach=True, flatten=True); b1 = ws_until(wb, 1)
check("broker: a second client that auto-attaches gets the pages the first one already has, each its own session",
      attached(a1) == attached(b1) == ["T1"] and a1[0]["params"]["sessionId"] != b1[0]["params"]["sessionId"], (a1, b1))
check("broker: a client's own browser session stays inside the broker — its answers and events look like a plain connection's",
      not any("sessionId" in m for m in a1 + b1) and "browser" not in attached(a1 + b1), (a1, b1))
ws_say(wb, 2, "Target.createTarget", url="about:blank"); b2 = ws_until(wb, 2); ws_say(wa, 2, "Browser.getVersion"); a2 = ws_until(wa, 2)
check("broker: a page one client opens reaches both, once each", attached(a2) == attached(b2) == ["T2"] and b2[-1]["result"] == {"targetId": "T2"}, (a2, b2))
pa_s = a1[0]["params"]["sessionId"]; ws_say(wa, 3, "Page.enable", pa_s); a3 = ws_until(wa, 3)
check("broker: a page's own session keeps its id", a3[-1] == {"id": 3, "result": {"on": pa_s}, "sessionId": pa_s}, a3)
wa.close()
for _ in range(100):
    if len(tch.sessions()) == 3: break
    _th.Event().wait(0.02)
ws_say(wb, 4, "Target.createTarget", url="about:blank"); b4 = ws_until(wb, 4)
check("broker: when a client leaves, its sessions end in Chrome and the other's go on", tch.sessions() == ["T1", "T2", "T3", "browser"] and attached(b4) == ["T3"], (tch.sessions(), b4))
wb.close()
late = cbm.Broker(brow, tmp / "late-home"); late_sent = []; late.to_browser = late_sent.append
lc = FakeClient(); late.own_session(lc); lc.ready = _th.Event(); lc.open = False
late.from_browser({"id": late_sent[0]["id"], "result": {"sessionId": "SX"}})
for _ in range(100):
    if len(late_sent) == 2: break
    _th.Event().wait(0.02)
check("broker: a client gone before Chrome answered leaves no session behind", late_sent[-1]["method"] == "Target.detachFromTarget"
      and late_sent[-1]["params"] == {"sessionId": "SX"} and not late.owner, late_sent)
# what the broker answers by itself, to a client on the port (Playwright, puppeteer) and to RainbowOMMA's own tools
ob = cbm.Broker(brow, tmp / "own-home"); ob_sent = []; ob.to_browser = ob_sent.append; ob._here = (time.time() + 999, True)
oc, ol = FakeClient(), FakeClient(); oc.local, ol.local = False, True; ob.owner.update(P1=oc, P2=oc, L1=ol)
ob.from_client(oc, {"id": 1, "method": "Page.bringToFront", "sessionId": "P1"}); ob.from_client(oc, {"id": 2, "method": "Target.activateTarget"})
check("broker: its own answers carry the request's sessionId, as Chrome's do, and none when there was none",
      oc.got == [{"id": 1, "sessionId": "P1", "result": {}}, {"id": 2, "result": {}}] and not ob_sent, oc.got)
def ctx_ev(sid, i, what="Created"):
    return {"method": f"Runtime.executionContext{what}", "sessionId": sid, "params": {"context": {"id": i}} if what == "Created" else {"executionContextId": i}}
for ev_ in (ctx_ev("P1", 1), ctx_ev("P1", 2), ctx_ev("P1", 1, "Destroyed"), ctx_ev("P2", 7)):
    ob.from_browser(ev_)
oc.got.clear(); hold_now = [{"state": "stuck"}]; _hget = cbm.rainbow_hold.get
cbm.rainbow_hold.get = lambda name: hold_now[0]
for c__, i_, me_, si_ in ((oc, 3, "Page.navigate", "P1"), (oc, 4, "Runtime.callFunctionOn", "P2"), (oc, 5, "Runtime.evaluate", "P1"), (ol, 6, "Runtime.evaluate", "L1")):
    ob.from_client(c__, {"id": i_, "method": me_, "sessionId": si_, "params": {}})
g3, g4, g5 = oc.got; ex_ = g5["result"]["exceptionDetails"]["exception"]
check("broker: a held command is refused in its own session; refused code reads as an exception in the page (a tool of ours gets an error)",
      (g3["id"], g3["sessionId"]) == (3, "P1") and "browser-owner resume alpha" in g3["error"]["message"] and g4["sessionId"] == "P2" and "exceptionDetails" in g4["result"]
      and "browser-owner resume alpha" in ex_["description"] and "error" not in g5 and ol.got[0]["sessionId"] == "L1" and "error" in ol.got[0] and not ob_sent, (oc.got, ol.got))
oc.got.clear(); _th.Event().wait(0.6); still = list(oc.got); hold_now[0] = None
for _ in range(100):
    if len(oc.got) >= 2: break
    _th.Event().wait(0.02)
_th.Event().wait(0.4)
check("broker: when the hold ends, a page whose helper script was refused is told its live contexts anew — once, and no other page",
      not still and oc.got == [{"method": "Runtime.executionContextsCleared", "params": {}, "sessionId": "P1"}, ctx_ev("P1", 2)], (still, oc.got))
cbm.rainbow_hold.get = _hget
# ── keepWarm: an agent's sites stay signed in while it waits; the broker does it, with code of its own ──
kwm = cbm.rainbow_keepwarm; KW_U = "https://portal.example/home"
def kw_bad(**k):
    try:
        kwm.rules([{"match": "portal.example", "url": KW_U, **k}]); return False
    except ValueError:
        return True
kw1 = kwm.rules([{"match": "portal.example", "url": KW_U}])[0]
check("keepWarm: a row is checked — https on that exact host, 2 to 240 minutes, plain texts, no key it doesn't know",
      kw1["everyMinutes"] == 7 and kw1["origin"] == "https://portal.example" and not kw1["idleEvents"] and kwm.rules(None) == []
      and all(kw_bad(**k) for k in ({"url": "http://portal.example/"}, {"url": "https://other.example/"}, {"url": "https://a.portal.example/"},
              {"url": "https://portal.example@other.example/"}, {"url": "https://x@portal.example/"}, {"url": KW_U + "#a"}, {"url": KW_U + " b"},
              {"url": "https://portal.example\\@other.example/"}, {"url": 5}, {"match": "*.portal.example"}, {"everyMinutes": 1}, {"everyMinutes": True},
              {"everyMinutes": 2.5}, {"signedIn": ""}, {"signedOut": "x"}, {"skipWhenPath": ["forms"]}, {"idleEvents": 1}, {"code": "alert(1)"})))
kw_t = [{"type": "page", "url": u, "targetId": i} for i, u in (("h", "http://portal.example/"), ("s", "https://a.portal.example/"), ("p", "https://portal.example:8443/"),
        ("f", "https://portal.example/forms/1"), ("ok", "https://portal.example/x"))] + [{"type": "iframe", "url": KW_U, "targetId": "i"}]
kw_skip = {**kw1, "skipWhenPath": ["/forms/"]}
check("keepWarm: only an open page on that very origin, and not one on a path to leave alone",
      kwm.tab_for(kw_skip, kw_t) == "ok" and kwm.tab_for(kw1, kw_t) == "f" and kwm.tab_for(kw_skip, kw_t[:4]) is None and kwm.tab_for(kw1, kw_t[-1:]) is None)
check("keepWarm: the page's code is fixed; a row's texts enter it as data only",
      kwm.expression({**kw1, "signedIn": '"});alert(1)//\u2028'}).startswith(kwm.CODE + "({") and '\\"});alert(1)//\\u2028"' in kwm.expression({**kw1, "signedIn": '"});alert(1)//\u2028'}))
kw_node = shutil.which("node")
if kw_node:                                   # the code itself, with a made-up page and answer
    def kw_js(url, status=200, text="home", **rule):
        page_ = {"origin": kw1["origin"], "pathname": "/home"}
        js = (f"globalThis.location={json.dumps(page_)};globalThis.fetch=async()=>({{url:{json.dumps(url)},status:{status},ok:{json.dumps(status < 400)},headers:new Headers(),"
              f"arrayBuffer:async()=>new TextEncoder().encode({json.dumps(text)}).buffer}});"
              + kwm.expression({**kw1, "signedOut": [], "signedIn": None, "skipWhenPath": [], "idleEvents": False, **rule}) + ".then(x=>console.log(x.result))")
        return _real_run([kw_node, "-e", js], capture_output=True, text=True, timeout=30).stdout.strip()
    kw_at = kw1["origin"] + "/home"
    kw_said = [kw_js(kw_at, signedOut=["/login"]), kw_js("", signedOut=["/login"]), kw_js("", signedOut=["/login"], signedIn="home"), kw_js("", signedIn="Sign out"),
               kw_js(kw1["origin"] + "/login", signedOut=["/login"]), kw_js(kw_at), kw_js("", status=500, signedOut=["/login"])]
    check("keep-warm: an answer without its address is no proof of being signed in, unless signedIn's text is in it",
          kw_said == ["ok", "unknown", "ok", "signed-out", "signed-out", "unknown", "error"], kw_said)
check("keep-warm: the browser itself stops a redirect to another origin (same-origin fetch: that site gets no request)",
      kwm.CODE.count("fetch(") == 1 and 'fetch(r.url, {method: "GET", mode: "same-origin", credentials: "same-origin"' in kwm.CODE)

class KwChrome:
    """answers the broker's own questions as Chrome does: a session of the browser, its tabs, a world, the page's answer"""
    def __init__(self, tabs, value={"result": "ok", "status": 200}, browser=True):
        self.tabs, self.value, self.browser, self.got, self.b, self.n, self.on_run = tabs, value, browser, [], None, 0, None
    def __call__(self, m):
        self.got.append(m); self.n += 1; me = m["method"]
        if me == "Runtime.evaluate" and self.on_run: self.on_run()
        if me == "Runtime.evaluate" and self.value is None: return
        res = {"Target.attachToBrowserTarget": {"sessionId": f"B{self.n}"}, "Target.getTargets": {"targetInfos": self.tabs}, "Target.attachToTarget": {"sessionId": f"T{self.n}"},
               "Page.createIsolatedWorld": {"executionContextId": 9}, "Runtime.evaluate": {"result": {"type": "object", "value": self.value}}}.get(me, {})
        ans = {"id": m["id"], **({"error": {"code": -1}} if me == "Target.attachToBrowserTarget" and not self.browser else {"result": res})}
        self.b.from_browser(ans)
    def ran(self): return [m for m in self.got if m["method"] == "Runtime.evaluate"]
def kw_setup(chrome, **row):
    b = cbm.Broker(brow, tmp / "kw-home"); chrome.b = b; b.to_browser = chrome; seen = []
    return b, kwm.Keeper("alpha", kwm.rules([{"match": "portal.example", "url": KW_U, **row}]), b.link, lambda **k: seen.append(k)), seen
rhx = cbm.rainbow_hold; rhx.resume("alpha"); act_f = cbm.rainbow_presence.activity_path()
kc = KwChrome(kw_t); kb, kk, kseen = kw_setup(kc, signedIn="Sign out"); kcl = FakeClient(); kcl.local = False; kb.clients.add(kcl); kcl.root = "R"
kk.tick(time.time() + 9999); free = list(kc.got)
act0 = act_f.read_bytes() if act_f.exists() else None
rhx.hold("alpha", "intervened", "a click"); hs = rhx.current("alpha")["since"]
kk.tick(hs + 7 * 60 - 1); early = list(kc.got); kk.tick(hs + 7 * 60 + 1); one = [m["method"] for m in kc.got]
kk.sent[0] = hs + 7 * 60 + 1; kk.tick(hs + 10 * 60); again = len(kc.ran()); kk.tick(hs + 14 * 60 + 2)
check("keepWarm: only while the agent is held; first a whole interval after the hold began, then an interval apart",
      not free and not early and again == 1 and len(kc.ran()) == 2, (free, early, one))
check("keepWarm: it only looks up the tabs, attaches, and runs its code in a world of its own — nothing that navigates, shows or closes",
      one == ["Target.attachToBrowserTarget", "Target.getTargets", "Target.attachToTarget", "Page.createIsolatedWorld", "Runtime.evaluate", "Target.detachFromTarget"]
      and kc.ran()[0]["params"]["contextId"] == 9 and not kb.pending and not kb.owner and not kcl.got, (one, kb.pending, kb.owner, kcl.got))
kst = json.loads((rhx.root() / "state" / "keepwarm.json").read_text())["alpha"]
check("keepWarm: it keeps when, the status and one word — no address; a receipt only when the word changes; it isn't the agent's activity, and the hold stays",
      set(kst[0]) == {"match", "at", "result", "status"} and (kst[0]["result"], kst[0]["status"]) == ("ok", 200) and kseen == [{"result": "ok", "site": "portal.example", "http": 200}]
      and (act_f.read_bytes() if act_f.exists() else None) == act0 and rhx.get("alpha")["state"] == "intervened" and kwm.last("alpha") == kst, (kst, kseen))
kc.got.clear(); kb.from_client(kcl, {"id": 5, "method": "Runtime.evaluate", "params": {"expression": "1"}, "sessionId": "P"}); kb.from_client(kcl, {"id": 6, "method": "Page.navigate", "params": {}, "sessionId": "P"})
check("keepWarm: the held agent's own evaluate and navigate are refused as before", not kc.got and "exceptionDetails" in kcl.got[0]["result"] and "error" in kcl.got[1], kcl.got)
kcl.got.clear(); kb.owner["P"] = kcl
kb.from_browser({"method": "Runtime.executionContextCreated", "sessionId": "P", "params": {"context": {"id": 9, "name": kwm.WORLD}}})
check("keepWarm: no client is told of the world the broker's code runs in", not kcl.got)
so = KwChrome(kw_t, {"result": "signed-out", "status": 200, "url": "https://secret.example/"}); _, sk, _ = kw_setup(so)
sk.tick(hs + 7 * 60 + 1); sk.sent[0] = hs; sk.tick(hs + 60 * 60); s1 = len(so.ran())
rhx.resume("alpha"); rhx.hold("alpha", "stuck", "x"); hs2 = rhx.current("alpha")["since"]; sk.tick(hs2 + 7 * 60 + 1)
check("keepWarm: signed out → nothing more until the next hold; whatever else the page answers is dropped",
      s1 == 1 and len(so.ran()) == 2 and "secret" not in (rhx.root() / "state" / "keepwarm.json").read_text(), len(so.ran()))
nt = KwChrome(kw_t[:3]); _, nk, nseen = kw_setup(nt); nk.tick(hs2 + 7 * 60 + 1); n1 = len(nt.got); nk.tick(hs2 + 7 * 60 + 6); n2 = len(nt.got); nk.tick(hs2 + 7 * 60 + 40)
check("keepWarm: no matching tab → nothing runs, and it looks again half a minute later", not nt.ran() and n1 == n2 < len(nt.got) and nseen[0]["result"] == "no-tab", nt.got)
nb = KwChrome(kw_t, browser=False); _, bk, _ = kw_setup(nb); bk.tick(hs2 + 7 * 60 + 1)
check("keepWarm: Chrome gives the broker no session of its own → nothing is done", {m["method"] for m in nb.got} == {"Target.attachToBrowserTarget"}, nb.got)
kwm.FETCH_TIMEOUT_S, _kft = -4.7, kwm.FETCH_TIMEOUT_S
to = KwChrome(kw_t, None); tb, tk, _ = kw_setup(to); t_was = kwm.last("alpha")[0]["at"]; tk.tick(hs2 + 7 * 60 + 1); t_got = kwm.last("alpha")[0]; kwm.FETCH_TIMEOUT_S = _kft
check("keepWarm: a page that never answers → error after the timeout, nothing left behind",
      to.ran() and t_got["result"] == "error" and t_got["at"] > t_was and not tb.pending and not tb.owner, t_got)
en = KwChrome(kw_t, None); _, ek, _ = kw_setup(en); en_was = kwm.last("alpha"); en.on_run = lambda: rhx.resume("alpha"); ek.tick(hs2 + 7 * 60 + 1)
check("keepWarm: the hold ends → it stops waiting at once and records nothing", en.ran() and kwm.last("alpha") == en_was and en.got[-1]["method"] == "Target.detachFromTarget", en.got)
for bad_ in ({"profileDirectory": "../x"}, {"profileDirectory": "a/b"}, {"profileDirectory": ""}, {"profileDirectory": "a..b"}, {"profileDirectory": 1}, {"keepWarm": [{"match": "a.example", "url": "http://a.example/"}]}):
    kreg = json.loads(REG.read_text()); kreg["agents"]["alpha"].update(bad_); kf = tmp / "kw-reg.json"; kf.write_text(json.dumps(kreg))
    try:
        bo.registry(kf); kmsg = ""
    except ValueError as exc:
        kmsg = str(exc)
    check(f"browsers.json: {json.dumps(bad_)[:60]} is refused, naming the agent", kmsg.startswith("alpha"), kmsg)
kreg = json.loads(REG.read_text()); kreg["agents"]["alpha"].update(profileDirectory="Profile 1", keepWarm=[{"match": "portal.example", "url": KW_U}]); kf.write_text(json.dumps(kreg))
pa, p0 = bo.registry(kf)["alpha"], bo.registry(REG)["alpha"]; pflag = "--profile-directory=Profile 1"
check("profileDirectory: Chrome opens that profile, on a port and on a pipe, and its files are the ones used; without it nothing changes",
      pflag in cbm.chrome_argv(pa) and pflag in bo.chrome_args(pa) and bo.prof_dir(pa).name == "Profile 1" and bo.prof_dir(p0).name == "Default"
      and [x for x in cbm.chrome_argv(pa) if x != pflag] == cbm.chrome_argv(p0) and [x for x in bo.chrome_args(pa) if x != pflag] == bo.chrome_args(p0)
      and pa["keepWarm"][0]["match"] == "portal.example" and p0["keepWarm"] == [])
import rainbow_hold as rh_, rainbow_presence as rp_
check("hold: a new page is let run while the agent waits (its tool attaches paused) — that isn't the agent working; running code still waits",
      rh_.allowed_while_held("Runtime.runIfWaitingForDebugger") and not rp_.counts_as_activity("Runtime.runIfWaitingForDebugger")
      and not rh_.allowed_while_held("Runtime.evaluate") and rp_.counts_as_activity("Runtime.evaluate"))
# R03: a WebSocket client that goes away takes its writer thread with it
_wexit = _th.Event()
class _WClient(cbm.Client):
    def _writer(self):
        try:
            super()._writer()
        finally:
            _wexit.set()
_cl0 = cbm.Client; cbm.Client = _WClient
_b3 = cbm.Broker(brow, tmp / "r03-home"); _b3.to_browser = lambda m: None
_s1, _s2 = _so.socketpair()
_t3 = _th.Thread(target=_b3.handle, args=(_s1, True), daemon=True); _t3.start()
_s2.sendall(b"GET /devtools/browser/rainbowomma HTTP/1.1\r\nUpgrade: websocket\r\nSec-WebSocket-Key: fake\r\n\r\n")
_resp = _s2.recv(4096); _s2.close()
check("R03 broker: a closed WebSocket client's writer thread ends (no thread piles up per health check)",
      _resp.startswith(b"HTTP/1.1 101") and _wexit.wait(0.5), _resp[:40])
cbm.Client = _cl0
# R04: a write into a full pipe never stops Chrome's answers from being routed
_b4 = cbm.Broker(brow, tmp / "r04-home"); _b4.to_chrome = 99
_gate4, _sent4 = _th.Event(), []
_ow = cbm.os.write
def _slow_write(fd, data):
    if fd == 99:
        _gate4.wait(2); return len(data)
    return _ow(fd, data)
cbm.os.write = _slow_write
_tw = _th.Thread(target=_b4.to_browser, args=({"id": 2, "method": "X"},), daemon=True); _tw.start(); time.sleep(0.05)
class _C4:
    def send(self, m): _sent4.append(m)
_b4.pending[1] = (_C4(), 99)
_tr = _th.Thread(target=_b4.from_browser, args=({"id": 1, "result": {}},), daemon=True); _tr.start(); _tr.join(0.3)
_routed = list(_sent4)
_gate4.set(); _tw.join(2); cbm.os.write = _ow
check("R04 broker: while a write into Chrome's pipe is blocked, an answer from Chrome still reaches its client (no deadlock)",
      _routed == [{"id": 99, "result": {}}], _routed)
# R05: two brokers writing the tab-focus extension at once both succeed
_tf5 = load("rainbow_tabfocus.py"); _d5 = tmp / "r05" / "tab-focus"
_bar5, _err5 = _th.Barrier(2), []
def _w5():
    try:
        _bar5.wait(2)
        for _ in range(30):
            _tf5.write(_d5)
    except Exception as e:
        _err5.append(repr(e))
_ts5 = [_th.Thread(target=_w5) for _ in range(2)]; [x.start() for x in _ts5]; [x.join(10) for x in _ts5]
check("R05 tab focus: two writers at once both succeed and leave exactly a valid manifest and worker, no temp files",
      not _err5 and sorted(x.name for x in _d5.iterdir()) == ["manifest.json", "worker.js"]
      and json.loads((_d5 / "manifest.json").read_text())["manifest_version"] == 3
      and not list(_d5.parent.glob("*.tmp")), (_err5, list(_d5.parent.iterdir())))
# R06: two panels editing the registry at once: both edits survive, no check files left behind
_reg6 = tmp / "r06-reg.json"; _reg6.write_text(REG.read_text())
_p6 = load("rainbow-panel.py"); _p6.bo.REGISTRY = _reg6
_err6 = []
def _w6(fn):
    try:
        def m(agents):
            fn(agents); time.sleep(0.2)        # both read before either writes, unless the writes are serialized
        _p6.write_registry(m)
    except Exception as e:
        _err6.append(repr(e))
_ts6 = [_th.Thread(target=_w6, args=(f_,)) for f_ in (lambda ag: ag["alpha"].update(color="#123456"),
                                                       lambda ag: ag["bravo"].update(label="Bravo Two"))]
[x.start() for x in _ts6]; [x.join(10) for x in _ts6]
_after6 = json.loads(_reg6.read_text())["agents"]
check("R06 panel: two writers at once → both the color and the label are kept; no check files remain",
      not _err6 and _after6["alpha"]["color"] == "#123456" and _after6["bravo"]["label"] == "Bravo Two"
      and not list(_reg6.parent.glob(".r06-reg.panel-check.*")), (_err6, _after6.get("alpha", {}).get("color"), _after6.get("bravo", {}).get("label")))
_bad6 = _reg6.read_bytes()
try:
    _p6.write_registry(lambda ag: ag["alpha"].update(port="nope")); _e6 = None
except Exception as e:
    _e6 = e
check("R06 panel: an invalid edit leaves the registry byte-for-byte as it was", _e6 is not None and _reg6.read_bytes() == _bad6, _e6)
# R02 + R07: a person's stop made while heal or the idle clock looks at the browser is never written over
_ra = dict(bo.registry(REG)["alpha"]); _ra["state"] = str(tmp / "r07-state.json"); _ra["lock"] = str(tmp / "r07.lock")
bo.save(_ra, {"theme": "old"})
_st7 = bo.load(_ra)                                  # the caller's snapshot, from before the stop
bo.save(_ra, {**bo.load(_ra), "offByHuman": True, "lastStop": {"by": "human"}})   # the person stops it now
_is0 = bo.idle_signals; bo.idle_signals = lambda a_: (False, "snap-new")
_last = bo.rainbow_presence.last_activity; bo.rainbow_presence.last_activity = lambda n_: None
bo.activity(_ra, _st7)
bo.idle_signals = _is0; bo.rainbow_presence.last_activity = _last
_s7 = bo.load(_ra)
check("R07 activity: a new tab fingerprint is merged into the state as it is now — the person's stop stays",
      _s7.get("offByHuman") is True and _s7.get("idleSnap") == "snap-new" and _s7.get("lastStop") == {"by": "human"}, _s7)
import fcntl as _fc
with bo.open_lock(_ra["lock"]) as _lk7:
    _fc.flock(_lk7, _fc.LOCK_EX)
    _t7 = time.time(); _ok7 = bo.merge_state(_ra, {"x": 1}, wait=0.3)
check("R07 merge_state: with the lock held elsewhere it gives up after its wait, writes nothing, never hangs",
      _ok7 is False and time.time() - _t7 < 1.5 and "x" not in bo.load(_ra))
# R02: heal reads the state again under the lock, so a stop committed during its look survives
_rb = dict(bo.registry(REG)["bravo"]); _rb["state"] = str(tmp / "r02-state.json"); _rb["lock"] = str(tmp / "r02.lock")
_rb.pop("managedBy", None); _rb.pop("noTheme", None)
bo.save(_rb, {"theme": "stale"})
_h0 = {k: getattr(bo, k) for k in ("auto_idle", "auto_update", "job_leftovers", "swap_alert", "theme_saved", "profile_unsafe",
                                    "view", "ensure_theme", "dock_missing", "chrome_version", "notify", "processes")}
bo.auto_idle = bo.auto_update = bo.job_leftovers = lambda reg_, *x: []
bo.swap_alert = lambda reg_: {}
bo.dock_missing = lambda reg_: []; bo.chrome_version = lambda: None; bo.notify = lambda *x, **k: None; bo.processes = lambda: []
def _human_stop(a_):                                # a real stop: takes the agent's lock (waits for it), then writes
    with bo.open_lock(a_["lock"]) as l_:
        _fc.flock(l_, _fc.LOCK_EX)
        bo.save(a_, {**bo.load(a_), "offByHuman": True, "lastStop": {"by": "human"}})
_stop2 = []
def _probe(a_):                                     # while heal looks at the profile, the person stops the browser
    t_ = _th.Thread(target=_human_stop, args=(a_,)); t_.start(); t_.join(0.3); _stop2.append(t_); return False
bo.theme_saved = lambda a_: False; bo.profile_unsafe = _probe
bo.view = lambda a_, st=None, rows=None: {"roots": [1], "profileBusy": False}
bo.ensure_theme = lambda a_, st_: "installed"
try:
    _hr = bo.heal({"bravo": _rb})
finally:
    for k_, v_ in _h0.items():
        setattr(bo, k_, v_)
[x.join(5) for x in _stop2]
_s2_ = bo.load(_rb)
check("R02 heal: a person's stop made while heal checks the theme is kept (its write is under the lock, on a fresh read)",
      _s2_.get("offByHuman") is True and _s2_.get("lastStop") == {"by": "human"} and _s2_.get("themePending") is True, (_s2_, _hr))

# ── tab health (#153): what each tab says when asked, two rounds before "doesn't answer", and where it shows ──
th = bo.rainbow_tabhealth
NOPROC = {"crash": "typed", "discarded": "reload", "held": None}      # a tab with no process → its page's transition in the history
class TabCdp:                                        # tabs by what they do; events and answers come as Chrome sends them
    def __init__(self, tabs, url="https://portal.example/a?private=1"):
        self.tabs, self.url, self.ids, self.sent, self.box, self.sk = tabs, url, 0, [], [], self
    def settimeout(self, s): pass
    def call(self, m, p=None, session=None):
        self.sent.append(m)
        if m == "Target.getTargets":
            return {"targetInfos": [{"targetId": t_, "type": "page", "url": self.url} for t_ in self.tabs]
                    + [{"targetId": "w", "type": "service_worker", "url": self.url}, {"targetId": "d", "type": "page", "url": "devtools://devtools/x"}]}
        if self.tabs[p["targetId"]] == "gone": raise OSError("cdp Target.attachToTarget: No target with given id found")
        return {"sessionId": "S" + p["targetId"]}
    def _send(self, m):
        self.sent.append(m["method"]); sid, does = m["sessionId"], self.tabs[m["sessionId"][1:]]
        if m["method"] == "Inspector.enable":
            self.box.append({"id": m["id"], "sessionId": sid, "result": {}})
            if does in NOPROC: self.box.append({"method": "Inspector.targetCrashed", "sessionId": sid, "params": {}})
        elif m["method"] == "Page.getNavigationHistory":
            self.box.append({"id": m["id"], "sessionId": sid, **({"error": {"message": "held"}} if NOPROC[does] is None else
                             {"result": {"currentIndex": 1, "entries": [{"transitionType": "reload" if NOPROC[does] == "typed" else "typed"}, {"transitionType": NOPROC[does]}]}})})
        elif does in ("ok", "slow"): self.box.append({"id": m["id"], "sessionId": sid, "result": {}})
        elif does == "leaving": self.box.append({"method": "Page.frameStartedNavigating", "sessionId": sid, "params": {}})
    def _recv_msg(self):
        if self.box: return self.box.pop(0)
        raise socket.timeout("timed out")
tc = TabCdp({"1": "ok", "2": "busy", "3": "crash", "4": "leaving", "5": "gone"}); th_r = th.ask(tc, 0.2)
check("tab health: a crash is what Chrome says, no answer is only 'silent', a tab on its way elsewhere is loading; one that closed meanwhile, workers and devtools aren't asked",
      {x["id"]: x["state"] for x in th_r} == {"1": "ok", "2": "silent", "3": "crashed", "4": "loading"} and {x["site"] for x in th_r} == {"portal.example"}, th_r)
check("tab health: every command but the history is one a held agent's browser allows, and none is the agent working",
      all((bo.rainbow_hold.allowed_while_held(m) or m == "Page.getNavigationHistory") and not bo.rainbow_presence.counts_as_activity(m) for m in tc.sent), tc.sent)
class DeadCdp(TabCdp):
    def call(self, m, p=None, session=None):
        if m != "Target.getTargets": raise OSError("cdp: closed")
        return super().call(m, p, session)
try: th.ask(DeadCdp({"1": "ok"}), 0.1); th_dead = "no error"
except OSError: th_dead = "raised"
check("tab health: a lost connection is no answer about the tabs", th_dead == "raised")
th_s = [{"id": "2", "site": "portal.example", "state": "silent"}, {"id": "1", "site": "portal.example", "state": "ok"}]
th_c = [{"id": "3", "site": "portal.example", "state": "crashed"}]
TH = Path(tempfile.mkdtemp(prefix="tab-health-")); T0 = 1_800_000_000.0
def th_play(*rounds, roots=(7,), at=None):           # (seconds, what was seen[, roots]) … → what is shown after the last
    rec = {}
    for r_ in rounds: rec = th.note(rec, r_[1], list(r_[2] if len(r_) > 2 else (7,)), T0 + r_[0])
    th.save_state(th.path(TH, "alpha"), rec)
    return th.read(TH, "alpha", list(roots), now=T0 + (rounds[-1][0] if at is None else at))
th_n = [th_play((0, th_s)), th_play((0, th_s), (300, th_s)), th_play((0, th_s), (20, th_s)), th_play((0, th_s), (300, th_s[1:]), (600, th_s)),
        th_play((0, th_s), (4000, th_s)), th_play((0, th_s, (6,)), (300, th_s)), th_play((0, th_c)), th_play((0, th_s), (300, [dict(th_s[0], id="9")])),
        th_play((0, th_s), (30, th_s), (59, th_s), (70, th_s))]
check("tab health: not answering only after a miss in two rounds in a row, of the same tab in the same browser; not twice within a minute, not across a sleep. A crash counts at once",
      [x["notAnswering"] for x in th_n] == [0, 1, 0, 0, 0, 0, 1, 0, 1] and th_n[1]["pages"] == 2 and th_n[6]["crashed"] == 1 and "tabs" not in th_n[1], th_n)
def th_life(*rounds):                                # what one tab does, round by round → is it shown as crashed after each
    rec, out = {}, []
    for n_, (id_, does) in enumerate(rounds):
        rec = th.note(rec, th.ask(TabCdp({id_: does}), 0.05), [7], T0 + 300 * n_); out.append([x["state"] for x in rec["tabs"]] == ["crashed"])
    return out
th_l = {"discarded, a new id": th_life(("a", "ok"), ("b", "discarded"), ("b", "discarded")), "then shown, then crashed": th_life(("b", "discarded"), ("b", "ok"), ("b", "discarded"), ("b", "discarded")),
        "seen busy, then crashed": th_life(("a", "busy"), ("a", "discarded")), "crashed before the first look": th_life(("a", "crash"), ("a", "held")), "first seen in a hold": th_life(("a", "held"), ("a", "held"))}
check("tab health: a tab Chrome discarded or hasn't loaded has no process either and isn't a crash; the same tab seen alive before, or a page that wasn't restored, is",
      th_l == {"discarded, a new id": [False] * 3, "then shown, then crashed": [False, False, True, True], "seen busy, then crashed": [False, True],
               "crashed before the first look": [True, True], "first seen in a hold": [False, False]}, th_l)
th_z = [{"id": "5", "site": "portal.example", "state": "unloaded"}, {"id": "1", "site": "portal.example", "state": "ok"}]
th_o = [th_play((0, th_z)), th_play((0, th_z), (300, th_z)), th_play((0, th_z), (300, [dict(th_z[0], state="ok"), th_z[1]])), th_play((0, th_c), (300, [dict(th_c[0], state="unloaded")]))]
_ = th_play((0, th_z), (300, th_z)); th_ov = th.read(TH, "alpha", [7], sites=True, now=T0 + 300)
check("tab health: a tab that isn't loaded is counted apart, never as one that doesn't answer, however many rounds; loaded again, it's gone; a crashed one stays crashed",
      [(x["notLoaded"], x["notAnswering"]) for x in th_o] == [(1, 0), (1, 0), (0, 0), (0, 1)] and not any("next" in x for x in th_o), th_o)
check("tab health: `status AGENT` names the site of a tab that isn't loaded, since when, and says to reload it first; with none there is no advice",
      [(x["site"], x["state"], x["since"]) for x in th_ov["tabs"]] == [("portal.example", "unloaded", time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(T0)))]
      and th_ov["next"] == th.t("tabs.not_loaded_next") and "next" not in th_play((0, th_c)) and "next" not in th.read(TH, "alpha", [7], sites=True, now=T0), th_ov)
th_was = th.last(TH, "alpha"); th_was.pop("unloaded"); th.save_state(th.path(TH, "alpha"), th_was)
check("tab health: a record a broker from before this version wrote still reads, with none not loaded",
      th.read(TH, "alpha", [7], sites=True, now=T0)["notLoaded"] == 0)
th_t = []; th_rec = {}
for at_, bad_ in ((0, "A"), (59, "AB"), (60, "AB"), (118, "AB"), (119, "AB"), (180, "A"), (240, "AB")):
    th_rec = th.note(th_rec, [{"id": k_, "site": "", "state": "silent" if k_ in bad_ else "ok"} for k_ in "AB"], [7], T0 + at_)
    th_t.append({x["id"]: x["misses"] for x in th_rec["tabs"]})
check("tab health: every tab has its own clock — another tab's earlier miss doesn't shorten the minute, and an answer starts over",
      [x.get("B") for x in th_t] == [None, 1, 1, 1, 2, None, 1] and th_t[2]["A"] == 2, th_t)
th_urls = ["file:///private/secret-name.txt", "data:text/html,secret-name", "https://[secret-name", "about:secret-name", "https:secret-name", "https://se%20cret-name/x", "blob:https://x.example/secret-name", "secret-name", ""]
check("tab health: only the host of a web address is kept; a file, data or broken address leaves nothing",
      [th.site(u_) for u_ in th_urls] == [""] * len(th_urls) and th.site("https://user:pw@Portal.example:8443/secret-name?q=1#x") == "portal.example"
      and [x["site"] for u_ in th_urls for x in th.ask(TabCdp({"1": "crash"}, u_), 0.1)] == [""] * len(th_urls), [th.site(u_) for u_ in th_urls])
th_old = {"at": T0, "roots": [7], "pages": 1, "tabs": [{"id": "1", "site": "file:///private/secret-name", "state": "silent", "since": T0, "misses": 2}]}
th.save_state(th.path(TH, "alpha"), th_old)          # as an earlier candidate build wrote it: no format, no missAt, an address
th_leg = [th.read(TH, "alpha", [7], sites=True, now=T0 + 90), th.due(TH, "alpha", now=T0 + 90), th.check(TabCdp({"1": "busy"}), TH, "alpha", [7], now=T0 + 90)["tabs"][0]["misses"]]
check("tab health: a record in another format is as good as none — nothing of it is shown, a round is due, and the round replaces it",
      th_leg == [None, True, 1] and "secret-name" not in th.path(TH, "alpha").read_text() and not th.due(TH, "alpha", now=T0 + 90), th_leg)
check("tab health: a round of another browser process, or an old one, shows nothing",
      th_play((0, th_c), roots=(8,)) is None and th_play((0, th_c), at=th.STALE_S + 1) is None and th.read(TH, "bravo", [7]) is None)
_ = th_play((0, th_c))
th_v = th.read(TH, "alpha", [7], sites=True, now=T0)
check("tab health: `status AGENT` names the site, never the address or title", [set(x) for x in th_v["tabs"]] == [{"site", "state", "since"}] and th_v["tabs"][0]["site"] == "portal.example", th_v)
th_keep = {k_: getattr(bo, k_) for k_ in ("processes", "healthy", "cdp_for", "SHARED", "log")}; th_logs = []
class CmCdp(TabCdp):
    def __enter__(self): return self
    def __exit__(self, *x): pass
th_row = dict(ALPHA_A); th_root = (70, 1, f"{CH} --remote-debugging-port={ALPHA_A['port']} --user-data-dir={ALPHA_A['profile']}")
try:
    bo.SHARED, bo.processes, bo.healthy, bo.log = TH / "home", (lambda: [th_root]), (lambda a_, timeout=2.0: True), (lambda a_, m_: th_logs.append(m_))
    bo.cdp_for = lambda a_, timeout=5.0: CmCdp({"1": "ok", "3": "crash"})
    th_one = bo.check_tabs(th_row); th_managed = bo.check_tabs(dict(th_row, managedBy="other"))
    bo.cdp_for = lambda a_, timeout=5.0: (_ for _ in ()).throw(OSError("refused"))
    bo.check_due_tabs({"alpha": th_row}); th_fresh = list(th_logs)      # a round was just made: not due, so nothing was asked
    bo.check_due_tabs({"bravo": dict(th_row, name="bravo")})            # due, and the look fails: logged, not raised
    bo.processes = lambda: []; th_down = bo.check_tabs(th_row)
finally:
    for k_, v_ in th_keep.items(): setattr(bo, k_, v_)
check("tab health: one round through browser-owner; not for a browser that is down or managed by another tool; the scheduled jobs look only where nobody did lately",
      th_one["notAnswering"] == 1 and th_one["crashed"] == 1 and th_managed is None and th_down is None and th_fresh == [] and th_logs == ["tab check: OSError"], (th_one, th_logs))
th_keep = {k_: getattr(bo, k_) for k_ in ("processes", "healthy", "cdp_for", "SHARED", "registry")}; th_env = os.environ.pop("RAINBOW_AGENT", None); th_who = {}
def th_cli(*argv):
    out_ = io.StringIO()
    with contextlib.redirect_stdout(out_): code_ = bo.main(list(argv))
    return code_, out_.getvalue()
try:
    bo.SHARED, bo.processes, bo.healthy = TH / "home2", (lambda: [th_root]), (lambda a_, timeout=2.0: True)
    bo.registry = lambda *x: {"alpha": th_row}
    bo.cdp_for = lambda a_, timeout=5.0: CmCdp({"1": "ok", "3": "crash"}, "https://own-site.example/private")
    th_who["human check"] = th_cli("tab-check", "alpha")
    for w_ in ("", "alpha", "bravo"):
        os.environ["RAINBOW_AGENT"] = w_
        th_who[w_] = [th_cli(c_, *x_) for c_, x_ in (("status", ["alpha"]), ("list", []), ("tab-check", ["alpha"]))]
finally:
    for k_, v_ in th_keep.items(): setattr(bo, k_, v_)
    os.environ.pop("RAINBOW_AGENT", None)
    if th_env is not None: os.environ["RAINBOW_AGENT"] = th_env
th_sees = {w_: ["own-site" in o_ for _, o_ in v_] for w_, v_ in th_who.items() if w_ != "human check"}
check("tab health: the human and the agent itself see the site in `status` and `tab-check`; a peer sees counts only and may not check; `list` never has it",
      th_sees == {"": [True, False, True], "alpha": [True, False, True], "bravo": [False, False, False]} and th_who["bravo"][2][0] == 2
      and all('"notAnswering": 1' in v_[0][1] for w_, v_ in th_who.items() if w_ != "human check"), (th_sees, th_who))
check("tab health: the saved record has the host, never the address", "own-site.example" in th.path(TH / "home2", "alpha").read_text() and "private" not in th.path(TH / "home2", "alpha").read_text())
th_b = cbm.Broker({"name": "alpha", "port": 1}, TH); th_calls = []
def th_look():
    th_calls.append(1)
    if len(th_calls) == 1: raise OSError("not yet")
    if len(th_calls) == 3: th_b.done.set()
th_b.watch_tabs(th_look, 0.01)
check("tab health (broker): it looks again and again, a failed look included, until Chrome is gone", th_b.done.wait(5) and len(th_calls) == 3, th_calls)
th_dr = load("rainbowomma-doctor.py"); th_dr._json = lambda tool, *x: {"agents": [
    {"agent": "alpha", "status": "up", "tabHealth": {"pages": 2, "notAnswering": 2, "crashed": 1}}, {"agent": "bravo", "status": "up", "tabHealth": None}]} if x == ("list",) and tool == "browser-owner" else {}
th_st = th_dr.status(); th_p = [x for x in th_st["problems"] if "tabs don't answer" in x["what"]]
check("doctor status: a browser whose tabs don't answer needs attention, and what to do is said",
      len(th_p) == 1 and th_p[0]["what"] == "alpha: 2 of 2 tabs don't answer (1 crashed)" and "browser-owner status alpha" in th_p[0]["fix"], th_st["problems"])

# ── #198: a maximized window that is minimized goes on saying "maximized" on macOS ──
class MacChrome(KwChrome):
    """windows as Chrome has them on macOS: {id: [minimized, maximized]}, tab id = str(window id)"""
    def __init__(self, wins, stuck=False): super().__init__([]); self.wins, self.stuck, self.shown = wins, stuck, []
    def says(self, w): return "maximized" if self.wins[w][1] else "minimized" if self.wins[w][0] else "normal"
    def answer(self, me, p):
        if me == "Target.attachToBrowserTarget": return {"sessionId": f"B{self.n}"}
        if me == "Target.getTargets": return {"targetInfos": [{"type": "page", "targetId": str(w), "url": "https://a.example/"} for w in self.wins] + [{"type": "page", "subtype": "prerender", "targetId": "p"}]}
        if me == "Browser.getWindowForTarget":
            w = int(p["targetId"]) if p["targetId"].isdigit() else None
            return {"windowId": w, "bounds": {"windowState": self.says(w)}} if w in self.wins else None
        if me == "Target.activateTarget": self.shown.append(p["targetId"])
        if me == "Browser.setWindowBounds":
            w, to = self.wins[p["windowId"]], p["bounds"]["windowState"]
            if to == "maximized":
                if w[0]: return "To maximize a minimized or fullscreen window, restore it to normal state first."
                w[1] = True
            elif to == "normal" and not self.stuck: w[0] = w[1] = False
        return {}
    def __call__(self, m):
        self.got.append(m); self.n += 1; r = self.answer(m["method"], m.get("params") or {})
        self.b.from_browser({"id": m["id"], **({"result": r} if isinstance(r, dict) else {"error": {"code": -32000, "message": r or "no"}})})
ws_ = cbm.rainbow_presence.window_state
check("window state: maximized is asked again, by what Chrome says to maximizing it; anything else is taken as it is, and an odd answer isn't known",
      [ws_("normal", None), ws_("minimized", None), ws_("fullscreen", None), ws_(None, None), ws_("maximized", lambda: None),
       ws_("maximized", lambda: "To maximize a minimized or fullscreen window, restore it to normal state first."), ws_("maximized", lambda: "no answer")]
      == ["normal", "minimized", "fullscreen", None, "maximized", "minimized", None])
def mac_broker(wins, here=True, **k):
    ch = MacChrome(wins, **k); b = cbm.Broker(brow, tmp / "mac-home"); ch.b = b; b.to_browser = ch; b.proc = FakeProc(); b._here = (time.time() + 999, here)
    cl = FakeClient(); vars(cl).update(local=True, root=None); return b, ch, cl
def mac_look(b):
    with b.link() as ask: return {w: s for w, (s, _) in b.all_windows(ask).items()}
def asked(ch): return sum(1 for m in ch.got if m["method"] == "Browser.setWindowBounds")
b_, ch_, cl_ = mac_broker({1: [False, True]}); ch_.box = [0, 0]; plain_ = ch_.answer
def boxed(me, p):
    r = plain_(me, p)
    if me == "Browser.getWindowForTarget" and r: r["bounds"].update(left=ch_.box[0], width=900 + ch_.box[1]); ch_.box[1] += ch_.box[0] and ch_.drag
    return r
ch_.answer, ch_.drag = boxed, 0; rest_ = [mac_look(b_)[1], asked(ch_)]; ch_.box[0], ch_.drag = 5, 7
for _ in range(4): rest_.append(mac_look(b_)[1])
ch_.drag = 0; mac_look(b_); mac_look(b_); rest_.append(asked(ch_)); b_.resting[1] = (b_.resting[1][0], time.monotonic() - 11); ch_.wins[1][0] = True; rest_ += [mac_look(b_)[1], asked(ch_)]
b_, ch_, cl_ = mac_broker({1: [False, True]}); ch_.box, plain_ = [5, 0], ch_.answer; ch_.answer, ch_.drag = boxed, 7; rest_ += [mac_look(b_)[1], asked(ch_)]
check("window state: a maximized window its person is sizing isn't asked, from the first look on; once it rests it is", rest_ == ["maximized", 1] + ["maximized"] * 4 + [1, "minimized", 2, "maximized", 0], rest_)
def mac_front(b, cl, **p): b.from_client(cl, {"id": 7, "method": "RainbowOMMA.front", "params": p}); return cl.got[-1]
cbm.rainbow_hold.resume("alpha"); cbm.rainbow_hold.CLICK = lambda: (1.0, 4242)
b_, ch_, cl_ = mac_broker({1: [True, True], 2: [True, False], 3: [False, True], 4: [False, False]}); q_ = b_.quiet_since = time.time() - 60
f_ = mac_front(b_, cl_, targetId="1", person=True); n_max = [m["params"] for m in ch_.got if m["method"] == "Browser.setWindowBounds" and m["params"]["windowId"] in (3, 4) and m["params"]["bounds"]["windowState"] != "maximized"]
check("front, pipe mode: with a person at the Mac, a minimized window comes back, maximized if it was; the agent's tab is shown; open windows aren't touched",
      f_ == {"id": 7, "result": {"restored": 2, "minimized": 0}} and ch_.wins == {1: [False, True], 2: [False, False], 3: [False, True], 4: [False, False]} and ch_.shown == ["1"] and not n_max, (f_, ch_.wins, ch_.shown))
check("front, pipe mode: windows were open and this browser in front: the last click may have been in it, so it still counts", b_.quiet_since == q_ and cbm.rainbow_hold.get("alpha") is None)
def after_front(wins, front, person=True):
    cbm.rainbow_hold.resume("alpha"); t_ = time.time(); cbm.rainbow_hold.CLICK = lambda: (time.time() - t_ + 0.5, front); time.sleep(0)
    b_, ch_, cl_ = mac_broker(wins); b_.quiet_since = t_ - 60; _hd = cbm.rainbow_hold._read("holds.json"); _hd.pop("_resumed", None); cbm.rainbow_hold._write("holds.json", _hd)
    mac_front(b_, cl_, person=person); cbm.rainbow_hold.CLICK = lambda: (time.time() - t_ + 0.5, 4242); return bool(b_.held("Page.navigate")), b_, cl_, ch_
a_icon = after_front({1: [True, True]}, 4242)[0]; a_other = after_front({1: [False, False]}, 77)[0]; a_open = after_front({1: [False, False]}, 4242)[0]; a_agent = after_front({1: [True, True]}, 4242, person=False)[0]
check("front, pipe mode: the click on the icon doesn't hold the agent when every window was minimized or another app was in front; a click that may have been in the page does, also when an agent asked",
      (a_icon, a_other, a_open, a_agent) == (False, False, True, True), (a_icon, a_other, a_open, a_agent))
def broken_file(): raise ValueError("browsers.json")
broken_ = []
for front_ in (4242, 77):
    cbm.rainbow_hold.resume("alpha"); t_ = time.time(); cbm.rainbow_hold.CLICK = lambda: (time.time() - t_ + 0.5, front_); _hd = cbm.rainbow_hold._read("holds.json"); _hd.pop("_resumed", None); cbm.rainbow_hold._write("holds.json", _hd)
    b_, ch_, cl_ = mac_broker({1: [False, False]}); b_.quiet_since = t_ - 60; b_.folded = cbm.rainbow_hold.Folded("alpha", broken_file, None, None)
    broken_.append((bool(b_.held("Page.navigate")), b_.quiet_since >= t_))
check("a click in the browser holds the agent from its first command on, and a check that found none counts, also when browsers.json can't be read", broken_ == [(True, False), (False, True)], broken_)
cbm.rainbow_hold.CLICK = lambda: (None, None); cbm.rainbow_hold.hold("alpha", "needs-permission", "may I"); b_, ch_, cl_ = mac_broker({1: [True, True]}); f_ = mac_front(b_, cl_, person=True)
check("front, pipe mode: it works while the agent is held, and the hold stays", f_["result"]["restored"] == 1 and ch_.wins == {1: [False, True]} and cbm.rainbow_hold.get("alpha")["state"] == "needs-permission", (f_, ch_.wins))
cbm.rainbow_hold.resume("alpha")
with_wait = cbm.WINDOW_WAIT_S; cbm.WINDOW_WAIT_S = 0.2; real_wait = threading.Event().wait
b_, ch_, cl_ = mac_broker({1: [True, True], 2: [True, False]}, stuck=True); f_ = mac_front(b_, cl_, person=True); cbm.WINDOW_WAIT_S = with_wait
check("front, pipe mode: a window that stays minimized is said, not counted as restored", f_["result"] == {"restored": 0, "minimized": 2}, f_)
b_, ch_, cl_ = mac_broker({1: [True, True]}); vars(cl_).update(local=False); b_.from_client(cl_, {"id": 8, "method": "RainbowOMMA.front", "params": {}})
check("front, pipe mode: only over the broker's own socket — over the network port it is just a word Chrome doesn't know", ch_.wins == {1: [True, True]} and ch_.got[-1]["method"] == "RainbowOMMA.front", ch_.got)
class MacCdp:                                        # browser-owner's connection to it: through the broker, an old broker, or a port
    def __init__(self, b, cl, own=True): self.b, self.cl, self.own, self.keep_rules = b, cl, own, []
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def call(self, method, params=None, session=None):
        if method.startswith("RainbowOMMA.") and not self.own: raise OSError(f"cdp {method}: '{method}' wasn't found")
        self.b.from_client(self.cl, {"id": 9, "method": method, "params": params or {}}); m = self.cl.got[-1]
        if "error" in m: raise OSError(f"cdp {method}: {m['error'].get('message')}")
        return m.get("result") or {}
fo = load("browser-owner.py"); fo.set_front = lambda pid: True; fo.processes = lambda: [(100, 1, ALPHA)]; pa_ = {**ALPHA_A, "cdp": "pipe"}; cbm.rainbow_hold.CLICK = lambda: (None, None)
def owner_front(wins, own=True, here=True, **k):
    b_, ch_, cl_ = mac_broker(wins, here=here, **k); b_.held = lambda m: None; fo.cdp_for = lambda a, timeout=5.0: MacCdp(b_, cl_, own); return fo.do_front(pa_, "human"), ch_
(o1, oc1), (o2, oc2), (o3, oc3) = owner_front({1: [True, True]}), owner_front({1: [True, True]}, own=False, here=False), (None, None)
cbm.WINDOW_WAIT_S = 0.2; o3, oc3 = owner_front({1: [True, True]}, stuck=True); cbm.WINDOW_WAIT_S = with_wait
check("browser-owner front: the maximized window is back (also with a broker from before this version); one that stays minimized is `no-front` with the reason, exit 1",
      o1 == (0, {"status": "front", "pid": 100, "restored": 1}) and oc1.wins == {1: [False, True]} and o2[0] == 0 and o2[1]["restored"] == 1 and oc2.wins == {1: [False, True]}
      and o3[0] == 1 and o3[1]["status"] == "no-front" and o3[1]["why"] == fo.t("bo.front_minimized", label=ALPHA_A["label"]), (o1, oc1.wins, o2, oc2.wins, o3))
wm_ = []
for wins_, own_ in (({1: [True, True]}, True), ({1: [True, True]}, False), ({1: [False, True]}, True), ({1: [False, True]}, False), ({1: [True, False]}, True), ({1: [False, False]}, True)):
    b_, ch_, cl_ = mac_broker(wins_); b_.held = lambda m: None; wm_.append((fo.window_minimized(MacCdp(b_, cl_, own_), "1"), ch_.wins == wins_))
check("window_minimized (the 30 minutes a minimized window stays down): a maximized one counts too, and looking changes nothing", wm_ == [(True, True), (True, True), (False, True), (False, True), (True, True), (False, True)], wm_)
cbm.rainbow_hold.CLICK = None; cbm.rainbow_hold.resume("alpha")
check("the Dock, the menu bar and the panel say that a person asked for the window", '"$OWNER" front "$WHO" --by human' in (HERE / "desk-browser.sh").read_text() and '"front", who, "--by", "human"' in (HERE / "rainbow-panel.py").read_text())

# ── releaseAfterMinutes (#194): a click hold its person forgot ends by itself — late if anything, never early ──
rh_home = os.environ["RAINBOW_HOME"]; os.environ["RAINBOW_HOME"] = str(tmp / "release-home")
rl = cbm.rainbow_hold; REL_ME = os.getpid(); rl_real_time = rl.time.time
class RelMac:                                        # a Mac: its clock, who is in front, the last input, the saved row
    def __init__(self, agent, minutes=10, command=None):
        self.now, self.awake, self.front, self.input_at, self.readable, self.out = 1_800_000_000.0, 50.0, 1, 0.0, True, []
        self.saved = {"minutes": minutes, "command": command}
        rl.time.time = lambda: self.now
        rl.CLICK = lambda: (self.now - self.input_at, self.front)
        self.agent = agent; self.new_clock()
    def new_clock(self):
        self.watch = rl.Watch(lambda: [4242], clock=lambda: self.awake, argv=[]); self.watch.argv = None; self.look()
        self.c = rl.Clock(self.agent, self.watch, lambda: self.saved, self.out.append); self.next = self.awake + 10
    def look(self): self.watch.look(self.now, self.now - self.input_at if self.readable else float("nan"), self.front)
    def go(self, seconds, typing=False, front=None, step=2):
        if front is not None: self.front = front
        for _ in range(int(seconds / step)):
            self.now += step; self.awake += step
            if typing: self.input_at = self.now - step / 4
            self.look()
            if self.awake >= self.next: self.next += 10; self.c.tick()
        return rl.get(self.agent)
@contextlib.contextmanager
def rel_swap(obj, name, new):
    old = getattr(obj, name); setattr(obj, name, new)
    try: yield
    finally: setattr(obj, name, old)
def rel(agent, state="intervened", **kw):
    m_ = RelMac(agent, **kw); m_.front, m_.input_at = 4242, m_.now; rl.hold(agent, state, "clicked", by="click"); return m_
try:
    m_ = rel("alpha"); rl.saw_session("alpha", "conv-1", "hermes", REL_ME, browser=True); rl.hold("alpha", "intervened", "clicked", by="click")
    r1 = m_.go(530), m_.go(40), m_.go(30); r2 = m_.go(20); rp = rl.ping("alpha"); rt_ = rl.claim("alpha", "hermes", REL_ME)
    check("timed release: a click hold with no input ends after the set time, once; the menu bar's minute comes first",
          "releaseAt" not in r1[0] and r1[1].get("releaseAt") and r1[2] and r2 is None and len(m_.out) == 1, (r1, r2, m_.out))
    check("timed release: the agent is told once that time passed and nobody approved anything, never that its person pressed Continue",
          rp["by"] == "timeout" and "time passed" in rt_["text"] and "approved nothing" in rt_["text"] and "Read the page again" in rt_["text"]
          and "pressed Continue" not in rt_["text"] and rl.claim("alpha", "hermes", REL_ME) is None, (rp, rt_))
    old_click = rl.intervened([4242], m_.now - rl.resumed_at("alpha")); m_.now += 5; m_.input_at = m_.now - 1
    check("timed release: the click from before it doesn't hold the agent again; a new one does", not old_click and rl.intervened([4242], m_.now - rl.resumed_at("alpha")))
    m_ = rel("bravo"); far = m_.go(300, typing=True, front=7), m_.go(310, typing=True)
    check("timed release: input in another app — a remote session's too — doesn't extend it", far[0] and far[1] is None, far)
    m_ = rel("bravo"); typed = m_.go(3000, typing=True); m_.go(580); back = m_.go(10, typing=True); soon = m_.go(590); gone = m_.go(30)
    def step_out(mac, *steps):                       # (seconds, front, an input at the end of the step) … at half-second looks, then only the other app
        for secs_, front_, input_ in steps:
            mac.go(secs_, front=front_, step=0.5)
            if input_: mac.input_at = mac.now + 0.1
        held_ = mac.go(560, typing=True, front=7); return held_, mac.go(70, typing=True, front=7)
    left_ = step_out(rel("bravo"), (590, 4242, False), (8.5, 4242, True)); visit_ = step_out(rel("bravo"), (591, 7, False), (1, 4242, True), (0.5, 7, False)); came_ = step_out(rel("bravo"), (595, 7, True), (0.5, 4242, False))
    check("timed release: typing and leaving at once, a visit between two ticks, and a click that brings the browser to the front start the term again; work elsewhere after it doesn't",
          all(a_ and b_ is None for a_, b_ in (left_, visit_, came_)), (left_, visit_, came_))
    check("timed release: typing in that browser, without a click, keeps it, also in the last minute; then a whole term again",
          typed and "releaseAt" not in typed and back and "releaseAt" not in back and soon and gone is None, (typed, back, soon, gone))
    never = {}
    for st_ in ("needs-permission", "stuck"): never[st_] = rel("charlie", st_).go(9000); rl.resume("charlie")
    never["off"] = rel("charlie", minutes=None).go(9000); rl.resume("charlie")
    m_ = rel("charlie"); m_.readable = False; never["input can't be read"] = m_.go(9000); rl.resume("charlie")
    m_ = rel("charlie"); m_.go(590); rl.hold("charlie", "stuck", "asked meanwhile"); never["asked meanwhile"] = m_.go(3000); rl.resume("charlie")
    check("timed release: needs-permission, stuck, no setting and unreadable input always wait for Continue", all(v_ and "releaseAt" not in v_ for v_ in never.values()), never)
    m_ = rel("charlie"); m_.go(560); kept = rl.keep_holding("charlie"); rl.hold("charlie", "intervened", "again", by="click"); k_long = m_.go(9000)
    rl.resume("charlie"); k_none = rl.keep_holding("charlie"); rl.hold("charlie", "intervened", "new", by="click"); k_new = rl.get("charlie"); rl.resume("charlie")
    check("timed release: 'keep holding' stays until Continue, and ends with that hold", kept and k_long.get("keep") and "releaseAt" not in k_long and not k_none and "keep" not in k_new, (kept, k_long, k_new))
    m_ = rel("charlie"); m_.go(590); m_.new_clock(); again_ = m_.go(590); m_.now += 8 * 3600; slept = m_.go(6); m_.go(30)
    check("timed release: a restart of the broker starts the clock over, and the Mac's sleep doesn't count", again_ and slept and rl.get("charlie") is None, (again_, slept))
    m_ = rel("charlie"); m_.go(590); hid = rl.current("charlie")["id"]
    rl.resume("charlie"); rl.hold("charlie", "intervened", "a new click", by="click"); stale = rl.release("charlie", hid, m_.now); st_get = rl.get("charlie")
    check("timed release: a clock that ran for an earlier hold doesn't end the new one", stale is None and st_get["why"] == "a new click", (stale, st_get))
    rl.resume("charlie"); ma = rel("charlie"); rl.hold("delta", "intervened", "d", by="click")
    ow_ = rl.Watch(lambda: [5555], clock=lambda: ma.awake); ow_.argv = None; other = rl.Clock("delta", ow_, lambda: {"minutes": 10}, lambda c_: None)
    for n_ in range(320):
        ma.go(2, typing=True); ow_.look(ma.now, ma.now - ma.input_at, ma.front)
        if n_ % 5 == 0: other.tick()
    check("timed release: two held agents, each with its own clock", rl.get("charlie") and rl.get("delta") is None)
    rl.resume("charlie")
    # keepWarm after it: until the agent's first browser command, half an hour at most; after Continue, not at all
    m_ = rel("alpha"); was_id = rl.waiting("alpha")["id"]; m_.go(620); w_after = rl.waiting("alpha"); m_.now += 29 * 60 - 20; w_late = rl.waiting("alpha"); m_.now += 120; w_end = rl.waiting("alpha")
    m_ = rel("alpha"); m_.go(620); w_two = rl.waiting("alpha"); rl.went_on("alpha"); w_works = rl.waiting("alpha")
    rl.hold("alpha", "intervened", "c", by="click"); rl.resume("alpha", person=True); w_cont = rl.waiting("alpha")
    check("timed release: keepWarm goes on until the agent's first browser command, 30 minutes at most; not after Continue",
          w_after["id"] == was_id and w_late and w_end is None and w_two and w_works is None and w_cont is None, (w_after, w_late, w_end, w_two, w_works, w_cont))
    m_ = rel("alpha"); m_.go(620); rkc = KwChrome(kw_t); rkb, rkk, _ = kw_setup(rkc); rkk.tick(m_.now); rl.went_on("alpha"); rkk.tick(m_.now + 3000)
    check("timed release: one keepWarm request in the pause, none once the agent works", len(rkc.ran()) == 1, rkc.got)
    def rel_run(change):                             # the broker's own wiring; the saved row changes while the agent is held
        m_ = rel("alpha"); sent_, rec_, got_ = [], [], []; row_ = {"now": dict(brow, name="alpha", releaseAfterMinutes=10, onResume=["/bin/old"])}
        b_ = cbm.Broker(dict(row_["now"]), tmp / "rel-b"); b_.proc = FakeProc()
        with rel_swap(rl, "send_later", lambda a_, c_: sent_.append((a_, c_))), rel_swap(rr, "write", lambda *a_, **k_: rec_.append(a_)), rel_swap(rl.Clock, "run", lambda s_, done: got_.append(s_)):
            b_.watch_hold(lambda: row_["now"]); [threading.Event().wait(0.05) for _ in range(40) if not got_]
            got_[0].watch, m_.c = m_.watch, got_[0]; m_.go(300); row_["now"] = change(dict(row_["now"])); m_.go(320); b_.done.set()
        held_ = rl.get("alpha"); ping_ = (rl._read("holds.json").get("_pings") or {}).get("alpha") or {}; rl.resume("alpha")
        return held_, sent_, rec_, ping_.get("how")
    r_same = rel_run(lambda r_: r_); r_new = rel_run(lambda r_: dict(r_, onResume=["/bin/new"])); r_gone = rel_run(lambda r_: dict(r_, onResume=None))
    check("timed release: the receipt says timeout, and the onResume saved now gets the message — a replaced or removed one doesn't",
          r_same == (None, [("alpha", ["/bin/old"])], [("cdp-broker", "resume", "alpha", "timeout", "released")], "command") and r_new[1] == [("alpha", ["/bin/new"])]
          and r_gone[0] is None and r_gone[1] == [] and r_gone[3] == "hermes", (r_same, r_new, r_gone))
    r_other = [rel_run(c_) for c_ in (lambda r_: dict(r_, profile="/another"), lambda r_: dict(r_, port=9299), lambda r_: None, lambda r_: dict(r_, releaseAfterMinutes=None))]
    check("timed release: a row that is gone, turned off, or about another browser by now releases nothing and sends nothing", all(x_[0] and not x_[1] and not x_[2] for x_ in r_other), r_other)
    rl.time.time = rl_real_time                      # the helper process itself, with a stand-in for osascript
    hw_ = rl.Watch(lambda: [4242], argv=[sys.executable, "-u", "-c", "import time\nprint(1.5, 0.2, 4242); print('oops')\nfor n in range(600): print(2.5, 0.2, 4242); time.sleep(0.05)"])
    hw_.start(); hp_ = hw_.proc; hw_.start(); h_same = hw_.proc is hp_; [threading.Event().wait(0.05) for _ in range(100) if not hw_.read()]; h_read = hw_.read(); hw_.stop()
    check("timed release: one helper process reads the input; it ends when nothing is to be watched", h_same and h_read and h_read[1] == 2.5 and hp_.poll() is not None and hw_.read() is None, (h_read, hp_.poll()))
finally:
    rl.time.time = rl_real_time; rl.CLICK = None; os.environ["RAINBOW_HOME"] = rh_home
rm1 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {"alpha": {"state": "intervened", "releaseAt": 1.0}})
rm2 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {"alpha": {"state": "intervened", "keep": True}})
rm3 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {}, {"alpha": {"status": "sent", "by": "timeout"}})
check("timed release: the menu bar says it, offers to keep holding, and tells it apart from Continue",
      hmb.t("mb.release_soon") in rm1 and "param1=keep-holding param2=alpha param3=--by param4=human" in rm1 and hmb.t("mb.kept") in rm2 and "keep-holding" not in rm2
      and hmb.t("mb.by_timeout") in rm3 and hmb.t("mb.by_timeout") not in mt2)
rel_home = tmp / "release-cli"; rel_env = dict(genv, RAINBOW_HOME=str(rel_home), BROWSER_OWNER_REGISTRY=str(rel_home / "reg.json")); rel_home.mkdir()
rel_reg = json.loads(REG.read_text()); (rel_home / "reg.json").write_text(json.dumps(rel_reg)); (rel_home / "state").mkdir()
(rel_home / "state" / "holds.json").write_text(json.dumps({"alpha": {"state": "intervened", "id": "x", "since": 1.0}}))
rel_no = bo_cli("keep-holding", "alpha", "--by", "human", env=dict(rel_env, RAINBOW_AGENT="alpha")); rel_yes = bo_cli("keep-holding", "alpha", "--by", "human", env=rel_env)
rel_bad = []
for v_ in (-1, 1441, "10", True, 2.5):
    rel_reg["agents"]["alpha"]["releaseAfterMinutes"] = v_; (rel_home / "reg.json").write_text(json.dumps(rel_reg)); rel_bad.append("releaseAfterMinutes" in json.dumps(bo_cli("status", "alpha", env=rel_env)[1]))
check("timed release: only the person keeps a hold; the setting is a whole number of minutes, 0 to 1440",
      rel_no[0] == 2 and rel_no[1]["status"] == "refused" and rel_yes[1] == {"status": "kept"} and json.loads((rel_home / "state" / "holds.json").read_text())["alpha"]["keep"] is True and all(rel_bad), (rel_no, rel_yes, rel_bad))

# ── resumeOnMinimize (#196): its person minimizes the browser they clicked in → the agent goes on ──
os.environ["RAINBOW_HOME"] = str(tmp / "fold-home")
class NoClicks:                                      # the helper process, counted
    sure = 0.0
    def __init__(self): self.on = False
    def start(self): self.on = True
    def stop(self): self.on = False
class FoldMac:                                       # a Mac whose windows a person opens, minimizes and closes
    def __init__(self, agent="alpha", state="intervened", wins=None, **saved):
        self.now, self.wins, self.out = 1_800_000_000.0, dict(wins or {1: "normal"}), []
        self.saved = {"minimize": True, "command": None, **saved}; self.agent = agent
        rl.time.time = lambda: self.now
        rl.resume(agent); rl.hold(agent, state, "clicked", by="click"); self.new()
    def new(self): self.f = rl.Folded(self.agent, lambda: self.saved, NoClicks(), self.out.append)
    def look(self): return None if self.wins is None else dict(self.wins)
    def go(self, looks, wins="same", sleep=0):
        if wins != "same": self.wins = wins
        for _ in range(looks): self.now += 0.5 + sleep; self.f.tick(self.look)
        return rl.get(self.agent)
MIN, OPEN = {1: "minimized"}, {1: "normal"}
try:
    m_ = FoldMac(); rl.saw_session("alpha", "conv-1", "hermes", REL_ME, browser=True); rl.hold("alpha", "intervened", "clicked", by="click")
    f1 = m_.go(3); f2 = m_.go(1, MIN); fp = rl.ping("alpha"); ft = rl.claim("alpha", "hermes", REL_ME); m_.go(30); m_.go(3, OPEN); m_.go(3, MIN)
    check("minimize: the first look that finds the last open window minimized lets the agent go on, once", f1 and f1.get("minimize") and f2 is None and len(m_.out) == 1 and m_.f.away, (f1, f2, m_.out))
    check("minimize: the agent is told once that the window was minimized and nobody approved anything, never that its person pressed Continue",
          fp["by"] == "minimized" and all(x_ in ft["text"] for x_ in ("minimized its window", "Leave the window minimized", "approved nothing", "Read the page again"))
          and "pressed Continue" not in ft["text"] and "time passed" not in ft["text"] and rl.claim("alpha", "hermes", REL_ME) is None, (fp, ft))
    keeps = {}
    def fold_keeps(name, mac, *steps):
        for s_ in steps: s_(mac) if callable(s_) else mac.go(*s_)
        keeps[name] = rl.get(mac.agent); rl.resume(mac.agent)
    fold_keeps("minimized before the hold", FoldMac(wins=MIN), (60,))
    fold_keeps("one of two windows", FoldMac(wins={1: "normal", 2: "normal"}), (3,), (60, {1: "minimized", 2: "normal"}))
    fold_keeps("the last open one closed, another minimized before", FoldMac(wins={1: "normal", 2: "minimized"}), (3,), (60, {2: "minimized"}))
    fold_keeps("every window closed", FoldMac(), (3,), (60, {}))
    fold_keeps("windows can't be read just then", FoldMac(), (3,), (1, None), (60, MIN))
    fold_keeps("never readable", FoldMac(), (60, None))
    fold_keeps("minimized while the Mac slept", FoldMac(), (3,), (1, MIN, 3600), (60,))
    fold_keeps("the broker restarted just then", FoldMac(), (3,), FoldMac.new, (60, MIN))
    fold_keeps("keep holding", FoldMac(), (3,), lambda m: rl.keep_holding("alpha"), (60, MIN), (3, OPEN), (60, MIN))
    fold_keeps("the setting is off", FoldMac(minimize=False), (3,), (60, MIN))
    fold_keeps("turned off meanwhile", FoldMac(), (3,), lambda m: m.saved.update(minimize=False), (60, MIN))
    fold_keeps("the row is another browser's now", FoldMac(), (3,), lambda m: setattr(m, "saved", None), (60, MIN))
    for st_ in ("needs-permission", "stuck"): fold_keeps(st_, FoldMac(state=st_), (3,), (60, MIN))
    fold_keeps("asked meanwhile", FoldMac(), (3,), lambda m: rl.hold("alpha", "needs-permission", "may I"), (60, MIN))
    fold_keeps("a new hold just then", FoldMac(), (3,), lambda m: (rl.resume("alpha"), rl.hold("alpha", "intervened", "new", by="click")), (60, MIN))
    def during(change, secs=0.0):                    # the look takes a while; something changes meanwhile, and the window comes back minimized
        def go(m):
            def slow(): m.now += secs; change(m); return dict(MIN)
            m.now += 0.5; m.f.tick(slow); m.late = list(m.out)
        return go
    for n_, c_ in (("turned off during the look", lambda m: m.saved.update(minimize=False, command=None)), ("another browser's row during the look", lambda m: setattr(m, "saved", None)),
                   ("asked during the look", lambda m: rl.hold("alpha", "needs-permission", "may I")), ("keep holding during the look", lambda m: rl.keep_holding("alpha")),
                   ("another hold during the look", lambda m: (rl.resume("alpha"), rl.hold("alpha", "intervened", "new", by="click")))): fold_keeps(n_, FoldMac(command=["/bin/old"]), (3,), during(c_))
    fold_keeps("a look that took too long", FoldMac(), (3,), during(lambda m: None, 3.5), (60, MIN))
    f_cmds = []
    for new_ in (["/bin/new"], None):
        m_ = FoldMac(command=["/bin/old"]); m_.go(3); during(lambda m: m.saved.update(command=new_), 1.0)(m_); f_cmds.append((rl.get("alpha"), m_.out))
    check("minimize: a sender replaced or removed during the look: the one saved at the release is used, or none", f_cmds == [(None, [["/bin/new"]]), (None, [None])], f_cmds)
    m_ = FoldMac(); h_ = rl.get("alpha"); m_.now += 4; m_.f.began(m_.now - 3.5, MIN, OPEN); f_slow = rl.get("alpha"); m_.f.began(m_.now, MIN, OPEN)
    check("minimize: before the next command too, a look that took too long holds", f_slow and rl.get("alpha") is None, f_slow)
    check("minimize: every other change, and everything that isn't sure, keeps the agent waiting", all(keeps.values()) and len(keeps) == 22, {k_: v_ for k_, v_ in keeps.items() if not v_})
    check("minimize: the menu bar's hint goes with the setting", "minimize" not in keeps["turned off meanwhile"] and "minimize" not in keeps["the setting is off"])
    m_ = FoldMac(wins={1: "fullscreen", 2: "normal"}); m_.go(3); f_l1 = m_.go(5, {1: "minimized", 2: "normal"}); f_l2 = m_.go(1, {1: "minimized", 2: "minimized"})
    check("minimize: with several windows, the last open one", f_l1 and f_l2 is None, (f_l1, f_l2))
    # the idle time runs out in the very look that finds the window minimized: one release, whichever is first
    f_both = []
    for first in ("clock", "fold"):
        m_ = FoldMac(minutes=10); m_.go(3); t_out = []
        w_ = rl.Watch(lambda: [4242], clock=lambda: m_.now); w_.argv = None; c_ = rl.Clock("alpha", w_, lambda: m_.saved, t_out.append); w_.look(m_.now, 0.0, 4242); c_.tick()
        for _ in range(299): m_.now += 2; w_.look(m_.now, 9999.0, 7)
        c_.tick(); m_.now += 2; w_.look(m_.now, 9999.0, 7); m_.f.at = m_.now; m_.wins = MIN
        for who_ in ((c_.tick, lambda: m_.f.tick(m_.look)) if first == "clock" else (lambda: m_.f.tick(m_.look), c_.tick)): who_()
        f_both.append((rl.get("alpha"), len(t_out), len(m_.out), rl.ping("alpha")["by"]))
    check("minimize: together with the idle time there is one release and one message", f_both == [(None, 1, 0, "timeout"), (None, 0, 1, "minimized")], f_both)
    # where a click was
    rl.time.time = lambda: 60.0; c_now = [100.0]; cl_ = rl.Clicks(lambda: [4242], clock=lambda: c_now[0], argv=[]); cl_.argv = None; c_got = [cl_.elsewhere(40.0)]
    for line_ in ((60.0, 30.0, -1), (61.0, 50.0, 99), (62.0, 51.0, 0), (63.0, 52.0, 4242), (64.0, 53.0, 0)): cl_.look(*line_); c_got.append(cl_.elsewhere(40.0))
    c_got.append(cl_.elsewhere(52.5)); cl_.look(65.0, 60.0, -1); c_got.append(cl_.elsewhere(52.5)); cl_.look(66.0, 70.0, 99); c_got.append(cl_.elsewhere(65.0))
    rl.time.time = lambda: 66.5; c_got.append(cl_.elsewhere(65.0)); cl_.look(67.0, 70.0, 99); c_got.append(cl_.elsewhere(65.0)); c_now[0] += 10; c_got.append(cl_.elsewhere(65.0)); cl_.look(68.0, float("nan"), 0); c_got.append(cl_.elsewhere(65.0))
    check("minimize: a click counts as elsewhere only when it is known to be: the Dock and menus are; one in the page before a menu, an unplaced one, no look since and a silent helper aren't",
          c_got == [False, True, True, True, False, False, True, False, True, False, True, False, False], c_got)
    # the first click in the browser after the Dock's, with the usual two seconds between checks left as they are
    rl.time.time = rl_real_time; rl.resume("alpha"); tb = cbm.Broker(dict(brow, name="alpha"), tmp / "fold-t"); tb.proc = FakeProc(); T0 = time.time() + 1000; t_now, t_click, t_n = [T0], [0.0], []
    tc = rl.Clicks(lambda: [tb.proc.pid]); tb.folded = types.SimpleNamespace(away=True, clicks=tc, settings=lambda: {}); t_pid = tb.proc.pid
    def t_looked(): t_n.append(1); return t_now[0] - t_click[0], t_pid
    def t_mouse(at, owner): t_click[0] = at; tc.look(t_now[0], at, owner)
    with rel_swap(rl.time, "time", lambda: t_now[0]), rel_swap(rl, "CLICK", t_looked):
        tb.quiet_since = T0 - 5; t_mouse(T0 - 0.1, 99); t_r = [bool(tb.held("Runtime.evaluate"))]
        t_now[0] += 0.1; t_mouse(t_now[0] - 0.02, 0); t_r.append(bool(tb.held("Runtime.evaluate"))); t_checks = len(t_n)
        t_now[0] += 0.1; t_mouse(t_now[0] - 0.05, t_pid); t_r += [bool(tb.held("Runtime.evaluate")), bool(rl.get("alpha"))]
        rl.resume("alpha", person=True); t_now[0] += 0.1; t_r.append(bool(tb.held("Runtime.evaluate")))
    check("minimize: the first click in the browser holds the very next command, 200 ms after one that followed the Dock; the Dock, a menu and a click before Continue don't, nor do they cost a check",
          t_r == [False, False, True, True, False] and t_checks == 1, (t_r, t_checks))
    rl.resume("alpha")
    # the broker's own wiring, with a Chrome that answers for its windows
    class FoldChrome(KwChrome):
        def __init__(self, wins): super().__init__([]); self.wins = wins
        def __call__(self, m):
            self.got.append(m); self.n += 1; me = m["method"]
            if me == "Target.getTargets": res = {"targetInfos": [{"type": "page", "targetId": str(w)} for w in self.wins] + [{"type": "page", "subtype": "prerender", "targetId": "p"}, {"type": "service_worker", "targetId": "s"}]}
            elif me == "Browser.getWindowForTarget":
                st = self.wins.get(int(m["params"]["targetId"])) if m["params"]["targetId"].isdigit() else None
                res = {"windowId": int(m["params"]["targetId"]), "bounds": {"windowState": st}} if st else None
            else: res = {"Target.attachToBrowserTarget": {"sessionId": f"B{self.n}"}}.get(me, {})
            self.b.from_browser({"id": m["id"], **({"result": res} if res is not None else {"error": {"code": -1}})})
    fc = FoldChrome({1: "normal", 2: "minimized"}); fb = cbm.Broker(dict(brow, name="alpha", resumeOnMinimize=True, releaseAfterMinutes=None, onResume=["/bin/new"]), tmp / "fold-b"); fc.b = fb; fb.to_browser = fc; fb.proc = FakeProc()
    with fb.windows() as look_: w_two = look_(); fc.wins = {1: None}; w_none = look_(); fc.wins = {}; w_zero = look_()
    check("minimize: the broker asks about every tab's window, not a prerendered page's; one that can't be told makes the whole look unknown",
          w_two == {1: "normal", 2: "minimized"} and w_none is None and w_zero == {} and {m["method"] for m in fc.got} == {"Target.attachToBrowserTarget", "Target.getTargets", "Browser.getWindowForTarget", "Target.detachFromTarget"}
          and not fb.pending and not fb.owner, (w_two, w_none, w_zero, fc.got[-3:]))
    mc_b, mc_c, _ = mac_broker({1: [False, True], 2: [False, False]}); mc_b.a = dict(brow, name="alpha"); mc_l = []; rl.time.time = rl_real_time; rl.resume("alpha"); rl.hold("alpha", "intervened", "clicked", by="click"); mc_f = rl.Folded("alpha", lambda: {"minimize": True}, NoClicks(), mc_l.append)
    with mc_b.windows() as look_:
        mc_r = []
        for w_, down_ in ((None, 0), (2, True), (1, True)):
            if w_: mc_c.wins[w_][0] = down_
            mc_f.tick(look_); mc_r.append(bool(rl.get("alpha")))
        mc_c.wins[1][0] = False; rl.hold("alpha", "intervened", "clicked", by="click"); mc_f.tick(look_); mc_c.wins[1][0] = True; mc_f.tick(look_); mc_r.append(bool(rl.get("alpha")))
    check("minimize: a maximized window that Chrome goes on calling maximized releases too, also after it was opened again; it stays maximized", mc_r == [True, True, False, False] and len(mc_l) == 2 and mc_c.wins[1] == [True, True], (mc_r, mc_l, mc_c.wins))
    # the whole round: minimize → open from the Dock to look → a click in it → minimize again. mouse: (when, whose window)
    rl.time.time = rl_real_time; rl.resume("alpha"); fc.wins = {1: "normal"}; f_sent, f_rec, mouse = [], [], [time.time() - 1, 4242]
    PID_ = fb.proc.pid; mouse[1] = PID_; rl.CLICK = lambda: (time.time() - mouse[0], PID_)
    helper = "import json, sys, time\nwhile 1:\n try: c, o = json.load(open(sys.argv[1])); print(time.time(), c, o, flush=True)\n except ValueError: pass\n time.sleep(0.02)"
    mfile = tmp / "mouse.json"
    def f_click(pid, ago=0.0): threading.Event().wait(0.05); mouse[:] = [time.time() - ago, pid]; t_ = tmp / "mouse.tmp"; t_.write_text(json.dumps(mouse)); os.replace(t_, mfile)
    def f_until(ok): return next((v_ for _ in range(500) if (v_ := ok()) or threading.Event().wait(0.02)), None)
    def f_cmd(): fb.click_checked = 0.0; return bool(fb.held("Runtime.evaluate"))
    def f_min(): f_until(lambda: fb.folded.open and rl.get("alpha")); fc.wins = {1: "minimized"}; return bool(f_until(lambda: not rl.get("alpha") and fb.folded.away))
    real_clicks = rl.Clicks
    with rel_swap(rl, "FOLD_EVERY_S", 0.02), rel_swap(rl, "send_later", lambda a_, c_: f_sent.append((a_, c_))), rel_swap(rr, "write", lambda *a_, **k_: f_rec.append(a_)), \
         rel_swap(rl, "Clicks", lambda pids: real_clicks(pids, argv=[sys.executable, "-u", "-c", helper, str(mfile)])):
        f_click(PID_); fb.quiet_since = time.time() - 60; fb.watch_hold(lambda: fb.a); r_ = [f_cmd()]; r_.append(f_min()); r_.append(f_cmd())
        fb.quiet_since = 0.0; f_click(99); fc.wins = {1: "normal"}; r_.append(f_cmd()); f_click(99); r_.append(f_cmd())          # the Dock, twice; the window is open to look
        f_click(PID_); r_.append(f_cmd()); r_.append(f_min()); r_.append(f_cmd()); f_click(0); r_.append(f_cmd()); f_help = fb.folded.clicks.proc
        fc.wins = {1: "normal"}; f_click(99); f_click(PID_); r_.append(f_cmd()); f_until(lambda: fb.folded.open); rl.resume("alpha", person=True); f_off = f_until(lambda: f_help.poll() is not None)
        f_click(99); r_.append(f_cmd()); fb.done.set(); threading.Event().wait(0.1)
    check("minimize: the whole round — held by a click, released, not held by the Dock, held by a click right after it, released, not held by a menu, held; after Continue the usual rule",
          r_ == [True, True, False, False, False, True, True, False, False, True, True], r_)
    check("minimize: one receipt and one message for each release; the helper ends when it isn't needed", f_sent == [("alpha", ["/bin/new"])] * 2 and f_rec.count(("cdp-broker", "resume", "alpha", "minimized", "released")) == 2 and f_off, (f_sent, f_rec, f_off))
    # clicked and minimized before the agent's next command: that command goes through, and the agent is told
    f_early = {}
    def f_before(name, first, then, state=None, on=True):
        rl.resume("alpha"); f_sent.clear(); f_rec.clear(); mouse[0] = 0.0
        b_ = cbm.Broker(dict(brow, name="alpha", resumeOnMinimize=on, releaseAfterMinutes=None, onResume=["/bin/new"]), tmp / "fold-e"); fc.b = b_; b_.to_browser = fc; b_.proc = FakeProc()
        def cmd(): b_.click_checked = 0.0; return bool(b_.held("Runtime.evaluate"))
        rl.saw_session("alpha", "conv-1", "hook", REL_ME, browser=True); real_pid = b_.proc.pid; rl.CLICK = lambda: (time.time() - mouse[0], real_pid)
        fc.wins = first; b_.watch_hold(lambda: b_.a); f_until(lambda: b_.folded); quiet = cmd() if first else None
        threading.Event().wait(0.3); mouse[0] = time.time(); fc.wins = then       # a click counts as new when it is later than a check takes
        if state: rl.hold("alpha", state, "asked")
        f_early[name] = (quiet, cmd(), cmd(), len(f_sent), [x_[3:] for x_ in f_rec]); return b_
    with rel_swap(rl, "FOLD_EVERY_S", 0.02), rel_swap(rl, "send_later", lambda a_, c_: f_sent.append((a_, c_))), rel_swap(rr, "write", lambda *a_, **k_: f_rec.append(a_)), rel_swap(rl, "Clicks", lambda pids: NoClicks()):
        for args_ in (("minimized", OPEN, MIN), ("looked at, clicked and minimized again", MIN, MIN), ("a second window open", {1: "normal", 2: "normal"}, {1: "minimized", 2: "normal"}), ("closed, another minimized", {1: "normal", 2: "minimized"}, {2: "minimized"}),
                      ("closed", OPEN, {}), ("unknown", OPEN, {1: None}), ("never looked before", None, MIN), ("asked", OPEN, MIN, "needs-permission"), ("stuck", OPEN, MIN, "stuck"), ("off", OPEN, MIN, None, False)): f_before(*args_).done.set(); threading.Event().wait(0.06)
        ask_ = cbm.Broker.windows_now
        def asks(self): rl.get("alpha") and rl.hold("alpha", "needs-permission", "may I"); return ask_(self)
        with rel_swap(cbm.Broker, "windows_now", asks): f_before("asked while it looked", OPEN, MIN).done.set()
        def broken(self): raise OSError("gone")
        with rel_swap(cbm.Broker, "windows", broken): f_before("the look fails", OPEN, MIN).done.set()
        b_ = f_before("open", OPEN, OPEN); fc.wins = MIN; f_quick = f_until(lambda: not rl.get("alpha")); b_.done.set()          # minimized right after the hold began, before the first look of its own
    f_go = (False, False, False, 1, [("click", "intervened"), ("minimized", "released")])
    check("minimize: clicked and minimized before the next command, that command isn't refused, and the agent gets the one message", f_early.pop("minimized") == f_go and f_early.pop("looked at, clicked and minimized again") == f_go, f_early)
    check("minimize: before the next command too — another window open, one closed, unknown, a failed look, ask (also just then), stuck and the setting off hold it", all(v_[1] and v_[2] and v_[3] == 0 for v_ in f_early.values()) and len(f_early) == 11, f_early)
    check("minimize: minimized right after the hold began, it is released", f_quick is True, f_quick)
    rl.resume("alpha")
finally:
    rl.time.time = rl_real_time; rl.CLICK = None; os.environ["RAINBOW_HOME"] = rh_home
fm1 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {"alpha": {"state": "intervened", "minimize": True}})
fm2 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {}, {"alpha": {"status": "sent", "by": "minimized"}})
fm3 = hmb.menu([{"agent": "alpha", "label": "Alpha", "color": "#7E57C2", "status": "up", "up": True}], False, [], None, {"alpha": {"state": "intervened", "minimize": True, "keep": True}})
del rel_reg["agents"]["alpha"]["releaseAfterMinutes"]; fold_bad = []
for v_ in ("yes", 1, None): rel_reg["agents"]["alpha"]["resumeOnMinimize"] = v_; (rel_home / "reg.json").write_text(json.dumps(rel_reg)); fold_bad.append("resumeOnMinimize" in json.dumps(bo_cli("status", "alpha", env=rel_env)[1]))
check("minimize: the menu bar says it and offers to keep holding; the setting is true or false",
      hmb.t("mb.minimize_goes_on") in fm1 and "param1=keep-holding" in fm1 and hmb.t("mb.by_timeout") in fm2 and "keep-holding" not in fm3 and all(fold_bad), (fm1, fm3, fold_bad))

print(f"\n{sum(results)}/{len(results)} passed")
if __name__ == "__main__":
    sys.exit(0 if all(results) else 1)


class Checks(unittest.TestCase):       # `python3 -m unittest discover -s tests`: the checks above ran at import; this reports them
    def test_all(self):
        self.assertTrue(results and all(results), f"{results.count(False)} of {len(results)} checks failed (❌ above)")
