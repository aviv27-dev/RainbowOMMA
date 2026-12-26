// rainbow-panel.js — the panel's window: a native AppKit window with a web view on the panel's local server, so no browser
// profile (the human's or an agent's) is opened just to show it. Closing the window ends it, and with it the server that
// started it. When the server is gone the page's "Reopen" sets its address to #reopen, and this runs rainbow-panel.sh.
// Usage: osascript -l JavaScript rainbow-panel.js <url> [title] [file that asks the window to come forward] [rainbow-panel.sh]
ObjC.import('Cocoa'); ObjC.import('WebKit');
function run(argv) {
  const app = $.NSApplication.sharedApplication;
  app.setActivationPolicy($.NSApplicationActivationPolicyRegular);
  const vis = $.NSScreen.mainScreen.visibleFrame;
  const W = Math.min(1220, vis.size.width - 40), H = Math.min(740, vis.size.height - 40);
  const win = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer(
    $.NSMakeRect(vis.origin.x + (vis.size.width - W) / 2, vis.origin.y + (vis.size.height - H) / 2, W, H), 15, $.NSBackingStoreBuffered, false);
  win.title = argv[1] || 'RainbowOMMA';
  win.releasedWhenClosed = false;
  win.contentMinSize = $.NSMakeSize(Math.min(900, W), Math.min(560, H));
  const wv = $.WKWebView.alloc.initWithFrameConfiguration($.NSMakeRect(0, 0, W, H), $.WKWebViewConfiguration.alloc.init);
  wv.autoresizingMask = $.NSViewWidthSizable | $.NSViewHeightSizable;
  wv.loadRequest($.NSURLRequest.requestWithURL($.NSURL.URLWithString(argv[0])));
  win.contentView = wv;
  win.makeKeyAndOrderFront(null);
  app.activateIgnoringOtherApps(true);
  const files = $.NSFileManager.defaultManager, raise = argv[2], opener = argv[3]; let left = false;
  $.NSTimer.scheduledTimerWithTimeIntervalRepeatsBlock(0.5, true, () => {
    // the red button hides the window: then the process ends (in the Dock, or hidden with the app, it is still open)
    if (!win.isVisible && !win.isMiniaturized && !app.isHidden) return app.terminate(null);
    if (raise && files.fileExistsAtPath(raise)) {
      files.removeItemAtPathError(raise, null);
      app.unhide(null); win.deminiaturize(null); win.makeKeyAndOrderFront(null); app.activateIgnoringOtherApps(true);
    }
    let at; try { at = ObjC.unwrap(wv.URL.fragment); } catch (e) { /* no address yet */ }
    if (opener && !left && at === 'reopen') {
      left = true; $.NSTask.launchedTaskWithLaunchPathArguments('/bin/bash', $([opener]));      // it closes this window
    }
  });
  app.run;
}
