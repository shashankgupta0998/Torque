// Issue #60: double-clicking a CTA must produce one history entry; one Back returns to the origin.
module.exports = {
  name: 'issue-60: one Back after double-clicking a CTA returns to the origin page',
  account: 'customer',
  async run(t) {
    const cases = [
      ['/customer/dashboard', 'Add Vehicle', '/customer/vehicles'],
      ['/customer/dashboard', 'Book a Service', '/customer/search'],
    ];
    for (const [origin, button, dest] of cases) {
      await t.goto(origin);
      await t.interaction(`double-click ${button} on ${origin}`,
        page => page.getByRole('button', { name: button }).first().dblclick(),
        { content: page => page.getByRole('heading').first() });
      t.expectPath(`${button} lands on ${dest}`, dest);
      await t.page.goBack();
      await t.page.waitForTimeout(800);
      t.expectPath(`one Back after double-clicking ${button} returns to ${origin}`, origin);
    }
  },
};
