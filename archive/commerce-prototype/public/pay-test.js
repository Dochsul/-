'use strict';
(function () {
  const el = (id) => document.getElementById(id);
  const ref = new URLSearchParams(location.search).get('ref');
  const messages = {
    paid: 'Оплата подтверждена (тест). Письмо с подтверждением и ссылкой на скачивание поставлено в очередь.',
    payment_failed: 'Оплата отклонена (тест). Заказ не оплачен, файл не выдан.',
    already_paid: 'Заказ уже оплачен.',
    ignored_state: 'Состояние заказа не позволяет это действие.',
  };

  if (!ref) {
    el('info').textContent = 'Ссылка оплаты неполная.';
    return;
  }
  el('info').textContent = 'Тестовая сессия готова. Выберите результат имитации.';
  el('actions').hidden = false;

  async function complete(outcome) {
    for (const b of ['ok', 'fail']) el(b).disabled = true;
    el('result').textContent = '';
    try {
      const res = await fetch('/api/test-provider/complete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ref, outcome }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        el('result').textContent = 'Не удалось выполнить тестовый платёж.';
      } else {
        el('result').textContent = `${messages[data.result] || 'Ответ получен.'} Номер заказа: ${data.order_number}.`;
      }
    } catch {
      el('result').textContent = 'Нет связи с сервером.';
    } finally {
      for (const b of ['ok', 'fail']) el(b).disabled = false;
    }
  }
  el('ok').addEventListener('click', () => complete('succeeded'));
  el('fail').addEventListener('click', () => complete('failed'));
})();
