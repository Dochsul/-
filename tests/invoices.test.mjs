// Invoices for paid orders: draft while seller details are incomplete, gap-free numbers once they are complete. Run: npm test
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
import { loadBankDetails } from '../server/bank-transfer.mjs';
import { missingSellerFields } from '../server/invoices.mjs';

const PASSWORD = 'correct horse battery staple';
const ORIGIN = 'https://site.test';
const SKU = 'inv-guide';
const COMPLETE = { legalName: 'Test Holder (EI)', legalForm: 'Entrepreneur individuel', siren: '000000000', address: 'Test street 1, 00000 Testville', vatNumber: 'franchise en base de TVA (à confirmer)' };
let server, base, db, dir, cookie, config;

before(async () => {
  const hash = await hashPassword(PASSWORD, { N: 1024 });
  dir = mkdtempSync(join(tmpdir(), 'invoices-'));
  mkdirSync(join(dir, 'private'), { recursive: true });
  writeFileSync(join(dir, 'private', `${SKU}.pdf`), Buffer.from('%PDF-1.4 fixture\n%%EOF'));
  const bank = join(dir, 'bank.json');
  writeFileSync(bank, JSON.stringify({ beneficiary: 'Test Holder', iban: 'DE89370400440532013000', bic: 'DEUTDEFF', bankName: 'Example Bank', bankAddress: 'Example street 1, Berlin' }));
  config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, ADMIN_PASSWORD_HASH: hash, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: ORIGIN });
  Object.assign(config, { dataDir: dir, privateDir: join(dir, 'private'), enabledCurrencies: ['EUR'], seller: {},
    catalog: [{ sku: SKU, prices: { EUR: 1900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU],
      i18n: { ru: { title: 'Inv', summary: 's', topics: [] }, fr: { title: 'Inv', summary: 's', topics: [] }, en: { title: 'Inv', summary: 's', topics: [] } } }],
    fileSkus: [SKU], bankTransferEnabled: true, bankTransfer: loadBankDetails(bank), downloadMaxCount: 5, downloadValidityDays: 7 });
  db = openDb(':memory:');
  const app = createApp({ config, db, transports: createTransports({ dataDir: dir, telegram: {}, smtp: {} }) });
  server = createServer(app);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const login = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN }, body: JSON.stringify({ password: PASSWORD }) });
  cookie = login.headers.get('set-cookie').split(';')[0];
});
after(() => { server.close(); db.close(); rmSync(dir, { recursive: true, force: true }); });

async function paidOrder() {
  const r = await fetch(`${base}/api/checkout`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN },
    body: JSON.stringify({ locale: 'en', email: 'buyer@example.com', currency: 'EUR', country: 'FR', items: [{ sku: SKU }], acceptTerms: true, acceptDigital: true, paymentMethod: 'bank_transfer' }) });
  const { orderId } = await r.json();
  const o = db.prepare('SELECT amount_cents, currency FROM orders WHERE id = ?').get(orderId);
  const c = await fetch(`${base}/api/admin/orders/${orderId}/confirm-transfer`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN, Cookie: cookie },
    body: JSON.stringify({ amount_cents: o.amount_cents, currency: o.currency, bank_reference: `INV-${orderId.slice(0, 10)}`, received_on: '2026-11-28' }) });
  assert.equal(c.status, 200);
  return orderId;
}

test('with incomplete seller details the invoice is a DRAFT with no number and says what is missing', async () => {
  const id = await paidOrder();
  const inv = db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(id);
  assert.equal(inv.status, 'draft');
  assert.equal(inv.number, null);
  assert.match(inv.html, /BROUILLON/);
  assert.match(inv.html, /À COMPLÉTER/);
  assert.ok(JSON.parse(inv.missing).includes('address'));
});

test('finalising drafts is refused while the seller details are incomplete (409)', async () => {
  const r = await fetch(`${base}/api/admin/invoices/finalize`, { method: 'POST', headers: { Origin: ORIGIN, Cookie: cookie } });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'seller_details_incomplete');
});

test('once the details are complete, drafts become final with gap-free sequential numbers, and new orders are final at once', async () => {
  config.seller = { ...COMPLETE };
  const r = await fetch(`${base}/api/admin/invoices/finalize`, { method: 'POST', headers: { Origin: ORIGIN, Cookie: cookie } });
  assert.equal(r.status, 200);
  const drafts = db.prepare('SELECT number, status FROM invoices ORDER BY issued_at').all();
  assert.ok(drafts.every((d) => d.status === 'final'));
  const first = drafts[0].number;
  assert.match(first, /^AE-\d{4}-000001$/);
  const second = await paidOrder();
  const row = db.prepare('SELECT number, status, html FROM invoices WHERE order_id = ?').get(second);
  assert.equal(row.status, 'final');
  assert.match(row.number, /^AE-\d{4}-00000[23]$/);
  assert.doesNotMatch(row.html, /BROUILLON/);
  const nums = db.prepare('SELECT number FROM invoices ORDER BY number').all().map((x) => x.number);
  assert.equal(new Set(nums).size, nums.length, 'no duplicate numbers');
});

test('invoice details are readable only with an admin session', async () => {
  const id = db.prepare('SELECT order_id FROM invoices LIMIT 1').get().order_id;
  assert.equal((await fetch(`${base}/api/admin/invoices/${id}`)).status, 401);
  const ok = await fetch(`${base}/api/admin/invoices/${id}`, { headers: { Cookie: cookie } });
  assert.equal(ok.status, 200);
  assert.equal((await ok.json()).status, 'final');
});

test('missing-field list is exact: a complete record has none', () => {
  assert.deepEqual(missingSellerFields({ ...COMPLETE }), []);
  assert.deepEqual(missingSellerFields({}).map((m) => m.key).sort(), ['address', 'legalForm', 'legalName', 'siren', 'vatNumber']);
});
