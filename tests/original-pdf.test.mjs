// Delivery of the ORIGINAL product PDF through the real download route (not a fixture).
// The file is read from private/products/ (git-ignored). If it is absent the test is skipped with a clear reason.
// Expected SHA-256 is the checksum of the Drive file AINA_Son_V3_1_REVIEW.pdf (owner's review copy, 71 pages).
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createHash, randomBytes } from 'node:crypto';
import { mkdtempSync, copyFileSync, existsSync, rmSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { loadConfig } from '../server/config.mjs';
import { createTransports } from '../server/outbox.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const SRC = join(root, 'private', 'products', 'child-sleep-guide-0-18.pdf');
const SKU = 'child-sleep-guide-0-18';
const EXPECTED_SHA256 = 'a5971e6fcb3416ae9be24f9adb8b9868bf76bf6948b8389bb416b6308fcda486';
const HAVE = existsSync(SRC);
const sha = (buf) => createHash('sha256').update(buf).digest('hex');

let server, base, db, dir, token, tokenHash;

before(async () => {
  if (!HAVE) return;
  dir = mkdtempSync(join(tmpdir(), 'original-pdf-'));
  copyFileSync(SRC, join(dir, `${SKU}.pdf`));
  const config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: 'https://site.test' });
  config.dataDir = dir;
  config.privateDir = dir;
  config.fileSkus = [SKU];
  db = openDb(':memory:');
  const transports = createTransports({ dataDir: dir, telegram: {}, smtp: {} });
  const app = createApp({ config, db, transports });
  server = createServer((req, res) => { app(req, res); });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;

  // A paid order with one download token (the webhook path that issues it is covered by server.test.mjs).
  const orderId = 'ord_original_pdf_000000000';
  const t = '2026-11-28T00:00:00Z';
  db.prepare(`INSERT INTO orders (id, created_at, updated_at, locale, email, items_json, amount_cents, currency, status, provider,
              provider_session_id, customer_country, terms_accepted_at, digital_waiver_at, paid_at)
              VALUES (?, ?, ?, 'ru', 'buyer@example.com', '[]', 1900, 'EUR', 'paid', 'revolut', 'rv_orig', 'FR', ?, ?, ?)`)
    .run(orderId, t, t, t, t, t);
  token = randomBytes(32).toString('base64url');
  tokenHash = sha(token);
  db.prepare(`INSERT INTO downloads (token_hash, order_id, sku, created_at, expires_at, max_downloads, download_count, revoked)
              VALUES (?, ?, ?, ?, '2099-01-01T00:00:00Z', 5, 0, 0)`).run(tokenHash, orderId, SKU, t);
});

after(() => {
  if (server) server.close();
  if (db) db.close();
  if (dir) rmSync(dir, { recursive: true, force: true });
});

test('the original product PDF matches the owner file checksum (SHA-256 of the Drive copy)', { skip: HAVE ? false : 'private/products/child-sleep-guide-0-18.pdf is not present in this checkout' }, () => {
  assert.equal(sha(readFileSync(SRC)), EXPECTED_SHA256);
});

test('the paid buyer receives the original PDF byte-for-byte through /api/download', { skip: HAVE ? false : 'original PDF not present' }, async () => {
  const r = await fetch(`${base}/api/download/${token}`);
  assert.equal(r.status, 200);
  assert.equal(r.headers.get('content-type'), 'application/pdf');
  assert.match(r.headers.get('content-disposition'), /attachment; filename="child-sleep-guide-0-18\.pdf"/);
  const body = Buffer.from(await r.arrayBuffer());
  assert.equal(body.subarray(0, 5).toString(), '%PDF-');
  assert.equal(sha(body), EXPECTED_SHA256);
});

test('the download counter moves on each delivery and the link stops at its limit', { skip: HAVE ? false : 'original PDF not present' }, async () => {
  const row = db.prepare('SELECT download_count FROM downloads WHERE token_hash = ?').get(tokenHash);
  assert.ok(row.download_count >= 1);
  db.prepare('UPDATE downloads SET download_count = max_downloads WHERE token_hash = ?').run(tokenHash);
  const r = await fetch(`${base}/api/download/${token}`);
  assert.equal(r.status, 404, 'a used-up link is not served');
});

test('a revoked link (after a refund or accepted withdrawal) is not served even if it was valid before', { skip: HAVE ? false : 'original PDF not present' }, async () => {
  db.prepare('UPDATE downloads SET download_count = 0, revoked = 1 WHERE token_hash = ?').run(tokenHash);
  const r = await fetch(`${base}/api/download/${token}`);
  assert.equal(r.status, 404);
});

test('a link is refused when its order is not paid (no delivery before confirmation)', { skip: HAVE ? false : 'original PDF not present' }, async () => {
  db.prepare('UPDATE downloads SET revoked = 0, download_count = 0 WHERE token_hash = ?').run(tokenHash);
  db.prepare("UPDATE orders SET status = 'pending_payment' WHERE id = 'ord_original_pdf_000000000'").run();
  const r = await fetch(`${base}/api/download/${token}`);
  assert.equal(r.status, 404);
  db.prepare("UPDATE orders SET status = 'paid' WHERE id = 'ord_original_pdf_000000000'").run();
});

test('a link for a SKU that is not in the catalog never reads a file', { skip: HAVE ? false : 'original PDF not present' }, async () => {
  const evil = randomBytes(32).toString('base64url');
  db.prepare(`INSERT INTO downloads (token_hash, order_id, sku, created_at, expires_at, max_downloads, download_count, revoked)
              VALUES (?, 'ord_original_pdf_000000000', '../../etc/passwd', '2026-11-28T00:00:00Z', '2099-01-01T00:00:00Z', 5, 0, 0)`).run(sha(evil));
  const r = await fetch(`${base}/api/download/${evil}`);
  assert.ok([404, 503].includes(r.status), `status ${r.status}`);
  const text = await r.text();
  assert.equal(text.includes('root:'), false);
});
