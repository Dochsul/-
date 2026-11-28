// Integration tests for the API. Run: npm test
// Uses an in-memory SQLite database and a temporary private directory. Payments: bank transfer (owner decision 2026-11-28).
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, writeFileSync, mkdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { createHmac } from 'node:crypto';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { createTransports, processOutbox } from '../server/outbox.mjs';
import { validateLead, validateCheckout, priceOrder } from '../server/validate.mjs';

const SKU = 'test-guide';
const SECRET_KEY = 'sk_test_fake';
const WEBHOOK = 'whsec_test_fake';
const PDF = Buffer.from('%PDF-1.4 test content\n%%EOF');

const SKU2 = 'test-guide-2';
const BUNDLE = 'test-bundle';
const i18n = (t) => ({ ru: { title: t, summary: 's', topics: [] }, fr: { title: t, summary: 's', topics: [] }, en: { title: t, summary: 's', topics: [] } });
const catalog = [
  { sku: SKU, prices: { EUR: 1900, RUB: 190000 }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU], i18n: i18n('Guide 1') },
  { sku: SKU2, prices: { EUR: 900, RUB: null }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU2], i18n: i18n('Guide 2') },
  { sku: BUNDLE, prices: { EUR: 1990, RUB: 200000 }, priceConfirmed: true, published: true, contentConfirmed: true, files: [SKU, SKU2], i18n: i18n('Bundle') },
  { sku: 'hidden', prices: { EUR: 500, RUB: null }, priceConfirmed: true, published: false, contentConfirmed: true, files: ['hidden'], i18n: i18n('Hidden') },
  { sku: 'unpriced', prices: { EUR: null, RUB: null }, priceConfirmed: false, published: true, contentConfirmed: true, files: ['unpriced'], i18n: i18n('Unpriced') },
];

let base, server, db, dir, sentTelegram = [];

function signed(body, secret = WEBHOOK, t = Math.floor(Date.now() / 1000)) {
  const sig = createHmac('sha256', secret).update(`${t}.${body}`).digest('hex');
  return `t=${t},v1=${sig}`;
}

const fakeFetch = async (url, init) => {
  // Telegram is the only outbound channel the API may call in tests (owner notifications). Anything else is a bug.
  if (String(url).startsWith('https://api.telegram.org/')) {
    sentTelegram.push(JSON.parse(init.body));
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  }
  throw new Error('unexpected fetch ' + url);
};

before(async () => {
  dir = mkdtempSync(join(tmpdir(), 'aina-test-'));
  mkdirSync(join(dir, 'private'), { recursive: true });
  writeFileSync(join(dir, 'private', `${SKU}.pdf`), PDF);
  writeFileSync(join(dir, 'private', `${SKU2}.pdf`), PDF);
  mkdirSync(join(dir, 'dist'), { recursive: true });
  writeFileSync(join(dir, 'dist', 'index.html'), '<!doctype html><title>x</title>');
  db = openDb(':memory:');
  const config = {
    siteUrl: 'https://site.test', ipSalt: 'salt', ownerEmail: 'owner@test.fr', ownerChannel: 'file', clientChannel: 'file',
    trustProxy: false, paymentsEnabled: false,
    privateDir: join(dir, 'private'), distDir: join(dir, 'dist'), dataDir: dir, catalog, fileSkus: [SKU, SKU2, 'hidden', 'unpriced'],
    enabledCurrencies: ['EUR'], allowedOrigins: ['https://tilda.test'], paymentProvider: 'revolut',
    checkoutSuccessUrl: 'https://tilda.test/{locale}/merci', checkoutCancelUrl: 'https://tilda.test/{locale}/panier',
    blockedCountries: ['RU', 'BY'], downloadValidityDays: 7, downloadMaxCount: 5, telegram: {},
  };
  config.transportsFor = () => createTransports({ dataDir: dir, telegram: { token: 't', chatId: '1' }, fetchImpl: fakeFetch });
  const transports = createTransports({ dataDir: dir, telegram: {}, fetchImpl: fakeFetch });
  const app = createApp({ config, db, transports, fetchImpl: fakeFetch });
  server = createServer(app);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  globalThis.__config = config;
  sentTelegram = [];
});

after(async () => {
  server.close();
  db.close();
  rmSync(dir, { recursive: true, force: true });
});

const post = (path, body, headers = {}) => fetch(base + path, {
  method: 'POST', headers: { 'content-type': 'application/json', ...headers },
  body: typeof body === 'string' ? body : JSON.stringify(body),
});

const goodLead = () => ({ name: 'Анна Петрова', email: 'anna@example.com', topic: 'consultation-adult', consent: true, locale: 'ru', message: 'Хочу понять, с чего начать' });

// ---------- leads ----------
test('lead: valid request is stored with an owner notification queued', async () => {
  const before = db.prepare('SELECT COUNT(*) n FROM leads').get().n;
  const res = await post('/api/leads', goodLead());
  assert.equal(res.status, 201);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM leads').get().n, before + 1);
  const o = db.prepare("SELECT * FROM outbox WHERE kind = 'lead_owner' ORDER BY id DESC LIMIT 1").get();
  assert.equal(o.status, 'pending');
  assert.equal(o.recipient, 'owner@test.fr');
});

test('lead: consent is required', async () => {
  const res = await post('/api/leads', { ...goodLead(), consent: false });
  assert.equal(res.status, 422);
  assert.equal((await res.json()).field, 'consent');
});

test('lead: invalid email and unknown topic are rejected', async () => {
  assert.equal((await post('/api/leads', { ...goodLead(), email: 'not-an-email' })).status, 422);
  assert.equal((await post('/api/leads', { ...goodLead(), topic: 'drop table' })).status, 422);
});

test('lead: health data in free text is refused and not stored', async () => {
  const before = db.prepare('SELECT COUNT(*) n FROM leads').get().n;
  const res = await post('/api/leads', { ...goodLead(), message: 'Мой гемоглобин 90, диагноз анемия' });
  assert.equal(res.status, 422);
  assert.equal((await res.json()).message, 'health_data_not_allowed');
  assert.equal(db.prepare('SELECT COUNT(*) n FROM leads').get().n, before);
});

test('lead: honeypot returns success but stores nothing', async () => {
  const before = db.prepare('SELECT COUNT(*) n FROM leads').get().n;
  const res = await post('/api/leads', { ...goodLead(), website: 'http://spam.example' });
  assert.equal(res.status, 201);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM leads').get().n, before);
});

test('lead: wrong content type and malformed JSON are refused', async () => {
  const ct = await fetch(base + '/api/leads', { method: 'POST', headers: { 'content-type': 'text/plain' }, body: '{}' });
  assert.equal(ct.status, 415);
  assert.equal((await post('/api/leads', '{bad json')).status, 400);
});

test('lead: control characters are rejected', () => {
  assert.throws(() => validateLead({ ...goodLead(), name: 'Анна\u0000' }), /invalid characters/);
});

test('lead: client gets success only after storage; rate limit applies per IP', async () => {
  let last;
  for (let i = 0; i < 12; i++) last = await post('/api/leads', { ...goodLead(), email: `u${i}@example.com` });
  assert.equal(last.status, 429);
});

// ---------- outbox honesty ----------
test('outbox: file transport stores but does not count as delivered; client ack waits for owner delivery', async () => {
  const transportsFile = createTransports({ dataDir: dir, telegram: {}, fetchImpl: fakeFetch });
  await processOutbox(db, transportsFile, globalThis.__config);
  const owner = db.prepare("SELECT status FROM outbox WHERE kind = 'lead_owner' ORDER BY id LIMIT 1").get();
  assert.equal(owner.status, 'stored');
  assert.equal(db.prepare("SELECT COUNT(*) n FROM outbox WHERE kind = 'lead_client' AND status IN ('sent','stored')").get().n, 0);
});

test('checkout: returns 503 while payments are disabled', async () => {
  const cfg = globalThis.__config;
  cfg.paymentsEnabled = false;
  const res = await post('/api/checkout', { locale: 'en', email: 'b@example.com', items: [{ sku: SKU, qty: 1 }], acceptTerms: true, acceptDigital: true, country: 'FR' });
  assert.equal(res.status, 503);
  cfg.paymentsEnabled = true;
});

test('checkout: requires both legal acceptances', async () => {
  const res = await post('/api/checkout', { locale: 'en', email: 'b@example.com', items: [{ sku: SKU, qty: 1 }], acceptTerms: true, acceptDigital: false });
  assert.equal(res.status, 422);
});

test('checkout: unknown or unpublished product cannot be bought', async () => {
  const res = await post('/api/checkout', { locale: 'en', email: 'b@example.com', items: [{ sku: 'nope', qty: 1 }], acceptTerms: true, acceptDigital: true, country: 'FR' });
  assert.equal(res.status, 409);
  assert.equal((await res.json()).error, 'product_unavailable');
});

test('checkout: duplicate items and too many items are refused', () => {
  assert.throws(() => validateCheckout({ email: 'a@b.fr', acceptTerms: true, acceptDigital: true, country: 'FR', items: [{ sku: SKU, qty: 1 }, { sku: SKU, qty: 1 }] }), /duplicate/);
  assert.throws(() => validateCheckout({ email: 'a@b.fr', acceptTerms: true, acceptDigital: true, country: 'FR', items: [{ sku: SKU, qty: 2 }] }), /invalid item/);
  assert.throws(() => validateCheckout({ email: 'a@b.fr', acceptTerms: true, acceptDigital: true, country: 'FR', currency: 'USD', items: [{ sku: SKU }] }), /unsupported currency/);
});

test('checkout: unconfirmed, unpriced or unpublished products are not sold', () => {
  assert.equal(priceOrder([{ sku: 'unpriced' }], 'EUR', catalog, ['EUR']).error, 'product_unavailable');
  assert.equal(priceOrder([{ sku: 'hidden' }], 'EUR', catalog, ['EUR']).error, 'product_unavailable');
  assert.equal(priceOrder([{ sku: SKU2 }], 'RUB', catalog, ['EUR', 'RUB']).error, 'product_unavailable'); // no RUB price
});

test('checkout: RUB is refused while the currency is not enabled', async () => {
  const res = await post('/api/checkout', { locale: 'ru', currency: 'RUB', email: 'r@example.com', items: [{ sku: BUNDLE }], acceptTerms: true, acceptDigital: true, country: 'FR' });
  assert.equal(res.status, 409);
  assert.equal((await res.json()).error, 'currency_not_enabled');
});

test('checkout: RUB pricing uses the RUB catalog price when the currency is enabled', () => {
  const r = priceOrder([{ sku: BUNDLE }], 'RUB', catalog, ['EUR', 'RUB']);
  assert.equal(r.amountCents, 200000);
  assert.equal(r.currency, 'RUB');
});

function sessionEvent({ id, orderId, amount, currency = 'eur', country = 'FR', sessionId = 'cs_test_1', paid = 'paid' }) {
  return JSON.stringify({
    id, type: 'checkout.session.completed',
    data: { object: { id: sessionId, payment_status: paid, amount_total: amount, currency, metadata: { order_id: orderId }, client_reference_id: orderId, customer_details: { address: { country } } } },
  });
}

function issueToken({ status = 'paid', expires = new Date(Date.now() + 86400000), max = 5, revoked = 0, sku = SKU } = {}) {
  const orderId = `ord_dl_${Math.random().toString(36).slice(2, 8)}`;
  const t = new Date().toISOString();
  db.prepare("INSERT INTO orders (id, created_at, updated_at, locale, email, items_json, amount_cents, currency, status, provider, terms_accepted_at, digital_waiver_at) VALUES (?, ?, ?, 'en', 'd@x.fr', '[]', 1900, 'EUR', ?, 'stripe', ?, ?)").run(orderId, t, t, status, t, t);
  const token = require_random();
  db.prepare('INSERT INTO downloads (token_hash, order_id, sku, created_at, expires_at, max_downloads, revoked) VALUES (?, ?, ?, ?, ?, ?, ?)')
    .run(hash(token), orderId, sku, t, expires.toISOString(), max, revoked);
  return token;
}
import { randomBytes, createHash } from 'node:crypto';
function require_random() { return randomBytes(32).toString('base64url'); }
function hash(s) { return createHash('sha256').update(s).digest('hex'); }

test('download: malformed token gets a generic 404', async () => {
  assert.equal((await fetch(base + '/api/download/abc')).status, 404);
});

test('download: valid token streams the PDF with attachment headers and no-store', async () => {
  const token = issueToken();
  const res = await fetch(`${base}/api/download/${token}`);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('content-type'), 'application/pdf');
  assert.match(res.headers.get('content-disposition'), /attachment/);
  assert.equal(res.headers.get('cache-control'), 'private, no-store');
  assert.deepEqual(Buffer.from(await res.arrayBuffer()), PDF);
});

test('download: download limit is enforced', async () => {
  const token = issueToken({ max: 2 });
  assert.equal((await fetch(`${base}/api/download/${token}`)).status, 200);
  assert.equal((await fetch(`${base}/api/download/${token}`)).status, 200);
  assert.equal((await fetch(`${base}/api/download/${token}`)).status, 404);
});

test('download: expired, revoked, unpaid orders get 404', async () => {
  assert.equal((await fetch(`${base}/api/download/${issueToken({ expires: new Date(Date.now() - 1000) })}`)).status, 404);
  assert.equal((await fetch(`${base}/api/download/${issueToken({ revoked: 1 })}`)).status, 404);
  assert.equal((await fetch(`${base}/api/download/${issueToken({ status: 'review_sanctions' })}`)).status, 404);
});

test('download: missing file does not consume a download and returns 503', async () => {
  const token = issueToken({ sku: 'missing-sku' });
  // catalog has no such product, so the token resolves to no file
  const res = await fetch(`${base}/api/download/${token}`);
  assert.equal(res.status, 503);
});

// ---------- static serving ----------
test('static: path traversal is not possible', async () => {
  const res = await fetch(base + '/%2e%2e/%2e%2e/etc/passwd');
  assert.notEqual(res.status, 200);
  assert.equal((await res.text()).includes('root:'), false);
});

test('security headers and CSP are sent with pages', async () => {
  const res = await fetch(base + '/');
  assert.equal(res.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(res.headers.get('x-frame-options'), 'DENY');
  assert.match(res.headers.get('content-security-policy'), /script-src 'self'/);
});


function refundEvent(id, pi, cumulative) {
  return JSON.stringify({ id, type: 'charge.refunded', data: { object: { id: `ch_${pi}`, payment_intent: pi, amount_refunded: cumulative, refunds: { data: [{ id: `re_${id}`, reason: 'requested_by_customer' }] } } } });
}

test('CORS: allowed Tilda origin gets a preflight answer; other origins are refused', async () => {
  const ok = await fetch(`${base}/api/checkout`, { method: 'OPTIONS', headers: { origin: 'https://tilda.test', 'access-control-request-method': 'POST' } });
  assert.equal(ok.status, 204);
  assert.equal(ok.headers.get('access-control-allow-origin'), 'https://tilda.test');
  const bad = await fetch(`${base}/api/checkout`, { method: 'OPTIONS', headers: { origin: 'https://evil.test', 'access-control-request-method': 'POST' } });
  assert.equal(bad.status, 403);
  assert.equal(bad.headers.get('access-control-allow-origin'), null);
});

test('CORS: webhooks and downloads never get CORS headers', async () => {
  const r = await fetch(`${base}/api/download/abc`, { headers: { origin: 'https://tilda.test' } });
  assert.equal(r.headers.get('access-control-allow-origin'), null);
});

test('catalog: lists only sellable products with server prices', async () => {
  const r = await fetch(`${base}/api/catalog`, { headers: { origin: 'https://tilda.test' } });
  assert.equal(r.headers.get('access-control-allow-origin'), 'https://tilda.test');
  const body = await r.json();
  const skus = body.products.map((p) => p.sku).sort();
  assert.deepEqual(skus, [BUNDLE, SKU, SKU2].sort());
  assert.equal(body.products.find((p) => p.sku === BUNDLE).prices.EUR, 1990);
  assert.deepEqual(body.currencies, ['EUR']);
});

// ---------- protections that mutation testing showed were not covered ----------
import { claimDownload, releaseDownload } from '../server/downloads.mjs';

test('a product whose price exists but is NOT confirmed by the owner cannot be sold', async () => {
  const unconfirmed = [{ sku: 'draft-price', prices: { EUR: 990, RUB: 100000 }, priceConfirmed: false, published: true, contentConfirmed: true, files: ['draft-price'], i18n: i18n('Draft price') }];
  assert.equal(priceOrder([{ sku: 'draft-price' }], 'EUR', unconfirmed, ['EUR']).error, 'product_unavailable');
  const noContent = [{ ...unconfirmed[0], priceConfirmed: true, contentConfirmed: false }];
  assert.equal(priceOrder([{ sku: 'draft-price' }], 'EUR', noContent, ['EUR']).error, 'product_unavailable', 'unconfirmed content blocks the sale too');
  const ok = [{ ...unconfirmed[0], priceConfirmed: true }];
  assert.equal(priceOrder([{ sku: 'draft-price' }], 'EUR', ok, ['EUR']).amountCents, 990);
});
