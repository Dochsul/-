'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { start } = require('../src/server');
const { signPayload } = require('../src/payments');

const SECRET = 'test-webhook-secret-not-real';
const ADMIN = 'test-admin-token-not-real';

// Clearly marked fixture. It is NOT a product file and is only written into a temp dir.
const FIXTURE_PDF = Buffer.from('%PDF-1.4\n% TEST FIXTURE - NOT A PRODUCT\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n');

const COMPLETE_SELLER = {
  legal_name: 'TEST SELLER', legal_form: 'TEST', siren: '000000000', address: 'TEST ADDRESS',
  tax_status: 'TEST-STATUS', vat_number: 'TEST-VAT', contact_email: 'test@example.invalid',
};
const INCOMPLETE_SELLER = { ...COMPLETE_SELLER, tax_status: null, vat_number: null };

async function setup(opts = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'aina-commerce-'));
  const privateDir = path.join(dir, 'private');
  fs.mkdirSync(path.join(privateDir, 'products'), { recursive: true });
  fs.writeFileSync(path.join(privateDir, 'products', 'prikorm-kashi-pure.pdf'), FIXTURE_PDF);
  fs.writeFileSync(path.join(privateDir, 'products', 'son-rebenka-0-18.pdf'), FIXTURE_PDF);

  const { server, cfg, db } = await start({
    port: 0,
    dataDir: path.join(dir, 'data'),
    privateDir,
    webhookSecret: SECRET,
    ephemeralSecret: false,
    adminToken: opts.adminToken === undefined ? ADMIN : opts.adminToken,
    consultationsEnabled: opts.consultations ?? true,
    seller: opts.seller || COMPLETE_SELLER,
    downloadMaxCount: opts.downloadMaxCount ?? 5,
    downloadTtlDays: 7,
    publicBaseUrl: 'https://shop.example.invalid',
    rateLimitScale: 1000,
    ...(opts.cfg || {}),
  });
  // Test fixtures: owner prices. Real prices are NOT set in the repo.
  db.exec(`UPDATE products SET price_cents = 1200, published = 1 WHERE sku = 'GUIDE-PRIKORM';
           UPDATE products SET price_cents = 1000, published = 1 WHERE sku = 'GUIDE-SON';`);
  const port = server.address().port;
  const base = `http://127.0.0.1:${port}`;
  return {
    base, cfg, db, server, dir,
    async close() { await new Promise((r) => server.close(r)); fs.rmSync(dir, { recursive: true, force: true }); },
  };
}

async function req(ctx, method, p, { body, headers = {}, raw } = {}) {
  const init = { method, headers: { ...headers } };
  if (raw !== undefined) init.body = raw;
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
  const res = await fetch(ctx.base + p, { ...init, redirect: 'manual' });
  const ct = res.headers.get('content-type') || '';
  const buf = Buffer.from(await res.arrayBuffer());
  let json = null;
  if (ct.includes('application/json')) { try { json = JSON.parse(buf.toString('utf8')); } catch { json = null; } }
  return { status: res.status, headers: res.headers, body: buf, text: buf.toString('utf8'), json };
}

const admin = (ctx, method, p, body) => req(ctx, method, p, { body, headers: { Authorization: `Bearer ${ADMIN}` } });

function signedEvent(ctx, evt, nowMs = Date.now()) {
  const raw = JSON.stringify(evt);
  return { raw, sig: signPayload(ctx.cfg.webhookSecret, raw, Math.floor(nowMs / 1000)) };
}

async function postWebhook(ctx, evt, opts = {}) {
  const { raw, sig } = signedEvent(ctx, evt, opts.nowMs);
  return req(ctx, 'POST', '/api/webhooks/payments', {
    raw: opts.rawOverride ?? raw,
    headers: { 'Content-Type': 'application/json', 'Payment-Signature': opts.sig ?? sig },
  });
}

async function createOrder(ctx, items, extra = {}) {
  return req(ctx, 'POST', '/api/orders', {
    body: {
      items,
      customer: { email: 'buyer@example.invalid', name: 'Test Buyer' },
      consents: { terms_accepted: true, immediate_supply: true, withdrawal_loss_ack: true, ...(extra.consents || {}) },
      ...extra.body,
    },
  });
}

/** Pay an order through the test provider flow (outcome: 'succeeded' | 'failed'). */
async function payViaTestProvider(ctx, orderRes, outcome = 'succeeded') {
  const ref = new URL(orderRes.json.payment.pay_url, 'http://x').searchParams.get('ref');
  return req(ctx, 'POST', '/api/test-provider/complete', { body: { ref, outcome } });
}

/** Find the download token in the confirmation email for this order (the only place it is delivered). */
function downloadTokenFromOutbox(ctx, orderNumber) {
  const rows = ctx.db.prepare("SELECT body FROM outbox WHERE kind = 'order_confirmation' ORDER BY id DESC").all();
  const row = rows.find((r) => r.body.includes(orderNumber));
  if (!row) return null;
  const m = row.body.match(/\/download\/([A-Za-z0-9_-]{20,100})/);
  return m ? m[1] : null;
}

module.exports = {
  setup, req, admin, postWebhook, signedEvent, createOrder, payViaTestProvider, downloadTokenFromOutbox,
  SECRET, ADMIN, COMPLETE_SELLER, INCOMPLETE_SELLER, FIXTURE_PDF,
};
