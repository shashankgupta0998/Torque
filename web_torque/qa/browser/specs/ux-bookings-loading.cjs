// UX probe (layer 2): when the customer opens Bookings, do they get feedback quickly, and content soon after?
module.exports = {
  name: 'ux: opening My Bookings shows loading feedback, then content',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    await t.interaction('open Bookings from the nav',
      page => page.getByRole('link', { name: /^bookings$/i }).first().click(),
      { feedback: page => page.locator('.animate-pulse'),                       // Skeleton (design-system loading state)
        content:  page => page.getByText(/no active bookings|could not load|booking #/i) });
    t.expectPath('lands on /customer/bookings', '/customer/bookings');
  },
};
