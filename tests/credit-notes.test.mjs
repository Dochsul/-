// Credit notes (avoirs), immutability of issued documents, double-issue protection and the accounting export. Run: npm test
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openDb } from '../server/db.mjs';
import { issueCreditNote, accountingCsv, issueInvoice, finalizeDrafts } from '../server/invoices.mjs';
import { applyRefund } from '../server/refunds.mjs';

const SELLER = { legalName: 'Test Holder (EI)', legalForm: 'Entrepreneur individuel', siren: '000000000', address: 'Test 1, Testville', vatNumber: 'franchise (à confirmer)' };
const T = '2026-11-28T10:00:00.000Z';

function paidOrder(db, id, amount = 1900) {
  db.prepare(`INSERT INTO orders (id, created_at, updated_at, locale, email, items_json, amount_cents, currency, status, provider,
              terms_accepted_at, digital_waiver_at, paid_at, customer_country) VALUES (?, ?, ?, 'ru', 'b@example.test', ?, ?, 'EUR', 'paid', 'bank_transfer', ?, ?, ?, 'FR')`)
    .run(id, T, T, JSON.stringify([{ sku: 'g', unitCents: amount, files: ['g'] }]), amount, T, T, T);
  return db.prepare('SELECT * FROM orders WHERE id = ?').get(id);
}

test('an issued (final) invoice cannot be changed or deleted', () => {
  const db = openDb(':memory:');
  const o = paidOrder(db, 'o1');
  issueInvoice(db, { seller: SELLER, orderId: 'o1', now: new Date(T) });
  assert.throws(() => db.prepare("UPDATE invoices SET total_cents = 1 WHERE order_id = 'o1'").run(), /immutable/);
  assert.throws(() => db.prepare("DELETE FROM invoices WHERE order_id = 'o1'").run(), /immutable/);
  assert.equal(db.prepare("SELECT total_cents FROM invoices WHERE order_id = 'o1'").get().total_cents, o.amount_cents);
});

test('a draft invoice can be finalised once (numbering starts at 000001) and cannot be re-numbered afterwards', () => {
  const db = openDb(':memory:');
  paidOrder(db, 'd1');
  issueInvoice(db, { seller: {}, orderId: 'd1', now: new Date(T) });
  assert.equal(db.prepare('SELECT status FROM invoices WHERE order_id = ?').get('d1').status, 'draft');
  assert.equal(finalizeDrafts(db, { seller: SELLER, now: new Date(T) }), 1);
  assert.match(db.prepare('SELECT number FROM invoices WHERE order_id = ?').get('d1').number, /^AE-2026-000001$/);
  assert.throws(() => db.prepare("UPDATE invoices SET number = 'AE-2026-999999' WHERE order_id = 'd1'").run(), /immutable/);
});

test('a partial then a full refund produce two credit notes in one sequence; the total never exceeds the payment', () => {
  const db = openDb(':memory:');
  const o = paidOrder(db, 'r1');
  issueInvoice(db, { seller: SELLER, orderId: 'r1', now: new Date(T) });
  const p = applyRefund(db, { order: o, providerName: 'bank_transfer', providerRefundId: 'REF-P', amountCents: 500, ownerEmail: 'o@t.fr', seller: SELLER });
  const f = applyRefund(db, { order: o, providerName: 'bank_transfer', providerRefundId: 'REF-F', amountCents: 1400, ownerEmail: 'o@t.fr', seller: SELLER });
  assert.match(p.avoir.number, /^AV-2026-000001$/);
  assert.match(f.avoir.number, /^AV-2026-000002$/);
  assert.throws(() => applyRefund(db, { order: o, providerName: 'bank_transfer', providerRefundId: 'REF-X', amountCents: 1, ownerEmail: 'o@t.fr', seller: SELLER }), /refund_exceeds_payment/);
});

test('the same refund reference never issues a second credit note (no double issue)', () => {
  const db = openDb(':memory:');
  paidOrder(db, 'dup1');
  issueInvoice(db, { seller: SELLER, orderId: 'dup1', now: new Date(T) });
  const o = db.prepare("SELECT * FROM orders WHERE id = 'dup1'").get();
  const a = issueCreditNote(db, { order: o, refundRef: 'SAME', amountCents: 100, seller: SELLER, now: new Date(T) });
  const b = issueCreditNote(db, { order: o, refundRef: 'SAME', amountCents: 100, seller: SELLER, now: new Date(T) });
  assert.equal(b.duplicate, true);
  assert.equal(b.number, a.number);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM credit_notes').get().n, 1);
});

test('no credit note is issued against a draft invoice: the refund is recorded and the avoir waits for finalisation', () => {
  const db = openDb(':memory:');
  const o = paidOrder(db, 'dr1');
  issueInvoice(db, { seller: {}, orderId: 'dr1', now: new Date(T) });
  const r = applyRefund(db, { order: o, providerName: 'bank_transfer', providerRefundId: 'REF-D', amountCents: 300, ownerEmail: 'o@t.fr', seller: {} });
  assert.equal(r.recorded, true);
  assert.equal(r.avoir.pending, true);
  assert.equal(db.prepare('SELECT COUNT(*) AS n FROM credit_notes').get().n, 0);
});

test('credit notes are immutable too', () => {
  const db = openDb(':memory:');
  const o = paidOrder(db, 'im1');
  issueInvoice(db, { seller: SELLER, orderId: 'im1', now: new Date(T) });
  issueCreditNote(db, { order: o, refundRef: 'IMM', amountCents: 100, seller: SELLER, now: new Date(T) });
  assert.throws(() => db.prepare("UPDATE credit_notes SET amount_cents = 1 WHERE refund_ref = 'IMM'").run(), /immutable/);
  assert.throws(() => db.prepare("DELETE FROM credit_notes WHERE refund_ref = 'IMM'").run(), /immutable/);
});

test('the accounting export is chronological, separates invoices from credit notes, and shows credit notes as negative', () => {
  const db = openDb(':memory:');
  const o = paidOrder(db, 'csv1');
  issueInvoice(db, { seller: SELLER, orderId: 'csv1', now: new Date(T) });
  issueCreditNote(db, { order: o, refundRef: 'CSV-R', amountCents: 500, seller: SELLER, now: new Date('2026-11-29T10:00:00.000Z') });
  const csv = accountingCsv(db, { from: '2026-01-01', to: '2026-12-31' });
  const lines = csv.trim().split('\n');
  assert.equal(lines[0], 'date;type;numero;statut;commande;montant;devise');
  assert.match(lines[1], /;facture;AE-2026-/);
  assert.match(lines[2], /;avoir;AV-2026-000001;final;csv1;-5\.00;EUR/);
});
