// control-bar-probe — can a bar follow a Chrome window from outside it, with no macOS permission? Run on a Mac before the
// control bar is built. It draws one small bar and prints what macOS let it do; it reads no title or page, changes no file,
// sends nothing to Chrome, and ends by itself (or with Ctrl-C).
//   osascript -l JavaScript tools/control-bar-probe.js <the main pid of a Chrome> [seconds, 90]
ObjC.import('Cocoa'); ObjC.import('CoreGraphics');
const EVERY_S = 0.25;

function windows() {                                      // on screen, front to back: numbers, owners, layers and bounds only
  const all = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1 | 16, 0))) || [];
  return all.map(w => ({ id: w.kCGWindowNumber, pid: w.kCGWindowOwnerPID, layer: w.kCGWindowLayer, b: w.kCGWindowBounds }));
}
const inside = (p, b) => p.x >= b.X && p.x < b.X + b.Width && p.y >= b.Y && p.y < b.Y + b.Height;
const secondsSinceClick = () => Math.min($.CGEventSourceSecondsSinceLastEventType(0, 1), $.CGEventSourceSecondsSinceLastEventType(0, 3));

function run(argv) {
  const pid = parseInt(argv[0], 10), limit = parseFloat(argv[1] || '90');
  if (!(pid > 0) || !(limit > 0)) return 'usage: osascript -l JavaScript tools/control-bar-probe.js <chrome pid> [seconds]';
  const app = $.NSApplication.sharedApplication, me = $.NSProcessInfo.processInfo.processIdentifier, t0 = Date.now();
  const say = s => console.log(`${((Date.now() - t0) / 1000).toFixed(2)}s  ${s}`);
  const attempt = (what, f) => { try { return f(); } catch (e) { say(`FAILED ${what}: ${e.message || e}`); return null; } };
  const front = () => $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;
  const who = p => (p === pid ? 'that Chrome' : p === me ? 'the bar' : 'another app');
  app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);

  const W = 300, H = 32, counts = { monitor: 0, clock: 0, button: 0 };
  const bar = $.NSPanel.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(0, 0, W, H), 1 << 7, $.NSBackingStoreBuffered, false);
  bar.hidesOnDeactivate = false; bar.becomesKeyOnlyIfNeeded = true; bar.releasedWhenClosed = false;
  bar.collectionBehavior = (1 << 0) | (1 << 6) | (1 << 8);        // every Space, not in the window cycle, beside a full-screen window
  bar.backgroundColor = $.NSColor.systemBlueColor;
  ObjC.registerSubclass({ name: 'RainbowProbeTarget', methods: { 'press:': { types: ['void', ['id']], implementation: () => {
    counts.button++; say(`BUTTON pressed; in front: ${who(front())}; the bar took the keyboard: ${!!bar.isKeyWindow}`);
  } } } });
  const target = $.RainbowProbeTarget.alloc.init;
  const button = $.NSButton.buttonWithTitleTargetAction('Probe: press me', target, 'press:');
  button.frame = $.NSMakeRect(75, 3, 150, 26); bar.contentView.addSubview(button);

  // 1. a click anywhere outside the bar, as it happens
  const monitor = attempt('global monitor', () => $.NSEvent.addGlobalMonitorForEventsMatchingMaskHandler((1 << 1) | (1 << 3), () => {
    counts.monitor++;
    attempt('monitor callback', () => {
      const m = $.NSEvent.mouseLocation, p = { x: m.x, y: $.NSScreen.screens.objectAtIndex(0).frame.size.height - m.y };
      const hit = windows().find(w => w.layer === 0 && inside(p, w.b));
      say(`MONITOR click on: ${hit ? who(hit.pid) : 'no window'}`);
    });
  }));
  say(monitor ? 'global monitor installed' : 'global monitor NOT installed');

  // 2. the bar just above that Chrome's front window, and 3. what happens in full screen
  let last = '', lastClick = secondsSinceClick(), shown = false, ticks = 0, spent = 0;
  const tick = () => {
    const began = Date.now(), all = windows(), wins = all.filter(w => w.layer === 0), num = bar.windowNumber;
    const c = secondsSinceClick(); if (c < lastClick) { counts.clock++; say('CLOCK saw a click'); } lastClick = c;
    const win = wins.find(w => w.pid === pid && w.b.Width > 300 && w.b.Height > 200);
    let now;
    if (!win) { if (shown) bar.orderOut(null); shown = false; now = 'no window of that Chrome on this screen or Space — bar hidden'; }
    else {
      const top = $.NSScreen.screens.objectAtIndex(0).frame.size.height;
      bar.setFrameOrigin($.NSMakePoint(win.b.X + (win.b.Width - W) / 2, top - win.b.Y - H - 4));
      const at = wins.findIndex(w => w.id === num), chrome = wins.indexOf(win);
      if (at < 0 || at !== chrome - 1) bar.orderWindowRelativeTo(1, win.id);
      shown = true;
      const after = windows().filter(w => w.layer === 0), a = after.findIndex(w => w.id === num), b = after.findIndex(w => w.id === win.id);
      const full = ObjC.unwrap($.NSScreen.screens).some(s => s.frame.size.width === win.b.Width && s.frame.size.height === win.b.Height);
      now = a < 0 ? 'bar is NOT on screen' : a === b - 1 ? 'bar is directly above the window' : a > b ? 'bar is BEHIND the window' : `bar is above, ${b - a - 1} other window(s) between`;
      now += `; windows in front of the bar: ${a < 0 ? '?' : a}; Chrome window fills the screen: ${full}; in front: ${who(front())}`;
    }
    if (now !== last) { say(`ORDER ${now}`); last = now; }
    ticks++; spent += Date.now() - began;
  };
  $.NSTimer.scheduledTimerWithTimeIntervalRepeatsBlock(EVERY_S, true, () => attempt('tick', tick));
  $.NSTimer.scheduledTimerWithTimeIntervalRepeatsBlock(limit, false, () => {
    if (monitor) attempt('remove monitor', () => $.NSEvent.removeMonitor(monitor));
    const sh = Application.currentApplication(); sh.includeStandardAdditions = true;
    say(`DONE clicks — monitor: ${counts.monitor}, clock: ${counts.clock}, button: ${counts.button}; ${ticks} looks, ${(spent / Math.max(1, ticks)).toFixed(1)} ms each`);
    attempt('ps', () => say(`cpu time and memory (KB): ${sh.doShellScript(`/bin/ps -o time=,rss= -p ${me}`)}`));
    app.terminate(null);
  });
  say(`probing for ${limit}s`);
  app.run;
}
