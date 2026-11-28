// Gmail API transport (official OAuth 2.0). Uses the owner's existing professional Gmail account.
// The owner grants access once in Google's consent screen and the server keeps only a refresh token, in the
// environment (never in git, never in chat). No password is ever used or requested.
// Required environment: GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN, GMAIL_FROM (the account address).
import { checkAddress, encodeHeader } from './smtp.mjs';

export class GmailError extends Error {
  constructor(message, code) { super(message); this.code = code; }
}

const TOKEN_URL = 'https://oauth2.googleapis.com/token';
const SEND_URL = 'https://gmail.googleapis.com/gmail/v1/users/me/messages/send';

/** Build the RFC 5322 message. Header values are checked for CR/LF and encoded for non-ASCII text. */
export function buildRawMessage({ from, to, subject, text }) {
  const body = Buffer.from(String(text), 'utf8').toString('base64').replace(/.{1,76}/g, '$&\r\n');
  const lines = [
    `From: ${checkAddress(from)}`,
    `To: ${checkAddress(to)}`,
    `Subject: ${encodeHeader(String(subject))}`,
    'MIME-Version: 1.0',
    'Content-Type: text/plain; charset="UTF-8"',
    'Content-Transfer-Encoding: base64',
    '',
    body,
  ];
  return Buffer.from(lines.join('\r\n'), 'utf8').toString('base64url');
}

export async function accessToken({ clientId, clientSecret, refreshToken, fetchImpl = fetch }) {
  const res = await fetchImpl(TOKEN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ client_id: clientId, client_secret: clientSecret, refresh_token: refreshToken, grant_type: 'refresh_token' }),
    signal: AbortSignal.timeout(10000),
  });
  const json = await res.json().catch(() => ({}));
  // The error text is reduced to a code: the response may echo parts of the request.
  if (!res.ok || !json.access_token) throw new GmailError(`oauth_refresh_failed_${res.status}`, 'oauth');
  return json.access_token;
}

/** Send one message through the Gmail API. Returns { status: 'sent', id } on acceptance. */
export async function sendViaGmail({ clientId, clientSecret, refreshToken, from, to, subject, text, fetchImpl = fetch }) {
  if (!clientId || !clientSecret || !refreshToken || !from) throw new GmailError('gmail_not_configured', 'config');
  const token = await accessToken({ clientId, clientSecret, refreshToken, fetchImpl });
  const res = await fetchImpl(SEND_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ raw: buildRawMessage({ from, to, subject, text }) }),
    signal: AbortSignal.timeout(10000),
  });
  const json = await res.json().catch(() => ({}));
  if (!res.ok || !json.id) throw new GmailError(`gmail_send_failed_${res.status}`, 'send');
  return { status: 'sent', id: json.id };
}
