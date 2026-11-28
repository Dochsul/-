// Online withdrawal function (droit de rétractation / renonciation en ligne) and related requests.
// Every request is stored, confirmed to the buyer by e-mail (durable medium) with a SHA-256 of the statement,
// and handled by the owner. Refunds are NOT sent by this code: they are made in the provider's dashboard and
// recorded with scripts/record-refund.mjs (the existing, tested path). This keeps the 14-day deadline visible to the owner.
// Legal wording: the consumer-law basis is to be checked by a lawyer against Légifrance before publication.
import { createHash, randomBytes } from 'node:crypto';
import { enqueue } from './outbox.mjs';

export const WITHDRAWAL_DAYS = 14;
export const WITHDRAWAL_TYPES = ['withdrawal', 'refund_request', 'consultation_cancel', 'subscription_cancel'];
const DAY_MS = 24 * 60 * 60 * 1000;
const EMAIL_RE = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,24}$/;

export class WithdrawalError extends Error {
  constructor(status, code) { super(code); this.status = status; }
}

export const sha256 = (s) => createHash('sha256').update(s).digest('hex');

const CONFIRM = {
  ru: { subject: 'Подтверждение обращения', intro: 'Ваше обращение получено.', hash: 'Контрольная сумма текста обращения (SHA-256)', keep: 'Сохраните это письмо как подтверждение на долговечном носителе.' },
  fr: { subject: 'Confirmation de votre demande', intro: 'Votre demande a bien été reçue.', hash: 'Empreinte du texte de la demande (SHA-256)', keep: 'Conservez ce courriel comme confirmation sur support durable.' },
  en: { subject: 'Confirmation of your request', intro: 'Your request has been received.', hash: 'SHA-256 of the request text', keep: 'Keep this e-mail as a confirmation on a durable medium.' },
};

/**
 * input: { orderId, email, type, reason?, confirm: true }
 * Throws WithdrawalError with an HTTP status on refusal.
 */
export function submitWithdrawal(db, cfg, input, { now = new Date(), locale = 'ru' } = {}) {
  if (!WITHDRAWAL_TYPES.includes(input.type)) throw new WithdrawalError(422, 'invalid_type');
  if (input.confirm !== true) throw new WithdrawalError(422, 'confirmation_required');
  const orderId = String(input.orderId || '');
  if (!/^[a-f0-9]{24}$/.test(orderId)) throw new WithdrawalError(422, 'invalid_order');
  const email = String(input.email || '').trim().toLowerCase();
  if (!EMAIL_RE.test(email) || email.length > 254) throw new WithdrawalError(422, 'invalid_email');
  const reason = input.reason == null || String(input.reason).trim() === '' ? null : String(input.reason).trim();
  if (reason && reason.length > 500) throw new WithdrawalError(422, 'reason_too_long');

  // Identification: order number AND the buyer's e-mail must match. The same generic refusal for both.
  const order = db.prepare('SELECT * FROM orders WHERE id = ?').get(orderId);
  if (!order || order.email.toLowerCase() !== email) throw new WithdrawalError(403, 'identification_failed');

  const items = JSON.parse(order.items_json);
  if (input.type === 'consultation_cancel' && !items.some((i) => i.kind === 'consultation')) {
    throw new WithdrawalError(422, 'no_consultation_in_order');
  }
  if (input.type === 'subscription_cancel' && !items.some((i) => i.kind === 'subscription')) {
    throw new WithdrawalError(422, 'no_subscription_in_order');
  }

  const nowMs = now.getTime();
  let status;
  let note;
  let refundDue = null;
  let revoke = false;

  if (input.type === 'withdrawal') {
    const digital = items.some((i) => (i.files || []).length > 0);
    const downloadsStarted = db.prepare('SELECT COALESCE(SUM(download_count), 0) AS n FROM downloads WHERE order_id = ?').get(orderId).n > 0;
    if (order.status !== 'paid' || !order.paid_at) {
      status = 'declined_not_paid';
      note = 'Заказ не оплачен или уже возвращён: отказ не применим.';
    } else if (nowMs - Date.parse(order.paid_at) > WITHDRAWAL_DAYS * DAY_MS) {
      status = 'declined_expired';
      note = `Срок ${WITHDRAWAL_DAYS} дней истёк.`;
    } else if (digital && downloadsStarted && order.digital_waiver_at) {
      status = 'declined_waiver_consumed';
      note = 'Вы просили немедленно предоставить цифровой продукт и начали загрузку: право на отказ утрачено. Если файл неисправен, оформите обращение «Возврат».';
    } else {
      status = 'accepted';
      note = `Отказ принят. Возврат средств необходимо провести в течение ${WITHDRAWAL_DAYS} дней с даты этого уведомления.`;
      refundDue = new Date(nowMs + WITHDRAWAL_DAYS * DAY_MS).toISOString();
      revoke = true;
    }
  } else if (input.type === 'refund_request') {
    status = 'pending_review';
    note = 'Обращение о возврате передано владельцу.';
  } else {
    status = 'pending_review';
    note = 'Запрос передан владельцу для рассмотрения.';
  }

  const reference = 'WD-' + randomBytes(5).toString('hex').toUpperCase();
  const createdAt = now.toISOString();
  const statement = {
    reference, type: input.type, status, created_at: createdAt, order_id: orderId,
    email, reason, note, refund_due_at: refundDue,
  };
  const statementJson = JSON.stringify(statement);
  const hash = sha256(statementJson);

  db.exec('BEGIN IMMEDIATE');
  try {
    db.prepare(`INSERT INTO withdrawals (reference, order_id, type, status, email, reason, created_at, statement_json, statement_sha256, refund_due_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)`)
      .run(reference, orderId, input.type, status, email, reason, createdAt, statementJson, hash, refundDue);
    if (revoke) db.prepare('UPDATE downloads SET revoked = 1 WHERE order_id = ?').run(orderId);
    const t = CONFIRM[locale] || CONFIRM.en;
    enqueue(db, {
      kind: 'withdrawal_confirmation', recipient: email, subject: `${t.subject} ${reference}`,
      body: `${t.intro}\n\nНомер: ${reference}\nТип: ${input.type}\nСтатус: ${status}\n${note}\n\n${statementJson}\n\n${t.hash}: ${hash}\n${t.keep}`,
      relatedId: reference,
    });
    enqueue(db, {
      kind: 'withdrawal_owner', recipient: cfg.ownerEmail || 'owner', subject: `Обращение ${reference}: ${input.type} (${status})`,
      body: `Заказ ${orderId}. ${refundDue ? `Возврат до ${refundDue}.` : ''} Причина: ${reason || '—'}`,
      relatedId: reference,
    });
    db.exec('COMMIT');
  } catch (e) {
    db.exec('ROLLBACK');
    throw e;
  }
  return { reference, type: input.type, status, note, refund_due_at: refundDue, statement_sha256: hash };
}

/** Owner decision on an open request. Refunds themselves are recorded via scripts/record-refund.mjs. */
export function decideWithdrawal(db, reference, decision, note, now = new Date()) {
  if (!['accept', 'reject', 'refund_recorded'].includes(decision)) throw new WithdrawalError(422, 'invalid_decision');
  const w = db.prepare('SELECT * FROM withdrawals WHERE reference = ?').get(String(reference));
  if (!w) throw new WithdrawalError(404, 'not_found');
  let next;
  if (decision === 'accept' && w.status === 'pending_review') next = 'accepted';
  else if (decision === 'reject' && w.status === 'pending_review') next = 'rejected';
  else if (decision === 'refund_recorded' && w.status === 'accepted') next = 'refund_recorded';
  else throw new WithdrawalError(409, 'invalid_transition');
  db.prepare('UPDATE withdrawals SET status = ?, admin_note = ?, decided_at = ? WHERE reference = ?')
    .run(next, note ? String(note).slice(0, 500) : null, now.toISOString(), w.reference);
  enqueue(db, { kind: 'withdrawal_decision', recipient: w.email, subject: `Решение по обращению ${w.reference}`,
    body: `Статус обращения ${w.reference}: ${next}.${note ? `\n${note}` : ''}`, relatedId: w.reference });
  return { reference: w.reference, status: next };
}

export function listWithdrawals(db, limit = 100) {
  return db.prepare(`SELECT reference, order_id, type, status, email, reason, created_at, refund_due_at, decided_at, admin_note
    FROM withdrawals ORDER BY created_at DESC LIMIT ?`).all(limit);
}
