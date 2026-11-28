// Gmail API transport over official OAuth: message format, header safety, token handling, configuration gate. Run: npm test
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRawMessage, sendViaGmail, GmailError } from '../server/gmail.mjs';
import { loadConfig, assertProductionConfig } from '../server/config.mjs';

const CFG = { clientId: 'cid.apps.example', clientSecret: 'csec-test-value', refreshToken: 'rtok-test-value', from: 'owner@example.test' };

function fakeFetch(handlers) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url: String(url), init });
    const h = handlers[String(url)];
    if (!h) throw new Error('unexpected ' + url);
    return h(init);
  };
  fn.calls = calls;
  return fn;
}
const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: { 'content-type': 'application/json' } });

test('the raw message carries the right headers and a base64 UTF-8 body', () => {
  const raw = Buffer.from(buildRawMessage({ from: 'owner@example.test', to: 'buyer@example.test', subject: 'Заказ AE-1', text: 'Здравствуйте' }), 'base64url').toString('utf8');
  assert.match(raw, /^From: owner@example\.test\r\n/);
  assert.match(raw, /To: buyer@example\.test\r\n/);
  assert.match(raw, /Subject: =\?UTF-8\?/);
  assert.match(raw, /Content-Transfer-Encoding: base64/);
  const body = raw.split('\r\n\r\n')[1].replace(/\r\n/g, '');
  assert.equal(Buffer.from(body, 'base64').toString('utf8'), 'Здравствуйте');
});

test('header injection is refused: a CR/LF in the subject or a bad address never reaches the message', () => {
  assert.throws(() => buildRawMessage({ from: 'owner@example.test', to: 'buyer@example.test', subject: 'x\r\nBcc: spy@example.test', text: 't' }), /invalid header/);
  assert.throws(() => buildRawMessage({ from: 'owner@example.test', to: 'a@b.c\r\nBcc: spy@example.test', subject: 's', text: 't' }), /invalid|bad/);
});

test('a successful send refreshes the access token first and then posts the raw message with a bearer token', async () => {
  const f = fakeFetch({
    'https://oauth2.googleapis.com/token': () => json(200, { access_token: 'at-test-value' }),
    'https://gmail.googleapis.com/gmail/v1/users/me/messages/send': () => json(200, { id: 'msg-1' }),
  });
  const r = await sendViaGmail({ ...CFG, to: 'buyer@example.test', subject: 'S', text: 'T', fetchImpl: f });
  assert.deepEqual(r, { status: 'sent', id: 'msg-1' });
  assert.equal(f.calls.length, 2);
  assert.equal(f.calls[1].init.headers.Authorization, 'Bearer at-test-value');
  assert.match(JSON.parse(f.calls[1].init.body).raw, /^[A-Za-z0-9_-]+$/);
});

test('an OAuth refresh failure is reported as a code only: no secret or response text leaks into the error', async () => {
  const f = fakeFetch({ 'https://oauth2.googleapis.com/token': () => json(400, { error: 'invalid_grant', echo: CFG.refreshToken }) });
  await assert.rejects(() => sendViaGmail({ ...CFG, to: 'buyer@example.test', subject: 'S', text: 'T', fetchImpl: f }), (e) => {
    assert.ok(e instanceof GmailError);
    assert.equal(e.code, 'oauth');
    assert.equal(String(e.message).includes(CFG.refreshToken), false);
    assert.equal(String(e.message).includes(CFG.clientSecret), false);
    return true;
  });
});

test('a rejected send returns a status code and nothing is marked delivered', async () => {
  const f = fakeFetch({
    'https://oauth2.googleapis.com/token': () => json(200, { access_token: 'at' }),
    'https://gmail.googleapis.com/gmail/v1/users/me/messages/send': () => json(403, { error: 'insufficient' }),
  });
  await assert.rejects(() => sendViaGmail({ ...CFG, to: 'buyer@example.test', subject: 'S', text: 'T', fetchImpl: f }), /gmail_send_failed_403/);
});

test('without the four settings nothing is sent', async () => {
  const f = fakeFetch({});
  await assert.rejects(() => sendViaGmail({ to: 'a@b.test', subject: 'S', text: 'T', fetchImpl: f }), /gmail_not_configured/);
  assert.equal(f.calls.length, 0);
});

test('production refuses the gmail channel without its four settings and accepts them when present', () => {
  const base = { NODE_ENV: 'production', SITE_URL: 'https://api.aina.test', IP_SALT: 'z'.repeat(32), TRUST_PROXY: 'true', OWNER_CHANNEL: 'gmail', CLIENT_CHANNEL: 'gmail' };
  const errs = (env) => assertProductionConfig(loadConfig(env), env).join('|');
  assert.match(errs(base), /GMAIL_CLIENT_ID/);
  assert.match(errs(base), /GMAIL_REFRESH_TOKEN/);
  const full = { ...base, GMAIL_CLIENT_ID: 'cid', GMAIL_CLIENT_SECRET: 'sec', GMAIL_REFRESH_TOKEN: 'rt', GMAIL_FROM: 'owner@example.test' };
  assert.doesNotMatch(errs(full), /GMAIL_/);
});
