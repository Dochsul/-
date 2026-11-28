'use strict';

const crypto = require('crypto');

const TOLERANCE_SECONDS = 300;

/** Header format: "t=<unix seconds>,v1=<hex HMAC-SHA256(secret, t + '.' + rawBody)>" */
function signPayload(secret, rawBody, nowSeconds) {
  const t = String(nowSeconds);
  const v1 = crypto.createHmac('sha256', secret).update(`${t}.${rawBody}`).digest('hex');
  return `t=${t},v1=${v1}`;
}

/** Throws an Error with .status = 401 on any signature problem. */
function verifySignature(secret, rawBody, header, nowSeconds) {
  const fail = (msg) => {
    const e = new Error(msg);
    e.status = 401;
    throw e;
  };
  if (typeof header !== 'string' || !header) fail('missing_signature');
  const parts = Object.fromEntries(header.split(',').map((p) => p.split('=')));
  const t = Number(parts.t);
  const v1 = parts.v1 || '';
  if (!Number.isInteger(t)) fail('bad_timestamp');
  if (Math.abs(nowSeconds - t) > TOLERANCE_SECONDS) fail('timestamp_out_of_tolerance');
  const expected = crypto.createHmac('sha256', secret).update(`${t}.${rawBody}`).digest('hex');
  const a = Buffer.from(expected, 'hex');
  const b = Buffer.from(v1, 'hex');
  if (b.length !== a.length || !crypto.timingSafeEqual(a, b)) fail('bad_signature');
  return true;
}

module.exports = { signPayload, verifySignature, TOLERANCE_SECONDS };
