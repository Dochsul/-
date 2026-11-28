// Approved palette: four colours, WCAG AA text contrast, gold never used as text on light backgrounds.
// Run: npm test
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const css = readFileSync(join(root, 'site/static/styles.css'), 'utf8');
const admin = readFileSync(join(root, 'server/admin/admin.css'), 'utf8');

const PALETTE = { ivory: 'FAF4EE', lavender: 'E6D9E7', gold: 'B79559', ink: '2E2427' };

function lum(hex) {
  const c = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
function ratio(a, b) {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test('site tokens are exactly the approved four colours', () => {
  const declared = Object.fromEntries([...css.matchAll(/--(ivory|lavender|gold|ink):\s*#([0-9A-Fa-f]{6})/g)].map((m) => [m[1], m[2].toUpperCase()]));
  assert.deepEqual(declared, PALETTE);
});

test('text contrast meets WCAG AA (4.5:1) for dark text on every light surface', () => {
  assert.ok(ratio(PALETTE.ink, PALETTE.ivory) >= 4.5, 'ink on ivory');
  assert.ok(ratio(PALETTE.ink, PALETTE.lavender) >= 4.5, 'ink on lavender');
  assert.ok(ratio(PALETTE.ink, PALETTE.gold) >= 4.5, 'ink on gold surfaces (buttons, marks)');
});

test('gold is never a text colour on a light background (contrast 2.58 < 4.5)', () => {
  assert.ok(ratio(PALETTE.gold, PALETTE.ivory) < 4.5, 'confirms the rule is needed');
  assert.doesNotMatch(css, /(^|[\s;{])color:\s*var\(--gold/m, 'no color: var(--gold) in site CSS');
  assert.doesNotMatch(admin, /(^|[\s;{])color:\s*var\(--gold/m, 'no color: var(--gold) in admin CSS');
});

test('no superseded colours remain in the stylesheets', () => {
  for (const old of ['FFF4E9', 'B4883E', '74283F', '174532', 'E4D3E4', 'F3D6CF', 'FFE58A', 'FFF4D6', 'CDBFAA']) {
    assert.doesNotMatch(css + admin, new RegExp('#' + old, 'i'), old);
  }
});
