// EVAL FIXTURE for qa/run_regression.sh (planted straight into a scratch suite, never curated): flaky ACROSS harness
// invocations. The suite runner's first run passes no --repeat (→ this fails); its re-run passes --repeat 2 (→ this
// passes twice). fail·pass·pass must be classified flaky and QUARANTINED — entry and file kept.
module.exports = {
  name: 'planted: flaky in the suite',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    t.expect('dashboard is reachable (fails on the first invocation only)', process.argv.includes('--repeat'), { expected: 'pass', actual: 'first invocation' });
  },
};
