'use strict';
(function () {
  const el = (id) => document.getElementById(id);
  const type = el('type');

  function syncFields() {
    const isConsult = type.value === 'consultation_cancel';
    el('consult-block').hidden = !isConsult;
    el('order-block').hidden = isConsult;
    el('cref').required = isConsult;
    el('order').required = !isConsult;
  }
  type.addEventListener('change', syncFields);
  syncFields();

  const errors = {
    identification_failed: 'Не удалось подтвердить заказ. Проверьте номер и адрес почты.',
    invalid_email: 'Проверьте адрес электронной почты.',
    confirmation_required: 'Подтвердите обращение.',
    reason_too_long: 'Причина не более 500 символов.',
    rate_limited: 'Слишком много попыток. Повторите позже.',
    already_cancelled: 'Консультация уже отменена.',
  };

  el('wd').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    el('err').textContent = '';
    const body = {
      type: type.value,
      email: el('email').value.trim(),
      reason: el('reason').value.trim() || undefined,
      confirm: el('confirm').checked,
    };
    if (type.value === 'consultation_cancel') body.consultation_reference = el('cref').value.trim();
    else body.order_number = el('order').value.trim();
    try {
      const res = await fetch('/api/withdrawals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 201) {
        el('o-ref').textContent = data.reference;
        el('o-status').textContent = data.status;
        el('o-note').textContent = data.note || '';
        el('o-hash').textContent = data.statement_hash;
        el('out').hidden = false;
        el('out').scrollIntoView({ behavior: 'smooth', block: 'start' });
        return;
      }
      el('err').textContent = errors[data.error] || 'Не удалось отправить обращение.';
    } catch {
      el('err').textContent = 'Нет связи с сервером. Обращение не отправлено.';
    }
  });
})();
