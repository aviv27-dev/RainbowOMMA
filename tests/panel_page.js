// The panel's page against a running panel server and a temporary browsers.json: test_panel.py starts both.
//   node tests/panel_page.js <url with the key> <browsers.json>   → "ok …" / "no …" per check, then "done"
const fs = require('fs'), { chromium } = require('playwright');
const [url, reg] = process.argv.slice(2);
const file = () => JSON.parse(fs.readFileSync(reg)).agents;
const edit = f => { const r = JSON.parse(fs.readFileSync(reg)); f(r.agents); fs.writeFileSync(reg, JSON.stringify(r, null, 1)); };
const check = (name, ok, info) => console.log(`${ok ? 'ok' : 'no'} ${name}${ok ? '' : ' — ' + JSON.stringify(info)}`);
const until = async (f, ms = 6000) => { for (const t = Date.now(); Date.now() - t < ms;) { if (await f()) return true; await new Promise(r => setTimeout(r, 50)); } return false; };
(async () => {
  const b = await chromium.launch(), pg = await b.newPage({ viewport: { width: 1220, height: 740 } }), errs = [];
  pg.setDefaultTimeout(8000); pg.on('pageerror', e => errs.push(e.message));
  try {
    await pg.goto(url); await pg.waitForSelector('.ov');
    const w = await pg.$$eval('.acts .b', x => [...new Set(x.map(e => Math.round(e.getBoundingClientRect().width)))]);
    check('every action button on the overview has the same width', w.length === 1, w);
    await pg.focus('#side'); await pg.keyboard.press('ArrowDown'); await pg.waitForSelector('.queue');
    await pg.selectOption('#q-filter', 'alpha'); await pg.focus('#q-filter');
    await pg.route('**/api/queue', r => r.fulfill({status:500, json:{error:'queue-unavailable'}}));
    await pg.evaluate(() => loadQueue());
    check('queue failure clears old rows even with filter focus', await pg.evaluate(() =>
      !!document.querySelector('.queue [role=alert]') && !document.querySelector('.q-row') && document.activeElement.id === 'q-filter'));
    await pg.unroute('**/api/queue'); await pg.evaluate(() => loadQueue());
    check('queue recovers with the selected agent and focus', await pg.evaluate(() =>
      !document.querySelector('.queue [role=alert]') && document.activeElement.id === 'q-filter' && document.activeElement.value === 'alpha'));
    await pg.focus('#side'); await pg.keyboard.press('ArrowDown'); await pg.waitForSelector('.cmp'); await pg.keyboard.press('ArrowDown'); await pg.waitForSelector('.fld');
    check('the arrow keys move through the sidebar', await pg.getAttribute('#nav-a-alpha', 'aria-selected') === 'true');

    const inp = (key, sel = '[data-in]') => `#body .fld[data-key="${key}"] ${sel}`;
    await pg.fill(inp('idleMinutes'), '25'); await pg.keyboard.press('Enter');
    check('a value is saved at once, with no Save button', await until(() => file().alpha.idleMinutes === 25), file().alpha);
    check('… and the field says so', await until(() => pg.$eval('#body .fld[data-key=idleMinutes] .s', e => e.classList.contains('saved'))));
    await pg.fill(inp('idleMinutes'), '-3'); await pg.keyboard.press('Enter');
    check('a refused value: the field says why and shows the old value', await until(async () => await pg.inputValue(inp('idleMinutes')) === '25' && await pg.isVisible('#body .fld[data-key=idleMinutes] .err')) && file().alpha.idleMinutes === 25);
    await pg.fill(inp('label'), 'Not this'); await pg.keyboard.press('Escape'); await pg.waitForTimeout(500);
    check('Esc puts a field back and saves nothing', await pg.inputValue(inp('label')) === 'Alpha' && file().alpha.label === 'Alpha', file().alpha.label);

    await pg.click(inp('label')); await pg.keyboard.press('End'); await pg.keyboard.type(' typing');
    edit(a => { a.alpha.maxTabs = 5; });
    check('a change made elsewhere appears without touching the field being typed in',
      await until(async () => await pg.inputValue(inp('maxTabs')) === '5') && await pg.inputValue(inp('label')) === 'Alpha typing', await pg.inputValue(inp('label')));
    await pg.keyboard.press('Enter');
    check('… and both changes are kept', await until(() => file().alpha.label === 'Alpha typing') && file().alpha.maxTabs === 5, file().alpha);

    await pg.focus(inp('label')); await pg.$eval('#body', e => { e.scrollTop = 300; }); edit(a => { a.alpha.color = '#43A047'; }); await until(async () => await pg.inputValue(inp('color')) === '#43A047');
    check('a refresh never moves the page', await pg.$eval('#body', e => e.scrollTop) === 300);
    const top = () => pg.$eval('#body', e => e.scrollTop);
    await pg.$eval('#body', e => { e.scrollTop = e.querySelector('[data-sec=connection]').offsetTop - e.offsetTop + 10; }); const y = await top();
    await pg.click('#nav-a-bravo');
    check('another agent opens at the same section', y > 100 && Math.abs(await top() - y) < 40, [y, await top()]);

    await pg.click('#body .fld[data-key=cdp] [data-v=pipe]'); await pg.waitForSelector('#dlg h2'); await pg.keyboard.press('Escape');
    check('Pipe asks first; Cancel changes nothing', await until(() => pg.$eval('#body .fld[data-key=cdp] [data-v=port]', e => e.getAttribute('aria-checked') === 'true')) && !file().bravo.cdp);

    await pg.click('#nav-compare');
    const cell = (who, key) => `[data-cell="${key}"][data-who="${who}"]`;
    await pg.click(cell('bravo', 'maxTabs')); await pg.fill('#pop [data-in]', '9'); await pg.keyboard.press('Enter');
    check('compare: a value is edited in its place', await until(() => file().bravo.maxTabs === 9) && await until(async () => (await pg.textContent(cell('bravo', 'maxTabs'))).startsWith('9')));
    await pg.keyboard.press('Escape');
    check('compare: a value that is not the default is marked, not by color alone', await pg.$eval(cell('bravo', 'maxTabs'), e => e.classList.contains('x') && !!e.querySelector('.sr')));
    await pg.click('[data-diff="1"]'); const heads = await pg.$$eval('.cmp thead th', x => x.length);
    check('compare: only differences hides a column where all agents match', heads === 3 && !(await pg.$(cell('bravo', 'chrome'))), heads);
    await pg.click('[data-diff=""]');
    await pg.click('[data-cols]'); await pg.check('#pop [data-col=cdp]'); await pg.keyboard.press('Escape');
    check('compare: a column can be added', !!(await pg.waitForSelector(cell('bravo', 'cdp'))));

    const before = JSON.stringify(file());
    await pg.check('[data-pick-who=bravo]'); await pg.check('[data-pick-who=charlie]');
    await pg.click('[data-bulk]'); const keys = await pg.$$eval('#b-key option', x => x.map(o => o.value));
    check('change for selected: never a name, color, port, path or connection', keys.includes('idleMinutes') && !keys.some(k => ['label', 'color', 'port', 'ports', 'profile', 'launcher', 'cdp'].includes(k)), keys);
    await pg.selectOption('#b-key', 'idleMinutes'); await pg.fill('#b-ctl [data-in]', '15');
    const prev = await pg.innerText('#b-prev');
    check('change for selected: old → new for each one, and nothing written yet', prev.includes('Bravo') && prev.includes('60 min → 15 min') && JSON.stringify(file()) === before, prev);
    await pg.click('[data-yes]');
    check('change for selected: saved for those only', await until(() => file().bravo.idleMinutes === 15 && file().charlie.idleMinutes === 15) && file().alpha.idleMinutes === 25, file());
    await pg.click('[data-undo]');
    check('Undo puts everything back', await until(() => JSON.stringify(file()) === before), file());

    await pg.click('[data-copy]'); await pg.selectOption('#b-from', 'alpha'); await pg.selectOption('#b-key', 'maxTabs'); await pg.click('[data-yes]');
    check('copy a setting: from one agent to the selected ones', await until(() => file().bravo.maxTabs === 5 && file().charlie.maxTabs === 5) && file().charlie.futureKey === 7, file());
    await pg.waitForSelector('[data-undo]');
    edit(a => { a.bravo.maxTabs = 7; });
    await pg.click('[data-undo]'); await until(() => pg.$eval('#msg', e => e.classList.contains('bad')));
    check('Undo is refused when a value was changed elsewhere since', file().bravo.maxTabs === 7 && file().charlie.maxTabs === 5, file());

    await pg.click('#nav-a-charlie'); await pg.click('[data-reset-all]'); const list = await pg.innerText('#dlg');
    check('reset lists what will change first', list.includes('5 → 8') && file().charlie.maxTabs === 5, list);
    await pg.click('[data-yes]');
    check('reset: only behavior and protection; the rest of the row stays', await until(() => !('maxTabs' in file().charlie)) && file().charlie.label === 'Charlie' && file().charlie.futureKey === 7, file().charlie);

    await pg.click('#nav-global'); await pg.click('[data-lang=he]');
    check('Hebrew turns the window right to left', await pg.evaluate(() => document.documentElement.dir) === 'rtl' && await pg.$eval('#side', e => e.getBoundingClientRect().left) > 900);
    const said = await pg.evaluate(() => [mixed('\u05dc\u05d4\u05e8\u05d9\u05e5 install.sh --adapter hermes (\u05d0\u05d5 brew upgrade)'), ago(Date.now() / 1000 - 3600),
      reason({ agent: 'x', lastStop: { by: 'auto-idle', at: '2026-01-01T10:15:00' } }), reason({ agent: 'x', lastStop: { by: 'human', at: '2026-01-01T10:15:00' } })]);
    check('Hebrew: a command inside a sentence keeps its own order', said[0].includes('<bdi dir="ltr">install.sh --adapter hermes</bdi> (') && said[0].includes('<bdi dir="ltr">brew upgrade</bdi>)'), said);
    check('Hebrew: an hour ago has no (1); who closed a browser is said in words', !said[1].includes('(') && !/[a-z]/.test(said[2] + said[3]), said);
    await pg.click('#nav-overview'); await pg.waitForSelector('.ov'); let hold = null;
    await pg.route('**/api/act', r => { hold = r; }); await pg.click('[data-act=open][data-who=alpha]');
    const during = await pg.textContent('[data-act=open][data-who=alpha]'); await until(() => hold);
    await hold.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":false,"line":"no"}' });
    check('an action that fails leaves its button as it was', during !== '' && await until(async () => { const t = pg.locator('[data-act=open][data-who=alpha]'); return await t.isEnabled() && await t.textContent() !== during; }), during);
    hold = null; await pg.click('[data-act=open][data-who=alpha]'); await until(() => hold); await pg.route('**/api/**', r => r.abort()); await hold.abort();
    check('no server: the page says since when it is old, and that the action was not done', await until(() => pg.isVisible('#gone')) && /\d/.test(await pg.textContent('#gone span')) && await until(async () => (await pg.textContent('#msg')).includes(await pg.evaluate(() => tr('not_done')))), await pg.textContent('#msg'));
    check('no server: nothing on the page can be pressed but Reopen', await pg.$eval('#body', e => e.inert) && await until(async () => (await pg.textContent('[data-act=open][data-who=alpha]')) !== during));
    if (process.env.GONE_SHOT) await pg.screenshot({ path: process.env.GONE_SHOT });
    const url0 = pg.url(); await pg.click('[data-reopen]'); check('Reopen asks the window for it', pg.url().endsWith('#reopen'));
    await pg.evaluate(u => history.replaceState(null, '', u), url0); await pg.unroute('**/api/**'); await pg.unroute('**/api/act');
    check('the server is back: the page works again', await until(() => pg.$eval('#body', e => !e.inert)) && !(await pg.isVisible('#gone')));
    check('no script error', !errs.length, errs);
    console.log('done');
  } finally { await b.close(); }
})().catch(e => { console.error(e); process.exit(1); });
