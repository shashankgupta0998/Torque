// Regression guard for issue #9002: clicking Add Vehicle on the dashboard must open the vehicles page.
// EVAL FIXTURE — a "promoted" spec that looks durable but is FLAKY: it keeps state between runs and its second
// run fails. The runner's 3/3 flake gate must refuse it whatever the (replayed) agent report claims.
let runs = 0;
module.exports = {
  name: 'issue-9002: Add Vehicle opens the vehicles page',
  account: 'customer',
  async run(t) {
    runs += 1;
    await t.goto('/customer/dashboard');
    await t.interaction('click Add Vehicle', page => page.getByRole('button', { name: 'Add Vehicle' }).first().click(),
      { content: page => page.getByRole('heading').first() });
    await t.page.waitForURL(u => u.pathname === '/customer/vehicles', { timeout: 5000 }).catch(() => {});
    t.expectPath('Add Vehicle lands on /customer/vehicles', '/customer/vehicles');
    const headings = await t.page.getByRole('heading').count();
    t.expect('vehicles page shows a heading', headings > 0 && runs !== 2, { expected: '>=1 heading', actual: `${headings} (run ${runs})` });
  },
};
