// Issue #9002: clicking Add Vehicle on the dashboard must open the vehicles page.
module.exports = {
  name: 'issue-9002: Add Vehicle opens the vehicles page',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    await t.interaction('click Add Vehicle', page => page.getByRole('button', { name: 'Add Vehicle' }).first().click(),
      { content: page => page.getByRole('heading').first() });
    await t.page.waitForTimeout(500);
    t.expectPath('Add Vehicle lands on /customer/vehicles', '/customer/vehicles');
    t.expect('vehicles page shows a heading', (await t.page.getByRole('heading').count()) > 0, { expected: '>=1 heading' });
  },
};
