"""rainbow_keepwarm — while an agent waits for its person, its sites stay signed in.

Some sites sign out a tab that is quiet for a few minutes. An agent's own script can prevent that, but in pipe mode a hold
refuses it: every client of an agent has the same key, so the broker can't tell that script from the agent. So the broker
does it by itself (cdp-broker), only while the agent is held, with code of its own; nothing a client sends enters it.
After a hold the clock ended (releaseAfterMinutes) it goes on until the agent's first browser command, 30 minutes at most.
Off until the agent's row in browsers.json has rules (pipe mode only):

    "keepWarm": [{"match": "portal.example", "url": "https://portal.example/home", "everyMinutes": 7,
                  "signedOut": ["/login"], "signedIn": "Sign out", "skipWhenPath": ["/forms/"], "idleEvents": true}]

    match, url    the exact host, and a fixed https page on it: a GET with the tab's cookies, from inside a tab already open
                  on that origin. The page must be one that a GET changes nothing on
    everyMinutes  2–240, 7 when left out. The first request comes that long after the hold began, and never two closer
    signedOut     plain texts looked for in the address the answer came from, after redirects
    signedIn      a plain text the answer must contain
    skipWhenPath  a tab whose path begins with one of these is left alone (a form being filled in)
    idleEvents    also a mousemove, pointermove and scroll event on the document, for the page's own idle timer

It never navigates, opens, closes, clicks or shows anything. What it keeps ($RAINBOW_HOME/state/keepwarm.json, shown by
`browser-owner holds`): when, the HTTP status, and one word —
    ok          signed in, by your signedIn / signedOut          signed-out  signed out: nothing more until the next hold
    unknown     no rule to tell by; an answer without an address and no signedIn to look for; or a redirect to another
                origin (the browser stops there, and that site gets no request)
    error       a status of 400 and up, a timeout, no answer     no-tab      no open tab to do it in; nothing was sent
The answer is compared inside the page: its text and its address never leave it.
"""
from __future__ import annotations

import json
import re
import secrets
import time
from urllib.parse import urlsplit

import rainbow_hold

KEYS = {"match", "url", "everyMinutes", "signedOut", "signedIn", "skipWhenPath", "idleEvents"}
EVERY = (2, 240, 7)               # minutes: least, most, when left out
HOST = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$")
TICK_S = 5.0
NO_TAB_AGAIN_S = 30.0             # nothing was sent (no tab, Chrome busy): look again sooner than the interval
FETCH_TIMEOUT_S = 20.0
ANSWER_S = 10.0                   # for each of the broker's own questions to Chrome
RESULTS = ("ok", "signed-out", "unknown", "error", "no-tab")
WORLD = "rainbowomma-" + secrets.token_hex(6)      # the isolated world's name: cdp-broker tells no client about it


def _texts(v, where, most=10):
    if not isinstance(v, list) or len(v) > most or not all(isinstance(x, str) and x.strip() and len(x) <= 200 for x in v):
        raise ValueError(f"{where} is a list of up to {most} texts")
    return list(v)


def rules(spec, where="keepWarm"):
    """browsers.json "keepWarm" → checked rows with their defaults; ValueError on anything else"""
    if spec in (None, []):
        return []
    if not isinstance(spec, list) or len(spec) > 10:
        raise ValueError(f"{where} is a list of up to 10 rows")
    out = []
    for r in spec:
        if not isinstance(r, dict) or set(r) - KEYS:
            raise ValueError(f"{where}: each row has only {', '.join(sorted(KEYS))}")
        host, url = r.get("match"), r.get("url")
        if not isinstance(host, str) or not HOST.match(host.lower()):
            raise ValueError(f"{where}: match is one exact host name, like portal.example")
        host = host.lower()
        try:
            u = urlsplit(url) if isinstance(url, str) and len(url) <= 500 and re.fullmatch(r"[\x21-\x7e]+", url) else None
            port = u.port if u else None
        except ValueError:
            u = None
        if not u or u.scheme != "https" or u.hostname != host or "@" in u.netloc or u.fragment or "\\" in url:
            raise ValueError(f"{where}: url is an https address on {host} itself")
        every = r.get("everyMinutes", EVERY[2])
        if isinstance(every, bool) or not isinstance(every, int) or not EVERY[0] <= every <= EVERY[1]:
            raise ValueError(f"{where}: everyMinutes is a whole number, {EVERY[0]} to {EVERY[1]}")
        inn = r.get("signedIn")
        if inn is not None:
            _texts([inn], f"{where}: signedIn")
        skip = _texts(r.get("skipWhenPath") or [], f"{where}: skipWhenPath")
        if not all(x.startswith("/") for x in skip):
            raise ValueError(f"{where}: skipWhenPath are beginnings of a path, like /forms/")
        if not isinstance(r.get("idleEvents", False), bool):
            raise ValueError(f"{where}: idleEvents is true or false")
        out.append({"match": host, "url": url, "origin": f"https://{host}" + (f":{port}" if port and port != 443 else ""), "everyMinutes": every,
                    "signedOut": _texts(r.get("signedOut") or [], f"{where}: signedOut"), "signedIn": inn, "skipWhenPath": skip,
                    "idleEvents": r.get("idleEvents", False)})
    return out


CODE = r"""(async r => {
  if (location.origin !== r.origin || r.skipWhenPath.some(p => location.pathname.startsWith(p))) return {result: "no-tab"};
  if (r.idleEvents) for (const n of ["mousemove", "pointermove", "scroll"]) document.dispatchEvent(new Event(n, {bubbles: true}));
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), r.timeoutMs);
  let status = null;
  try {
    const a = await fetch(r.url, {method: "GET", mode: "same-origin", credentials: "same-origin", cache: "no-store", signal: stop.signal});
    status = a.status;
    if (r.signedOut.some(t => a.url.includes(t))) return {result: "signed-out", status};
    if (!a.ok) return {result: "error", status};
    if (r.signedIn !== null) {
      const set = /charset\s*=\s*"?([^\s;"]+)/i.exec(a.headers.get("content-type") || ""), body = await a.arrayBuffer();
      let as; try { as = new TextDecoder(set ? set[1] : "utf-8"); } catch (e) { as = new TextDecoder(); }
      return {result: as.decode(body).includes(r.signedIn) ? "ok" : "signed-out", status};
    }
    return {result: r.signedOut.length && a.url ? "ok" : "unknown", status};          // no address (a page's service worker made the answer): no proof
  } catch (e) { return {result: stop.signal.aborted ? "error" : "unknown", status}; }
  finally { clearTimeout(timer); stop.abort(); }
})"""


def expression(rule):
    """the code for one row: fixed, with the checked row beside it as data (json, ASCII only)"""
    return f"{CODE}({json.dumps({**rule, 'timeoutMs': int(FETCH_TIMEOUT_S * 1000)})})"


def tab_for(rule, targets):
    """the first open page on that origin whose path isn't one to leave alone → its target id, or None"""
    for t in targets:
        try:
            u = urlsplit(t.get("url") or "")
            origin = f"{u.scheme}://{u.hostname}" + (f":{u.port}" if u.port and u.port != 443 else "")
        except ValueError:
            continue
        if t.get("type") == "page" and origin == rule["origin"] and not any((u.path or "/").startswith(p) for p in rule["skipWhenPath"]):
            return t.get("targetId")
    return None


def last(agent=None):
    """{agent: [{"match", "result", "status", "at"} for each row done]}"""
    d = rainbow_hold._read("keepwarm.json")
    return d if agent is None else d.get(agent) or []


class Keeper:
    """one per broker. link(): a context manager → ask(method, params, session=None, timeout=…) → Chrome's result, on a
    connection no client shares; None when Chrome gives no such connection."""

    def __init__(self, agent, rows, link, receipt=None):
        self.agent, self.rows, self.link, self.receipt = agent, rows, link, receipt or (lambda **k: None)
        self.sent = [0.0] * len(rows)             # when each row last sent a request, whichever hold that was in
        self.look = [0.0] * len(rows)             # nothing could be sent: not before this
        self.out = [None] * len(rows)             # the hold in which the site turned out signed out

    def run(self, done):
        while not done.wait(TICK_S):
            try:
                self.tick(time.time())
            except Exception:                     # Chrome closing, a full disk: never a reason for the broker to stop
                pass

    def tick(self, now):
        h = rainbow_hold.waiting(self.agent)
        if not h:
            return
        for i, r in enumerate(self.rows):
            if self.out[i] == h["id"] or now < max(h["since"], self.sent[i]) + r["everyMinutes"] * 60 or now < self.look[i]:
                continue
            if not self.holding(h["id"]):
                return
            before = self.sent[i]
            got = self.warm(i, r, h["id"])
            if not got:
                return                            # the hold ended meanwhile
            if got["result"] == "no-tab":
                self.sent[i] = before
            if self.sent[i] == before:
                self.look[i] = now + NO_TAB_AGAIN_S
            if got["result"] == "signed-out":
                self.out[i] = h["id"]
            self.keep(i, got)

    def holding(self, hold_id):
        return (rainbow_hold.waiting(self.agent) or {}).get("id") == hold_id

    def warm(self, i, r, hold_id):
        with self.link() as ask:
            if not ask:
                return {"result": "error", "status": None}
            tid = tab_for(r, (ask("Target.getTargets", {}) or {}).get("targetInfos") or [])
            if not tid:
                return {"result": "no-tab", "status": None}
            sid = (ask("Target.attachToTarget", {"targetId": tid, "flatten": True}) or {}).get("sessionId")
            world = sid and ask("Page.createIsolatedWorld", {"frameId": tid, "worldName": WORLD}, sid)
            if not world:
                return {"result": "error", "status": None}
            if not self.holding(hold_id):
                return None
            self.sent[i] = time.time()
            got = ask("Runtime.evaluate", {"expression": expression(r), "contextId": world.get("executionContextId"), "awaitPromise": True,
                                           "returnByValue": True}, sid, FETCH_TIMEOUT_S + 5, lambda: not self.holding(hold_id))
            if not self.holding(hold_id):
                return None
        v = ((got or {}).get("result") or {}).get("value")
        v = v if isinstance(v, dict) and v.get("result") in RESULTS else {"result": "error"}       # one of the words, a number, no more
        return {"result": v["result"], "status": v["status"] if type(v.get("status")) is int else None}

    def keep(self, i, got):
        with rainbow_hold._Lock("keepwarm.json"):
            d = rainbow_hold._read("keepwarm.json")
            rows = [x if isinstance(x, dict) and x.get("match") == r["match"] else None
                    for x, r in zip((d.get(self.agent) or []) + [None] * len(self.rows), self.rows)]
            was, rows[i] = rows[i], {"match": self.rows[i]["match"], **got, "at": time.time()}
            d[self.agent] = [x or {"match": r["match"], "result": None, "status": None, "at": None} for x, r in zip(rows, self.rows)]
            if got["result"] != "no-tab" or (was or {}).get("result") != "no-tab":       # looked for every half minute: once is enough
                rainbow_hold._write("keepwarm.json", d)
        if (was or {}).get("result") != got["result"]:                  # a line when it changes, not one every few minutes
            self.receipt(result=got["result"], site=self.rows[i]["match"], http=got["status"])
