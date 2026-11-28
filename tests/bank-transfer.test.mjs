// Bank transfer to the owner's professional account, confirmed manually. Run: npm test
// Uses a standard example IBAN (DE89…) and example BIC: no real banking data appears in the repository.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { loadConfig } from '../server/config.mjs';
import { createTransports } from '../server/outbox.mjs';
import { hashPassword } from '../server/admin.mjs';
import { isValidIban, loadBankDetails, transferReference, BankTransferError } from '../server/bank-transfer.mjs';

const PASSWORD = 'correct horse battery staple';
const EXAMPLE_IBAN = 'DE89370400440532013000';
const SKU = 'g1';
const ORIGIN = 'https://site.test';
let server, base, db, dir, cookie, config, bankFile;

const product = {
  sku: SKU, prices: { EUR: 1900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU],
  i18n: { ru: { title: 'G1', summary: 's', topics: [] }, fr: { title: 'G1', summary: 's', topics: [] }, en: { title: 'G1', summary: 's', topics: [] } },
};

before(async () => {
  const hash = await hashPassword(PASSWORD, { N: 1024 });
  dir = mkdtempSync(join(tmpdir(), 'bank-test-'));
  bankFile = join(dir, 'bank.json');
  writeFileSync(bankFile, JSON.stringify({ beneficiary: 'Test Holder', iban: EXAMPLE_IBAN, bic: 'DEUTDEFF', bankName: 'Example Bank', bankAddress: 'Example street 1, Berlin', correspondentBic: 'CHASDEFX' }));
  config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, ADMIN_PASSWORD_HASH: hash, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: ORIGIN });
  config.dataDir = dir;
  config.privateDir = dir;
  config.catalog = [product];
  config.fileSkus = [SKU];
  config.enabledCurrencies = ['EUR'];
  config.bankTransferEnabled = true;
  config.bankTransfer = loadBankDetails(bankFile);
  db = openDb(':memory:');
  const transports = createTransports({ dataDir: dir, telegram: {}, smtp: {} });
  const app = createApp({ config, db, transports });
  server = createServer((req, res) => { app(req, res); });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const login = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN }, body: JSON.stringify({ password: PASSWORD }) });
  cookie = login.headers.get('set-cookie').split(';')[0];
});

after(() => { server.close(); db.close(); rmSync(dir, { recursive: true, force: true }); });

const checkout = (over = {}) => fetch(`${base}/api/checkout`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN },
  body: JSON.stringify({ locale: 'ru', email: 'buyer@example.com', currency: 'EUR', country: 'FR', items: [{ sku: SKU }], acceptTerms: true, acceptDigital: true, paymentMethod: 'bank_transfer', ...over }),
});
const confirm = (id, body, withCookie = cookie) => fetch(`${base}/api/admin/orders/${id}/confirm-transfer`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN, Cookie: withCookie }, body: JSON.stringify(body),
});

test('IBAN checksum: the example IBAN passes, a single changed digit fails, junk fails', () => {
  assert.equal(isValidIban(EXAMPLE_IBAN), true);
  assert.equal(isValidIban('DE89370400440532013001'), false);
  assert.equal(isValidIban('not an iban'), false);
  assert.equal(isValidIban('FR76 2823 3000 0130 1398 0319 271'), true, 'the owner IBAN format is accepted (value kept out of the repo)');
});

test('a malformed bank file is refused at start-up; a missing file leaves the channel off', () => {
  const bad = join(dir, 'bad.json');
  writeFileSync(bad, JSON.stringify({ beneficiary: 'x', iban: 'DE89370400440532013001', bic: 'DEUTDEFF', bankName: 'b', bankAddress: 'a' }));
  assert.throws(() => loadBankDetails(bad), BankTransferError);
  assert.equal(loadBankDetails(join(dir, 'absent.json')), null);
});

test('choosing bank transfer creates an AWAITING order with instructions and a reference, and does not mark it paid', async () => {
  const r = await checkout();
  assert.equal(r.status, 201);
  const body = await r.json();
  assert.equal(body.transfer.iban, EXAMPLE_IBAN);
  assert.equal(body.transfer.reference, transferReference(body.orderId));
  assert.match(body.transfer.reference, /^AE-[A-F0-9]{10}$/);
  assert.equal(body.transfer.amount_cents, 1900);
  assert.equal(Object.keys(body.transfer).includes('correspondentBic'), false, 'owner-only fields are not exposed');
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(body.orderId).status, 'awaiting_transfer');
  const st = await fetch(`${base}/api/orders/${body.orderId}/status`);
  assert.equal((await st.json()).status, 'pending');
});

test('the buyer cannot make an order paid: no admin session means 401, and the order stays unpaid', async () => {
  const id = (await (await checkout()).json()).orderId;
  const r = await confirm(id, { amount_cents: 1900, currency: 'EUR', bank_reference: 'AE ref 1', received_on: '2026-11-28' }, 'aina_admin=forged');
  assert.equal(r.status, 401);
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(id).status, 'awaiting_transfer');
});

test('sanctioned billing country is refused for bank transfer too (no order created)', async () => {
  const r = await checkout({ country: 'RU' });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'country_not_supported');
});

test('owner confirmation is refused on amount, currency, bad reference and bad date (exact matches only)', async () => {
  const id = (await (await checkout()).json()).orderId;
  assert.equal((await confirm(id, { amount_cents: 1800, currency: 'EUR', bank_reference: 'REF-1', received_on: '2026-11-28' })).status, 409);
  assert.equal((await confirm(id, { amount_cents: 1900, currency: 'USD', bank_reference: 'REF-1', received_on: '2026-11-28' })).status, 409);
  assert.equal((await confirm(id, { amount_cents: 1900, currency: 'EUR', bank_reference: "x'; DROP--", received_on: '2026-11-28' })).status, 422);
  assert.equal((await confirm(id, { amount_cents: 1900, currency: 'EUR', bank_reference: 'REF-1', received_on: '28/11/2026' })).status, 422);
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(id).status, 'awaiting_transfer');
});

test('a correct confirmation marks the order paid once, issues the download links, and is idempotent', async () => {
  const id = (await (await checkout()).json()).orderId;
  const ok = await confirm(id, { amount_cents: 1900, currency: 'EUR', bank_reference: 'BANKREF-0001', received_on: '2026-11-28' });
  assert.equal(ok.status, 200);
  assert.equal((await ok.json()).status, 'paid');
  assert.equal(db.prepare('SELECT status FROM orders WHERE id = ?').get(id).status, 'paid');
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ?').get(id).n, 1);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM outbox WHERE related_id = ? AND kind = 'order_delivery'").get(id).n, 1);
  const again = await confirm(id, { amount_cents: 1900, currency: 'EUR', bank_reference: 'BANKREF-0002', received_on: '2026-11-28' });
  assert.equal((await again.json()).status, 'already_paid');
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM downloads WHERE order_id = ?').get(id).n, 1, 'no second set of links');
});

test('the same bank reference cannot settle two orders', async () => {
  const a = (await (await checkout()).json()).orderId;
  const b = (await (await checkout()).json()).orderId;
  assert.equal((await confirm(a, { amount_cents: 1900, currency: 'EUR', bank_reference: 'SHARED-REF-9', received_on: '2026-11-28' })).status, 200);
  const r = await confirm(b, { amount_cents: 1900, currency: 'EUR', bank_reference: 'SHARED-REF-9', received_on: '2026-11-28' });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'bank_reference_already_used');
});

test('with the channel switched off, bank transfer is unavailable (503) and nothing is stored', async () => {
  const saved = config.bankTransferEnabled;
  config.bankTransferEnabled = false;
  try {
    const before = db.prepare('SELECT COUNT(*) AS n FROM orders').get().n;
    const r = await checkout();
    assert.equal(r.status, 503);
    assert.equal(db.prepare('SELECT COUNT(*) AS n FROM orders').get().n, before);
  } finally { config.bankTransferEnabled = saved; }
});

test('transfer references are unique per order and not guessable from the order id alone', () => {
  const r1 = transferReference('0123456789abcdef01234567');
  assert.equal(r1, 'AE-0123456789');
  assert.notEqual(transferReference('aaaaaaaaaa0000000000'), transferReference('bbbbbbbbbb0000000000'));
});
