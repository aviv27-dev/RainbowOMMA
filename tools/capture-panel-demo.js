#!/usr/bin/env node
// capture-panel-demo — screenshots of the panel in --demo mode (fixed generic agents; nothing on this Mac is read or changed).
//   node tools/capture-panel-demo.js [out-folder]   → home / agent / general / doctor, English and Hebrew, light and dark
// Needs Playwright with a Chromium (npm i playwright). The panel runs with a temporary RAINBOW_HOME and a registry path that
// does not exist, so a slip in demo mode fails here instead of reading a real one.
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), net = require('net');
const { chromium } = require('playwright');
const ROOT = path.resolve(__dirname, '..');
const freePort = () => new Promise(r => { const s = net.createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => r(p)); }); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const out = path.resolve(process.argv[2] || 'panel-demo'); fs.mkdirSync(out, { recursive: true });
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'rainbow-demo-'));
  const port = await freePort();
  const srv = spawn('python3', ['-I', path.join(ROOT, 'bin', 'rainbow-panel.py'), '--demo', '--port', String(port)],
                    { env: { ...process.env, RAINBOW_HOME: home, BROWSER_OWNER_REGISTRY: path.join(home, 'absent.json'), RAINBOW_LANG: 'en' } });
  const url = await new Promise((res, rej) => { srv.stdout.once('data', d => res(JSON.parse(String(d).split('\n')[0]).url)); srv.once('exit', c => rej(new Error('panel exited ' + c))); });
  const b = await chromium.launch();
  try {
    for (const scheme of ['light', 'dark']) for (const lang of ['en', 'he']) {
      const pg = await b.newPage({ viewport: { width: 640, height: 820 }, deviceScaleFactor: 2, colorScheme: scheme });
      await pg.addInitScript(l => localStorage.setItem('rb.lang', l), lang);
      await pg.goto(url); await pg.waitForSelector('.ov'); await sleep(400);
      await pg.screenshot({ path: path.join(out, `home-${lang}-${scheme}.png`) });
      await pg.click('[data-go=agent][data-who=alpha] >> nth=0'); await pg.waitForSelector('.fld'); await sleep(500);
      await pg.screenshot({ path: path.join(out, `agent-${lang}-${scheme}.png`) });
      await pg.click('#back'); await sleep(450);
      await pg.click('[data-go=general]'); await sleep(600);
      await pg.screenshot({ path: path.join(out, `general-${lang}-${scheme}.png`) });
      await pg.click('#back'); await sleep(450);
      await pg.click('[data-go=doctor] >> nth=0'); await pg.waitForSelector('.chk'); await sleep(500);
      await pg.screenshot({ path: path.join(out, `doctor-${lang}-${scheme}.png`) });
      await pg.close();
    }
  } finally { await b.close(); srv.kill(); }
  console.log(JSON.stringify({ status: 'ok', out }));
})().catch(e => { console.error(e); process.exit(1); });
