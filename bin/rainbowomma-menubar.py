#!/usr/bin/env python3
"""rainbowomma-menubar — the menu-bar item (a SwiftBar plugin): every agent as a dot in its color, a stop button for all.

SwiftBar (https://swiftbar.app) runs the plugin install.sh --with-menubar writes, every 10 seconds; this prints its menu:
    the title     one dot per agent — filled when its browser is up — or ⏸ while the human paused all agents
    the menu      waiting for you: each held agent, why, and its own Continue
                  · browsers: each agent's status, open / bring to front, close
                  · you: pause / resume all agents (⌘⌥⌃P), take over the screen / hand it back, the panel
                  · the latest receipts · the doctor
Read-only: every action in the menu runs the same tool the human could run in a terminal.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # -I drops the script's folder; the message catalog lives beside it
import rainbow_receipts  # noqa: E402
from rainbow_i18n import t  # noqa: E402

PAUSE_SHORTCUT = "CMD+OPTION+CTRL+P"


def ansi_dot(hex_rgb, filled):
    v = int(hex_rgb[1:], 16)
    return f"\033[38;2;{(v >> 16) & 255};{(v >> 8) & 255};{v & 255}m{'●' if filled else '○'}\033[0m"


def run_json(*argv):
    try:
        r = subprocess.run([str(HERE / argv[0]), *argv[1:]], capture_output=True, text=True, timeout=20)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {}


def action(tool, *params, terminal=False, refresh=True):
    """SwiftBar's parameters for running one of the tools beside this one"""
    def q(x):
        x = str(x)
        return f'"{x}"' if any(c in x for c in " \t\"'") else x       # SwiftBar reads double-quoted values
    out = f"bash={q(HERE / tool)}"
    for i, p in enumerate(params, 1):
        out += f" param{i}={q(p)}"
    return out + f" terminal={'true' if terminal else 'false'}" + (" refresh=true" if refresh else "")


def clean(x):
    """one menu line's text: a newline or | in a label, a holder or a receipt would start a menu item of its own (bash=…)"""
    return re.sub(r"[\x00-\x1f\x7f|]+", " ", str(x if x is not None else ""))


def header(text, symbol):
    """a section title: grey, not clickable, with an SF Symbol (macOS 11+; older SwiftBar shows the text alone)"""
    return f"{clean(text)} | sfimage={symbol} color=#757575 size=12"


def menu(agents, paused, receipts, screen=None, holds=None, pings=None):
    """the held agents first (each with its own Continue), then the browsers, then what the human controls"""
    lines = []
    if paused:
        lines.append(f"⏸ {t('mb.paused_title')}")
    else:
        lines.append(" ".join(ansi_dot(a["color"], a.get("up")) for a in agents) + " | ansi=true" if agents else "🌈")
    lines.append("---")
    holds = holds or {}
    held = [a for a in agents if a["agent"] in holds]
    if held:
        lines.append(header(t("mb.h_waiting"), "hand.raised"))
        for a in held:
            h = holds[a["agent"]]
            color = a["color"] if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(a.get("color"))) else "#757575"
            lines.append(f"⏳ {clean(a['label'])} — {clean(t('mb.held_' + h['state']))} | color={color}")
            if h.get("why"):
                lines.append(f"{clean(h['why'])[:80]} | color=#757575 size=12")
            lines.append(f"▶ {t('mb.resume_agent')}: {clean(a['label'])} | " + action("browser-owner", "resume", a["agent"], "--by", "human")
                         )
            if (h.get("releaseAt") or h.get("minimize")) and not h.get("keep"):
                lines.append(f"⏱ {clean(t('mb.release_soon' if h.get('releaseAt') else 'mb.minimize_goes_on'))} | color=#757575 size=12")
                lines.append(f"⏸ {t('mb.keep_holding')}: {clean(a['label'])} | " + action("browser-owner", "keep-holding", a["agent"], "--by", "human"))
            elif h.get("keep"):
                lines.append(f"{clean(t('mb.kept'))} | color=#757575 size=12")
        lines.append("---")
    told = [a for a in agents if a["agent"] in (pings or {}) and a["agent"] not in holds]
    for a in told:                                            # what became of the last Continue
        st = pings[a["agent"]]["status"]
        lines.append(f"{'✓' if st == 'continuing' else '↩'} {clean(a['label'])} — {clean(t('mb.by_timeout')) + ' · ' if pings[a['agent']].get('by') in ('timeout', 'minimized') else ''}{clean(t('mb.ping_' + st))} | color=#757575 size=12")
        if st in ("failed", "no-answer"):
            lines.append(f"↻ {t('mb.ping_again')}: {clean(a['label'])} | " + action("browser-owner", "resume", a["agent"], "--by", "human", "--again"))
    if told:
        lines.append("---")
    lines.append(header(t("mb.h_browsers"), "macwindow.on.rectangle"))
    for a in agents:
        color = a["color"] if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(a.get("color"))) else "#757575"
        h, th = holds.get(a["agent"]), a.get("tabHealth") or {}
        silent = f" · ⚠ {t('tabs.silent', n=th['notAnswering'], all=th['pages'])}" if th.get("notAnswering") else ""
        lines.append(f"{clean(a['label'])} — {clean(a['status'])}" + silent + (f" · ⏳ {clean(t('mb.held_' + h['state']))}" if h else "") + f" | color={color}")
        if h:
            lines.append(f"--▶ {t('mb.resume_agent')} | " + action("browser-owner", "resume", a["agent"], "--by", "human"))
        lines.append(f"--{t('mb.front') if a.get('up') else t('mb.open')} | " + action("desk-browser.sh", "open", a["agent"]))
        if a.get("up"):
            lines.append(f"--{t('mb.close')} | " + action("desk-browser.sh", "close", a["agent"]))
    if any(a.get("updatePending") for a in agents):
        lines.append(f"⬆ {t('mb.update_all')} | " + action("browser-owner", "update", "all", "--by", "human"))
    lines.append("---")
    lines.append(header(t("mb.h_you"), "person.crop.circle"))
    if paused:
        lines.append(f"▶ {t('mb.resume_all')} | " + action("rainbowomma-pause", "off") + f" shortcut={PAUSE_SHORTCUT}")
    else:
        lines.append(f"⏸ {t('mb.pause_all')} | " + action("rainbowomma-pause", "on") + f" shortcut={PAUSE_SHORTCUT}")
    if screen and screen.get("holder") == "human":
        lines.append(f"🖐 {t('mb.handback')} | " + action("screen-owner", "handback"))
    else:
        if screen and screen.get("holder"):
            lines.append(f"{clean(t('mb.screen_held', who=screen['holder']))} | color=#757575")
        lines.append(f"🖐 {t('mb.takeover')} | " + action("screen-owner", "takeover"))
    if (HERE / "rainbow-panel.sh").exists():
        lines.append(f"{t('mb.panel')} | " + action("rainbow-panel.sh", refresh=False) + " sfimage=slider.horizontal.3")
    lines.append("---")
    lines.append(t("mb.recent"))
    for r in reversed(receipts):
        who = r.get("agent") or "—"
        lines.append("--" + clean(f"{str(r.get('at', ''))[11:16]} {who}: {r.get('tool')} {r.get('action')} → {r.get('status')}")[:120]
                     + " | size=12")
    lines.append(f"{t('mb.doctor')} | " + action("rainbowomma-doctor", terminal=True, refresh=False) + " sfimage=stethoscope")
    return "\n".join(lines)


def main():
    listing = run_json("browser-owner", "list").get("agents", [])
    paused = (rainbow_receipts.path().parent.parent / "state" / "paused.json").exists()     # $RAINBOW_HOME/state
    waiting = run_json("browser-owner", "holds")
    print(menu(listing, paused, rainbow_receipts.read(n=8), run_json("screen-owner", "who"), waiting.get("holds"), waiting.get("pings")))
    return 0


if __name__ == "__main__":
    import os as _os, sys as _sys  # noqa: E401
    _sys.path.insert(0, _os.path.dirname(_os.path.realpath(__file__))); __import__("rainbow_help").handle(__file__)   # --help: one shape, never acts
    sys.exit(main())
