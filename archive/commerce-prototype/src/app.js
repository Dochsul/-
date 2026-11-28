'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const svc = require('./service');
const { signPayload } = require('./payments');

const MAX_BODY = 32 * 1024;
const STATIC = {
  '/': 'shop.html',
  '/shop.html': 'shop.html',
  '/withdraw.html': 'withdraw.html',
  '/pay-test.html': 'pay-test.html',
  '/admin.html': 'admin.html',
  '/styles.css': 'styles.css',
  '/shop.js': 'shop.js',
  '/pay-test.js': 'pay-test.js',
  '/withdraw.js': 'withdraw.js',
  '/admin.js': 'admin.js',
};
const MIME = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };

function createApp(cfg, db) {
  const hits = new Map();

  function rateOk(ip, bucket, limit = 30) {
    const max = limit * (cfg.rateLimitScale || 1);
    const key = `${bucket}:${ip}`;
    const now = Date.now();
    const rec = hits.get(key);
    if (!rec || rec.reset < now) {
      hits.set(key, { n: 1, reset: now + 60000 });
      return true;
    }
    rec.n += 1;
    return rec.n <= max;
  }

  function baseHeaders(extra = {}) {
    return {
      'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'no-referrer',
      'X-Frame-Options': 'DENY',
      'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
      ...extra,
    };
  }

  function send(res, status, body, headers = {}) {
    const isJson = typeof body === 'object' && !Buffer.isBuffer(body);
    const payload = isJson ? JSON.stringify(body) : body;
    res.writeHead(status, baseHeaders({
      'Content-Type': isJson ? 'application/json; charset=utf-8' : (headers['Content-Type'] || 'text/plain; charset=utf-8'),
      'Cache-Control': 'no-store',
      ...headers,
    }));
    res.end(payload);
  }

  function readBody(req, limit = MAX_BODY) {
    return new Promise((resolve, reject) => {
      const chunks = [];
      let size = 0;
      req.on('data', (c) => {
        size += c.length;
        if (size > limit) {
          reject(Object.assign(new Error('body_too_large'), { status: 413 }));
          req.destroy();
        } else chunks.push(c);
      });
      req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
      req.on('error', reject);
    });
  }

  function isAdmin(req) {
    if (!cfg.adminToken) return 'disabled';
    const h = req.headers.authorization || '';
    const given = Buffer.from(h.startsWith('Bearer ') ? h.slice(7) : '');
    const expected = Buffer.from(cfg.adminToken);
    if (given.length !== expected.length) return false;
    return crypto.timingSafeEqual(given, expected);
  }

  function clientIp(req) {
    // Only the socket address is trusted. Behind a proxy, configure the proxy to set it.
    return req.socket.remoteAddress || 'unknown';
  }

  async function handle(req, res) {
    const url = new URL(req.url, 'http://localhost');
    const p = url.pathname;
    const ip = clientIp(req);

    // ----- static pages -----
    if (req.method === 'GET' && STATIC[p]) {
      const file = path.join(cfg.publicDir, STATIC[p]);
      const ext = path.extname(file);
      return send(res, 200, fs.readFileSync(file), { 'Content-Type': MIME[ext] });
    }

    // ----- public catalog -----
    if (req.method === 'GET' && p === '/api/catalog') {
      return send(res, 200, { products: svc.publicCatalog(db), consultations_enabled: cfg.consultationsEnabled, payment_mode: cfg.paymentMode });
    }

    // ----- create order -----
    if (req.method === 'POST' && p === '/api/orders') {
      if (!rateOk(ip, 'orders', 20)) return send(res, 429, { error: 'rate_limited' });
      const input = JSON.parse(await readBody(req) || '{}');
      const out = svc.createOrder(cfg, db, input, { ip });
      return send(res, 201, {
        order_number: out.order_number,
        total_cents: out.total_cents,
        currency: out.currency,
        payment: { mode: cfg.paymentMode, pay_url: `/pay-test.html?ref=${encodeURIComponent(out.provider_ref)}` },
      });
    }

    // ----- order status (POST so the email is not in logs/URLs) -----
    if (req.method === 'POST' && p === '/api/orders/status') {
      if (!rateOk(ip, 'status', 30)) return send(res, 429, { error: 'rate_limited' });
      const input = JSON.parse(await readBody(req) || '{}');
      const o = svc.getOrderForCustomer(db, input.order_number, input.email);
      const inv = db.prepare('SELECT number, status FROM invoices WHERE order_id = ?').get(o.id);
      return send(res, 200, { order_number: o.order_number, status: o.status, total_cents: o.total_cents,
        currency: o.currency, invoice: inv || null });
    }

    // ----- payment webhook (raw body must be the signed bytes) -----
    if (req.method === 'POST' && p === '/api/webhooks/payments') {
      const raw = await readBody(req, 64 * 1024);
      const out = svc.handleWebhook(cfg, db, raw, req.headers['payment-signature']);
      return send(res, out.status || 200, { received: true, duplicate: out.duplicate, result: out.result });
    }

    // ----- test provider checkout (TEST MODE ONLY) -----
    if (req.method === 'POST' && p === '/api/test-provider/complete') {
      if (cfg.paymentMode !== 'test') return send(res, 404, { error: 'not_found' });
      if (!rateOk(ip, 'testpay', 20)) return send(res, 429, { error: 'rate_limited' });
      const input = JSON.parse(await readBody(req) || '{}');
      const pay = db.prepare(`SELECT p.provider_ref, o.order_number, o.total_cents, o.currency
                              FROM payments p JOIN orders o ON o.id = p.order_id WHERE p.provider_ref = ?`)
        .get(String(input.ref || ''));
      if (!pay) return send(res, 404, { error: 'not_found' });
      if (!['succeeded', 'failed'].includes(input.outcome)) return send(res, 422, { error: 'invalid_outcome' });
      const evt = {
        id: 'evt_' + crypto.randomBytes(12).toString('hex'),
        type: input.outcome === 'succeeded' ? 'payment.succeeded' : 'payment.failed',
        data: { order_number: pay.order_number, amount_cents: pay.total_cents, currency: pay.currency, provider_ref: pay.provider_ref },
      };
      const body = JSON.stringify(evt);
      const out = svc.handleWebhook(cfg, db, body, signPayload(cfg.webhookSecret, body, Math.floor(Date.now() / 1000)));
      return send(res, 200, { order_number: pay.order_number, result: out.result });
    }

    // ----- protected file download -----
    if (req.method === 'GET' && p.startsWith('/download/')) {
      if (!rateOk(ip, 'download', 60)) return send(res, 429, { error: 'rate_limited' });
      const token = decodeURIComponent(p.slice('/download/'.length));
      const { filePath, fileName } = svc.resolveDownload(cfg, db, token);
      const data = fs.readFileSync(filePath);
      return send(res, 200, data, {
        'Content-Type': 'application/pdf',
        'Content-Disposition': `attachment; filename="${fileName.replace(/[^a-zA-Z0-9._-]/g, '_')}"`,
        'X-Robots-Tag': 'noindex, nofollow',
      });
    }

    // ----- withdrawal / cancellation / refund / subscription requests -----
    if (req.method === 'POST' && p === '/api/withdrawals') {
      if (!rateOk(ip, 'withdraw', 10)) return send(res, 429, { error: 'rate_limited' });
      const input = JSON.parse(await readBody(req) || '{}');
      const out = svc.createWithdrawal(cfg, db, input);
      return send(res, 201, out);
    }

    // ----- consultation request (feature-flagged) -----
    if (req.method === 'POST' && p === '/api/consultations') {
      if (!rateOk(ip, 'consult', 10)) return send(res, 429, { error: 'rate_limited' });
      const input = JSON.parse(await readBody(req) || '{}');
      return send(res, 201, svc.createConsultation(cfg, db, input));
    }

    // ----- admin -----
    if (p.startsWith('/api/admin/')) {
      const auth = isAdmin(req);
      if (auth === 'disabled') return send(res, 503, { error: 'admin_disabled' });
      if (auth !== true) return send(res, 401, { error: 'unauthorized' }, { 'WWW-Authenticate': 'Bearer' });
      return handleAdmin(req, res, p, url);
    }

    return send(res, 404, { error: 'not_found' });
  }

  async function handleAdmin(req, res, p, url) {
    if (req.method === 'GET' && p === '/api/admin/orders') {
      const rows = db.prepare(`SELECT o.order_number, o.status, o.email, o.name, o.total_cents, o.currency,
          o.created_at, o.paid_at, o.anonymized_at, i.number AS invoice_number, i.status AS invoice_status
          FROM orders o LEFT JOIN invoices i ON i.order_id = o.id ORDER BY o.id DESC LIMIT 200`).all();
      return send(res, 200, { orders: rows });
    }
    if (req.method === 'GET' && p === '/api/admin/withdrawals') {
      const rows = db.prepare(`SELECT reference, type, status, email, reason, created_at, decided_at, refund_due_at,
          admin_note, statement_hash FROM withdrawals ORDER BY id DESC LIMIT 200`).all();
      return send(res, 200, { withdrawals: rows });
    }
    if (req.method === 'GET' && p === '/api/admin/consultations') {
      const rows = db.prepare('SELECT reference, name, email, slot_at, status, reschedule_used, created_at FROM consultations ORDER BY slot_at DESC LIMIT 200').all();
      return send(res, 200, { consultations: rows });
    }
    if (req.method === 'GET' && p === '/api/admin/outbox') {
      const rows = db.prepare('SELECT id, created_at, to_addr, subject, kind FROM outbox ORDER BY id DESC LIMIT 200').all();
      return send(res, 200, { outbox: rows });
    }
    let m = p.match(/^\/api\/admin\/withdrawals\/([A-Z0-9-]{6,30})\/decision$/);
    if (req.method === 'POST' && m) {
      const input = JSON.parse(await readBody(req) || '{}');
      return send(res, 200, svc.decideWithdrawal(cfg, db, m[1], input.decision, input.note));
    }
    m = p.match(/^\/api\/admin\/withdrawals\/([A-Z0-9-]{6,30})\/refund$/);
    if (req.method === 'POST' && m) {
      return send(res, 200, svc.testRefund(cfg, db, m[1]));
    }
    if (req.method === 'POST' && p === '/api/admin/invoices/finalize') {
      return send(res, 200, { finalized: svc.finalizeInvoices(cfg, db) });
    }
    return send(res, 404, { error: 'not_found' });
  }

  return async function requestListener(req, res) {
    try {
      await handle(req, res);
    } catch (err) {
      if (err instanceof svc.HttpError || err.status) {
        return send(res, err.status || 400, { error: err.code || err.message || 'bad_request' });
      }
      if (err instanceof SyntaxError) return send(res, 400, { error: 'invalid_json' });
      console.error('unhandled', err);
      return send(res, 500, { error: 'internal_error' });
    }
  };
}

module.exports = { createApp };
