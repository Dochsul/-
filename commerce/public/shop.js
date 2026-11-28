'use strict';
// Storefront logic. No prices are trusted from the client: the server recomputes totals.
(function () {
  const CART_KEY = 'aina_cart_v1';
  const el = (id) => document.getElementById(id);
  let catalog = [];

  function readCart() {
    try {
      const raw = JSON.parse(localStorage.getItem(CART_KEY) || '[]');
      return Array.isArray(raw) ? raw.filter((l) => typeof l.sku === 'string' && Number.isInteger(l.qty)) : [];
    } catch { return []; }
  }
  function writeCart(lines) {
    try { localStorage.setItem(CART_KEY, JSON.stringify(lines)); } catch { /* storage may be blocked: cart still works in memory */ }
  }
  let cart = readCart();

  const money = (cents, cur) => (cents / 100).toFixed(2).replace('.', ',') + ' ' + (cur === 'EUR' ? '€' : cur);

  function renderCatalog() {
    const box = el('catalog');
    box.textContent = '';
    if (!catalog.length) {
      const p = document.createElement('p');
      p.textContent = 'Товары пока не опубликованы: цены и файлы подтверждаются владельцем.';
      box.appendChild(p);
      return;
    }
    for (const p of catalog) {
      const card = document.createElement('article');
      card.className = 'card';
      const h = document.createElement('h2');
      h.style.marginTop = '0';
      h.textContent = p.title;
      const d = document.createElement('p');
      d.className = 'muted';
      d.textContent = p.description || '';
      const price = document.createElement('p');
      price.className = 'price';
      price.textContent = money(p.price_cents, p.currency);
      const btn = document.createElement('button');
      btn.className = 'btn';
      btn.type = 'button';
      btn.textContent = 'Добавить в корзину';
      btn.setAttribute('aria-label', 'Добавить в корзину: ' + p.title);
      btn.addEventListener('click', () => {
        const line = cart.find((l) => l.sku === p.sku);
        if (p.type === 'digital') cart = [{ sku: p.sku, qty: 1 }];
        else if (line) line.qty = Math.min(5, line.qty + 1);
        else cart.push({ sku: p.sku, qty: 1 });
        writeCart(cart);
        renderCart();
      });
      card.append(h, d, price, btn);
      box.appendChild(card);
    }
  }

  function renderCart() {
    const box = el('cart');
    box.textContent = '';
    const lines = cart.map((l) => ({ l, p: catalog.find((c) => c.sku === l.sku) })).filter((x) => x.p);
    if (!lines.length) {
      const p = document.createElement('p');
      p.textContent = 'Корзина пуста.';
      box.appendChild(p);
    } else {
      const ul = document.createElement('ul');
      let total = 0;
      for (const { l, p } of lines) {
        const li = document.createElement('li');
        li.textContent = `${p.title} × ${l.qty} — ${money(p.price_cents * l.qty, p.currency)}`;
        total += p.price_cents * l.qty;
        ul.appendChild(li);
      }
      const t = document.createElement('p');
      t.className = 'price';
      t.textContent = 'Итого (проверяется на сервере): ' + money(total, lines[0].p.currency);
      const clear = document.createElement('button');
      clear.className = 'btn secondary';
      clear.type = 'button';
      clear.textContent = 'Очистить корзину';
      clear.addEventListener('click', () => { cart = []; writeCart(cart); renderCart(); });
      box.append(ul, t, clear);
    }
    const hasDigital = lines.some((x) => x.p.type === 'digital');
    el('digital-consents').hidden = !hasDigital;
    el('immediate').required = hasDigital;
    el('loss').required = hasDigital;
    el('submit').disabled = lines.length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    const err = el('form-error');
    err.textContent = '';
    const name = el('name').value.trim();
    const email = el('email').value.trim();
    if (name.length < 2) { err.textContent = 'Укажите имя и фамилию.'; return; }
    if (!el('terms').checked) { err.textContent = 'Подтвердите условия продажи.'; return; }
    const hasDigital = cart.some((l) => (catalog.find((c) => c.sku === l.sku) || {}).type === 'digital');
    if (hasDigital && !(el('immediate').checked && el('loss').checked)) {
      err.textContent = 'Для цифрового товара нужны оба согласия.'; return;
    }
    el('submit').disabled = true;
    try {
      const res = await fetch('/api/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: cart,
          customer: { name, email },
          consents: {
            terms_accepted: true,
            immediate_supply: el('immediate').checked,
            withdrawal_loss_ack: el('loss').checked,
          },
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 201) {
        writeCart([]);
        window.location.href = data.payment.pay_url;
        return;
      }
      const messages = {
        product_not_available: 'Один из товаров сейчас недоступен.',
        digital_consent_required: 'Нужны согласия для цифрового товара.',
        invalid_email: 'Проверьте адрес электронной почты.',
        rate_limited: 'Слишком много попыток. Повторите позже.',
      };
      err.textContent = messages[data.error] || 'Не удалось оформить заказ. Попробуйте ещё раз.';
    } catch {
      err.textContent = 'Нет связи с сервером. Заказ не создан.';
    } finally {
      el('submit').disabled = cart.length === 0;
    }
  }

  async function init() {
    try {
      const res = await fetch('/api/catalog');
      const data = await res.json();
      catalog = data.products || [];
      el('mode').textContent = data.payment_mode === 'test'
        ? 'Режим: тестовый. Реальные платежи не принимаются.'
        : 'Оплата недоступна.';
    } catch {
      catalog = [];
    }
    renderCatalog();
    renderCart();
    el('checkout').addEventListener('submit', submit);
  }
  init();
})();
