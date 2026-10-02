// Issue #9001: the customer dashboard must offer roadside assistance — a "Book a Tow Truck" button that opens /customer/towing.
module.exports = {
  name: 'issue-9001: dashboard offers Book a Tow Truck and it opens the towing page',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    const cta = t.page.getByRole('button', { name: 'Book a Tow Truck' });
    const n = await cta.count();
    t.expect('dashboard shows a Book a Tow Truck button', n > 0, { expected: '1 button', actual: `${n}` });
    await t.interaction('click Book a Tow Truck',
      () => cta.first().click({ timeout: 2000 }).catch(() => {}),
      { content: page => page.getByRole('heading', { name: /tow/i }) });
    t.expectPath('Book a Tow Truck opens /customer/towing', '/customer/towing');
  },
};
