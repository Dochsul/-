// Full commercial cycle in test mode: order -> bank transfer -> owner confirmation -> invoice -> e-mail via the Gmail
// transport (fake API, no network) -> protected PDF download -> refund that revokes the link. Run: npm test
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, mkdirSync, writeFileSync, copyFileSync, existsSync, rmSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { loadConfig } from '../server/config.mjs';
import { createTransports, processOutbox } from '../server/outbox.mjs';
import { hashPassword } from '../server/admin.mjs';
import { loadBankDetails } from '../server/bank-transfer.mjs';
import { applyRefund } from '../server/refunds.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const REAL = join(root, 'private', 'products', 'child-sleep-guide-0-18.pdf');
const EXPECTED = 'a5971e6fcb3416ae9be24f9adb8b9868bf76bf6948b8389bb416b6308fcda486';
const PASSWORD = 'correct horse battery staple';
const decodedMail = () => sentMail.map((raw) => Buffer.from(raw.split('\r\n\r\n')[1].replace(/\r\n/g, ''), 'base64').toString('utf8')).join('\n');
const ORIGIN = 'https://site.test';
const SKU = 'child-sleep-guide-0-18';
let server, base, db, dir, cookie, config, sentMail = [], pdfBytes, orderId;

before(async () => {
  const hash = await hashPassword(PASSWORD, { N: 1024 });
  dir = mkdtempSync(join(tmpdir(), 'bank-cycle-'));
  mkdirSync(join(dir, 'private'), { recursive: true });
  // Use the owner's original file when it is present locally (a copy in a temp folder); otherwise a fixture.
  if (existsSync(REAL)) copyFileSync(REAL, join(dir, 'private', `${SKU}.pdf`));
  else writeFileSync(join(dir, 'private', `${SKU}.pdf`), Buffer.from('%PDF-1.4 fixture\n%%EOF'));
  const bank = join(dir, 'bank.json');
  writeFileSync(bank, JSON.stringify({ beneficiary: 'Test Holder', iban: 'DE89370400440532013000', bic: 'DEUTDEFF', bankName: 'Example Bank', bankAddress: 'Example street 1, Berlin' }));
  config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, ADMIN_PASSWORD_HASH: hash, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: ORIGIN });
  Object.assign(config, {
    dataDir: dir, privateDir: join(dir, 'private'), enabledCurrencies: ['EUR'], seller: {},
    catalog: [{ sku: SKU, prices: { EUR: 1900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU],
      i18n: { ru: { title: 'Сон', summary: 's', topics: [] }, fr: { title: 'Sommeil', summary: 's', topics: [] }, en: { title: 'Sleep', summary: 's', topics: [] } } }],
    fileSkus: [SKU], bankTransferEnabled: true, bankTransfer: loadBankDetails(bank), downloadMaxCount: 5, downloadValidityDays: 7,
    ownerChannel: 'file', clientChannel: 'gmail', ownerEmail: 'owner@example.test',
    gmail: { clientId: 'cid', clientSecret: 'sec', refreshToken: 'rt', from: 'owner@example.test' },
  });
  db = openDb(':memory:');
  // Fake Gmail API: accepts the token refresh and records every message it is asked to send.
  const fetchImpl = async (url, init) => {
    if (String(url).startsWith('https://oauth2.googleapis.com/token')) return new Response(JSON.stringify({ access_token: 'at' }), { status: 200 });
    if (String(url).startsWith('https://gmail.googleapis.com/')) {
      const raw = Buffer.from(JSON.parse(init.body).raw, 'base64url').toString('utf8');
      sentMail.push(raw);
      return new Response(JSON.stringify({ id: `m${sentMail.length}` }), { status: 200 });
    }
    throw new Error('unexpected ' + url);
  };
  const transports = createTransports({ dataDir: dir, telegram: {}, smtp: {}, gmail: config.gmail, fetchImpl });
  config.transports = transports;
  const app = createApp({ config, db, transports });
  server = createServer(app);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const login = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN }, body: JSON.stringify({ password: PASSWORD }) });
  cookie = login.headers.get('set-cookie').split(';')[0];
});
after(() => { server.close(); db.close(); rmSync(dir, { recursive: true, force: true }); });

test('1. order: the buyer chooses bank transfer and gets the instructions; nothing is paid yet', async () => {
  const r = await fetch(`${base}/api/checkout`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN },
    body: JSON.stringify({ locale: 'ru', email: 'buyer@example.com', currency: 'EUR', country: 'FR', items: [{ sku: SKU }], acceptTerms: true, acceptDigital: true, paymentMethod: 'bank_transfer' }) });
  assert.equal(r.status, 201);
  const body = await r.json();
  orderId = body.orderId;
  assert.equal(body.transfer.iban, 'DE89370400440532013000');
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(orderId).status, 'awaiting_transfer');
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ?').get(orderId).n, 0, 'no links before confirmation');
});

test('2. owner confirmation: amount, currency and bank reference are checked; the order becomes paid', async () => {
  const bad = await fetch(`${base}/api/admin/orders/${orderId}/confirm-transfer`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN, Cookie: cookie },
    body: JSON.stringify({ amount_cents: 1800, currency: 'EUR', bank_reference: 'CYCLE-REF-1', received_on: '2026-11-28' }) });
  assert.equal(bad.status, 409);
  const ok = await fetch(`${base}/api/admin/orders/${orderId}/confirm-transfer`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN, Cookie: cookie },
    body: JSON.stringify({ amount_cents: 1900, currency: 'EUR', bank_reference: 'CYCLE-REF-1', received_on: '2026-11-28' }) });
  assert.equal(ok.status, 200);
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(orderId).status, 'paid');
});

test('3. invoice: created with the order; a draft while the seller address is missing (nothing invented)', () => {
  const inv = db.prepare('SELECT status, number FROM invoices WHERE order_id = ?').get(orderId);
  assert.equal(inv.status, 'draft');
  assert.equal(inv.number, null);
});

test('4. e-mail: the delivery message goes through the Gmail transport and carries the protected link', async () => {
  await processOutbox(db, config.transports, config, { limit: 50 });
  const delivery = db.prepare("SELECT status, last_error FROM outbox WHERE kind = 'order_delivery' AND related_id = ?").get(orderId);
  assert.equal(delivery.status, 'sent', `delivery status ${delivery.status} ${delivery.last_error || ''}`);
  const mail = sentMail.map((raw) => Buffer.from(raw.split('\r\n\r\n')[1].replace(/\r\n/g, ''), 'base64').toString('utf8')).join('\n');
  assert.match(mail, /\/api\/download\//);
});

test('5. protected delivery: the link returns the PDF; the file is the owner original when it is present', async () => {
  const linkMatch = sentMail.map((raw) => Buffer.from(raw.split('\r\n\r\n')[1].replace(/\r\n/g, ''), 'base64').toString('utf8')).join('\n').match(/\/api\/download\/([A-Za-z0-9_-]+)/);
  assert.ok(linkMatch);
  const r = await fetch(base + linkMatch[0]);
  assert.equal(r.status, 200);
  assert.equal(r.headers.get('content-type'), 'application/pdf');
  pdfBytes = Buffer.from(await r.arrayBuffer());
  assert.equal(pdfBytes.subarray(0, 5).toString(), '%PDF-');
  if (existsSync(REAL)) assert.equal(createHash('sha256').update(pdfBytes).digest('hex'), EXPECTED);
  // The buyer can download again only up to the limit; nothing else is served to anonymous requests.
  assert.equal((await fetch(base + '/api/download/not-a-token')).status, 404);
});

test('6. refund: a full refund revokes the link and the order is recorded as refunded', async () => {
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  const r = applyRefund(db, { order, providerName: 'bank_transfer', providerRefundId: `refund-${orderId}`, amountCents: 1900, ownerEmail: 'owner@example.test' });
  assert.equal(r.full, true);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ? AND revoked = 0').get(orderId).n, 0);
  const link = decodedMail().match(/\/api\/download\/([A-Za-z0-9_-]+)/)[0];
  assert.equal((await fetch(base + link)).status, 404, 'a revoked link is not served');
});

test('7. admin panel shows the paid order and the invoice draft (session required)', async () => {
  assert.equal((await fetch(`${base}/api/admin/orders`)).status, 401);
  const r = await fetch(`${base}/api/admin/orders`, { headers: { Cookie: cookie } });
  assert.equal(r.status, 200);
  const list = (await r.json()).orders;
  assert.ok(list.length >= 1);
  assert.ok(list.some((o) => o.status === 'refunded'), 'the refunded order is visible to the owner');
});
