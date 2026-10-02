#!/usr/bin/env node
/**
 * Browser verification harness. Runs ONE spec against ONE frontend URL and MEASURES everything,
 * so verdicts come from numbers, not from a model's impression (an agent driving a browser is
 * itself slow and cannot "feel" a 5-second delay).
 *
 *   node harness.cjs <spec.cjs> --url http://localhost:5273 --out <dir> [--repeat 3] [--slow-api 2000] [--network slow3g]
 *   --state <file> reuses a saved login across invocations (Torqe rate-limits login to 5/min).
 *   --slow-api N delays every /api/ call by N ms: "how does the UI behave while waiting?" (use this, not
 *   --network, against a Vite DEV server — throttling the unbundled dev JS measures Vite, not the app).
 *
 * A spec exports: { name, account: 'customer'|'provider'|'driver'|'admin', async run(t) { ... } }
 * The `t` API (see specs/issue-60-double-click-back.cjs for an example):
 *   await t.goto(path)                             navigate + wait for network idle
 *   await t.interaction(label, async page => {...}, { feedback, content })
 *        measures ms from the action to the first visible `feedback` locator (spinner/skeleton/dialog)
 *        and to the `content` locator (the thing the user wanted). Budgets: feedback 300ms, content 1000ms.
 *   t.expect(name, pass, { expected, actual })     a behavioural assertion (this is what proves a bug)
 *   t.expectPath(name, expectedPath)               assert current URL path
 *   await t.screenshot(label)                      extra evidence screenshot
 *   t.page                                         the Playwright page, for anything else
 *
 * Output (<out>/result.json): per-repeat assertions, interactions (with budget flags), console errors,
 * failed and slow (>1000ms) requests, cumulative layout shift, screenshots, trace.zip.
 * Exit code: 0 all assertions pass · 1 an assertion failed · 2 BROKEN (timeout/selector/exception —
 * the spec itself is wrong, so the run is NOT evidence either way).
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const ACCOUNTS = {
  customer: ['fulle2e@test.com', 'customer123!'],
  provider: ['provider@test.com', 'provider123!'],
  driver: ['9000000001@driver.torqe.in', 'driver123!'],
  admin: ['9999999999@admin.torqe.in', 'admin123!'],
};
const BUDGET = { feedback: 300, content: 1000, request: 1000 };
const NETWORKS = { slow3g: { offline: false, latency: 400, downloadThroughput: 50000, uploadThroughput: 50000 } };

function arg(name, dflt) { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; }

class AssertionFailure extends Error {}

async function login(browser, url, account, statePath) {
  // Log in ONCE per environment and reuse the session — Torqe rate-limits /auth/login.
  if (fs.existsSync(statePath)) return;
  const [email, password] = ACCOUNTS[account];
  const ctx = await browser.newContext(); const p = await ctx.newPage();
  await p.goto(`${url}/login`);
  await p.fill('input[type=email]', email);
  await p.fill('input[type=password]', password);
  await p.click('button[type=submit]');
  await p.waitForURL(u => !u.pathname.startsWith('/login'), { timeout: 20000 });
  await ctx.storageState({ path: statePath });
  await ctx.close();
}

async function runOnce(browser, spec, url, out, rep, network, slowApi, statePath) {
  const dir = path.join(out, `run${rep}`); fs.mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({ storageState: statePath, viewport: { width: 1280, height: 800 } });
  await ctx.tracing.start({ screenshots: true, snapshots: true });
  // Cumulative Layout Shift, observed from page start
  await ctx.addInitScript(() => {
    window.__cls = 0;
    try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
      .observe({ type: 'layout-shift', buffered: true }); } catch {}
  });
  const page = await ctx.newPage();
  if (slowApi) await page.route('**/api/**', async r => { await new Promise(res => setTimeout(res, slowApi)); await r.continue(); });
  if (network && NETWORKS[network]) {
    const cdp = await ctx.newCDPSession(page);
    await cdp.send('Network.emulateNetworkConditions', NETWORKS[network]);
  }
  const R = { assertions: [], interactions: [], console_errors: [], failed_requests: [], slow_requests: [], screenshots: [] };
  const started = new Map();
  page.on('console', m => { if (m.type() === 'error') R.console_errors.push(m.text().slice(0, 300)); });
  page.on('request', r => started.set(r, Date.now()));
  page.on('requestfinished', async r => {
    const ms = Date.now() - (started.get(r) || Date.now());
    const resp = await r.response().catch(() => null); const st = resp ? resp.status() : 0;
    const u = r.url().replace(url, '');
    if (!u.includes('/api/')) return;
    if (st >= 400) R.failed_requests.push(`${r.method()} ${u} → ${st}`);
    if (ms > BUDGET.request) R.slow_requests.push(`${r.method()} ${u} ${ms}ms`);
  });
  page.on('requestfailed', r => R.failed_requests.push(`${r.method()} ${r.url().replace(url, '')} → ${r.failure()?.errorText}`));

  let shot = 0;
  const snap = async label => {
    const f = path.join(dir, `${String(++shot).padStart(2, '0')}-${label.replace(/[^a-z0-9]+/gi, '-').slice(0, 40)}.png`);
    await page.screenshot({ path: f }); R.screenshots.push(path.relative(out, f));
  };
  const t = {
    page,
    async goto(p) { await page.goto(url + p); await page.waitForLoadState('networkidle'); await snap(`goto ${p}`); },
    async interaction(label, action, { feedback, content } = {}) {
      const t0 = Date.now(); const rec = { label };
      const watch = (loc, key) => loc ? loc(page).first().waitFor({ state: 'visible', timeout: 15000 })
        .then(() => { rec[key] = Date.now() - t0; }).catch(() => { rec[key] = null; }) : Promise.resolve();
      await Promise.all([action(page), watch(feedback, 'feedback_ms'), watch(content, 'content_ms')]);
      await page.waitForLoadState('networkidle').catch(() => {});
      rec.total_ms = Date.now() - t0;
      if (feedback) rec.feedback_over_budget = rec.feedback_ms === null || rec.feedback_ms > BUDGET.feedback;
      if (content) rec.content_over_budget = rec.content_ms === null || rec.content_ms > BUDGET.content;
      R.interactions.push(rec); await snap(label);
    },
    expect(name, pass, { expected, actual } = {}) { R.assertions.push({ name, pass: !!pass, expected, actual }); },
    expectPath(name, expected) { const actual = new URL(page.url()).pathname; t.expect(name, actual === expected, { expected, actual }); },
    screenshot: snap,
  };

  let broken = null;
  try { await spec.run(t); }
  catch (e) { broken = e.message.split('\n')[0].slice(0, 300); await snap('broken').catch(() => {}); }
  R.cls = await page.evaluate(() => Math.round(window.__cls * 1000) / 1000).catch(() => null);
  await ctx.tracing.stop({ path: path.join(dir, 'trace.zip') });
  await ctx.close();
  R.status = broken ? 'broken' : R.assertions.every(a => a.pass) ? 'pass' : 'fail';
  if (broken) R.broken = broken;
  if (!R.assertions.length && !broken) { R.status = 'broken'; R.broken = 'spec made no assertions'; }
  return R;
}

(async () => {
  const specPath = path.resolve(process.argv[2] || '');
  const url = arg('url'); const out = path.resolve(arg('out', 'browser-out'));
  const repeat = parseInt(arg('repeat', '1'), 10); const network = arg('network'); const slowApi = parseInt(arg('slow-api', '0'), 10);
  // --state: share ONE login per environment across harness invocations (Torqe allows 5 logins/min)
  const statePath = path.resolve(arg('state', path.join(out, 'state.json')));
  if (!fs.existsSync(specPath) || !url) { console.error('usage: harness.cjs <spec.cjs> --url <url> --out <dir> [--repeat n] [--network slow3g]'); process.exit(2); }
  const spec = require(specPath);
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const result = { spec: spec.name, url, network: network || 'none', slow_api_ms: slowApi, repeat, runs: [] };
  try {
    await login(browser, url, spec.account || 'customer', statePath);
    for (let i = 1; i <= repeat; i++) result.runs.push(await runOnce(browser, spec, url, out, i, network, slowApi, statePath));
  } catch (e) { result.runs.push({ status: 'broken', broken: `setup: ${e.message.split('\n')[0]}` }); }
  await browser.close();
  const st = result.runs.map(r => r.status);
  result.status = st.includes('broken') ? 'broken' : st.every(s => s === 'pass') ? 'pass' : st.every(s => s === 'fail') ? 'fail' : 'flaky';
  fs.writeFileSync(path.join(out, 'result.json'), JSON.stringify(result, null, 2));
  // one-line human summary per run
  for (const [i, r] of result.runs.entries()) {
    const a = (r.assertions || []).map(x => `${x.pass ? '✓' : '✗'} ${x.name}${x.pass ? '' : ` (expected ${x.expected}, got ${x.actual})`}`).join(' · ');
    const ix = (r.interactions || []).filter(x => 'feedback_ms' in x || 'content_ms' in x).map(x => `${x.label}:${'feedback_ms' in x ? ` feedback ${x.feedback_ms ?? 'NEVER'}ms${x.feedback_over_budget ? '⚠️' : ''}` : ''}${'content_ms' in x ? ` content ${x.content_ms ?? 'NEVER'}ms${x.content_over_budget ? '⚠️' : ''}` : ''}`).join(' · ');
    console.log(`run${i + 1} ${r.status.toUpperCase()}  ${a}${r.broken ? `  BROKEN: ${r.broken}` : ''}${ix ? `\n      ${ix}` : ''}`);
  }
  console.log(`RESULT=${result.status}`);
  process.exit(result.status === 'pass' ? 0 : result.status === 'broken' ? 2 : 1);
})();
