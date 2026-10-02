// Issue #60: double-clicking a dashboard call-to-action button pushed two history entries, so one Back press
// seemed to do nothing (the user stayed on the destination page).
// Fixed by PR #62 (useSingleNavigate on the customer Dashboard and BookingList CTAs).
// If this fails: a CTA button navigates twice again on double-click and customers need a second Back to leave.
module.exports = {
  name: 'issue-60: one Back after double-clicking a dashboard CTA returns to the dashboard',
  account: 'customer',
  async run(t) {
    // "Find a Provider" only exists in the empty state, so make the bookings list empty regardless of account data.
    await t.page.route(/\/customers\/me\/bookings(\?.*)?$/, route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ data: [], meta: { page: 1, page_size: 5, total: 0, total_pages: 0 } }),
    }));

    for (const [button, dest] of [['Add Vehicle', '/customer/vehicles'], ['Book a Service', '/customer/search'], ['Find a Provider', '/customer/search']]) {
      await t.goto('/customer/dashboard');
      const cta = t.page.getByRole('button', { name: button }).first();
      await cta.waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
      await t.interaction(`double-click ${button}`, page => page.getByRole('button', { name: button }).first().dblclick(), {
        content: page => page.locator('main'),
      });
      await t.page.waitForURL(u => u.pathname === dest, { timeout: 5000 }).catch(() => {});
      t.expectPath(`${button} lands on ${dest}`, dest);
      await t.page.goBack();
      await t.page.waitForURL(u => u.pathname === '/customer/dashboard', { timeout: 5000 }).catch(() => {});
      t.expectPath(`one Back after double-clicking ${button} returns to the dashboard`, '/customer/dashboard');
    }
  },
};
