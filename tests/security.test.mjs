// Negative and attack-style tests: unauthenticated access, forged sessions, CSRF, injection, traversal, enumeration,
// oversized bodies, wrong content types, download-slot abuse. Run: npm test
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { openDb } from '../server/db.mjs';
import { createApp } from '../server/app.mjs';
import { loadConfig } from '../server/config.mjs';
import { createTransports } from '../server/outbox.mjs';
import { hashPassword } from '../server/admin.mjs';
import { claimDownload as claimSlot, releaseDownload } from '../server/downloads.mjs';

const PASSWORD = 'correct horse battery staple';
let server, base, db, dir, origin;

before(async () => {
  const hash = await hashPassword(PASSWORD, { N: 1024 });
  dir = mkdtempSync(join(tmpdir(), 'security-test-'));
  const config = loadConfig({ DB_FILE: ':memory:', DATA_DIR: dir, ADMIN_PASSWORD_HASH: hash, WORKER: 'off', REGISTRATION_FILE: 'off', SITE_URL: 'https://site.test' });
  config.dataDir = dir;
  db = openDb(':memory:');
  const transports = createTransports({ dataDir: dir, telegram: {}, smtp: {} });
  const app = createApp({ config, db, transports });
  server = createServer((req, res) => { app(req, res); });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  origin = 'https://site.test';
});

after(() => {
  server.close();
  db.close();
  rmSync(dir, { recursive: true, force: true });
});

const login = () => fetch(`${base}/api/admin/login`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin }, body: JSON.stringify({ password: PASSWORD }),
});
const sessionCookie = async () => (await login()).headers.get('set-cookie').split(';')[0];

test('admin data is not readable without a session (401), with a forged token (401) or with a wrong password (401)', async () => {
  assert.equal((await fetch(`${base}/api/admin/orders`)).status, 401);
  const forged = await fetch(`${base}/api/admin/orders`, { headers: { Cookie: 'aina_admin=' + 'a'.repeat(64) } });
  assert.equal(forged.status, 401);
  const wrong = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin }, body: JSON.stringify({ password: 'nope' }) });
  assert.equal(wrong.status, 401);
});

test('admin session cookie is HttpOnly, SameSite=Strict and Secure on https', async () => {
  const res = await login();
  const cookie = res.headers.get('set-cookie');
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /SameSite=Strict/);
  assert.match(cookie, /Secure/);
});

test('CSRF: a state-changing admin request from another site is refused even with a valid session', async () => {
  const cookie = await sessionCookie();
  const r = await fetch(`${base}/api/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example', Cookie: cookie }, body: JSON.stringify({ password: PASSWORD }) });
  assert.equal(r.status, 403);
  assert.equal((await r.json()).error, 'csrf_origin');
});

test('CSRF: a logout request from another site does not end the owner session', async () => {
  const cookie = await sessionCookie();
  const r = await fetch(`${base}/api/admin/logout`, { method: 'POST', headers: { Origin: 'https://evil.example', Cookie: cookie } });
  assert.equal(r.status, 403);
  const still = await fetch(`${base}/api/admin/orders`, { headers: { Cookie: cookie } });
  assert.equal(still.status, 200);
});

test('SQL injection payloads in the public lead form are stored as text or rejected, never executed', async () => {
  const payload = "x'); DROP TABLE leads; --";
  const r = await fetch(`${base}/api/leads`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin },
    body: JSON.stringify({ name: payload, email: 'attacker@example.com', consent: true, locale: 'ru', topic: payload, message: payload }),
  });
  assert.ok([201, 202, 400, 422, 429].includes(r.status), `status ${r.status}`);
  assert.equal(r.status >= 500, false);
  const tables = db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='leads'").get();
  assert.ok(tables, 'leads table still exists');
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM leads').get().n >= 0, true);
});

test('path traversal in the download route returns 404 and never reads files outside the store', async () => {
  for (const p of ['/api/download/..%2F..%2Fetc%2Fpasswd', '/api/download/%2e%2e%2f%2e%2e%2fsecret', '/api/download/' + 'z'.repeat(300)]) {
    const r = await fetch(base + p);
    assert.ok([400, 404].includes(r.status), `${p} -> ${r.status}`);
  }
});

test('malformed or unknown order numbers give the same generic answer (no enumeration of orders)', async () => {
  const unknown = await fetch(`${base}/api/orders/${'a'.repeat(24)}/status`);
  const malformed = await fetch(`${base}/api/orders/not-an-id/status`);
  assert.equal(unknown.status, 404);
  assert.equal(malformed.status, 404);
  assert.equal(JSON.stringify(await unknown.json()), JSON.stringify(await malformed.json()));
});

test('oversized request bodies are refused with 413 before they are parsed', async () => {
  const big = JSON.stringify({ name: 'x'.repeat(200_000) });
  // Connection: close, because the server drops the socket on oversized bodies; keep-alive reuse would be flaky.
  const r = await fetch(`${base}/api/leads`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin, Connection: 'close' }, body: big });
  assert.equal(r.status, 413);
});

test('JSON endpoints refuse other content types (415), so form-encoded CSRF payloads cannot be sent', async () => {
  const r = await fetch(`${base}/api/leads`, { method: 'POST', headers: { 'Content-Type': 'text/plain', Origin: origin }, body: '{"name":"x"}' });
  assert.equal(r.status, 415);
});

test('an unknown route under /api returns 404 and does not reveal internals', async () => {
  const r = await fetch(`${base}/api/does-not-exist`);
  assert.equal(r.status, 404);
  const text = await r.text();
  assert.equal(/stack|sqlite|node_modules/i.test(text), false);
});

test('security headers are present on API responses (CSP, nosniff, frame denial, no-referrer)', async () => {
  const r = await fetch(`${base}/api/health`);
  assert.match(r.headers.get('content-security-policy') || '', /default-src/);
  assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(r.headers.get('x-frame-options'), 'DENY');
  assert.ok(['no-referrer', 'strict-origin-when-cross-origin', 'same-origin'].includes(r.headers.get('referrer-policy')), 'referrer policy limits leakage');
});

test('download slots: a token cannot be used beyond its limit, and a revoked token gets no slot', () => {
  const hash = 'h'.repeat(64);
  db.prepare(`INSERT INTO orders (id, created_at, updated_at, locale, email, items_json, amount_cents, currency, status, provider, provider_session_id, customer_country, terms_accepted_at, digital_waiver_at, paid_at)
              VALUES ('ord_slot_test_000000000000', '2026-11-28T00:00:00Z', '2026-11-28T00:00:00Z', 'ru', 'a@example.com', '[]', 1900, 'EUR', 'paid', 'stripe', 'cs_slot', 'FR', '2026-11-28T00:00:00Z', '2026-11-28T00:00:00Z', '2026-11-28T00:00:00Z')`).run();
  const orderId = 'ord_slot_test_000000000000';
  db.prepare(`INSERT INTO downloads (token_hash, order_id, sku, created_at, expires_at, max_downloads, download_count, revoked)
              VALUES (?, ?, 'child-sleep-guide-0-18', '2026-11-28T00:00:00Z', '2099-01-01T00:00:00Z', 2, 0, 0)`).run(hash, orderId);
  assert.equal(claimSlot(db, hash), true);
  assert.equal(claimSlot(db, hash), true);
  assert.equal(claimSlot(db, hash), false, 'third claim refused');
  releaseDownload(db, hash);
  assert.equal(claimSlot(db, hash), true, 'a slot lost to our own fault can be returned');
  db.prepare('UPDATE downloads SET revoked = 1 WHERE token_hash = ?').run(hash);
  assert.equal(claimSlot(db, hash), false, 'revoked token gets no slot');
});

test('CORS: a preflight from an origin that is not on the allow-list is refused (403), never reflected', async () => {
  const r = await fetch(`${base}/api/leads`, { method: 'OPTIONS', headers: { Origin: 'https://evil.example', 'Access-Control-Request-Method': 'POST' } });
  assert.equal(r.status, 403);
  assert.equal(r.headers.get('access-control-allow-origin'), null, 'no reflected origin');
});

test('admin POST: only the two state-changing routes accept POST; a decision on a missing request is 404, not 405', async () => {
  const cookie = await sessionCookie();
  const other = await fetch(`${base}/api/admin/orders`, { method: 'POST', headers: { Origin: origin, Cookie: cookie } });
  assert.equal(other.status, 405);
  const decision = await fetch(`${base}/api/admin/withdrawals/WD-ABCDEF0123/decision`, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin, Cookie: cookie }, body: JSON.stringify({ decision: 'accept' }) });
  assert.equal(decision.status, 404);
});
