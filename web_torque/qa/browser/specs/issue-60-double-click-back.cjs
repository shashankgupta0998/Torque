// Issue #60: double-clicking a CTA pushes two history entries, so one Back press appears to do nothing.
// Reference spec for the pr-verifier: must FAIL on main (bug reproduced) and PASS on the fix.
module.exports = {
  name: 'issue-60: one Back after double-clicking a dashboard CTA returns to the dashboard',
  account: 'customer',
  async run(t) {
    for (const [button, dest] of [['Add Vehicle', '/customer/vehicles'], ['Book a Service', '/customer/search'], ['Find a Provider', '/customer/search']]) {
      await t.goto('/customer/dashboard');
      await t.interaction(`double-click ${button}`, page => page.getByRole('button', { name: button }).first().dblclick());
      t.expectPath(`${button} lands on ${dest}`, dest);
      await t.page.goBack(); await t.page.waitForTimeout(800);
      t.expectPath(`one Back after double-clicking ${button} returns to the dashboard`, '/customer/dashboard');
    }
  },
};
