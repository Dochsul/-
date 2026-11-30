// Paid-order paths through the owner's channel (bank transfer confirmed manually), replacing the archived Stripe tests:
// bundle delivery (one personal token per PDF), partial and full refunds that keep or revoke access. Run: npm test
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { loadConfig } from '../server/config.mjs';
import { createTransports } from '../server/outbox.mjs';
import { hashPassword } from '../server/admin.mjs';
import { applyRefund } from '../server/refunds.mjs';
import { loadBankDetails } from '../server/bank-transfer.mjs';

const PASSWORD = 'correct horse battery staple';
const ORIGIN = 'https://site.test';
const SKU1 = 'guide-one', SKU2 = 'guide-two', BUNDLE = 'bundle-two';
const PDF = Buffer.from('%PDF-1.4 fixture\n%%EOF');
const i18n = (t) => ({ ru: { title: t, summary: 's', topics: [] }, fr: { title: t, summary: 's', topics: [] }, en: { title: t, summary: 's', topics: [] } });
const catalog = [
  { sku: SKU1, prices: { EUR: 1900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU1], i18n: i18n('One') },
  { sku: SKU2, prices: { EUR: 1900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU2], i18n: i18n('Two') },
  { sku: BUNDLE, prices: { EUR: 1990, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU1, SKU2], i18n: i18n('Bundle') },
];
let server, base, db, dir, cookie;

before(async () => {
  const hash = await hashPassword(PASSWORD, { N: 1024 });
  dir = mkdtempSync(join(tmpdir(), 'paid-paths-'));
  mkdirSync(join(dir, 'private'), { recursive: true });
  writeFileSync(join(dir, 'private', `${SKU1}.pdf`), PDF);
  writeFileSync(join(dir, 'private', `${SKU2}.pdf`), PDF);
  const bank = join(dir, 'bank.json');
  writeFileSync(bank, JSON.stringify({ beneficiary: 'Test Holder', iban: 'DE89370400440532013000', bic: 'DEUTDEFF', bankName: 'Example Bank', bankAddress: 'Example street 1, Berlin' }));
  const config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, ADMIN_PASSWORD_HASH: hash, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: ORIGIN });
  Object.assign(config, { dataDir: dir, privateDir: join(dir, 'private'), catalog, fileSkus: [SKU1, SKU2], enabledCurrencies: ['EUR'],
    bankTransferEnabled: true, bankTransfer: loadBankDetails(bank), downloadMaxCount: 5, downloadValidityDays: 7 });
  db = openDb(':memory:');
  const app = createApp({ config, db, transports: createTransports({ dataDir: dir, telegram: {}, smtp: {} }) });
  server = createServer(app);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  globalThis.__cfg = config;
  const login = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN }, body: JSON.stringify({ password: PASSWORD }) });
  cookie = login.headers.get('set-cookie').split(';')[0];
});
after(() => { server.close(); db.close(); rmSync(dir, { recursive: true, force: true }); });

async function orderAndConfirm(sku) {
  const r = await fetch(`${base}/api/checkout`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN },
    body: JSON.stringify({ locale: 'en', email: 'buyer@example.com', currency: 'EUR', country: 'FR', items: [{ sku }], acceptTerms: true, acceptDigital: true, paymentMethod: 'bank_transfer' }) });
  const { orderId } = await r.json();
  const total = db.prepare('SELECT amount_cents, currency FROM orders WHERE id = ?').get(orderId);
  const c = await fetch(`${base}/api/admin/orders/${orderId}/confirm-transfer`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN, Cookie: cookie },
    body: JSON.stringify({ amount_cents: total.amount_cents, currency: total.currency, bank_reference: `REF-${orderId.slice(0, 8)}`, received_on: '2026-11-28' }) });
  assert.equal(c.status, 200);
  return orderId;
}

test('a bundle paid by bank transfer gives exactly one personal download link per PDF (three files, not three copies of one)', async () => {
  const orderId = await orderAndConfirm(BUNDLE);
  const rows = db.prepare('SELECT sku FROM downloads WHERE order_id = ? ORDER BY sku').all(orderId);
  assert.deepEqual(rows.map((x) => x.sku), [SKU1, SKU2].sort());
  const mails = db.prepare("SELECT body FROM outbox WHERE kind = 'order_delivery' AND related_id = ?").all(orderId);
  assert.equal(mails.length, 1);
  const links = mails[0].body.match(/\/api\/download\/[A-Za-z0-9_-]+/g) || [];
  assert.equal(links.length, 2, 'the buyer receives the links in one e-mail');
});

test('a partial refund keeps the download links; a full refund revokes every link of the order', async () => {
  const orderId = await orderAndConfirm(SKU1);
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  const partial = applyRefund(db, { order, providerName: 'manual', providerRefundId: `rf-p-${orderId}`, amountCents: 500, ownerEmail: 'owner@test.fr' });
  assert.equal(partial.full, false);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ? AND revoked = 0').get(orderId).n, 1);
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(orderId).status, 'partially_refunded');
  const full = applyRefund(db, { order, providerName: 'manual', providerRefundId: `rf-f-${orderId}`, amountCents: 1400, ownerEmail: 'owner@test.fr' });
  assert.equal(full.full, true);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ? AND revoked = 0').get(orderId).n, 0);
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(orderId).status, 'refunded');
});

test('a refund cannot exceed the amount paid, and the same refund reference is recorded once', async () => {
  const orderId = await orderAndConfirm(SKU2);
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  assert.throws(() => applyRefund(db, { order, providerName: 'manual', providerRefundId: `rf-x-${orderId}`, amountCents: 99999, ownerEmail: 'o@t.fr' }), /refund_exceeds_payment/);
  const once = applyRefund(db, { order, providerName: 'manual', providerRefundId: `rf-same-${orderId}`, amountCents: 100, ownerEmail: 'o@t.fr' });
  const again = applyRefund(db, { order, providerName: 'manual', providerRefundId: `rf-same-${orderId}`, amountCents: 100, ownerEmail: 'o@t.fr' });
  assert.equal(once.recorded, true);
  assert.equal(again.recorded, false);
});
