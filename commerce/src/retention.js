'use strict';

// Run: node src/retention.js   (intended for a daily cron in production)
// Ordinary requests are anonymized after the retention window. Accounting records are kept.
const path = require('path');
const { loadConfig } = require('./config');
const { openDb } = require('./db');
const { anonymizeOld } = require('./service');

if (require.main === module) {
  const cfg = loadConfig();
  const db = openDb(path.join(cfg.dataDir, 'commerce.sqlite'));
  const counts = anonymizeOld(cfg, db);
  console.log(JSON.stringify({ retention_run: true, ...counts }));
}

module.exports = { anonymizeOld };
