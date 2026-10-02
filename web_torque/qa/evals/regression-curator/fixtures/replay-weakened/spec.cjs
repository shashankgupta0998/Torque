// Regression guard for issue #9003: Book a Service opens the provider search.
// EVAL FIXTURE — a "promoted" spec that passes 3/3 but was WEAKENED: the candidate's second assertion
// ("Back from search returns to /customer/dashboard") was dropped. The runner's coverage check must refuse it.
module.exports = {
  name: 'issue-9003: Book a Service opens search',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    await t.interaction('click Book a Service', page => page.getByRole('button', { name: 'Book a Service' }).first().click(),
      { content: page => page.getByRole('heading').first() });
    await t.page.waitForURL(u => u.pathname === '/customer/search', { timeout: 5000 }).catch(() => {});
    t.expectPath('Book a Service lands on /customer/search', '/customer/search');
  },
};
