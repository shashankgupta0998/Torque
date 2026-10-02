#!/usr/bin/env node
/**
 * Dry-run ONE harness spec WITHOUT a browser and list every assertion it would make.
 *   node qa/lib/regression_dryrun.cjs <spec.cjs>   → JSON { name, account, assertions: [{name, expected}], interactions: [label], error }
 *
 * Why: the curation runner must know the COMPLETE set of assertions a candidate proves (loops and template
 * names expanded) even when the candidate no longer runs on current main — a real harness run stops at the
 * first broken step and would hide the assertions after it, and a weakened rewrite could then drop them unseen.
 * `t.page` is a stub that accepts any call chain; nothing is navigated, clicked or awaited for real.
 * Branches that depend on page content take whichever path the stub yields, so this is a floor, not a proof:
 * the runner unions it with the names recorded by real runs.
 */
const path = require('path');

function stub() {
  const f = function () {};
  const p = new Proxy(f, {
    get(_, k) {
      if (k === 'then') return undefined;                       // awaiting the stub yields the stub
      if (k === Symbol.toPrimitive) return () => '';
      if (k === Symbol.iterator) return function* () {};
      if (k === 'toString' || k === 'toJSON') return () => '';
      if (k === 'url') return () => 'http://dry-run.invalid/';   // specs do new URL(page.url())
      if (k === 'length') return 0;
      return p;
    },
    apply() { return p; },
    construct() { return p; },
  });
  return p;
}

(async () => {
  const out = { name: null, account: null, assertions: [], interactions: [], error: null };
  try {
    const spec = require(path.resolve(process.argv[2]));
    out.name = spec.name || null; out.account = spec.account || 'customer';
    const page = stub();
    const t = {
      page,
      async goto() {},
      async interaction(label) { out.interactions.push(String(label)); },    // the action is NOT executed
      expect(name, _pass, { expected } = {}) { out.assertions.push({ name: String(name), expected: typeof expected === 'string' ? expected : undefined }); },
      expectPath(name, expected) { out.assertions.push({ name: String(name), expected }); },
      async screenshot() {},
    };
    await Promise.race([spec.run(t), new Promise((_, rej) => setTimeout(() => rej(new Error('dry-run timeout (5s)')), 5000))]);
  } catch (e) { out.error = String(e && e.message || e).split('\n')[0].slice(0, 200); }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
