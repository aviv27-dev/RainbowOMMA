"""rainbow_tabs — tab housekeeping for the agents' own browsers: a tab that keeps burning CPU long after anyone used it is
reloaded, and if it stays hot, closed. Run by `browser-owner tabs` (and its launchd job every 15 minutes).

    one run        through each agent's own CDP port: every page tab, its renderer's main-thread time over a few seconds
                   (Performance.getMetrics TaskDuration) → % of one core
    the rule       hot (≥ cpuPercent) in every run for hotMinutes, and stale (seen for minAgeHours, or on the same URL for
                   idleMinutes), and no other client attached to it (an agent driving it) → reload it; still hot for another
                   hotMinutes after the reload → close it. Never the browser's last tab.
    never          the human's Chrome or any browser outside browsers.json; an agent with "tabSweep": false, one in
                   tabSweep.exclude, or one managedBy another tool (a signed-in session that must not be reloaded, say); a browser whose
                   port isn't its own tree's. Nothing is killed: reload and close go through CDP (Page.reload,
                   Target.closeTarget) — no process is ever signalled.
    dry run        the default: what it would do is reported and logged, nothing is touched, until browsers.json says
                   "tabSweep": {"mode": "apply"} (or --apply is given by hand).

Settings (browsers.json, top level, all optional):
    "tabSweep": {"mode": "dry-run", "cpuPercent": 10, "hotMinutes": 30, "minAgeHours": 6, "idleMinutes": 120,
                 "sampleSeconds": 10, "gpuPercent": 15, "exclude": ["delta"]}
The browser's GPU process is measured too (SystemInfo.getProcessInfo): it can't be told per tab, so it is only reported,
with one notification when it stays above gpuPercent for hotMinutes.
"""
from __future__ import annotations

import fnmatch
import json
import os
import tempfile
import time
from urllib.parse import urlsplit

DEFAULTS = {"mode": "dry-run", "cpuPercent": 10.0, "hotMinutes": 30.0, "minAgeHours": 6.0, "idleMinutes": 120.0,
            "sampleSeconds": 10.0, "gpuPercent": 15.0, "exclude": []}
SKIP_URLS = ("devtools://", "chrome://", "chrome-extension://", "chrome-untrusted://", "about:blank")


def config(raw):
    """the tabSweep settings from the registry's raw JSON, with defaults; nonsense values fall back to the defaults"""
    got = raw.get("tabSweep") if isinstance(raw.get("tabSweep"), dict) else {}
    out = dict(DEFAULTS)
    for k, v in got.items():
        if k == "mode" and v in ("dry-run", "apply"):
            out[k] = v
        elif k == "exclude" and isinstance(v, list):
            out[k] = [str(x).strip().lower() for x in v]
        elif k in DEFAULTS and k not in ("mode", "exclude") and isinstance(v, (int, float)) and v > 0:
            out[k] = float(v)
    out["sampleSeconds"] = min(out["sampleSeconds"], 60.0)
    return out


def host(url):
    try:
        return urlsplit(url).hostname or url[:40]
    except ValueError:
        return url[:40]


def gpu_time(cdp):
    """the browser's GPU process CPU time so far (seconds), or None — it can't be told per tab, only per browser"""
    try:
        procs = cdp.call("SystemInfo.getProcessInfo").get("processInfo", [])
        return sum(float(x.get("cpuTime") or 0) for x in procs if x.get("type") == "GPU") if procs else None
    except OSError:
        return None


def sample(cdp, seconds, sleep=time.sleep):
    """→ ([{"id", "url", "title", "attached", "cpu"}] for every page tab, the number of page tabs, the GPU process's % of
    one core) — cpu: % over the window, None when unknown. One connection, flattened sessions; detached at the end."""
    infos = cdp.call("Target.getTargets").get("targetInfos", [])
    g1, t1 = gpu_time(cdp), time.monotonic()
    pages = [t for t in infos if t.get("type") == "page" and not str(t.get("url", "")).startswith(SKIP_URLS)]
    first = {}
    for t in pages:
        try:
            sid = cdp.call("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
            cdp.call("Performance.enable", {}, sid)
            first[t["targetId"]] = (sid, _metrics(cdp.call("Performance.getMetrics", {}, sid)))
        except OSError:
            continue
    if first or g1 is not None:
        sleep(seconds)
    g2, wall_g = gpu_time(cdp), max(time.monotonic() - t1, seconds)
    gpu = round(max(0.0, g2 - g1) / wall_g * 100, 1) if g1 is not None and g2 is not None else None
    out = []
    for t in pages:
        cpu, sid = None, None
        if t["targetId"] in first:
            sid, m1 = first[t["targetId"]]
            try:
                m2 = _metrics(cdp.call("Performance.getMetrics", {}, sid))
                wall = m2.get("Timestamp", 0) - m1.get("Timestamp", 0)
                if wall > 0 and "TaskDuration" in m1 and "TaskDuration" in m2:
                    cpu = round(max(0.0, m2["TaskDuration"] - m1["TaskDuration"]) / wall * 100, 1)
            except OSError:
                pass
        out.append({"id": t["targetId"], "url": str(t.get("url", "")), "title": str(t.get("title", ""))[:80],
                    "attached": bool(t.get("attached")), "cpu": cpu, "session": sid})
    kept = kept_ids(out, getattr(cdp, "keep_rules", None))       # never reloaded or closed (keepTabs)
    for x in out:
        if x["id"] in kept:
            x["attached"] = True
    return out, len([t for t in infos if t.get("type") == "page"]), gpu


def _metrics(res):
    return {m.get("name"): float(m.get("value") or 0) for m in res.get("metrics", []) if isinstance(m, dict)}


def plan(tabs, recs, cfg, now, page_count):
    """the rule, with no I/O → (tabs with an "action", the new per-tab records). action: None · reload · close ·
    skip-in-use (a client is attached: an agent drives it) · skip-last-tab"""
    new, out, left = {}, [], page_count
    for t in tabs:
        r = dict(recs.get(t["id"]) or {"firstSeen": now, "url": t["url"], "urlSince": now})
        if r.get("url") != t["url"]:                     # it navigated: someone uses it — start over
            r.update(url=t["url"], urlSince=now, hotSince=None, reloaded=False)
        hot = t["cpu"] is not None and t["cpu"] >= cfg["cpuPercent"]
        if hot:
            r["hotSince"] = r.get("hotSince") or now
            r.pop("coolSince", None)
        else:
            r["hotSince"] = None
            r["coolSince"] = r.get("coolSince") or now
            if now - r["coolSince"] >= cfg["hotMinutes"] * 60:
                r["reloaded"] = False                    # cool long enough: a later fever starts with a reload again
        hot_long = hot and now - r["hotSince"] >= cfg["hotMinutes"] * 60
        stale = now - r["firstSeen"] >= cfg["minAgeHours"] * 3600 or now - r["urlSince"] >= cfg["idleMinutes"] * 60
        action = None
        if hot_long and stale:
            if t["attached"]:
                action = "skip-in-use"
            elif not r.get("reloaded"):
                action = "reload"
            elif left <= 1:
                action = "skip-last-tab"
            else:
                action = "close"
                left -= 1
        new[t["id"]] = r
        out.append({**t, "action": action, "hotForMinutes": int((now - r["hotSince"]) / 60) if r.get("hotSince") else 0,
                    "seenForHours": round((now - r["firstSeen"]) / 3600, 1)})
    return out, new


def state_path(shared, agent):
    return shared / "state" / f"tabs-{agent}.json"


def load_state(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path, d):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(d, ensure_ascii=False))
    os.replace(tmp, path)


def sweep_agent(a, cfg, apply, view, shared, cdp_class, now=None, sleep=time.sleep):
    """one agent's browser → {"agent", "status", "tabs": [...]}; acts only when apply. view, shared and cdp_class are
    browser-owner's (its picture of the browser, $RAINBOW_HOME, cdp_for: its CDP connection to the agent)"""
    now = time.time() if now is None else now
    v = view(a)
    if v["status"] != "up":                              # down, hung, blocked (a foreign listener on its port) …: nothing to do
        return {"agent": a["name"], "status": v["status"], "tabs": []}
    sp = state_path(shared, a["name"])
    st = load_state(sp)
    with cdp_class(a, timeout=10) as cdp:
        tabs, pages, gpu = sample(cdp, cfg["sampleSeconds"], sleep)
        for t in tabs:                                   # before anything is decided: while the measurement is attached every tab
            if t["session"]:                             # reads as in use, and another client can't be told from it
                try:
                    cdp.call("Target.detachFromTarget", {"sessionId": t["session"]})
                except OSError:
                    pass
        planned, recs = plan(tabs, st.get("tabs") or {}, cfg, now, pages)
        for t in planned:
            t["done"] = False
            if not apply or t["action"] not in ("reload", "close"):
                continue
            try:
                why = in_the_way(cdp, t["id"], t["url"], last=t["action"] == "close")
                if why:
                    t["action"] = "skip-last-tab" if why == "last" else "skip-in-use"
                elif t["action"] == "reload":
                    sid = cdp.call("Target.attachToTarget", {"targetId": t["id"], "flatten": True})["sessionId"]
                    try:
                        cdp.call("Page.reload", {"ignoreCache": False}, sid)
                        t["done"] = True
                        recs[t["id"]].update(reloaded=True, reloadedAt=now, hotSince=None)
                    finally:
                        cdp.call("Target.detachFromTarget", {"sessionId": sid})
                else:
                    cdp.call("Target.closeTarget", {"targetId": t["id"]})
                    recs.pop(t["id"], None)
                    t["done"] = True
            except (OSError, ValueError, KeyError) as exc:
                t["error"] = str(exc)[:120]
    st["tabs"] = recs                                    # tabs that are gone drop out with it
    save_state(sp, st)
    st["gpuHotSince"] = (st.get("gpuHotSince") or now) if gpu is not None and gpu >= cfg["gpuPercent"] else None
    alert = bool(st["gpuHotSince"]) and now - st["gpuHotSince"] >= cfg["hotMinutes"] * 60 and not st.get("gpuAlerted")
    st["gpuAlerted"] = bool(st["gpuHotSince"]) and (alert or bool(st.get("gpuAlerted")))     # once per hot spell
    save_state(sp, st)
    return {"agent": a["name"], "status": "swept", "gpu": gpu, "gpuAlert": alert,
            "gpuHotMinutes": int((now - st["gpuHotSince"]) / 60) if st.get("gpuHotSince") else 0,
            "tabs": [{k: x[k] for k in ("id", "url", "title", "cpu", "action", "done", "hotForMinutes", "seenForHours", "attached")}
                     | ({"error": x["error"]} if "error" in x else {}) for x in planned]}


def summarize(results, cpu_percent):
    """counts across agents → {"reloaded", "closed", "wouldReload", "wouldClose", "hot"}"""
    c = {"reloaded": 0, "closed": 0, "wouldReload": 0, "wouldClose": 0, "hot": 0, "gpuHot": 0}
    for r in results:
        if r.get("gpuHotMinutes"):
            c["gpuHot"] += 1
        for t in r.get("tabs", []):
            if (t.get("cpu") or 0) >= cpu_percent:
                c["hot"] += 1
            if t.get("action") == "reload":
                c["reloaded" if t.get("done") else "wouldReload"] += 1
            elif t.get("action") == "close":
                c["closed" if t.get("done") else "wouldClose"] += 1
    return c


def daily(shared, counts, today=None):
    """add this run's counts to today's; → yesterday's totals when the day just changed (one summary a day), else None"""
    today = today or time.strftime("%Y-%m-%d")
    p = shared / "state" / "tabs-daily.json"
    d = load_state(p)
    prev = None
    if d.get("day") and d["day"] != today:
        prev = {"day": d["day"], **{k: d.get(k, 0) for k in counts}}
        d = {}
    d["day"] = today
    for k, v in counts.items():
        d[k] = int(d.get(k, 0)) + int(v)
    save_state(p, d)
    return prev


# ── a job's tabs (#43): what a job opened is closed when it ends — after asking the agent ──
JOB_GRACE_S = 60


def jobs_path(shared, agent):
    return shared / "state" / f"tabs-job-{agent}.json"


# ── tabs that must stay (keepTabs): a session a person must enter again — a smart card and its PIN, say — dies with its tab ──
def keep_rules(spec, where="keepTabs"):
    """browsers.json "keepTabs" (top level, and/or in an agent's row) → [{"match", "keep", "why"}]. Each rule: "match" — a
    host pattern ("*.portal.example") or, with "://", a pattern on the whole address; "keep" — how many of its tabs stay
    (the most recently used first; default 1); "why" — shown in the answer. Raises ValueError on anything else."""
    if spec in (None, []):
        return []
    if not isinstance(spec, list):
        raise ValueError(f"{where} must be a list of {{\"match\": …, \"keep\": N, \"why\": …}}")
    out = []
    for r in spec:
        m = str(r.get("match") or "").strip() if isinstance(r, dict) else ""
        if not m or len(m) > 200 or any(c in m for c in "\x00\n\r"):
            raise ValueError(f"{where}: each rule needs a \"match\" (a host like *.portal.example, or an address pattern)")
        try:
            keep = int(r.get("keep", 1))
        except (TypeError, ValueError):
            raise ValueError(f"{where}: \"keep\" is a number of tabs (1 or more)") from None
        if keep < 1:
            raise ValueError(f"{where}: \"keep\" is a number of tabs (1 or more)")
        out.append({"match": m, "keep": keep, "why": str(r.get("why") or "keepTabs")[:80]})
    return out


def keep_matches(pattern, url):
    if "://" in pattern:
        return fnmatch.fnmatchcase(url, pattern)
    h = (urlsplit(url).hostname or "").lower()
    return bool(h) and fnmatch.fnmatchcase(h, pattern.lower())


def kept_ids(tabs, rules):
    """{tab id: why} — for each rule, its first `keep` matching tabs in Chrome's order (no I/O)"""
    out = {}
    for r in rules or ():
        hits = [t["id"] for t in tabs if t["id"] not in out and keep_matches(r["match"], t["url"])]
        out.update({i: r["why"] for i in hits[:r["keep"]]})
    return out


def pages_of(cdp):
    """→ [{"id", "url", "title", "attached", "opener"}] for the browser's page tabs. A tab keepTabs keeps (the rules ride on
    the connection: browser-owner's cdp_for) reads as attached — every closing path already leaves such a tab alone."""
    pages = [{"id": t["targetId"], "url": str(t.get("url", "")), "title": str(t.get("title", ""))[:80], "attached": bool(t.get("attached")),
              "opener": t.get("openerId")} for t in cdp.call("Target.getTargets").get("targetInfos", []) if t.get("type") == "page"]
    kept = kept_ids(pages, getattr(cdp, "keep_rules", None))
    for p in pages:
        if p["id"] in kept:
            p.update(attached=True, keep=kept[p["id"]])
    return pages


def in_the_way(cdp, tab, url=None, last=True, attached_too=False):
    """a new look at one tab, right before it is closed or reloaded → None: go on; else why not: "held" (its person has the
    browser), "gone", "in-use" (a client is attached, or keepTabs keeps it), "moved" (not at `url` any more: somebody uses it)
    or "last". attached_too: a session's end — only a kept tab is in use. An error is the caller's: no answer, no action.
    Between this look and the command that follows it a client can still come in: a moment, not a whole round of closing"""
    held = getattr(cdp, "held", None)                       # browser-owner's cdp_for
    if held and held():
        return "held"
    pages = pages_of(cdp)
    p = next((x for x in pages if x["id"] == tab), None)
    if not p:
        return "gone"
    if p.get("keep") if attached_too else p["attached"]:
        return "in-use"
    if url is not None and p["url"] != url:
        return "moved"
    return "last" if last and len(pages) <= 1 else None


def close_tab(cdp, tab, url=None, attached_too=False):
    """close it if nothing is in the way (in_the_way) → did it"""
    try:
        if in_the_way(cdp, tab, url, attached_too=attached_too):
            return False
        cdp.call("Target.closeTarget", {"targetId": tab})
        return True
    except (OSError, ValueError, KeyError):
        return False


def job_candidates(before, pages, kept=()):
    """the tabs a job opened that may close (no I/O): opened since job-start, no other client attached, not kept by the
    agent, and not opened by a tab that stays open — and never the browser's last tab"""
    ids = {p["id"] for p in pages}
    fresh = [p for p in pages if p["id"] not in set(before)]
    cands = [p for p in fresh if not p["attached"] and p["id"] not in set(kept)]
    staying = ids - {p["id"] for p in cands}
    cands = [p for p in cands if not (p.get("opener") and p["opener"] in staying and p["opener"] not in set(before))]
    while cands and len(ids) - len(cands) < 1:             # one tab always stays
        cands.pop()
    return cands


def job_start(cdp, shared, agent, now=None):
    """a job begins. Tabs a finished job left pending whose grace ran out close first (#55: a new session must not forget
    them); the ones still in their grace stay pending."""
    old = load_state(jobs_path(shared, agent))
    closed = job_close(cdp, shared, agent, now=now, only_expired=True)["closed"] if old.get("pending") else []
    still = load_state(jobs_path(shared, agent)).get("pending") or {}
    d = {"start": time.time() if now is None else now, "before": [p["id"] for p in pages_of(cdp)], "pending": {}, "kept": []}
    d["pending"] = still
    save_state(jobs_path(shared, agent), d)
    return {"status": "started", "tabs": len(d["before"]), **({"closedFromLastJob": closed} if closed else {})}


def newest_job_tab(before, pages, leaving=()):
    """the tab a job opened most recently among those that stay (no I/O): not one about to close, and not the opener of
    another staying job tab (what it opened is newer); last in Chrome's list among the rest. None when the job opened none."""
    staying = [p for p in pages if p["id"] not in set(before) and p["id"] not in set(leaving)]
    openers = {p.get("opener") for p in staying}
    leaves = [p for p in staying if p["id"] not in openers]
    return (leaves or staying or [None])[-1]


def activate_newest(cdp, before, pages, leaving=()):
    """bring the job's newest staying tab to the front of the agent's window (Target.activateTarget) → its id, or None"""
    tab = newest_job_tab(before, pages, leaving)
    if not tab:
        return None
    try:
        cdp.call("Target.activateTarget", {"targetId": tab["id"]})
        return tab["id"]
    except OSError:
        return None


def job_end(cdp, shared, agent, grace=JOB_GRACE_S, now=None, activate=False):
    """→ the tabs that will close unless the agent keeps them (the question to the agent); nothing closes here. activate:
    the job's newest tab that stays comes to the front (never while the human is at the Mac — the caller decides).
    Tabs an earlier job left stay pending with their own deadline; one that is in use now doesn't."""
    now = time.time() if now is None else now
    d = load_state(jobs_path(shared, agent))
    if not d.get("start"):
        return 2, {"status": "refused", "why": f"no job was started — run `browser-owner job-start {agent}` when a job begins"}
    pages = pages_of(cdp)
    cands = job_candidates(d.get("before") or [], pages, d.get("kept") or [])
    front = activate_newest(cdp, d.get("before") or [], pages, [p["id"] for p in cands]) if activate else None
    free = {p["id"] for p in pages if not p["attached"]}
    earlier = {i: {**v, "earlier": True} for i, v in (d.get("pending") or {}).items() if i in free}
    asked = {p["id"]: {"title": p["title"], "site": host(p["url"]), "closeAfter": now + grace, "opener": p.get("opener"), "url": p["url"]}
             for p in cands}
    d["pending"] = {**earlier, **asked}
    d["kept"] = []                                           # what was kept is asked about again next time
    save_state(jobs_path(shared, agent), d)
    return 0, {"status": "ask" if cands else "nothing", "close": [{"id": i, "title": v["title"], "site": v["site"]} for i, v in asked.items()],
               "graceSeconds": int(grace), **({"front": front} if front else {}),
               "keep": f"keep any you still need: browser-owner job-keep {agent} <id> … — the rest close: browser-owner job-close {agent}"
                       f" (or by themselves after {int(grace)} s)"}


def job_keep(shared, agent, ids):
    """keep these tabs — and the tabs they opened (a popup of a page the agent still needs stays with it)"""
    d = load_state(jobs_path(shared, agent))
    pending = d.get("pending") or {}
    kept = [i for i in ids if i in pending]
    grew = True
    while grew:
        more = [i for i, v in pending.items() if i not in kept and v.get("opener") in kept]
        kept += more
        grew = bool(more)
    for i in kept:
        pending.pop(i, None)
    d["kept"] = sorted(set(d.get("kept") or []) | set(kept))
    save_state(jobs_path(shared, agent), d)
    return {"status": "kept", "kept": kept}


def job_close(cdp, shared, agent, now=None, only_expired=False, activate=False):
    """close the pending tabs (after the agent's answer, or once their grace ran out); each is looked at again right before
    (in_the_way). The answer is about the job that just ended: a tab an earlier one left waits for its own deadline. A tab
    whose time ran out at another address than at the job's end is used for something else: it is off the list, and stays"""
    now = time.time() if now is None else now
    d = load_state(jobs_path(shared, agent))
    pending = d.get("pending") or {}
    if not pending:
        return {"status": "nothing", "closed": []}
    pages = pages_of(cdp)
    live = {p["id"]: p for p in pages}
    by_time = {i for i, v in pending.items() if only_expired or v.get("earlier")}
    todo = [i for i, v in pending.items() if i in live and not live[i]["attached"] and (i not in by_time or v.get("closeAfter", 0) <= now)]
    moved = [i for i in todo if i in by_time and pending[i].get("url", live[i]["url"]) != live[i]["url"]]
    closed = [i for i in todo if i not in moved and close_tab(cdp, i, live[i]["url"])]
    for i in list(pending):
        if i in closed or i in moved or i not in live:
            pending.pop(i)
    d["pending"] = pending
    save_state(jobs_path(shared, agent), d)
    front = activate_newest(cdp, d.get("before") or [], [p for p in pages if p["id"] not in closed], list(pending)) if activate and closed else None
    return {"status": "closed", "closed": closed, "stillPending": list(pending), **({"front": front} if front else {})}


# ── a tidy agent browser (#76): on start and before idle-stop, duplicates, blank pages and too many tabs go ──
MAX_TABS = 8
BLANK = ("about:blank", "chrome://newtab/", "chrome://new-tab-page/", "chrome-search://local-ntp/local-ntp.html")


def is_blank(url):
    return url.strip() in BLANK or url.startswith("chrome://newtab") or url.startswith("chrome://new-tab-page")


def by_last_use(cdp, pages):
    """→ (the pages, most recently used first, True), or (the pages, False) when Chrome doesn't say: Target.getTargets has no
    order, only a port's /json/list does (browser-owner's cdp_for brings it as `last_use`)"""
    ask = getattr(cdp, "last_use", None)
    try:
        at = {i: n for n, i in enumerate(ask() or ())} if ask else {}
    except (OSError, ValueError, KeyError, TypeError):
        at = {}
    if not pages or any(p["id"] not in at for p in pages):
        return pages, False
    return sorted(pages, key=lambda p: at[p["id"]]), True


def tidy_plan(pages, max_tabs=MAX_TABS, drop_urls=(), ordered=True):
    """the tabs to close (no I/O), each with its reason — "job" (a finished job left it), "duplicate" (the same address in a
    more recently used tab), "blank", "over-cap" (the least recently used past max_tabs). pages: most recently used
    first (by_last_use). Never closed: a tab another client is attached to, the most recently used tab, and the browser's last
    tab. Not ordered: which tab was used last isn't known, so no duplicate and no tab past max_tabs closes"""
    if not pages:
        return []
    protected = {p["id"] for p in pages if p.get("attached")} | ({pages[0]["id"]} if ordered else set())
    drop = set(drop_urls)
    close, seen = [], {p["url"] for p in pages if p["id"] in protected and not is_blank(p["url"])}
    for p in pages:
        if p["id"] in protected:
            continue
        if p["url"] in drop:
            close.append(dict(p, reason="job"))
        elif is_blank(p["url"]):
            close.append(dict(p, reason="blank"))
        elif ordered and p["url"] in seen:
            close.append(dict(p, reason="duplicate"))
        else:
            seen.add(p["url"])
    gone = {c["id"] for c in close}
    left = [p for p in pages if p["id"] not in gone]
    extra = len(left) - max(1, int(max_tabs)) if ordered else 0
    for p in reversed(left):                                  # least recently used first
        if extra <= 0:
            break
        if p["id"] not in protected:
            close.append(dict(p, reason="over-cap"))
            extra -= 1
    while close and len(pages) - len(close) < 1:              # one tab always stays
        close.pop()
    return close


def close_tabs(cdp, ids, attached_too=False, urls=None):
    """close these tabs through CDP — each looked at again right before (in_the_way). urls: {tab id: its address when this was
    decided}. attached_too (a session's end, `finish`): a client still attached is that session's own leftover connection, so
    only a kept tab (keepTabs, stayUp) stays."""
    return [i for i in ids if close_tab(cdp, i, (urls or {}).get(i), attached_too)]


def tidy(cdp, shared, agent, max_tabs=MAX_TABS, apply=False):
    """the tidy pass on one agent's browser; apply=False (tabSweep's dry run) only reports. The addresses a finished job
    left (`lastJobUrls`, kept by idle-stop) are closed too — so a relaunch brings back the session without them."""
    d = load_state(jobs_path(shared, agent))
    drop = d.get("lastJobUrls") or ()
    closed = []
    def plan_now():                                          # Chrome may list a tab it is still closing: not one of the open ones
        pages, ordered = by_last_use(cdp, [p for p in pages_of(cdp) if p["id"] not in closed])
        return tidy_plan(pages, max_tabs, drop, ordered), ordered
    plan_, ordered = plan_now()
    for c in plan_ if apply else ():                         # a new plan before each: its twin may be gone, or it is the one in use now
        try:
            still = {(x["id"], x["url"]) for x in plan_now()[0]}
        except (OSError, ValueError, KeyError):
            break
        if (c["id"], c["url"]) in still and close_tab(cdp, c["id"], c["url"]):
            closed.append(c["id"])
    if apply and d.get("lastJobUrls"):
        d.pop("lastJobUrls")
        save_state(jobs_path(shared, agent), d)
    return {"status": ("tidied" if apply else "would-tidy") if plan_ else "nothing", "maxTabs": int(max_tabs),
            "close": [{"id": c["id"], "site": host(c["url"]), "reason": c["reason"]} for c in plan_], "closed": closed,
            **({} if ordered else {"lastUse": "unknown"})}


def idle_close(cdp, shared, agent):
    """before idle-stop: the tabs the agent's job opened close now — no question, the agent is idle by definition — and
    their addresses are kept, so a relaunch that restores the last session can drop them (restoreTabs "lastJob")"""
    d = load_state(jobs_path(shared, agent))
    pages = pages_of(cdp)
    ids = list((d.get("pending") or {}).keys())
    if d.get("start"):
        ids += [p["id"] for p in job_candidates(d.get("before") or [], pages, d.get("kept") or []) if p["id"] not in ids]
    if not ids:
        return {"status": "nothing", "closed": []}
    urls = {p["id"]: p["url"] for p in pages}
    closed = close_tabs(cdp, ids, urls=urls)
    d.update({"pending": {}, "start": None, "before": [], "kept": [], "lastJobUrls": sorted({urls[i] for i in closed if i in urls})})
    save_state(jobs_path(shared, agent), d)
    return {"status": "closed", "closed": closed}

