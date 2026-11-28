'use strict';

const fs = require('fs');
const http = require('http');
const path = require('path');
const { loadConfig } = require('./config');
const { openDb } = require('./db');
const { createApp } = require('./app');

/** Load catalog.json into the products table. Prices/published come from the file; nothing is invented. */
function seedCatalog(db) {
  const data = JSON.parse(fs.readFileSync(path.join(__dirname, 'catalog.json'), 'utf8'));
  const up = db.prepare(`INSERT INTO products (sku, title, description, type, price_cents, currency, file_name, published, regulated)
    VALUES (?,?,?,?,?,?,?,?,?)
    ON CONFLICT(sku) DO UPDATE SET title=excluded.title, description=excluded.description, type=excluded.type,
      file_name=excluded.file_name, regulated=excluded.regulated`);
  for (const p of data.products) {
    // price_cents and published are only set on first insert, so a later DB edit by the owner is not overwritten.
    up.run(p.sku, p.title, p.description, p.type, p.price_cents, p.currency, p.file_name, p.published ? 1 : 0, p.regulated ? 1 : 0);
  }
  return data.products.length;
}

function start(overrides = {}) {
  const cfg = loadConfig(overrides);
  fs.mkdirSync(cfg.dataDir, { recursive: true });
  fs.mkdirSync(path.join(cfg.privateDir, 'products'), { recursive: true });
  const db = openDb(path.join(cfg.dataDir, 'commerce.sqlite'));
  seedCatalog(db);
  const server = http.createServer(createApp(cfg, db));
  return new Promise((resolve) => {
    server.listen(cfg.port, () => resolve({ server, cfg, db }));
  });
}

module.exports = { start, seedCatalog };

if (require.main === module) {
  start().then(({ cfg }) => {
    console.log(`commerce (TEST MODE) listening on :${cfg.port}`);
    if (cfg.ephemeralSecret) console.warn('PAYMENT_WEBHOOK_SECRET not set: using a random per-process secret (test only).');
  });
}
