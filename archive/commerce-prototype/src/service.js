'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const { tx, nextCounter } = require('./db');
const { verifySignature } = require('./payments');

const DAY_MS = 24 * 60 * 60 * 1000;
const EMAIL_RE = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,24}$/;
// Words that signal medical data. Consultation goals must not contain them.
const MEDICAL_RE = /(диагноз|диагно|анализ|лекарств|препарат|температур|аллерг|болезн|болит|врач|таблетк|diagnos|medication|analys|allerg|disease|symptom)/i;

class HttpError extends Error {
  constructor(status, code, message) {
    super(message || code);
    this.status = status;
    this.code = code;
  }
}

const sha256 = (s) => crypto.createHash('sha256').update(s).digest('hex');
const nowIso = (ms = Date.now()) => new Date(ms).toISOString();

function requireEmail(email) {
  const e = String(email || '').trim().toLowerCase();
  if (!EMAIL_RE.test(e) || e.length > 254) throw new HttpError(422, 'invalid_email');
  return e;
}

function requireText(v, min, max, code) {
  const s = String(v || '').trim();
  if (s.length < min || s.length > max) throw new HttpError(422, code);
  return s;
}

function genOrderNumber(db, now) {
  // 30-char alphabet without 0/O/1/I, 8 chars = 40 bits of randomness.
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const d = new Date(now);
  const ymd = `${d.getUTCFullYear()}${String(d.getUTCMonth() + 1).padStart(2, '0')}${String(d.getUTCDate()).padStart(2, '0')}`;
  for (let attempt = 0; attempt < 10; attempt++) {
    const bytes = crypto.randomBytes(8);
    let code = '';
    for (const b of bytes) code += alphabet[b % alphabet.length];
    const number = `AE-${ymd}-${code}`;
    const clash = db.prepare('SELECT 1 FROM orders WHERE order_number = ?').get(number);
    if (!clash) return number;
  }
  throw new Error('order_number_generation_failed');
}

function audit(db, action, ref, detail) {
  db.prepare('INSERT INTO audit_log (at, action, ref, detail) VALUES (?,?,?,?)')
    .run(nowIso(), action, ref || null, detail ? JSON.stringify(detail) : null);
}

function enqueueEmail(db, { to, subject, body, kind }) {
  db.prepare('INSERT INTO outbox (created_at, to_addr, subject, body, kind) VALUES (?,?,?,?,?)')
    .run(nowIso(), to, subject, body, kind);
}

// ---------- catalog ----------

function publicCatalog(db) {
  return db.prepare(
    `SELECT sku, title, description, type, price_cents, currency, regulated
       FROM products WHERE published = 1 AND regulated = 0 AND price_cents IS NOT NULL
       ORDER BY sku`
  ).all().map((p) => ({ ...p, published: true }));
}

// ---------- orders ----------

/**
 * input = { items: [{sku, qty, slot_at?}], customer: {email, name},
 *            consents: {terms_accepted, immediate_supply, withdrawal_loss_ack, service_start_ack} }
 * Prices come ONLY from the database. Client-sent prices are ignored.
 */
function createOrder(cfg, db, input, ctx = {}, now = Date.now()) {
  const customer = input.customer || {};
  const email = requireEmail(customer.email);
  const name = requireText(customer.name, 2, 120, 'invalid_name');
  const consents = input.consents || {};
  if (consents.terms_accepted !== true) throw new HttpError(422, 'terms_not_accepted');

  const rawItems = Array.isArray(input.items) ? input.items : [];
  if (rawItems.length < 1 || rawItems.length > 10) throw new HttpError(422, 'invalid_items');

  const lines = rawItems.map((it) => {
    const qty = Number.isInteger(it.qty) ? it.qty : 1;
    if (qty < 1 || qty > 5) throw new HttpError(422, 'invalid_qty');
    const p = db.prepare('SELECT * FROM products WHERE sku = ?').get(String(it.sku || ''));
    if (!p) throw new HttpError(422, 'unknown_product');
    if (!p.published || p.price_cents === null) throw new HttpError(409, 'product_not_available');
    if (p.regulated) throw new HttpError(403, 'service_not_available');
    if (p.type === 'digital' && qty !== 1) throw new HttpError(422, 'digital_qty_must_be_1');
    let slot = null;
    if (p.type === 'consultation') {
      if (!cfg.consultationsEnabled) throw new HttpError(403, 'service_not_available');
      slot = parseFutureSlot(it.slot_at, now);
    }
    return { p, qty, slot };
  });

  const hasDigital = lines.some((l) => l.p.type === 'digital');
  const hasConsult = lines.some((l) => l.p.type === 'consultation');
  if (hasDigital && !(consents.immediate_supply === true && consents.withdrawal_loss_ack === true)) {
    // Explicit request for immediate supply of digital content and acknowledgement that the
    // right of withdrawal is lost once supply starts (exception under art. L221-28 du Code de la
    // consommation; wording to be validated by counsel).
    throw new HttpError(422, 'digital_consent_required');
  }
  if (hasConsult && consents.service_start_ack !== true) throw new HttpError(422, 'service_consent_required');

  const total = lines.reduce((s, l) => s + l.p.price_cents * l.qty, 0);
  const currency = lines[0].p.currency;
  if (lines.some((l) => l.p.currency !== currency)) throw new HttpError(422, 'mixed_currency');

  return tx(db, () => {
    const orderNumber = genOrderNumber(db, now);
    const consentsRecord = {
      terms_accepted: true,
      terms_version: cfg.termsVersion,
      immediate_supply: hasDigital ? true : null,
      withdrawal_loss_ack: hasDigital ? true : null,
      service_start_ack: hasConsult ? true : null,
      recorded_at: nowIso(now),
    };
    const res = db.prepare(
      `INSERT INTO orders (order_number, status, email, name, total_cents, currency, created_at, consents_json, terms_version, ip_hash)
       VALUES (?,?,?,?,?,?,?,?,?,?)`
    ).run(orderNumber, 'pending_payment', email, name, total, currency, nowIso(now),
      JSON.stringify(consentsRecord), cfg.termsVersion,
      ctx.ip ? sha256(cfg.ipSalt + ctx.ip) : null);
    const orderId = Number(res.lastInsertRowid);
    for (const l of lines) {
      db.prepare('INSERT INTO order_items (order_id, sku, title, type, unit_cents, qty, slot_at) VALUES (?,?,?,?,?,?,?)')
        .run(orderId, l.p.sku, l.p.title, l.p.type, l.p.price_cents, l.qty, l.slot);
    }
    const providerRef = 'tp_' + crypto.randomBytes(12).toString('hex');
    db.prepare('INSERT INTO payments (order_id, provider_ref, status, amount_cents, currency, created_at, updated_at) VALUES (?,?,?,?,?,?,?)')
      .run(orderId, providerRef, 'pending', total, currency, nowIso(now), nowIso(now));
    audit(db, 'order_created', orderNumber, { total_cents: total, items: lines.length });
    return { order_number: orderNumber, total_cents: total, currency, provider_ref: providerRef };
  });
}

function parseFutureSlot(value, now) {
  const t = Date.parse(String(value || ''));
  if (!Number.isFinite(t)) throw new HttpError(422, 'invalid_slot');
  if (t <= now + 60 * 60 * 1000) throw new HttpError(422, 'slot_in_past_or_too_soon');
  return nowIso(t);
}

function getOrderForCustomer(db, orderNumber, email) {
  const order = db.prepare('SELECT * FROM orders WHERE order_number = ?').get(String(orderNumber || ''));
  if (!order || order.email !== requireEmail(email)) throw new HttpError(403, 'identification_failed');
  return order;
}

// ---------- webhooks ----------

/**
 * Verify, de-duplicate and apply a payment provider event.
 * rawBody is the exact bytes that were signed.
 */
function handleWebhook(cfg, db, rawBody, signatureHeader, now = Date.now()) {
  verifySignature(cfg.webhookSecret, rawBody, signatureHeader, Math.floor(now / 1000));
  let evt;
  try {
    evt = JSON.parse(rawBody);
  } catch {
    throw new HttpError(400, 'invalid_json');
  }
  if (!evt || typeof evt.id !== 'string' || typeof evt.type !== 'string' || !evt.data) {
    throw new HttpError(400, 'invalid_event');
  }
  const orderNumber = evt.data.order_number ? String(evt.data.order_number) : null;

  const seen = db.prepare('SELECT result FROM webhook_events WHERE event_id = ?').get(evt.id);
  if (seen) return { duplicate: true, result: seen.result };

  return tx(db, () => {
    let result;
    let status = 200;
    const order = orderNumber ? db.prepare('SELECT * FROM orders WHERE order_number = ?').get(orderNumber) : null;

    if (evt.type === 'payment.succeeded') {
      if (!order) {
        result = 'unknown_order';
      } else if (Number(evt.data.amount_cents) !== order.total_cents || evt.data.currency !== order.currency) {
        result = 'amount_mismatch';
        status = 409;
      } else if (order.status === 'paid' || order.status === 'withdrawn' || order.status === 'refunded') {
        result = 'already_paid';
      } else {
        result = markPaid(cfg, db, order, evt, now);
      }
    } else if (evt.type === 'payment.failed') {
      if (!order) result = 'unknown_order';
      else if (order.status === 'pending_payment') {
        db.prepare("UPDATE orders SET status = 'payment_failed' WHERE id = ?").run(order.id);
        db.prepare("UPDATE payments SET status = 'failed', updated_at = ? WHERE order_id = ? AND status = 'pending'")
          .run(nowIso(now), order.id);
        result = 'payment_failed';
      } else result = 'ignored_state';
    } else if (evt.type === 'refund.succeeded') {
      if (!order) result = 'unknown_order';
      else if (order.status === 'withdrawn' || order.status === 'paid') {
        db.prepare("UPDATE orders SET status = 'refunded' WHERE id = ?").run(order.id);
        db.prepare("UPDATE withdrawals SET status = 'refunded', decided_at = COALESCE(decided_at, ?) WHERE order_id = ? AND status IN ('accepted','refund_pending')")
          .run(nowIso(now), order.id);
        db.prepare("UPDATE payments SET status = 'refunded', updated_at = ? WHERE order_id = ? AND status IN ('succeeded','refund_pending')")
          .run(nowIso(now), order.id);
        result = 'refunded';
      } else result = 'ignored_state';
    } else {
      result = 'ignored_type';
    }

    db.prepare('INSERT INTO webhook_events (event_id, type, order_number, received_at, result) VALUES (?,?,?,?,?)')
      .run(evt.id, evt.type, orderNumber, nowIso(now), result);
    audit(db, 'webhook', orderNumber, { event_id: evt.id, type: evt.type, result });
    return { duplicate: false, result, status };
  });
}

function markPaid(cfg, db, order, evt, now) {
  const t = nowIso(now);
  db.prepare("UPDATE orders SET status = 'paid', paid_at = ? WHERE id = ?").run(t, order.id);
  db.prepare("UPDATE payments SET status = 'succeeded', updated_at = ? WHERE order_id = ?").run(t, order.id);
  const items = db.prepare('SELECT * FROM order_items WHERE order_id = ?').all(order.id);

  const deliveries = [];
  for (const it of items) {
    if (it.type === 'digital') {
      const product = db.prepare('SELECT file_name FROM products WHERE sku = ?').get(it.sku);
      const fileOk = product && product.file_name && fileExists(cfg, product.file_name);
      if (!fileOk) {
        enqueueEmail(db, { to: cfg.seller.contact_email || 'admin', kind: 'admin',
          subject: `Оплачен заказ ${order.order_number}: файл не найден`,
          body: `SKU ${it.sku}: файл отсутствует в private/products. Выдача не выполнена, требуется ручная проверка.` });
        deliveries.push({ sku: it.sku, delivered: false });
        continue;
      }
      const token = crypto.randomBytes(32).toString('base64url');
      db.prepare(`INSERT INTO download_tokens (token_hash, order_id, sku, created_at, expires_at, max_downloads)
                  VALUES (?,?,?,?,?,?)`)
        .run(sha256(token), order.id, it.sku, t, nowIso(now + cfg.downloadTtlDays * DAY_MS), cfg.downloadMaxCount);
      deliveries.push({ sku: it.sku, delivered: true, token });
    } else if (it.type === 'consultation') {
      const ref = 'CN-' + crypto.randomBytes(5).toString('hex').toUpperCase();
      db.prepare(`INSERT INTO consultations (reference, name, email, slot_at, goal, status, created_at, order_id)
                  VALUES (?,?,?,?,?,?,?,?)`)
        .run(ref, order.name, order.email, it.slot_at, null, 'scheduled', t, order.id);
    }
  }

  const invoice = issueInvoice(cfg, db, order.id, now);
  const links = deliveries.filter((d) => d.delivered).map((d) =>
    `Ссылка на скачивание (${d.sku}), действует ${cfg.downloadTtlDays} дн., до ${cfg.downloadMaxCount} загрузок:\n${cfg.publicBaseUrl || ''}/download/${d.token}`);
  enqueueEmail(db, {
    to: order.email, kind: 'order_confirmation',
    subject: `Заказ ${order.order_number} оплачен`,
    body: [
      `Здравствуйте, ${order.name}!`,
      `Заказ ${order.order_number} на сумму ${(order.total_cents / 100).toFixed(2)} ${order.currency} оплачен.`,
      invoice.number ? `Счёт № ${invoice.number}.` : `Счёт сформирован как черновик: реквизиты продавца ещё не подтверждены.`,
      ...links,
      '',
      'Право на отказ от цифрового содержимого: если вы попросили немедленное предоставление и начали загрузку, право на отказ утрачивается (см. условия).',
      'Отказ от договора: форма на сайте, сохранится подтверждение на почте.',
    ].join('\n\n'),
  });
  return 'paid';
}

function fileExists(cfg, fileName) {
  if (!/^[a-z0-9][a-z0-9._-]{0,120}\.pdf$/i.test(fileName)) return false;
  return fs.existsSync(path.join(cfg.privateDir, 'products', fileName));
}

// ---------- downloads ----------

function resolveDownload(cfg, db, token, now = Date.now()) {
  if (typeof token !== 'string' || token.length < 20 || token.length > 100) throw new HttpError(404, 'not_found');
  const row = db.prepare('SELECT * FROM download_tokens WHERE token_hash = ?').get(sha256(token));
  if (!row) throw new HttpError(404, 'not_found');
  if (row.revoked_at) throw new HttpError(410, 'revoked');
  if (Date.parse(row.expires_at) < now) throw new HttpError(410, 'expired');
  const product = db.prepare('SELECT file_name FROM products WHERE sku = ?').get(row.sku);
  if (!product || !fileExists(cfg, product.file_name)) throw new HttpError(503, 'file_unavailable');

  // Atomic counter increment: only succeeds while under the limit.
  const upd = db.prepare('UPDATE download_tokens SET downloads = downloads + 1 WHERE token_hash = ? AND downloads < max_downloads AND revoked_at IS NULL')
    .run(row.token_hash);
  if (upd.changes !== 1) throw new HttpError(410, 'download_limit');
  audit(db, 'download', String(row.order_id), { sku: row.sku });
  return { filePath: path.join(cfg.privateDir, 'products', product.file_name), fileName: product.file_name };
}

// ---------- invoices ----------

function sellerMissing(cfg) {
  return Object.entries(cfg.seller).filter(([, v]) => !v).map(([k]) => k);
}

function issueInvoice(cfg, db, orderId, now = Date.now()) {
  const existing = db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(orderId);
  if (existing) return existing;
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  const items = db.prepare('SELECT * FROM order_items WHERE order_id = ?').all(orderId);
  const missing = sellerMissing(cfg);
  const status = missing.length === 0 ? 'final' : 'draft';
  const number = status === 'final' ? `AE-${new Date(now).getUTCFullYear()}-${String(nextCounter(db, 'invoice')).padStart(6, '0')}` : null;
  const html = renderInvoiceHtml({ cfg, order, items, number, status, missing, now });
  db.prepare(`INSERT INTO invoices (number, order_id, status, issued_at, total_cents, currency, html, missing_fields)
              VALUES (?,?,?,?,?,?,?,?)`)
    .run(number, orderId, status, nowIso(now), order.total_cents, order.currency, html, JSON.stringify(missing));
  return db.prepare('SELECT * FROM invoices WHERE order_id = ?').get(orderId);
}

/** Convert every draft invoice to final once seller details are complete. Numbers are gap-free. */
function finalizeInvoices(cfg, db, now = Date.now()) {
  if (sellerMissing(cfg).length) throw new HttpError(409, 'seller_details_incomplete');
  return tx(db, () => {
    const drafts = db.prepare("SELECT i.*, o.order_number FROM invoices i JOIN orders o ON o.id = i.order_id WHERE i.status = 'draft' ORDER BY i.id").all();
    for (const inv of drafts) {
      const number = `AE-${new Date(now).getUTCFullYear()}-${String(nextCounter(db, 'invoice')).padStart(6, '0')}`;
      const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(inv.order_id);
      const items = db.prepare('SELECT * FROM order_items WHERE order_id = ?').all(inv.order_id);
      const html = renderInvoiceHtml({ cfg, order, items, number, status: 'final', missing: [], now });
      db.prepare("UPDATE invoices SET number = ?, status = 'final', html = ?, missing_fields = '[]' WHERE id = ?").run(number, html, inv.id);
    }
    audit(db, 'invoices_finalized', null, { count: drafts.length });
    return drafts.length;
  });
}

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function renderInvoiceHtml({ cfg, order, items, number, status, missing, now }) {
  const s = cfg.seller;
  const val = (k, label) => s[k] ? esc(s[k]) : `<span class="missing">[НЕ ЗАПОЛНЕНО: ${esc(label)}]</span>`;
  const rows = items.map((it) => `<tr><td>${esc(it.title)}</td><td>${it.qty}</td><td>${(it.unit_cents / 100).toFixed(2)}</td><td>${((it.unit_cents * it.qty) / 100).toFixed(2)}</td></tr>`).join('');
  const banner = status === 'draft'
    ? `<p class="draft">ЧЕРНОВИК. Документ не является счётом, пока не заполнены: ${esc(missing.join(', '))}.</p>` : '';
  return `<!doctype html><html lang="fr"><meta charset="utf-8"><title>${esc(number || 'Brouillon')}</title>
<body style="font-family:sans-serif;color:#2E2427">
${banner}
<h1>Facture ${number ? esc(number) : '(brouillon)'}</h1>
<p>Date : ${esc(nowIsoDate(now))} — Référence commande : ${esc(order.order_number)}</p>
<h3>Vendeur</h3>
<p>Dénomination : ${val('legal_name', 'dénomination')}<br>Forme juridique : ${val('legal_form', 'forme juridique')}<br>SIREN : ${val('siren', 'SIREN')}<br>Adresse : ${val('address', 'adresse')}<br>Statut fiscal / TVA : ${val('tax_status', 'statut fiscal')} / ${val('vat_number', 'numéro de TVA')}<br>Contact : ${val('contact_email', 'contact')}</p>
<h3>Client</h3><p>${esc(order.name)} — ${esc(order.email)}</p>
<table border="1" cellpadding="6" cellspacing="0"><tr><th>Désignation</th><th>Qté</th><th>PU (${esc(order.currency)})</th><th>Total</th></tr>${rows}</table>
<p><strong>Total TTC : ${(order.total_cents / 100).toFixed(2)} ${esc(order.currency)}</strong></p>
</body></html>`;
}

const nowIsoDate = (ms) => new Date(ms).toISOString().slice(0, 10);

// ---------- withdrawals / cancellations ----------

const WITHDRAWAL_TYPES = ['withdrawal', 'consultation_cancel', 'refund_request', 'subscription_cancel'];

function createWithdrawal(cfg, db, input, now = Date.now()) {
  const type = String(input.type || '');
  if (!WITHDRAWAL_TYPES.includes(type)) throw new HttpError(422, 'invalid_type');
  if (input.confirm !== true) throw new HttpError(422, 'confirmation_required');
  const reason = input.reason ? requireText(input.reason, 0, 500, 'reason_too_long') : null;
  const email = requireEmail(input.email);

  return tx(db, () => {
    let order = null;
    let consult = null;
    if (type === 'consultation_cancel') {
      consult = db.prepare('SELECT * FROM consultations WHERE reference = ? AND email = ?')
        .get(String(input.consultation_reference || ''), email);
      if (!consult) throw new HttpError(403, 'identification_failed');
    } else {
      order = getOrderForCustomer(db, input.order_number, email);
    }

    const reference = 'WD-' + crypto.randomBytes(5).toString('hex').toUpperCase();
    let status;
    let note = null;
    let refundDue = null;
    let revoke = false;

    if (type === 'withdrawal') {
      if (order.status !== 'paid' || !order.paid_at) {
        status = 'declined_not_paid';
        note = 'Заказ не оплачен или уже возвращён: отказ не применим.';
      } else if (now - Date.parse(order.paid_at) > cfg.withdrawalDays * DAY_MS) {
        status = 'declined_expired';
        note = `Срок ${cfg.withdrawalDays} дней с момента заключения договора истёк.`;
      } else {
        const digital = db.prepare("SELECT COUNT(*) AS n FROM order_items WHERE order_id = ? AND type = 'digital'").get(order.id).n > 0;
        const consumed = db.prepare('SELECT COUNT(*) AS n FROM download_tokens WHERE order_id = ? AND downloads > 0').get(order.id).n > 0;
        const consent = JSON.parse(order.consents_json);
        if (digital && consumed && consent.immediate_supply === true && consent.withdrawal_loss_ack === true) {
          status = 'declined_waiver_consumed';
          note = 'Вы просили немедленно предоставить цифровое содержимое и начали загрузку: право на отказ утрачено. Если файл неисправен, оформите обращение «Возврат / дефект».';
        } else {
          status = 'accepted';
          revoke = true;
          refundDue = nowIso(now + 14 * DAY_MS);
          note = 'Отказ принят. Возврат средств в течение 14 дней с даты уведомления.';
          db.prepare("UPDATE orders SET status = 'withdrawn' WHERE id = ?").run(order.id);
          db.prepare("UPDATE payments SET status = 'refund_pending', updated_at = ? WHERE order_id = ? AND status = 'succeeded'")
            .run(nowIso(now), order.id);
        }
      }
    } else if (type === 'consultation_cancel') {
      if (consult.status === 'cancelled') throw new HttpError(409, 'already_cancelled');
      const hoursLeft = (Date.parse(consult.slot_at) - now) / 3600000;
      if (hoursLeft >= cfg.consultationFreeRescheduleHours) {
        status = 'rescheduled_free';
        note = 'Отмена за 24 часа и более: бесплатный перенос.';
      } else if (!consult.reschedule_used) {
        status = 'rescheduled_free_late';
        note = 'Поздняя отмена: один бесплатный перенос.';
        db.prepare('UPDATE consultations SET reschedule_used = 1 WHERE id = ?').run(consult.id);
      } else {
        status = 'pending_review';
        note = 'Повторная поздняя отмена: индивидуальное рассмотрение.';
      }
    } else if (type === 'refund_request') {
      status = 'pending_review';
      note = 'Обращение о возврате передано администрации.';
    } else {
      status = 'pending_review';
      note = 'Запрос на прекращение подписки передан администрации (подписки в каталоге пока не подключены).';
    }

    const statement = {
      reference,
      type,
      status,
      created_at: nowIso(now),
      order_number: order ? order.order_number : null,
      consultation_reference: consult ? consult.reference : null,
      email,
      reason,
      note,
      refund_due_at: refundDue,
      terms_version: cfg.termsVersion,
    };
    const statementJson = JSON.stringify(statement);
    const hash = sha256(statementJson);
    db.prepare(`INSERT INTO withdrawals (reference, order_id, consultation_id, type, status, email, reason, created_at,
                  statement_json, statement_hash, refund_due_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)`)
      .run(reference, order ? order.id : null, consult ? consult.id : null, type, status, email, reason,
        statement.created_at, statementJson, hash, refundDue);

    if (revoke) {
      db.prepare('UPDATE download_tokens SET revoked_at = ? WHERE order_id = ? AND revoked_at IS NULL').run(nowIso(now), order.id);
    }

    // Durable-medium confirmation: the statement and its SHA-256 hash are emailed to the customer.
    enqueueEmail(db, {
      to: email, kind: 'withdrawal_confirmation',
      subject: `Подтверждение обращения ${reference}`,
      body: `Ваше обращение получено ${statement.created_at}.\nТип: ${type}\nСтатус: ${status}\n${note}\n\nПолный текст обращения (JSON):\n${statementJson}\n\nSHA-256: ${hash}\nСохраните это письмо как подтверждение на долговечном носителе.`,
    });
    enqueueEmail(db, { to: cfg.seller.contact_email || 'admin', kind: 'admin',
      subject: `Новое обращение ${reference} (${type}, ${status})`, body: `Заказ/консультация: ${statement.order_number || statement.consultation_reference}` });
    audit(db, 'withdrawal_created', reference, { type, status });
    return { reference, type, status, note, refund_due_at: refundDue, statement_hash: hash, statement };
  });
}

// ---------- consultations ----------

function createConsultation(cfg, db, input, now = Date.now()) {
  if (!cfg.consultationsEnabled) throw new HttpError(403, 'service_not_available');
  const name = requireText(input.name, 2, 120, 'invalid_name');
  const email = requireEmail(input.email);
  const goal = input.goal ? requireText(input.goal, 0, 300, 'goal_too_long') : '';
  if (MEDICAL_RE.test(goal)) throw new HttpError(422, 'medical_data_not_allowed');
  if (input.consent_no_medical !== true) throw new HttpError(422, 'consent_required');
  const slot = parseFutureSlot(input.slot_at, now);
  return tx(db, () => {
    const reference = 'CN-' + crypto.randomBytes(5).toString('hex').toUpperCase();
    db.prepare(`INSERT INTO consultations (reference, name, email, slot_at, goal, status, created_at) VALUES (?,?,?,?,?,?,?)`)
      .run(reference, name, email, slot, goal || null, 'requested', nowIso(now));
    enqueueEmail(db, { to: email, kind: 'consultation_confirmation', subject: `Запрос на консультацию ${reference}`,
      body: `Запрос получен. Номер: ${reference}. Желаемое время: ${slot}. Подтверждение времени придёт отдельным письмом.` });
    audit(db, 'consultation_requested', reference, null);
    return { reference, slot_at: slot, status: 'requested' };
  });
}

// ---------- admin ----------

function decideWithdrawal(cfg, db, reference, decision, note, now = Date.now()) {
  if (!['processed', 'rejected'].includes(decision)) throw new HttpError(422, 'invalid_decision');
  return tx(db, () => {
    const w = db.prepare('SELECT * FROM withdrawals WHERE reference = ?').get(reference);
    if (!w) throw new HttpError(404, 'not_found');
    if (!['pending_review'].includes(w.status)) throw new HttpError(409, 'not_pending');
    const newStatus = decision === 'processed' ? 'accepted' : 'rejected';
    db.prepare('UPDATE withdrawals SET status = ?, admin_note = ?, decided_at = ? WHERE id = ?')
      .run(newStatus, note ? String(note).slice(0, 500) : null, nowIso(now), w.id);
    if (w.order_id && decision === 'processed' && w.type === 'refund_request') {
      db.prepare("UPDATE payments SET status = 'refund_pending', updated_at = ? WHERE order_id = ? AND status = 'succeeded'")
        .run(nowIso(now), w.order_id);
      db.prepare("UPDATE withdrawals SET refund_due_at = ? WHERE id = ?").run(nowIso(now + 14 * DAY_MS), w.id);
    }
    if (w.email) {
      enqueueEmail(db, { to: w.email, kind: 'withdrawal_decision', subject: `Решение по обращению ${reference}`,
        body: `Статус обращения ${reference}: ${newStatus}.\n${note || ''}` });
    }
    audit(db, 'withdrawal_decided', reference, { decision });
    return { reference, status: newStatus };
  });
}

/**
 * TEST MODE ONLY: issue a refund through the test provider path.
 * Sends a properly signed refund.succeeded event through the same webhook handler.
 */
function testRefund(cfg, db, reference, now = Date.now()) {
  if (cfg.paymentMode !== 'test') throw new HttpError(403, 'live_refunds_disabled');
  const w = db.prepare('SELECT w.*, o.order_number FROM withdrawals w JOIN orders o ON o.id = w.order_id WHERE w.reference = ?').get(reference);
  if (!w) throw new HttpError(404, 'not_found');
  // Replays are allowed: the same event id returns duplicate:true instead of refunding twice.
  if (!['accepted', 'refunded'].includes(w.status)) throw new HttpError(409, 'not_accepted');
  const evt = { id: 'evt_refund_' + reference, type: 'refund.succeeded', data: { order_number: w.order_number } };
  const body = JSON.stringify(evt);
  const { signPayload } = require('./payments');
  return handleWebhook(cfg, db, body, signPayload(cfg.webhookSecret, body, Math.floor(now / 1000)), now);
}

function anonymizeOld(cfg, db, now = Date.now()) {
  const orderCut = nowIso(now - cfg.orderRetentionMonths * 30 * DAY_MS);
  const counts = { orders: 0, withdrawals: 0, consultations: 0 };
  tx(db, () => {
    counts.orders = db.prepare("UPDATE orders SET email = '[anonymized]', name = '[anonymized]', anonymized_at = ? WHERE created_at < ? AND anonymized_at IS NULL")
      .run(nowIso(now), orderCut).changes;
    const ws = db.prepare('SELECT id, statement_json FROM withdrawals WHERE created_at < ? AND anonymized_at IS NULL').all(orderCut);
    for (const w of ws) {
      const s = JSON.parse(w.statement_json);
      s.email = '[anonymized]';
      s.reason = null;
      db.prepare('UPDATE withdrawals SET email = ?, reason = NULL, statement_json = ?, anonymized_at = ? WHERE id = ?')
        .run('[anonymized]', JSON.stringify(s), nowIso(now), w.id);
    }
    counts.withdrawals = ws.length;
    counts.consultations = db.prepare("UPDATE consultations SET name = '[anonymized]', email = '[anonymized]', goal = NULL, anonymized_at = ? WHERE created_at < ? AND anonymized_at IS NULL")
      .run(nowIso(now), orderCut).changes;
    audit(db, 'retention_run', null, counts);
  });
  // Invoices and payment totals are kept for accounting (10 years). Nothing here deletes them.
  return counts;
}

module.exports = {
  HttpError, createOrder, getOrderForCustomer, handleWebhook, resolveDownload,
  issueInvoice, finalizeInvoices, createWithdrawal, createConsultation,
  decideWithdrawal, testRefund, anonymizeOld, publicCatalog, renderInvoiceHtml,
  sellerMissing, esc, sha256, MEDICAL_RE,
};
