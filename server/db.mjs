// SQLite storage (node:sqlite, built into Node 22). Schema is created on start; no ORM, no dependencies.
// Personal data kept to the minimum: contact details of leads and buyers. IPs are stored only as salted hashes.

import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

export function openDb(file) {
  if (file !== ':memory:') mkdirSync(dirname(file), { recursive: true });
  const db = new DatabaseSync(file);
  db.exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 3000;');
  db.exec(`
    CREATE TABLE IF NOT EXISTS leads (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      locale TEXT NOT NULL,
      name TEXT NOT NULL,
      email TEXT NOT NULL,
      phone TEXT,
      topic TEXT NOT NULL,
      message TEXT,
      consent_at TEXT NOT NULL,
      ip_hash TEXT,
      status TEXT NOT NULL DEFAULT 'new'
    );
    CREATE TABLE IF NOT EXISTS orders (
      id TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      locale TEXT NOT NULL,
      email TEXT NOT NULL,
      items_json TEXT NOT NULL,
      amount_cents INTEGER NOT NULL,
      currency TEXT NOT NULL,
      status TEXT NOT NULL,
      provider TEXT,
      provider_session_id TEXT UNIQUE,
      customer_country TEXT,
      terms_accepted_at TEXT NOT NULL,
      digital_waiver_at TEXT NOT NULL,
      paid_at TEXT
    );
    CREATE TABLE IF NOT EXISTS downloads (
      token_hash TEXT PRIMARY KEY,
      order_id TEXT NOT NULL REFERENCES orders(id),
      sku TEXT NOT NULL,
      created_at TEXT NOT NULL,
      expires_at TEXT NOT NULL,
      max_downloads INTEGER NOT NULL,
      download_count INTEGER NOT NULL DEFAULT 0,
      revoked INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS processed_events (
      event_id TEXT PRIMARY KEY,
      type TEXT NOT NULL,
      received_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS outbox (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      created_at TEXT NOT NULL,
      kind TEXT NOT NULL,
      recipient TEXT NOT NULL,
      subject TEXT NOT NULL,
      body TEXT NOT NULL,
      related_id TEXT,
      status TEXT NOT NULL DEFAULT 'pending',
      attempts INTEGER NOT NULL DEFAULT 0,
      last_error TEXT,
      sent_at TEXT
    );
    CREATE INDEX IF NOT EXISTS outbox_status ON outbox(status, id);
    -- Accounting ledger. Amounts in minor units of the order currency. One row per provider payment / refund.
    CREATE TABLE IF NOT EXISTS payments (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id TEXT NOT NULL REFERENCES orders(id),
      provider TEXT NOT NULL,
      provider_payment_id TEXT NOT NULL UNIQUE,
      amount_cents INTEGER NOT NULL,
      currency TEXT NOT NULL,
      fee_cents INTEGER,               -- NULL until the provider reports the fee (reconcile before closing books)
      net_cents INTEGER,
      fee_currency TEXT,               -- settlement currency of fee/net (may differ from the order currency)
      status TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS refunds (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id TEXT NOT NULL REFERENCES orders(id),
      provider TEXT NOT NULL,
      provider_refund_id TEXT NOT NULL UNIQUE,
      amount_cents INTEGER NOT NULL,
      currency TEXT NOT NULL,
      reason TEXT,
      created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS payments_created ON payments(created_at);
    -- Owner admin sessions: only a SHA-256 of the token is stored.
    CREATE TABLE IF NOT EXISTS admin_sessions (
      token_hash TEXT PRIMARY KEY,
      created_at TEXT NOT NULL,
      expires_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS refunds_created ON refunds(created_at);

    -- Online withdrawal / refund / cancellation requests. The statement is kept with its SHA-256.
    CREATE TABLE IF NOT EXISTS withdrawals (
      reference TEXT PRIMARY KEY,
      order_id TEXT REFERENCES orders(id),
      type TEXT NOT NULL,
      status TEXT NOT NULL,
      email TEXT NOT NULL,
      reason TEXT,
      created_at TEXT NOT NULL,
      statement_json TEXT NOT NULL,
      statement_sha256 TEXT NOT NULL,
      refund_due_at TEXT,
      decided_at TEXT,
      admin_note TEXT
    );
    CREATE INDEX IF NOT EXISTS withdrawals_order ON withdrawals(order_id);
    -- Sequential counters (gap-free invoice numbers are taken inside a transaction).
    CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
    -- Invoices: one per paid order. status 'draft' until the seller's legal details are complete.
    -- Credit notes (avoirs) for refunds. Numbered in their own gap-free series. One per provider refund.
    CREATE TABLE IF NOT EXISTS credit_notes (
      refund_ref TEXT PRIMARY KEY,
      number TEXT NOT NULL UNIQUE,
      order_id TEXT NOT NULL REFERENCES orders(id),
      invoice_number TEXT NOT NULL,
      issued_at TEXT NOT NULL,
      amount_cents INTEGER NOT NULL,
      currency TEXT NOT NULL,
      html TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS invoices (
      order_id TEXT PRIMARY KEY REFERENCES orders(id),
      number TEXT UNIQUE,
      status TEXT NOT NULL CHECK (status IN ('final','draft')),
      issued_at TEXT NOT NULL,
      total_cents INTEGER NOT NULL,
      currency TEXT NOT NULL,
      missing TEXT NOT NULL,
      html TEXT NOT NULL
    );

    -- Issued documents are immutable: a final invoice or any credit note cannot be changed or deleted.
    CREATE TRIGGER IF NOT EXISTS invoices_final_no_update BEFORE UPDATE ON invoices WHEN OLD.status = 'final'
      BEGIN SELECT RAISE(ABORT, 'final invoice is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS invoices_final_no_delete BEFORE DELETE ON invoices WHEN OLD.status = 'final'
      BEGIN SELECT RAISE(ABORT, 'final invoice is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS credit_notes_no_update BEFORE UPDATE ON credit_notes
      BEGIN SELECT RAISE(ABORT, 'credit note is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS credit_notes_no_delete BEFORE DELETE ON credit_notes
      BEGIN SELECT RAISE(ABORT, 'credit note is immutable'); END;
  `);
  return db;
}

export const nowIso = () => new Date().toISOString();
