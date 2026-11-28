// Bank transfer to the owner's professional account (Revolut Pro), confirmed MANUALLY by the owner.
// Rules:
//  - The details live in a git-ignored file (BANK_TRANSFER_FILE, default private/bank-transfer.json). Never in the repo.
//  - A transfer order is NOT paid when the buyer chooses it, nor when the buyer says "I have paid", nor on a screenshot.
//    It becomes paid only after the owner checks the account statement and confirms amount, currency and the bank reference.
//  - Buyers see only what they need to pay: beneficiary, IBAN, BIC, bank and the order reference.

import { readFileSync, existsSync } from 'node:fs';

export class BankTransferError extends Error {
  constructor(message) { super(message); this.name = 'BankTransferError'; }
}

/** ISO 13616 check: move the first four characters to the end, letters to numbers, mod 97 must equal 1. */
export function isValidIban(raw) {
  const iban = String(raw || '').replace(/\s+/g, '').toUpperCase();
  if (!/^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$/.test(iban)) return false;
  const rearranged = iban.slice(4) + iban.slice(0, 4);
  let remainder = 0;
  for (const ch of rearranged) {
    const digits = /[A-Z]/.test(ch) ? String(ch.charCodeAt(0) - 55) : ch;
    for (const d of digits) remainder = (remainder * 10 + Number(d)) % 97;
  }
  return remainder === 1;
}

export const isValidBic = (raw) => /^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$/.test(String(raw || '').toUpperCase());

/**
 * Load and validate the private details. Returns null when the file is absent (the channel stays off).
 * Throws BankTransferError when the file exists but is wrong: a wrong IBAN must never reach a buyer.
 */
export function loadBankDetails(file) {
  if (!file || !existsSync(file)) return null;
  let d;
  try { d = JSON.parse(readFileSync(file, 'utf8')); } catch { throw new BankTransferError('bank-transfer file is not valid JSON'); }
  for (const k of ['beneficiary', 'iban', 'bic', 'bankName', 'bankAddress']) {
    if (typeof d[k] !== 'string' || !d[k].trim()) throw new BankTransferError(`bank-transfer: ${k} is missing`);
  }
  if (!isValidIban(d.iban)) throw new BankTransferError('bank-transfer: IBAN failed the checksum (ISO 13616)');
  if (!isValidBic(d.bic)) throw new BankTransferError('bank-transfer: BIC is malformed');
  if (d.correspondentBic && !isValidBic(d.correspondentBic)) throw new BankTransferError('bank-transfer: correspondent BIC is malformed');
  return {
    beneficiary: d.beneficiary.trim(),
    iban: d.iban.replace(/\s+/g, '').toUpperCase(),
    bic: d.bic.trim().toUpperCase(),
    bankName: d.bankName.trim(),
    bankAddress: d.bankAddress.trim(),
    correspondentBic: d.correspondentBic ? d.correspondentBic.trim().toUpperCase() : null,
  };
}

/** Reference the buyer must put in the transfer label. Derived from the order id, so it is unique and not guessable. */
export const transferReference = (orderId) => `AE-${String(orderId).slice(0, 10).toUpperCase()}`;

/** What the buyer sees. Deliberately contains no owner-only fields. */
export function buyerView(details, { orderId, amountCents, currency }) {
  return {
    beneficiary: details.beneficiary,
    iban: details.iban,
    bic: details.bic,
    bank_name: details.bankName,
    bank_address: details.bankAddress,
    reference: transferReference(orderId),
    amount_cents: amountCents,
    currency,
  };
}
