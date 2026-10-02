// EVAL FIXTURE for qa/run_regression.sh (planted straight into a scratch suite, never curated): a REAL failure —
// fails on every run, like a bug that came back. Must make the suite exit 1 and must NOT be quarantined.
module.exports = {
  name: 'planted: consistently failing in the suite',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    t.expectPath('dashboard lives at /customer/nowhere (never true)', '/customer/nowhere');
  },
};
