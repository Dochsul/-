'use strict';

const path = require('path');
const crypto = require('crypto');

const ROOT = path.resolve(__dirname, '..');

function env(name, def) {
  const v = process.env[name];
  return v === undefined || v === '' ? def : v;
}

function num(name, def) {
  const n = Number(env(name, def));
  if (!Number.isFinite(n)) throw new Error(`${name} must be a number`);
  return n;
}

function bool(name, def) {
  return env(name, def ? '1' : '0') === '1';
}

/**
 * Build runtime configuration.
 *
 * Safety rules enforced here:
 *  - PAYMENT_MODE must be "test". Any other value aborts startup: this build
 *    contains no live payment adapter and must not pretend to have one.
 *  - Seller identity fields are NOT invented. If an env var is missing the
 *    value is null, and invoices are issued as drafts until all are set.
 */
function loadConfig(overrides = {}) {
  const paymentMode = env('PAYMENT_MODE', 'test');
  if (paymentMode !== 'test') {
    throw new Error('PAYMENT_MODE must be "test": live payments are not enabled in this build');
  }

  let webhookSecret = env('PAYMENT_WEBHOOK_SECRET', null);
  let ephemeralSecret = false;
  if (!webhookSecret) {
    // Test-only fallback: a random per-process secret. Never a fixed default.
    webhookSecret = crypto.randomBytes(32).toString('hex');
    ephemeralSecret = true;
  }

  return {
    root: ROOT,
    publicDir: path.join(ROOT, 'public'),
    port: num('PORT', 8080),
    publicBaseUrl: env('PUBLIC_BASE_URL', 'http://localhost:8080'),
    rateLimitScale: 1,
    dataDir: env('DATA_DIR', path.join(ROOT, 'data')),
    // Paid files live OUTSIDE the public web root. They are never served directly.
    privateDir: env('PRIVATE_DIR', path.join(ROOT, 'private')),
    paymentMode,
    webhookSecret,
    ephemeralSecret,
    adminToken: env('ADMIN_TOKEN', null),
    ipSalt: crypto.randomBytes(16).toString('hex'),
    downloadTtlDays: num('DOWNLOAD_TTL_DAYS', 7),
    downloadMaxCount: num('DOWNLOAD_MAX_COUNT', 5),
    withdrawalDays: 14,
    consultationFreeRescheduleHours: 24,
    orderRetentionMonths: 12,
    accountingRetentionYears: 10,
    consultationsEnabled: bool('FEATURE_CONSULTATIONS', false),
    termsVersion: env('TERMS_VERSION', 'DRAFT-2026-11'),
    seller: {
      legal_name: env('SELLER_LEGAL_NAME', null),
      legal_form: env('SELLER_LEGAL_FORM', null),
      siren: env('SELLER_SIREN', null),
      address: env('SELLER_ADDRESS', null),
      tax_status: env('SELLER_TAX_STATUS', null),
      vat_number: env('SELLER_VAT_NUMBER', null),
      contact_email: env('SELLER_CONTACT_EMAIL', null),
    },
    ...overrides,
  };
}

module.exports = { loadConfig, ROOT };
