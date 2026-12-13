"""rainbow_tabfocus — the tab an agent works in is the one its window shows, without raising the window.

On macOS, CDP's Target.activateTarget (and Page.bringToFront) raise the browser window over whatever a person is looking
at, so RainbowOMMA opens agent tabs in the background while someone is at the Mac — and the tab shown went stale. This
small extension, loaded into the agent's own Chrome by cdp-broker (pipe mode: Extensions.loadUnpacked over the pipe),
switches the shown tab from inside Chrome, which selects the tab in its window and nothing more:

    a tab opens                        → it is shown
    a page commits a navigation        → its tab is shown (an agent starting work in a tab; a reload — a keep-alive
                                         refresh of a fixed tab — is not work and changes nothing)
    the SHOWN tab closes               → the tab worked in before it is shown, not Chrome's neighbour (a
                                         background tab closing changes nothing, in that window or any other)

write(dir) puts the extension's two files there, rewritten at every start (nothing else ever loads from that folder).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

MANIFEST = {
    "manifest_version": 3,
    "name": "RainbowOMMA tab focus",
    "version": "1.0",
    "description": "The tab the agent works in is the one shown (RainbowOMMA)",
    "permissions": ["tabs", "webNavigation"],
    "background": {"service_worker": "worker.js"},
}

WORKER = r"""// RainbowOMMA tab focus — the tab the agent works in is the shown one (see bin/rainbow_tabfocus.py)
const recent = new Map();          // windowId → [tabId …], most recently worked in last
const shown = new Map();           // windowId → the tab shown now
const closing = new Map();         // windowId → when its SHOWN tab closed (Chrome then shows a neighbour: not work)
function touch(windowId, tabId) {
  const list = (recent.get(windowId) || []).filter(id => id !== tabId);
  list.push(tabId);
  recent.set(windowId, list.slice(-50));
}
function show(tabId) { chrome.tabs.update(tabId, {active: true}).catch(() => {}); }
chrome.tabs.onCreated.addListener(tab => { touch(tab.windowId, tab.id); if (!tab.active) show(tab.id); });
chrome.tabs.onActivated.addListener(({tabId, windowId}) => {
  shown.set(windowId, tabId);
  if (Date.now() - (closing.get(windowId) || 0) > 300) touch(windowId, tabId);
});
chrome.webNavigation.onCommitted.addListener(d => {
  if (d.frameId !== 0 || d.transitionType === "reload") return;
  chrome.tabs.get(d.tabId).then(tab => { touch(tab.windowId, tab.id); if (!tab.active) show(tab.id); }).catch(() => {});
});
chrome.tabs.onRemoved.addListener((tabId, info) => {
  const list = (recent.get(info.windowId) || []).filter(id => id !== tabId);
  recent.set(info.windowId, list);
  if (info.isWindowClosing || shown.get(info.windowId) !== tabId || !list.length) return;   // only the SHOWN tab
  const at = Date.now();
  closing.set(info.windowId, at);
  setTimeout(() => {                         // unless someone chose a tab in this window meanwhile
    if (closing.get(info.windowId) === at) show(list[list.length - 1]);
  }, 50);
});
"""


def write(folder):
    """the extension's files into folder (made if needed), exactly these two and nothing else → the folder"""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    for x in d.iterdir():                      # nothing but what is written here may load
        if x.name not in ("manifest.json", "worker.js") and x.is_file():
            x.unlink()
    for name, body in (("manifest.json", json.dumps(MANIFEST, indent=1)), ("worker.js", WORKER)):
        p = d / name                           # staged beside the folder, under a name of its own: two brokers starting
        fd, tmp = tempfile.mkstemp(prefix=f".tab-focus.{name}.", suffix=".tmp", dir=str(d.parent))   # at once never
        try:                                   # share (or delete, above) each other's half-written file
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp, p)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return d
