// Invoices for paid orders. A final invoice needs the seller's complete legal details (from the private registration file).
// Until they are complete the invoice is stored as a DRAFT with no number, and nothing is invented to fill the gaps.
import { nowIso } from './db.mjs';

const REQUIRED = [
  ['legalName', 'dénomination (nom de l’entreprise individuelle)'],
  ['legalForm', 'forme juridique'],
  ['siren', 'SIREN'],
  ['address', 'adresse d’immatriculation'],
  ['vatNumber', 'régime de TVA (numéro ou mention de franchise, à confirmer)'],
];

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export function missingSellerFields(seller = {}) {
  return REQUIRED.filter(([k]) => !seller[k]).map(([k, label]) => ({ key: k, label }));
}

export function renderInvoice({ seller, order, items, number, status, missing }) {
  const v = (k, label) => (seller[k] ? esc(seller[k]) : `<span class="missing">[À COMPLÉTER : ${esc(label)}]</span>`);
  const rows = items.map((it) => `<tr><td>${esc(it.title || it.sku)}</td><td>${(it.unitCents / 100).toFixed(2)}</td></tr>`).join('');
  const banner = status === 'draft'
    ? `<p class="draft">BROUILLON — ce document n’est pas une facture tant que les mentions suivantes ne sont pas confirmées : ${esc(missing.map((m) => m.label).join(', '))}.</p>` : '';
  return `<!doctype html><html lang="fr"><meta charset="utf-8"><title>${esc(number || 'Brouillon')}</title><body style="font-family:sans-serif;color:#2E2427">
${banner}
<h1>Facture ${number ? esc(number) : '(brouillon)'}</h1>
<p>Date : ${esc(order.paid_at || order.created_at)} · Commande : ${esc(order.id)}</p>
<h3>Vendeur</h3>
<p>${v('legalName', 'dénomination')} — ${v('legalForm', 'forme juridique')} — SIREN ${v('siren', 'SIREN')}<br>Adresse : ${v('address', 'adresse')}<br>TVA : ${v('vatNumber', 'régime de TVA')}</p>
<h3>Client</h3><p>${esc(order.name || '')} — ${esc(order.email)}</p>
<table border="1" cellpadding="6" cellspacing="0"><tr><th>Désignation</th><th>Montant (${esc(order.currency)})</th></tr>${rows}</table>
<p><strong>Total : ${(order.amount_cents / 100).toFixed(2)} ${esc(order.currency)}</strong></p>
</body></html>`;
}

/** Create the invoice for an order once (idempotent). Runs inside the caller's transaction. */
export function issueInvoice(db, { seller, orderId, now = new Date() }) {
  const existing = db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(orderId);
  if (existing) return existing;
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  const items = JSON.parse(order.items_json).map((it) => ({ sku: it.sku, unitCents: it.unitCents }));
  const missing = missingSellerFields(seller);
  const status = missing.length === 0 ? 'final' : 'draft';
  let number = null;
  if (status === 'final') {
    db.prepare('INSERT INTO counters (name, value) VALUES (?, 0) ON CONFLICT(name) DO NOTHING').run('invoice');
    db.prepare('UPDATE counters SET value = value + 1 WHERE name = ?').run('invoice');
    const n = db.prepare('SELECT value FROM counters WHERE name = ?').get('invoice').value;
    number = `AE-${new Date(now).getUTCFullYear()}-${String(n).padStart(6, '0')}`;
  }
  const html = renderInvoice({ seller, order: { ...order, paid_at: order.paid_at }, items, number, status, missing });
  db.prepare(`INSERT INTO invoices (order_id, number, status, issued_at, total_cents, currency, missing, html) VALUES (?,?,?,?,?,?,?,?)`)
    .run(orderId, number, status, nowIso(), order.amount_cents, order.currency, JSON.stringify(missing.map((m) => m.key)), html);
  return db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(orderId);
}

/** Turn draft invoices into final ones once the seller data is complete. Numbers continue without gaps. */
export function finalizeDrafts(db, { seller, now = new Date() }) {
  if (missingSellerFields(seller).length) throw Object.assign(new Error('seller_details_incomplete'), { status: 409 });
  const drafts = db.prepare("SELECT order_id FROM invoices WHERE status = 'draft' ORDER BY issued_at").all();
  for (const d of drafts) {
    db.prepare('INSERT INTO counters (name, value) VALUES (?, 0) ON CONFLICT(name) DO NOTHING').run('invoice');
    db.prepare('UPDATE counters SET value = value + 1 WHERE name = ?').run('invoice');
    const n = db.prepare('SELECT value FROM counters WHERE name = ?').get('invoice').value;
    const number = `AE-${new Date(now).getUTCFullYear()}-${String(n).padStart(6, '0')}`;
    const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(d.order_id);
    const items = JSON.parse(order.items_json).map((it) => ({ sku: it.sku, unitCents: it.unitCents }));
    const html = renderInvoice({ seller, order, items, number, status: 'final', missing: [] });
    db.prepare("UPDATE invoices SET number = ?, status = 'final', html = ?, missing = '[]' WHERE order_id = ?").run(number, html, d.order_id);
  }
  return drafts.length;
}

/**
 * Credit note (avoir) for one provider refund. Only for a FINAL invoice: a refund on a draft is recorded and
 * the credit note is issued after the invoice is finalised (never with an invented number).
 */
export function issueCreditNote(db, { order, refundRef, amountCents, seller = {}, now = new Date() }) {
  const existing = db.prepare('SELECT * FROM credit_notes WHERE refund_ref = ?').get(refundRef);
  if (existing) return { ...existing, duplicate: true };
  const inv = db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(order.id);
  if (!inv || inv.status !== 'final') return { pending: true, reason: 'invoice_not_final' };
  db.prepare('INSERT INTO counters (name, value) VALUES (?, 0) ON CONFLICT(name) DO NOTHING').run('credit_note');
  db.prepare('UPDATE counters SET value = value + 1 WHERE name = ?').run('credit_note');
  const n = db.prepare('SELECT value FROM counters WHERE name = ?').get('credit_note').value;
  const number = `AV-${new Date(now).getUTCFullYear()}-${String(n).padStart(6, '0')}`;
  const html = `<!doctype html><html lang="fr"><meta charset="utf-8"><title>${esc(number)}</title><body style="font-family:sans-serif;color:#2E2427">
<h1>Avoir ${esc(number)}</h1>
<p>Annule partiellement ou totalement la facture ${esc(inv.number)} (commande ${esc(order.id)}).</p>
<p>Montant remboursé : -${(amountCents / 100).toFixed(2)} ${esc(order.currency)}</p>
<p>Référence du remboursement : ${esc(refundRef)}</p>
<p>Vendeur : ${esc(seller.legalName || '[À COMPLÉTER]')} — SIREN ${esc(seller.siren || '[À COMPLÉTER]')}</p>
</body></html>`;
  db.prepare(`INSERT INTO credit_notes (refund_ref, number, order_id, invoice_number, issued_at, amount_cents, currency, html) VALUES (?,?,?,?,?,?,?,?)`)
    .run(refundRef, number, order.id, inv.number, now.toISOString(), amountCents, order.currency, html);
  return db.prepare('SELECT * FROM credit_notes WHERE refund_ref = ?').get(refundRef);
}

/** Accounting export: one line per invoice and per credit note, chronological. Credit notes are negative. */
export function accountingCsv(db, { from = '0000-01-01', to = '9999-12-31' } = {}) {
  const rows = [];
  for (const i of db.prepare("SELECT i.number, i.status, i.issued_at, i.total_cents, i.currency, i.order_id FROM invoices i WHERE i.issued_at >= ? AND i.issued_at <= ?").all(from, to + 'T23:59:59.999Z')) {
    rows.push({ date: i.issued_at, type: 'facture', number: i.number || '(brouillon)', status: i.status, order: i.order_id, amount: (i.total_cents / 100).toFixed(2), currency: i.currency });
  }
  for (const c of db.prepare("SELECT number, issued_at, amount_cents, currency, order_id FROM credit_notes WHERE issued_at >= ? AND issued_at <= ?").all(from, to + 'T23:59:59.999Z')) {
    rows.push({ date: c.issued_at, type: 'avoir', number: c.number, status: 'final', order: c.order_id, amount: (-c.amount_cents / 100).toFixed(2), currency: c.currency });
  }
  rows.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  const head = 'date;type;numero;statut;commande;montant;devise';
  return [head, ...rows.map((r) => [r.date, r.type, r.number, r.status, r.order, r.amount, r.currency].join(';'))].join('\n') + '\n';
}
