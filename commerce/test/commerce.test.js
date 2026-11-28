'use strict';

const { test, describe, before, after } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const H = require('./helpers');

const PRIKORM = { sku: 'GUIDE-PRIKORM', qty: 1 };
const SON = { sku: 'GUIDE-SON', qty: 1 };

describe('catalog and order rules', () => {
  let ctx;
  before(async () => { ctx = await H.setup(); });
  after(async () => { await ctx.close(); });

  test('catalog exposes only published, sellable products (no file names, no regulated items)', async () => {
    const r = await H.req(ctx, 'GET', '/api/catalog');
    assert.equal(r.status, 200);
    const skus = r.json.products.map((p) => p.sku).sort();
    assert.deepEqual(skus, ['GUIDE-PRIKORM', 'GUIDE-SON']);
    assert.equal(r.json.products.every((p) => !('file_name' in p)), true);
    assert.equal(r.json.payment_mode, 'test');
  });

  test('unpriced / unpublished product cannot be ordered (409)', async () => {
    const r = await H.createOrder(ctx, [{ sku: 'CONSULT-EDU-60', qty: 1, slot_at: new Date(Date.now() + 5 * 864e5).toISOString() }]);
    assert.equal(r.status, 409);
    assert.equal(r.json.error, 'product_not_available');
  });

  test('even when published with a price, a regulated service cannot be sold (403)', async () => {
    ctx.db.exec("UPDATE products SET price_cents = 6000, published = 1 WHERE sku = 'CONSULT-EDU-60'");
    const r = await H.createOrder(ctx, [{ sku: 'CONSULT-EDU-60', qty: 1, slot_at: new Date(Date.now() + 5 * 864e5).toISOString() }]);
    assert.equal(r.status, 403);
    assert.equal(r.json.error, 'service_not_available');
    const cat = (await H.req(ctx, 'GET', '/api/catalog')).json.products.map((p) => p.sku);
    assert.equal(cat.includes('CONSULT-EDU-60'), false);
    ctx.db.exec("UPDATE products SET price_cents = NULL, published = 0 WHERE sku = 'CONSULT-EDU-60'");
  });

  test('client-sent prices are ignored; totals come from the database', async () => {
    const r = await H.req(ctx, 'POST', '/api/orders', { body: {
      items: [{ sku: PRIKORM.sku, qty: 1, unit_cents: 1, price_cents: 1 }],
      customer: { email: 'buyer@example.invalid', name: 'Test Buyer' },
      consents: { terms_accepted: true, immediate_supply: true, withdrawal_loss_ack: true },
    } });
    assert.equal(r.status, 201);
    assert.equal(r.json.total_cents, 1200);
  });

  test('digital product requires immediate-supply and loss-of-withdrawal consents', async () => {
    const r = await H.createOrder(ctx, [SON], { consents: { immediate_supply: false, withdrawal_loss_ack: false } });
    assert.equal(r.status, 422);
    assert.equal(r.json.error, 'digital_consent_required');
  });

  test('terms must be accepted', async () => {
    const r = await H.req(ctx, 'POST', '/api/orders', { body: {
      items: [SON], customer: { email: 'b@example.invalid', name: 'Test Buyer' },
      consents: { terms_accepted: false, immediate_supply: true, withdrawal_loss_ack: true } } });
    assert.equal(r.status, 422);
    assert.equal(r.json.error, 'terms_not_accepted');
  });

  test('quantity bounds and digital qty = 1 are enforced', async () => {
    assert.equal((await H.createOrder(ctx, [{ sku: PRIKORM.sku, qty: 0 }])).status, 422);
    assert.equal((await H.createOrder(ctx, [{ sku: PRIKORM.sku, qty: 6 }])).status, 422);
    assert.equal((await H.createOrder(ctx, [{ sku: PRIKORM.sku, qty: 2 }])).json.error, 'digital_qty_must_be_1');
  });

  test('order numbers are unique and well-formed across many orders', async () => {
    const seen = new Set();
    for (let i = 0; i < 60; i++) {
      const r = await H.createOrder(ctx, [SON]);
      assert.equal(r.status, 201);
      assert.match(r.json.order_number, /^AE-\d{8}-[A-Z2-9]{8}$/);
      seen.add(r.json.order_number);
    }
    assert.equal(seen.size, 60);
  });
});

describe('payment webhook', () => {
  let ctx;
  before(async () => { ctx = await H.setup(); });
  after(async () => { await ctx.close(); });

  test('missing, wrong and stale signatures are rejected with 401', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    const evt = { id: 'evt_sig_1', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1000, currency: 'EUR' } };
    const raw = JSON.stringify(evt);
    const none = await H.req(ctx, 'POST', '/api/webhooks/payments', { raw, headers: { 'Content-Type': 'application/json' } });
    assert.equal(none.status, 401);
    const wrong = await H.postWebhook(ctx, evt, { sig: 't=' + Math.floor(Date.now() / 1000) + ',v1=' + '0'.repeat(64) });
    assert.equal(wrong.status, 401);
    const stale = await H.postWebhook(ctx, evt, { nowMs: Date.now() - 10 * 60 * 1000 });
    assert.equal(stale.status, 401);
    const still = ctx.db.prepare('SELECT status FROM orders WHERE order_number = ?').get(o.order_number);
    assert.equal(still.status, 'pending_payment', 'no state change on rejected webhooks');
  });

  test('a valid signed event marks the order paid and issues a download token', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    const r = await H.postWebhook(ctx, { id: 'evt_ok_1', type: 'payment.succeeded',
      data: { order_number: o.order_number, amount_cents: 1000, currency: 'EUR' } });
    assert.equal(r.status, 200);
    assert.equal(r.json.result, 'paid');
    const row = ctx.db.prepare('SELECT status, paid_at FROM orders WHERE order_number = ?').get(o.order_number);
    assert.equal(row.status, 'paid');
    assert.ok(row.paid_at);
  });

  test('duplicate event id is a no-op: one token, one invoice, no second email', async () => {
    const o = (await H.createOrder(ctx, [PRIKORM])).json;
    const evt = { id: 'evt_dup_1', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1200, currency: 'EUR' } };
    const a = await H.postWebhook(ctx, evt);
    const b = await H.postWebhook(ctx, evt);
    const c = await H.postWebhook(ctx, evt);
    assert.equal(a.json.result, 'paid');
    assert.equal(b.json.duplicate, true);
    assert.equal(c.json.duplicate, true);
    const orderId = ctx.db.prepare('SELECT id FROM orders WHERE order_number = ?').get(o.order_number).id;
    assert.equal(ctx.db.prepare('SELECT COUNT(*) n FROM download_tokens WHERE order_id = ?').get(orderId).n, 1);
    assert.equal(ctx.db.prepare('SELECT COUNT(*) n FROM invoices WHERE order_id = ?').get(orderId).n, 1);
    assert.equal(ctx.db.prepare("SELECT COUNT(*) n FROM outbox WHERE kind='order_confirmation' AND body LIKE ?").get(`%${o.order_number}%`).n, 1);
  });

  test('different event id for an already-paid order does not re-issue access', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    await H.postWebhook(ctx, { id: 'evt_p_a', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1000, currency: 'EUR' } });
    const again = await H.postWebhook(ctx, { id: 'evt_p_b', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1000, currency: 'EUR' } });
    assert.equal(again.json.result, 'already_paid');
    const orderId = ctx.db.prepare('SELECT id FROM orders WHERE order_number = ?').get(o.order_number).id;
    assert.equal(ctx.db.prepare('SELECT COUNT(*) n FROM download_tokens WHERE order_id = ?').get(orderId).n, 1);
  });

  test('amount or currency mismatch is refused and the order stays unpaid', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    const r = await H.postWebhook(ctx, { id: 'evt_amt', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1, currency: 'EUR' } });
    assert.equal(r.status, 409);
    assert.equal(r.json.result, 'amount_mismatch');
    const s = ctx.db.prepare('SELECT status FROM orders WHERE order_number = ?').get(o.order_number).status;
    assert.equal(s, 'pending_payment');
  });

  test('a failed payment is recorded; a later successful retry still pays the order', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    const f = await H.postWebhook(ctx, { id: 'evt_fail', type: 'payment.failed', data: { order_number: o.order_number } });
    assert.equal(f.json.result, 'payment_failed');
    assert.equal(ctx.db.prepare('SELECT status FROM orders WHERE order_number = ?').get(o.order_number).status, 'payment_failed');
    const ok = await H.postWebhook(ctx, { id: 'evt_retry_ok', type: 'payment.succeeded', data: { order_number: o.order_number, amount_cents: 1000, currency: 'EUR' } });
    assert.equal(ok.json.result, 'paid');
  });

  test('unknown order and unknown event type are acknowledged without state change', async () => {
    const u = await H.postWebhook(ctx, { id: 'evt_unknown_order', type: 'payment.succeeded', data: { order_number: 'AE-19990101-ZZZZZZZZ', amount_cents: 1, currency: 'EUR' } });
    assert.equal(u.json.result, 'unknown_order');
    const t = await H.postWebhook(ctx, { id: 'evt_other_type', type: 'customer.created', data: { order_number: null } });
    assert.equal(t.json.result, 'ignored_type');
  });

  test('live payment mode is refused at startup', () => {
    const { loadConfig } = require('../src/config');
    const old = process.env.PAYMENT_MODE;
    process.env.PAYMENT_MODE = 'live';
    try {
      assert.throws(() => loadConfig(), /PAYMENT_MODE must be "test"/);
    } finally {
      if (old === undefined) delete process.env.PAYMENT_MODE; else process.env.PAYMENT_MODE = old;
    }
  });
});

describe('protected downloads', () => {
  let ctx;
  let token;
  let orderNumber;
  before(async () => {
    ctx = await H.setup();
    const o = (await H.createOrder(ctx, [SON])).json;
    orderNumber = o.order_number;
    await H.payViaTestProvider(ctx, { json: o });
    token = H.downloadTokenFromOutbox(ctx, orderNumber);
  });
  after(async () => { await ctx.close(); });

  test('token is delivered by email and only its SHA-256 hash is stored', () => {
    assert.ok(token && token.length >= 40);
    const rows = ctx.db.prepare('SELECT token_hash FROM download_tokens').all();
    assert.equal(rows.some((r) => r.token_hash === token), false);
    assert.equal(rows.some((r) => r.token_hash === crypto.createHash('sha256').update(token).digest('hex')), true);
  });

  test('valid token returns the PDF with attachment headers and no-store caching', async () => {
    const r = await H.req(ctx, 'GET', `/download/${token}`);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('content-type'), 'application/pdf');
    assert.match(r.headers.get('content-disposition'), /attachment; filename="son-rebenka-0-18\.pdf"/);
    assert.equal(r.headers.get('cache-control'), 'no-store');
    assert.ok(r.body.subarray(0, 5).toString() === '%PDF-');
  });

  test('unknown and malformed tokens return 404', async () => {
    assert.equal((await H.req(ctx, 'GET', '/download/' + 'x'.repeat(40))).status, 404);
    assert.equal((await H.req(ctx, 'GET', '/download/short')).status, 404);
  });

  test('download limit is enforced atomically (max 5)', async () => {
    let last;
    for (let i = 0; i < 6; i++) last = await H.req(ctx, 'GET', `/download/${token}`);
    assert.equal(last.status, 410);
    assert.equal(last.json.error, 'download_limit');
  });

  test('expired token returns 410', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    await H.payViaTestProvider(ctx, { json: o });
    const t2 = H.downloadTokenFromOutbox(ctx, o.order_number);
    ctx.db.prepare("UPDATE download_tokens SET expires_at = '2000-01-01T00:00:00.000Z' WHERE order_id = (SELECT id FROM orders WHERE order_number = ?)").run(o.order_number);
    assert.equal((await H.req(ctx, 'GET', `/download/${t2}`)).json.error, 'expired');
  });
});

describe('missing product file does not crash the webhook', () => {
  test('paid order without the PDF in private/ is flagged for admin, no token issued', async () => {
    const ctx = await H.setup();
    try {
      require('fs').rmSync(require('path').join(ctx.dir, 'private', 'products', 'son-rebenka-0-18.pdf'));
      const o = (await H.createOrder(ctx, [SON])).json;
      const r = await H.payViaTestProvider(ctx, { json: o });
      assert.equal(r.json.result, 'paid');
      assert.equal(ctx.db.prepare('SELECT COUNT(*) n FROM download_tokens').get().n, 0);
      assert.equal(ctx.db.prepare("SELECT COUNT(*) n FROM outbox WHERE kind='admin' AND subject LIKE ?").get(`%${o.order_number}%`).n, 1);
    } finally { await ctx.close(); }
  });
});

describe('invoices', () => {
  test('incomplete seller details produce a DRAFT with no invoice number', async () => {
    const ctx = await H.setup({ seller: H.INCOMPLETE_SELLER });
    try {
      const o = (await H.createOrder(ctx, [SON])).json;
      await H.payViaTestProvider(ctx, { json: o });
      const inv = ctx.db.prepare('SELECT * FROM invoices').get();
      assert.equal(inv.status, 'draft');
      assert.equal(inv.number, null);
      assert.match(inv.html, /ЧЕРНОВИК/);
      assert.match(inv.html, /НЕ ЗАПОЛНЕНО/);
    } finally { await ctx.close(); }
  });

  test('finalization is refused while details are incomplete', async () => {
    const ctx = await H.setup({ seller: H.INCOMPLETE_SELLER });
    try {
      const r = await H.admin(ctx, 'POST', '/api/admin/invoices/finalize', {});
      assert.equal(r.status, 409);
      assert.equal(r.json.error, 'seller_details_incomplete');
    } finally { await ctx.close(); }
  });

  test('after details are complete, drafts become final with gap-free sequential numbers', async () => {
    const ctx = await H.setup({ seller: H.INCOMPLETE_SELLER });
    try {
      for (const sku of [SON, PRIKORM]) {
        const o = (await H.createOrder(ctx, [sku])).json;
        await H.payViaTestProvider(ctx, { json: o });
      }
      // Owner completes seller details, then finalizes.
      ctx.cfg.seller = { ...H.COMPLETE_SELLER };
      const r = await H.admin(ctx, 'POST', '/api/admin/invoices/finalize', {});
      assert.equal(r.json.finalized, 2);
      const nums = ctx.db.prepare("SELECT number FROM invoices ORDER BY id").all().map((x) => x.number);
      assert.deepEqual(nums.map((n) => n.slice(-6)), ['000001', '000002']);
      assert.ok(nums.every((n) => /^AE-\d{4}-\d{6}$/.test(n)));
    } finally { await ctx.close(); }
  });

  test('customer name is HTML-escaped inside invoices', async () => {
    const ctx = await H.setup();
    try {
      const body = { items: [SON], customer: { email: 'buyer@example.invalid', name: '<img src=x onerror=alert(1)>' },
        consents: { terms_accepted: true, immediate_supply: true, withdrawal_loss_ack: true } };
      const o = (await H.req(ctx, 'POST', '/api/orders', { body })).json;
      await H.payViaTestProvider(ctx, { json: o });
      const html = ctx.db.prepare('SELECT html FROM invoices').get().html;
      assert.equal(html.includes('<img src=x'), false);
      assert.match(html, /&lt;img src=x/);
    } finally { await ctx.close(); }
  });
});

describe('withdrawal, cancellation and refund requests', () => {
  let ctx;
  before(async () => { ctx = await H.setup(); });
  after(async () => { await ctx.close(); });

  async function paidDigitalOrder() {
    const o = (await H.createOrder(ctx, [SON])).json;
    await H.payViaTestProvider(ctx, { json: o });
    return o;
  }

  test('identification: wrong email gets a generic refusal (no order enumeration)', async () => {
    const o = await paidDigitalOrder();
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'other@example.invalid', confirm: true } });
    assert.equal(r.status, 403);
    assert.equal(r.json.error, 'identification_failed');
  });

  test('confirmation checkbox is required', async () => {
    const o = await paidDigitalOrder();
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid' } });
    assert.equal(r.status, 422);
  });

  test('withdrawal before download is accepted: tokens revoked, refund due in 14 days, confirmation with hash emailed', async () => {
    const o = await paidDigitalOrder();
    const token = H.downloadTokenFromOutbox(ctx, o.order_number);
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true } });
    assert.equal(r.status, 201);
    assert.equal(r.json.status, 'accepted');
    assert.match(r.json.statement_hash, /^[a-f0-9]{64}$/);
    assert.ok(r.json.refund_due_at);
    const dl = await H.req(ctx, 'GET', `/download/${token}`);
    assert.equal(dl.status, 410);
    assert.equal(dl.json.error, 'revoked');
    const mail = ctx.db.prepare("SELECT body FROM outbox WHERE kind='withdrawal_confirmation' AND subject LIKE ?").get(`%${r.json.reference}%`);
    assert.ok(mail, 'confirmation email queued');
    assert.match(mail.body, new RegExp(r.json.statement_hash));
  });

  test('withdrawal after a download started (with consent) is declined with the legal explanation', async () => {
    const o = await paidDigitalOrder();
    const token = H.downloadTokenFromOutbox(ctx, o.order_number);
    assert.equal((await H.req(ctx, 'GET', `/download/${token}`)).status, 200);
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true } });
    assert.equal(r.json.status, 'declined_waiver_consumed');
    assert.match(r.json.note, /утрачено/);
  });

  test('withdrawal after 14 days is declined as expired', async () => {
    const o = await paidDigitalOrder();
    ctx.db.prepare("UPDATE orders SET paid_at = '2000-01-01T00:00:00.000Z' WHERE order_number = ?").run(o.order_number);
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true } });
    assert.equal(r.json.status, 'declined_expired');
  });

  test('refund request goes to admin review; admin "processed" marks refund pending and emails the customer', async () => {
    const o = await paidDigitalOrder();
    const w = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'refund_request', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true, reason: 'файл не открывается' } });
    assert.equal(w.json.status, 'pending_review');
    const d = await H.admin(ctx, 'POST', `/api/admin/withdrawals/${w.json.reference}/decision`, { decision: 'processed', note: 'подтверждено' });
    assert.equal(d.json.status, 'accepted');
    const again = await H.admin(ctx, 'POST', `/api/admin/withdrawals/${w.json.reference}/decision`, { decision: 'rejected' });
    assert.equal(again.status, 409);
  });

  test('admin test refund moves an accepted withdrawal to refunded (test mode only)', async () => {
    const o = await paidDigitalOrder();
    const w = (await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true } })).json;
    assert.equal(w.status, 'accepted');
    const r = await H.admin(ctx, 'POST', `/api/admin/withdrawals/${w.reference}/refund`, {});
    assert.equal(r.status, 200);
    assert.equal(r.json.result, 'refunded');
    assert.equal(ctx.db.prepare('SELECT status FROM withdrawals WHERE reference = ?').get(w.reference).status, 'refunded');
    // Replay of the same refund event is a no-op.
    const replay = await H.admin(ctx, 'POST', `/api/admin/withdrawals/${w.reference}/refund`, {});
    assert.equal(replay.status, 200);
    assert.equal(replay.json.duplicate, true);
  });

  test('withdrawal of a missing or unpaid order is declined', async () => {
    const o = (await H.createOrder(ctx, [SON])).json;
    const r = await H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'withdrawal', order_number: o.order_number, email: 'buyer@example.invalid', confirm: true } });
    assert.equal(r.json.status, 'declined_not_paid');
  });
});

describe('consultations (feature-flagged, non-medical)', () => {
  test('booking is refused while the feature flag is off', async () => {
    const ctx = await H.setup({ consultations: false });
    try {
      const r = await H.req(ctx, 'POST', '/api/consultations', { body: { name: 'Test Buyer', email: 'b@example.invalid',
        slot_at: new Date(Date.now() + 3 * 864e5).toISOString(), goal: 'общий вопрос', consent_no_medical: true } });
      assert.equal(r.status, 403);
    } finally { await ctx.close(); }
  });

  test('medical data in the goal field is refused', async () => {
    const ctx = await H.setup();
    try {
      for (const goal of ['у ребёнка аллергия на молоко', 'нужен диагноз по анализу', 'даём лекарство от колик']) {
        const r = await H.req(ctx, 'POST', '/api/consultations', { body: { name: 'Test Buyer', email: 'b@example.invalid',
          slot_at: new Date(Date.now() + 3 * 864e5).toISOString(), goal, consent_no_medical: true } });
        assert.equal(r.json.error, 'medical_data_not_allowed', goal);
      }
    } finally { await ctx.close(); }
  });

  test('consent to not share medical data is required; past slots are refused', async () => {
    const ctx = await H.setup();
    try {
      const future = new Date(Date.now() + 3 * 864e5).toISOString();
      assert.equal((await H.req(ctx, 'POST', '/api/consultations', { body: { name: 'Test Buyer', email: 'b@example.invalid', slot_at: future, goal: 'питание' } })).json.error, 'consent_required');
      assert.equal((await H.req(ctx, 'POST', '/api/consultations', { body: { name: 'Test Buyer', email: 'b@example.invalid', slot_at: '2000-01-01T10:00:00Z', goal: 'питание', consent_no_medical: true } })).json.error, 'slot_in_past_or_too_soon');
    } finally { await ctx.close(); }
  });

  test('cancellation rules: free reschedule ≥24h; one free late reschedule; second late cancel goes to review', async () => {
    const ctx = await H.setup();
    try {
      const consult = async (hoursAhead) => (await H.req(ctx, 'POST', '/api/consultations', { body: {
        name: 'Test Buyer', email: 'b@example.invalid', slot_at: new Date(Date.now() + hoursAhead * 3600e3).toISOString(),
        goal: 'общие вопросы питания', consent_no_medical: true } })).json.reference;
      const cancel = (ref) => H.req(ctx, 'POST', '/api/withdrawals', { body: { type: 'consultation_cancel', consultation_reference: ref, email: 'b@example.invalid', confirm: true } });

      const early = await consult(72);
      assert.equal((await cancel(early)).json.status, 'rescheduled_free');

      const late = await consult(5);
      assert.equal((await cancel(late)).json.status, 'rescheduled_free_late');
      const second = await cancel(late);
      assert.equal(second.json.status, 'pending_review');
    } finally { await ctx.close(); }
  });
});

describe('admin panel API', () => {
  test('no token → 401; wrong token → 401; disabled without ADMIN_TOKEN → 503', async () => {
    const ctx = await H.setup();
    try {
      assert.equal((await H.req(ctx, 'GET', '/api/admin/orders')).status, 401);
      assert.equal((await H.req(ctx, 'GET', '/api/admin/orders', { headers: { Authorization: 'Bearer nope' } })).status, 401);
    } finally { await ctx.close(); }
    const off = await H.setup({ adminToken: null });
    try {
      assert.equal((await H.admin(off, 'GET', '/api/admin/orders')).status, 503);
    } finally { await off.close(); }
  });

  test('authorised admin lists orders and outbox without bodies (download links stay out of listings)', async () => {
    const ctx = await H.setup();
    try {
      const o = (await H.createOrder(ctx, [SON])).json;
      await H.payViaTestProvider(ctx, { json: o });
      const orders = await H.admin(ctx, 'GET', '/api/admin/orders');
      assert.equal(orders.status, 200);
      assert.equal(orders.json.orders[0].status, 'paid');
      const outbox = await H.admin(ctx, 'GET', '/api/admin/outbox');
      assert.equal(JSON.stringify(outbox.json).includes('/download/'), false);
    } finally { await ctx.close(); }
  });

  test('admin responses carry no-store and the security headers', async () => {
    const ctx = await H.setup();
    try {
      const r = await H.admin(ctx, 'GET', '/api/admin/orders');
      assert.equal(r.headers.get('cache-control'), 'no-store');
      assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
      assert.match(r.headers.get('content-security-policy'), /frame-ancestors 'none'/);
    } finally { await ctx.close(); }
  });
});

describe('retention and personal data', () => {
  test('old orders and requests are anonymized; invoices and totals are kept', async () => {
    const ctx = await H.setup();
    try {
      const o = (await H.createOrder(ctx, [SON])).json;
      await H.payViaTestProvider(ctx, { json: o });
      const { anonymizeOld } = require('../src/service');
      const old = Date.now() + 13 * 30 * 864e5; // run "now" 13 months ahead
      const counts = anonymizeOld(ctx.cfg, ctx.db, old);
      assert.equal(counts.orders >= 1, true);
      const row = ctx.db.prepare('SELECT email, name, total_cents, anonymized_at FROM orders WHERE order_number = ?').get(o.order_number);
      assert.equal(row.email, '[anonymized]');
      assert.equal(row.name, '[anonymized]');
      assert.equal(row.total_cents, 1000);
      assert.ok(row.anonymized_at);
      assert.equal(ctx.db.prepare('SELECT COUNT(*) n FROM invoices').get().n, 1);
    } finally { await ctx.close(); }
  });

  test('IP addresses are stored only as salted hashes', async () => {
    const ctx = await H.setup();
    try {
      const o = (await H.createOrder(ctx, [SON])).json;
      const row = ctx.db.prepare('SELECT ip_hash FROM orders WHERE order_number = ?').get(o.order_number);
      assert.match(row.ip_hash, /^[a-f0-9]{64}$/);
      assert.equal(row.ip_hash.includes('127.0.0.1'), false);
    } finally { await ctx.close(); }
  });
});

describe('end-to-end: select → order → test payment → webhook → PDF → customer email → admin panel', () => {
  test('full path works in test mode', async () => {
    const ctx = await H.setup();
    try {
      // 1. select product from catalog
      const cat = (await H.req(ctx, 'GET', '/api/catalog')).json;
      const pick = cat.products.find((p) => p.sku === 'GUIDE-PRIKORM');
      assert.ok(pick);
      // 2. checkout
      const order = await H.createOrder(ctx, [{ sku: pick.sku, qty: 1 }]);
      assert.equal(order.status, 201);
      assert.equal(order.json.payment.mode, 'test');
      // 3. test payment (provider → signed webhook)
      const pay = await H.payViaTestProvider(ctx, order, 'succeeded');
      assert.equal(pay.json.result, 'paid');
      // 4. customer notification with download link
      const token = H.downloadTokenFromOutbox(ctx, order.json.order_number);
      assert.ok(token, 'confirmation email contains download link');
      // 5. PDF delivered
      const dl = await H.req(ctx, 'GET', `/download/${token}`);
      assert.equal(dl.status, 200);
      assert.equal(dl.headers.get('content-type'), 'application/pdf');
      // 6. order visible in admin panel
      const adm = await H.admin(ctx, 'GET', '/api/admin/orders');
      const row = adm.json.orders.find((x) => x.order_number === order.json.order_number);
      assert.equal(row.status, 'paid');
      assert.match(row.invoice_status, /^(draft|final)$/);
      // 7. customer can check status with email (POST, not in URL)
      const st = await H.req(ctx, 'POST', '/api/orders/status', { body: { order_number: order.json.order_number, email: 'buyer@example.invalid' } });
      assert.equal(st.json.status, 'paid');
    } finally { await ctx.close(); }
  });
});
