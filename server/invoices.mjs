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
