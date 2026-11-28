'use strict';
// All server values are rendered with textContent / DOM nodes, never innerHTML.
(function () {
  const el = (id) => document.getElementById(id);
  let token = null;
  let tab = 'orders';

  async function api(method, path, body) {
    const res = await fetch(path, {
      method,
      headers: { Authorization: 'Bearer ' + token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || 'error'), { status: res.status });
    return data;
  }

  function table(headers, rows, render) {
    const wrap = document.createElement('div');
    const t = document.createElement('table');
    const thead = document.createElement('tr');
    for (const h of headers) { const th = document.createElement('th'); th.textContent = h; thead.appendChild(th); }
    t.appendChild(thead);
    for (const r of rows) {
      const tr = document.createElement('tr');
      for (const cell of render(r)) {
        const td = document.createElement('td');
        if (cell instanceof Node) td.appendChild(cell); else td.textContent = cell == null ? '—' : String(cell);
        tr.appendChild(td);
      }
      t.appendChild(tr);
    }
    wrap.appendChild(t);
    return wrap;
  }

  function button(label, onClick) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn secondary';
    b.textContent = label;
    b.addEventListener('click', onClick);
    return b;
  }

  async function show(name) {
    tab = name;
    const c = el('content');
    c.textContent = '';
    el('msg').textContent = '';
    try {
      if (name === 'orders') {
        const { orders } = await api('GET', '/api/admin/orders');
        c.appendChild(table(['Номер', 'Статус', 'Сумма', 'Создан', 'Оплачен', 'Счёт'], orders, (o) => [
          o.order_number, o.status, (o.total_cents / 100).toFixed(2) + ' ' + o.currency,
          o.created_at, o.paid_at, o.invoice_number ? `${o.invoice_number} (${o.invoice_status})` : (o.invoice_status || '—'),
        ]));
      } else if (name === 'withdrawals') {
        const { withdrawals } = await api('GET', '/api/admin/withdrawals');
        c.appendChild(table(['Номер', 'Тип', 'Статус', 'Создано', 'Возврат до', 'Действия'], withdrawals, (w) => {
          const actions = document.createElement('div');
          actions.className = 'row';
          if (w.status === 'pending_review') {
            actions.append(
              button('Принять', () => decide(w.reference, 'processed')),
              button('Отклонить', () => decide(w.reference, 'rejected')),
            );
          }
          if (w.status === 'accepted' || w.status === 'refund_pending') {
            actions.append(button('Тестовый возврат', () => testRefund(w.reference)));
          }
          return [w.reference, w.type, w.status, w.created_at, w.refund_due_at, actions];
        }));
      } else if (name === 'consultations') {
        const { consultations } = await api('GET', '/api/admin/consultations');
        c.appendChild(table(['Номер', 'Имя', 'Время', 'Статус', 'Перенос использован'], consultations,
          (x) => [x.reference, x.name, x.slot_at, x.status, x.reschedule_used ? 'да' : 'нет']));
      } else if (name === 'outbox') {
        const { outbox } = await api('GET', '/api/admin/outbox');
        c.appendChild(table(['Дата', 'Кому', 'Тема', 'Вид'], outbox, (m) => [m.created_at, m.to_addr, m.subject, m.kind]));
      }
    } catch (e) {
      if (e.status === 401) logout('Токен не принят.');
      else el('msg').textContent = 'Ошибка загрузки: ' + e.message;
    }
    for (const b of document.querySelectorAll('[data-tab]')) b.setAttribute('aria-selected', String(b.dataset.tab === name));
  }

  async function decide(ref, decision) {
    const note = decision === 'rejected' ? (prompt('Причина отказа (для клиента):') || '') : '';
    try {
      await api('POST', `/api/admin/withdrawals/${encodeURIComponent(ref)}/decision`, { decision, note });
      el('msg').textContent = `Обращение ${ref}: решение записано.`;
      show(tab);
    } catch (e) { el('msg').textContent = 'Ошибка: ' + e.message; }
  }

  async function testRefund(ref) {
    if (!confirm('Тестовый возврат (без списания средств). Продолжить?')) return;
    try {
      const r = await api('POST', `/api/admin/withdrawals/${encodeURIComponent(ref)}/refund`, {});
      el('msg').textContent = `Возврат (тест): ${r.result}${r.duplicate ? ' (повтор, без изменений)' : ''}.`;
      show(tab);
    } catch (e) { el('msg').textContent = 'Ошибка: ' + e.message; }
  }

  function logout(msg) {
    token = null;
    el('panel').hidden = true;
    el('auth').hidden = false;
    el('auth-err').textContent = msg || '';
  }

  el('auth').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    token = el('tok').value;
    el('tok').value = '';
    try {
      await api('GET', '/api/admin/outbox');
      el('auth').hidden = true;
      el('panel').hidden = false;
      el('auth-err').textContent = '';
      show('orders');
    } catch (e) {
      token = null;
      el('auth-err').textContent = e.status === 503 ? 'Администрирование отключено на сервере.' : 'Неверный токен.';
    }
  });

  for (const b of document.querySelectorAll('[data-tab]')) b.addEventListener('click', () => show(b.dataset.tab));
  el('finalize').addEventListener('click', async () => {
    try {
      const r = await api('POST', '/api/admin/invoices/finalize', {});
      el('msg').textContent = `Выпущено счетов: ${r.finalized}.`;
      show(tab);
    } catch (e) {
      el('msg').textContent = e.message === 'seller_details_incomplete'
        ? 'Реквизиты продавца не заполнены: счета остаются черновиками.' : 'Ошибка: ' + e.message;
    }
  });
})();
