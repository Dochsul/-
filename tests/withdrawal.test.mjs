// Online withdrawal function: eligibility rules, identification, confirmation on a durable medium, owner decisions.
// Run: npm test
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { openDb } from '../server/db.mjs';
import { submitWithdrawal, decideWithdrawal, WithdrawalError, WITHDRAWAL_DAYS } from '../server/withdrawal.mjs';

const CFG = { ownerEmail: 'owner@test.fr' };
const DAY = 86400000;
const ORDER_ID = 'a'.repeat(24);
const DIGITAL_ITEMS = JSON.stringify([{ sku: 'child-sleep-guide-0-18', unitCents: 990, files: ['child-sleep-guide-0-18'] }]);

function seed(db, { id = ORDER_ID, status = 'paid', paidDaysAgo = 1, items = DIGITAL_ITEMS, downloads = 0, email = 'buyer@example.test', waiver = true } = {}) {
  const paidAt = status === 'paid' ? new Date(Date.now() - paidDaysAgo * DAY).toISOString() : null;
  const t = new Date().toISOString();
  db.prepare(`INSERT INTO orders (id, created_at, updated_at, locale, email, items_json, amount_cents, currency, status, provider,
              provider_session_id, customer_country, terms_accepted_at, digital_waiver_at, paid_at)
              VALUES (?, ?, ?, 'ru', ?, ?, 990, 'EUR', ?, 'revolut', ?, 'FR', ?, ?, ?)`)
    .run(id, t, t, email, items, status, 'sess_' + id, t, waiver ? t : null, paidAt);
  db.prepare(`INSERT INTO downloads (token_hash, order_id, sku, created_at, expires_at, max_downloads, download_count, revoked)
              VALUES (?, ?, 'child-sleep-guide-0-18', ?, ?, 5, ?, 0)`)
    .run('hash_' + id, id, t, new Date(Date.now() + 7 * DAY).toISOString(), downloads);
}

const outboxOf = (db, kind) => db.prepare('SELECT * FROM outbox WHERE kind = ? ORDER BY id').all(kind);

test('wrong e-mail or unknown order gives the same generic refusal (no enumeration)', () => {
  const db = openDb(':memory:');
  seed(db);
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'other@example.test', type: 'withdrawal', confirm: true }),
    (e) => e instanceof WithdrawalError && e.status === 403 && e.message === 'identification_failed');
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: 'b'.repeat(24), email: 'buyer@example.test', type: 'withdrawal', confirm: true }),
    (e) => e.status === 403 && e.message === 'identification_failed');
});

test('the confirmation checkbox and valid input are required', () => {
  const db = openDb(':memory:');
  seed(db);
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal' }), (e) => e.status === 422);
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: 'zz', email: 'buyer@example.test', type: 'withdrawal', confirm: true }), (e) => e.message === 'invalid_order');
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'nonsense', confirm: true }), (e) => e.message === 'invalid_type');
});

test('withdrawal within 14 days before any download: accepted, links revoked, refund deadline set, confirmation sent', () => {
  const db = openDb(':memory:');
  seed(db, { paidDaysAgo: 1 });
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'BUYER@example.test', type: 'withdrawal', confirm: true, reason: 'передумал' });
  assert.equal(r.status, 'accepted');
  assert.ok(r.refund_due_at);
  assert.ok(Date.parse(r.refund_due_at) - Date.now() > (WITHDRAWAL_DAYS - 1) * DAY);
  assert.equal(db.prepare('SELECT revoked FROM downloads WHERE order_id = ?').get(ORDER_ID).revoked, 1);
  const confirm = outboxOf(db, 'withdrawal_confirmation');
  assert.equal(confirm.length, 1);
  assert.equal(confirm[0].recipient, 'buyer@example.test');
  assert.equal(outboxOf(db, 'withdrawal_owner').length, 1);
});

test('the SHA-256 in the confirmation matches the stored statement (durable medium is verifiable)', () => {
  const db = openDb(':memory:');
  seed(db);
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true });
  const row = db.prepare('SELECT statement_json, statement_sha256 FROM withdrawals WHERE reference = ?').get(r.reference);
  const computed = createHash('sha256').update(row.statement_json).digest('hex');
  assert.equal(computed, row.statement_sha256);
  assert.equal(r.statement_sha256, computed);
  assert.match(outboxOf(db, 'withdrawal_confirmation')[0].body, new RegExp(computed));
});

test('after a download has started (with the immediate-supply consent) withdrawal is declined with the explanation', () => {
  const db = openDb(':memory:');
  seed(db, { downloads: 1 });
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true });
  assert.equal(r.status, 'declined_waiver_consumed');
  assert.match(r.note, /утрачено/);
  assert.equal(db.prepare('SELECT revoked FROM downloads WHERE order_id = ?').get(ORDER_ID).revoked, 0, 'no revocation on a declined request');
});

test('after 14 days withdrawal is declined as expired', () => {
  const db = openDb(':memory:');
  seed(db, { paidDaysAgo: WITHDRAWAL_DAYS + 1 });
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true });
  assert.equal(r.status, 'declined_expired');
});

test('an unpaid order cannot be withdrawn from', () => {
  const db = openDb(':memory:');
  seed(db, { status: 'pending_payment' });
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true });
  assert.equal(r.status, 'declined_not_paid');
});

test('consultation cancellation and subscription cancellation are refused when the order has no such item', () => {
  const db = openDb(':memory:');
  seed(db);
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'consultation_cancel', confirm: true }), (e) => e.message === 'no_consultation_in_order');
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'subscription_cancel', confirm: true }), (e) => e.message === 'no_subscription_in_order');
});

test('refund request goes to the owner; owner decisions follow a strict state machine', () => {
  const db = openDb(':memory:');
  seed(db, { downloads: 2 });
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'refund_request', confirm: true, reason: 'файл не открывается' });
  assert.equal(r.status, 'pending_review');
  assert.equal(decideWithdrawal(db, r.reference, 'accept', 'подтверждено').status, 'accepted');
  assert.equal(decideWithdrawal(db, r.reference, 'refund_recorded').status, 'refund_recorded');
  assert.throws(() => decideWithdrawal(db, r.reference, 'reject'), (e) => e.status === 409);
  assert.throws(() => decideWithdrawal(db, 'WD-NOPE000000', 'accept'), (e) => e.status === 404);
  assert.equal(outboxOf(db, 'withdrawal_decision').length, 2);
});

test('an accepted withdrawal can be marked refunded only after acceptance', () => {
  const db = openDb(':memory:');
  seed(db);
  const r = submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true });
  assert.throws(() => decideWithdrawal(db, r.reference, 'accept'), (e) => e.status === 409, 'accepted already, not pending');
  assert.equal(decideWithdrawal(db, r.reference, 'refund_recorded').status, 'refund_recorded');
});

test('reason is limited to 500 characters', () => {
  const db = openDb(':memory:');
  seed(db);
  assert.throws(() => submitWithdrawal(db, CFG, { orderId: ORDER_ID, email: 'buyer@example.test', type: 'withdrawal', confirm: true, reason: 'x'.repeat(501) }), (e) => e.message === 'reason_too_long');
});
