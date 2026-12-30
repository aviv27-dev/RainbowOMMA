"""Read-only intervention queue. Only registered names, known events and times leave this module."""
from __future__ import annotations

import json
import os
import re
import stat
from datetime import datetime

import rainbow_hold
import rainbow_receipts

DELIVERY = ("sending", "sent", "no-answer", "failed", "gone", "no-session", "not-configured")
EVENTS = {("ask", "held"): "needs-permission", ("stuck", "held"): "stuck",
          ("resume", "resumed"): "released", ("resume", "told-again"): "retry",
          ("ping", "sent"): "sent", ("ping", "failed"): "failed"}


BROKER_EVENTS = {("hold", "intervened", "click"): "intervened",
                 ("resume", "released", "timeout"): "timeout"}


def tail(path):
    """Bound work per refresh even if receipt rotation is disabled. Skip incomplete records."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                return
            start = max(0, info.st_size - 131072)
            f.seek(start)
            lines = f.read(131072).splitlines()
    except OSError:
        return
    yield from reversed(lines[1:] if start else lines)


# Only recognize fixed browser-owner events from the agent logs Doctor reads.
# Never put raw log text, destinations or the identity of the caller in the panel.
LOG_EVENT = re.compile(r"^\[([0-9-]+ [0-9:]+)\] ([a-z][a-z0-9-]+): (start by [^:]+: FAILED |recover by [^:]+: closed a hung browser )")


def recent(agents):
    events = []
    for line in tail(rainbow_receipts.path()):
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                continue
            if row.get("tool") == "cdp-broker":
                event = BROKER_EVENTS.get((row.get("action"), row.get("status"), row.get("by")))
            elif row.get("tool") == "browser-owner":
                event = EVENTS.get((row.get("action"), row.get("status")))
            else:
                continue
            if event:
                events.append((row.get("agent"), event, datetime.strptime(row["at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()))
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            continue


    for path in {a["log"] for a in agents.values()}:
        for line in tail(path):
            match = LOG_EVENT.match(line.decode("utf-8", errors="replace"))
            if not match:
                continue
            at, name, message = match.groups()
            if name not in agents or agents[name]["log"] != path:
                continue
            try:
                ts = datetime.strptime(at, "%Y-%m-%d %H:%M:%S").timestamp()
            except (ValueError, OverflowError, OSError):
                continue
            events.append((name, "start-failed" if message.startswith("start") else "recovered", ts))
    return sorted(events, key=lambda event: -event[2])


def stamp(value, now):
    return value if type(value) in (int, float) and 0 < value <= now else None


def project(agents, snapshot, events, now):
    waiting, deliveries, timeline = [], [], []
    pings = snapshot.get("_pings")
    for name in agents:
        hold = snapshot.get(name)
        if isinstance(hold, dict) and hold.get("state") in ("needs-permission", "intervened", "stuck"):
            waiting.append(dict(agent=name, reason=hold["state"], since=stamp(hold.get("since"), now)))
            continue
        ping = pings.get(name) if isinstance(pings, dict) else None
        if not isinstance(ping, dict) or not stamp(ping.get("lifted"), now) or not stamp(ping.get("at"), now):
            continue
        # A later browser action does not prove the message was delivered.
        view = rainbow_hold._ping_view(dict(ping, wentOnAt=None), now)
        if not view or view["status"] not in DELIVERY:
            continue
        observed = stamp(ping.get("wentOnAt"), now)
        outcome = view["status"]
        if observed and ping.get("status") == "sent":
            outcome = "sent"
        deliveries.append(dict(agent=name, released=ping["lifted"], delivery=outcome,
                               **({"timeout": True} if ping.get("by") == "timeout" else {}),
                               observed=observed if observed and observed >= ping["lifted"] else None))
    for name, event, at in events:
        if isinstance(name, str) and name in agents and event in (*EVENTS.values(), *BROKER_EVENTS.values(), "start-failed", "recovered") and stamp(at, now):
            timeline.append(dict(agent=name, event=event, at=at))
            if len(timeline) == 50:
                break
    waiting.sort(key=lambda row: row["since"] or float("inf"))
    deliveries.sort(key=lambda row: -row["released"])
    return dict(waiting=waiting, deliveries=deliveries, timeline=timeline)
