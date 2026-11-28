'use strict';
// Browser smoke test (Playwright, pre-installed Chromium). Run: node test/ui-smoke.js
// Covers: mobile width without horizontal scroll, full purchase through the UI, withdrawal form, admin login.
const { chromium } = require('playwright');
const H = require('./helpers');

const PAGES = ['/', '/withdraw.html', '/admin.html', '/pay-test.html?ref=none'];
const results = [];
const check = (name, ok, extra = '') => { results.push({ name, ok, extra }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${extra}`); };

(async () => {
  const ctx = await H.setup();
  const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium', args: ['--no-sandbox'] }).catch(() => chromium.launch({ args: ['--no-sandbox'] }));
  try {
    // 1. mobile layout: no horizontal overflow at 375px
    const mctx = await browser.newContext({ viewport: { width: 375, height: 740 }, isMobile: true, hasTouch: true });
    const page = await mctx.newPage();
    for (const p of ['/', '/withdraw.html', '/admin.html', '/pay-test.html?ref=none']) {
      await page.goto(ctx.base + p, { waitUntil: 'domcontentloaded' });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      check(`no horizontal scroll at 375px: ${p}`, overflow <= 0, `overflow=${overflow}px`);
    }

    // 2. full purchase path through the storefront UI
    await page.goto(ctx.base + '/', { waitUntil: 'networkidle' });
    await page.getByRole('button', { name: /Добавить в корзину: Прикорм/ }).click();
    await page.fill('#name', 'Test Buyer');
    await page.fill('#email', 'buyer@example.invalid');
    await page.check('#terms');
    // digital product: both consents required, submit must be blocked without them
    await page.click('#submit');
    const err = await page.textContent('#form-error');
    check('digital product blocks checkout without consents', /оба согласия/.test(err), err);
    await page.check('#immediate');
    await page.check('#loss');
    await Promise.all([page.waitForURL(/pay-test\.html/), page.click('#submit')]);
    await page.click('#ok');
    await page.waitForFunction(() => /Оплата подтверждена/.test(document.getElementById('result').textContent));
    check('test payment confirms order in UI', true, await page.textContent('#result'));

    // 3. withdrawal form (wrong email → generic refusal)
    await page.goto(ctx.base + '/withdraw.html', { waitUntil: 'networkidle' });
    const orderNumber = ctx.db.prepare("SELECT order_number FROM orders WHERE status = 'paid' ORDER BY id DESC LIMIT 1").get().order_number;
    await page.fill('#order', orderNumber);
    await page.fill('#email', 'stranger@example.invalid');
    await page.check('#confirm');
    await page.click('button[type=submit]');
    await page.waitForFunction(() => document.getElementById('err').textContent.length > 0);
    check('withdrawal with wrong email shows generic error', /Не удалось подтвердить/.test(await page.textContent('#err')));
    await page.fill('#email', 'buyer@example.invalid');
    await page.click('button[type=submit]');
    await page.waitForFunction(() => !document.getElementById('out').hidden);
    check('withdrawal accepted shows reference and SHA-256', /WD-/.test(await page.textContent('#o-ref')) &&
      /^[a-f0-9]{64}$/.test(await page.textContent('#o-hash')), await page.textContent('#o-status'));

    // 4. admin login and order list
    await page.goto(ctx.base + '/admin.html', { waitUntil: 'networkidle' });
    await page.fill('#tok', 'wrong-token');
    await page.click('button[type=submit]');
    await page.waitForFunction(() => document.getElementById('auth-err').textContent.length > 0);
    check('admin rejects wrong token', /Неверный/.test(await page.textContent('#auth-err')));
    await page.fill('#tok', H.ADMIN);
    await page.click('button[type=submit]');
    await page.waitForFunction(() => !document.getElementById('panel').hidden);
    await page.waitForSelector('#content table');
    const rows = await page.locator('#content tr').count();
    check('admin sees orders table', rows >= 2, `rows=${rows}`);
    await mctx.close();
  } catch (e) {
    check('UI smoke run', false, e.stack || e.message);
  } finally {
    await browser.close();
    await ctx.close();
  }
  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - failed}/${results.length} UI checks passed`);
  process.exitCode = failed ? 1 : 0;
})();
