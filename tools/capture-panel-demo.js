#!/usr/bin/env node
// capture-panel-demo — screenshots of the panel in --demo mode (fixed generic agents; nothing on this Mac is read or changed).
//   node tools/capture-panel-demo.js [out-folder]   → overview / compare / agent / global / doctor, English and Hebrew, light and
//   dark, at the window's default size and at its smallest. Fails if a page is wider than its window.
// Needs Playwright with a Chromium (npm i playwright). The panel runs with a temporary RAINBOW_HOME and a registry path that
// does not exist, so a slip in demo mode fails here instead of reading a real one.
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), net = require('net');
const { chromium } = require('playwright');
const ROOT = path.resolve(__dirname, '..');
const freePort = () => new Promise(r => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => r(p)); }); });
const PAGES = { overview: ['#nav-overview', '.ov'], compare: ['#nav-compare', '.cmp'], agent: ['#nav-a-bravo', '.fld'], global: ['#nav-global', '.fld'], doctor: ['#nav-doctor', '.chk'] };
const SIZES = { default: [1220, 740], small: [900, 560] };
(async () => {
  const out = path.resolve(process.argv[2] || 'panel-demo'); fs.mkdirSync(out, { recursive: true });
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-demo-'));
  const port = await freePort();
  const srv = spawn('python3', ['-I', path.join(ROOT, 'bin', 'rainbow-panel.py'), '--demo', '--port', String(port)],
                    { env: { ...process.env, RAINBOW_HOME: home, BROWSER_OWNER_REGISTRY: path.join(home, 'absent.json'), RAINBOW_LANG: 'en' } });
  let b;                                     // whatever fails from here on, the demo server ends with this script
  try {
  const url = await new Promise((res, rej) => { srv.stdout.once('data', d => res(JSON.parse(String(d).split('\n')[0]).url)); srv.once('exit', c => rej(new Error('panel exited ' + c))); });
  b = await chromium.launch();
    for (const [size, [width, height]] of Object.entries(SIZES)) for (const scheme of ['light', 'dark']) for (const lang of ['en', 'he']) {
      const pg = await b.newPage({ viewport: { width, height }, deviceScaleFactor: 2, colorScheme: scheme });
      pg.on('pageerror', e => { throw e; });
      await pg.addInitScript(l => localStorage.setItem('rb.lang', l), lang);
      await pg.goto(url); await pg.waitForSelector('.ov');
      for (const [name, [nav, ready]] of Object.entries(PAGES)) {
        await pg.click(nav); await pg.waitForSelector(ready);
        const over = await pg.evaluate(() => ['page', 'side', 'tb', 'body'].filter(id => { const e = document.getElementById(id) || document.documentElement; if (id === 'page' && (scrollX || document.body.scrollLeft)) return true; return e.scrollWidth > e.clientWidth + 1 && !(id === 'body' && e.querySelector('.cmp')); }));
        if (over.length) throw new Error(`${name} ${lang} ${size}: wider than its window (${over})`);
        await pg.screenshot({ path: path.join(out, `${name}-${lang}-${scheme}-${size}.png`) });
      }
      await pg.close();
    }
  } finally { srv.kill(); await b?.close(); }
  console.log(JSON.stringify({ status: 'ok', out }));
})().catch(e => { console.error(e); process.exit(1); });
