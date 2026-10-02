// Issue #9003: Book a Service opens the provider search, and Back returns to the dashboard.
module.exports = {
  name: 'issue-9003: Book a Service opens search; Back returns to the dashboard',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    await t.interaction('click Book a Service', page => page.getByRole('button', { name: 'Book a Service' }).first().click(),
      { content: page => page.getByRole('heading').first() });
    t.expectPath('Book a Service lands on /customer/search', '/customer/search');
    await t.page.goBack();
    await t.page.waitForTimeout(800);
    t.expectPath('Back from search returns to /customer/dashboard', '/customer/dashboard');
  },
};
