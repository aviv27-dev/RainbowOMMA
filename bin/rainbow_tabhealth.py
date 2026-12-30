"""rainbow_tabhealth — do the tabs of an agent's browser still answer? Checked and shown, never touched (#153).

A browser whose tabs all crashed still answers on its port, so it reads as "up". One round asks every page tab two things:
    Inspector.enable    a tab with no process says so at once (Inspector.targetCrashed): it crashed, or Chrome never loaded it
    Page.enable         answered by the page's own process. No answer in ANSWER_S = a miss
Neither runs code in the page, takes focus, loads anything, or counts as the agent working, and a held agent's browser
allows both. Measured on Chrome 158: a busy loop and an open alert/confirm/prompt look the same from outside (no answer), so
both are "silent", never "crashed". A frozen tab, one Chrome discarded (it isn't woken), one waiting for its first byte
and one paused in a debugger all answer; a miss while the tab is on its way to another page isn't one.
A tab Chrome discarded or didn't load yet after a restart is well, but on some versions it has no process either (Chrome 159
on a Mac). Its page came back from a saved list, which its history shows as "reload"; so can a page someone reloaded. Such
a tab is "unloaded", and becomes "crashed" only if the same tab was seen with a process before (a discard gives a new id).
It is shown apart, as "not loaded": nothing is wrong, but a command sent to its page waits until the tab is loaded again.
"silent" is reported after misses in two rounds in a row, at least GAP_S apart; a crash at once.
"""
from __future__ import annotations

import re
import socket
import time
from urllib.parse import urlsplit

from rainbow_i18n import t
from rainbow_tabs import load_state, save_state

ANSWER_S = 3.0
EVERY_S = 300.0          # cdp-broker's rounds (pipe mode); in port mode the scheduled jobs make them, less often
GAP_S = 60.0             # two misses of one tab closer than this are one
STALE_S = 45 * 60.0      # a round this old says nothing about now
FORMAT = 2                # of the state file; one in another format is as good as none, so no upgrade has to read it
SKIP = ("devtools://", "chrome-extension://")


def path(shared, agent):
    return shared / "state" / f"tab-health-{agent}.json"


def site(url):
    """the host of a web page's address, or "" — never another part of the address: this is kept in a file and shown"""
    try:
        u = urlsplit(url)
        name = (u.hostname or "") if u.scheme in ("http", "https") else ""
    except ValueError:
        return ""
    return name if re.fullmatch(r"[a-z0-9._:-]{1,253}", name) else ""


def last(shared, agent):
    """the last round's record, or {}"""
    rec = load_state(path(shared, agent))
    return rec if rec.get("format") == FORMAT else {}


def ask(cdp, seconds=ANSWER_S):
    """one round on an open connection → [{"id", "site", "state": ok | crashed | unloaded | loading | silent}], one for each page tab"""
    pages = [x for x in cdp.call("Target.getTargets").get("targetInfos", [])
             if x.get("type") == "page" and not str(x.get("url", "")).startswith(SKIP)]
    by_session, waiting, asked, state = {}, {}, {}, {}
    for x in pages:
        try:
            by_session[cdp.call("Target.attachToTarget", {"targetId": x["targetId"], "flatten": True})["sessionId"]] = x["targetId"]
        except OSError as exc:
            if not str(exc).startswith("cdp Target.attachToTarget"):     # the connection, not a tab that closed meanwhile
                raise
    for sid in by_session:                                  # all at once: the wait is one ANSWER_S, however many tabs
        for method in ("Inspector.enable", "Page.enable"):
            cdp.ids += 1
            cdp._send({"id": cdp.ids, "method": method, "params": {}, "sessionId": sid})
        waiting[cdp.ids] = sid
    until = time.monotonic() + seconds
    while (waiting or asked) and time.monotonic() < until:
        cdp.sk.settimeout(max(0.05, until - time.monotonic()))
        try:
            m = cdp._recv_msg()
        except socket.timeout:            # its own class before Python 3.10
            break
        sid = m.get("sessionId")
        if m.get("method") == "Inspector.targetCrashed" and sid in by_session and sid not in asked.values():
            state[sid] = "unloaded"                         # until its history says otherwise; a held agent's browser refuses that
            waiting = {i: s for i, s in waiting.items() if s != sid}
            cdp.ids += 1
            asked[cdp.ids] = sid
            cdp._send({"id": cdp.ids, "method": "Page.getNavigationHistory", "params": {}, "sessionId": sid})
        elif m.get("id") in asked:
            sid, h = asked.pop(m["id"]), m.get("result") or {}
            now_at = h.get("currentIndex", -1)
            if 0 <= now_at < len(h.get("entries") or []) and h["entries"][now_at].get("transitionType", "reload") != "reload":
                state[sid] = "crashed"
        elif m.get("method") == "Page.frameStartedNavigating" and sid in by_session:
            state.setdefault(sid, "loading")
        elif m.get("id") in waiting:
            state[waiting.pop(m["id"])] = "ok"              # an error is an answer too
    url = {x["targetId"]: str(x.get("url", "")) for x in pages}
    return [{"id": tid, "site": site(url[tid]), "state": state.get(sid, "silent")} for sid, tid in by_session.items()]


def note(prev, seen, roots, now):
    """the record after this round: prev (the last record) + what this round saw"""
    age = now - float(prev.get("at") or 0)
    old = {x["id"]: x for x in prev.get("tabs", [])} if prev.get("roots") == roots and 0 <= age < STALE_S else {}
    lived = set(prev.get("lived", [])) if prev.get("roots") == roots else set()
    before = {x["id"]: x["since"] for x in prev.get("unloaded", [])} if prev.get("roots") == roots else {}
    tabs, unloaded = [], []
    for x in seen:
        if x["state"] == "unloaded" and (x["id"] in lived or old.get(x["id"], {}).get("state") == "crashed"):
            x = {**x, "state": "crashed"}
        if x["state"] == "unloaded":
            unloaded.append({**x, "since": before.get(x["id"], now)})
        if x["state"] not in ("crashed", "silent"):
            continue
        was = old.get(x["id"], {})
        if was.get("state") != x["state"]:
            tabs.append({**x, "since": now, "misses": 1, "missAt": now})
        else:                                               # each tab has its own clock: misses closer than GAP_S are one
            more = now - was["missAt"] >= GAP_S
            tabs.append({**x, "since": was["since"], "misses": was["misses"] + more, "missAt": now if more else was["missAt"]})
    return {"format": FORMAT, "at": now, "roots": roots, "pages": len(seen), "tabs": tabs, "unloaded": unloaded,
            "lived": [x["id"] for x in seen if x["state"] not in ("crashed", "unloaded") or x["id"] in lived]}


def check(cdp, shared, agent, roots, now=None):
    f = path(shared, agent)
    rec = note(last(shared, agent), ask(cdp), roots, time.time() if now is None else now)
    save_state(f, rec)
    return rec


def due(shared, agent, now=None):
    """no round in the last two broker rounds: a browser on a port, or a broker from before this version"""
    return (time.time() if now is None else now) - float(last(shared, agent).get("at") or 0) > 2 * EVERY_S


def read(shared, agent, roots, sites=False, now=None):
    """what to show → {"pages", "notAnswering", "crashed" (how many of those), "notLoaded" (none of those), "at"[, "tabs"]};
    None: no round on this browser lately"""
    rec = last(shared, agent)
    now = time.time() if now is None else now
    if not roots or rec.get("roots") != roots or not 0 <= now - float(rec.get("at") or 0) < STALE_S:
        return None
    asleep = rec.get("unloaded", [])           # a record from before this key has none
    bad = [x for x in rec["tabs"] if x["state"] == "crashed" or x["misses"] >= 2]
    def iso(s): return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(s))
    out = {"pages": rec["pages"], "notAnswering": len(bad), "crashed": sum(x["state"] == "crashed" for x in bad),
           "notLoaded": len(asleep), "at": iso(rec["at"])}
    if sites:
        out["tabs"] = [{"site": x["site"], "state": x["state"], "since": iso(x["since"])} for x in bad + asleep]
        if asleep:
            out["next"] = t("tabs.not_loaded_next")
    return out
