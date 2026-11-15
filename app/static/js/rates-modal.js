(function(){
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function computeRate(base, markupPercent, userType) {
    if (base === null || base === undefined || base === '') return null;
    const b = parseFloat(base);
    if (isNaN(b)) return null;
    const m = parseFloat(markupPercent) || 0;
    return b * (1 + m / 100); // + = курс выше, − = курс ниже
  }

  async function open(type, userId, email) {
    const isTrader = type === 'trader';
    const isMerchant = type === 'merchant';
    const showHold = isTrader || isMerchant;

    const backdrop = document.createElement('div');
    backdrop.className = 'add-check-backdrop';

    // Строим HTML модалки
    let html = '<div class="add-check-modal" role="dialog" style="max-width: 540px;">' +
      '<div class="add-check-head">' +
        '<div>' +
          '<div class="add-check-eyebrow">' + (isMerchant ? 'МЕРЧАНТ' : 'ТРЕЙДЕР') + ' · ID ' + userId + '</div>' +
          '<h3 class="add-check-title">Настройки</h3>' +
          '<p class="add-check-sub">' + esc(email) + '</p>' +
        '</div>' +
        '<button class="add-check-close" type="button">×</button>' +
      '</div>' +

      '<div class="doc-tabs" style="margin-bottom: 20px; border-bottom: 1px solid var(--border); padding: 0; gap: 16px;">' +
        '<button class="doc-tab active" data-target="tab-rates" style="padding: 10px 0; border-bottom: 2px solid var(--green); color: var(--green);">Курсы</button>';

    if (showHold) {
      html += '<button class="doc-tab" data-target="tab-hold" style="padding: 10px 0; border-bottom: 2px solid transparent; color: var(--text-2);">Холд</button>';
    }
    if (isTrader) {
      html += '<button class="doc-tab" data-target="tab-merchants" style="padding: 10px 0; border-bottom: 2px solid transparent; color: var(--text-2);">Мерчанты</button>';
    }

    html += '</div>' + // конец doc-tabs

      '<div class="add-check-body">' +
        // Вкладка Курсы
        '<div id="tab-rates" class="settings-tab-content">' +
          '<div id="ratesList"><p style="color:#94a3b8;text-align:center;padding:20px 0;">Загрузка…</p></div>' +
          '<div class="rates-hint"><b>+</b> — курс выше, <b>−</b> — курс ниже.</div>' +
        '</div>';

    // Вкладка Холд
    if (showHold) {
      html += '<div id="tab-hold" class="settings-tab-content" style="display:none;">' +
        '<div class="add-check-field" style="margin-bottom: 16px;">' +
          '<label>Время холда (в часах)</label>' +
          '<p style="font-size:12px; color:var(--text-2); margin-bottom:8px;">Сколько времени деньги будут заморожены после закрытия чека.</p>' +
          '<input type="number" id="holdTimeInput" placeholder="24" min="0" style="background:var(--bg-0); border:1px solid var(--border-strong); border-radius:8px; padding:12px; color:var(--text-0); width:100%; font-size:16px; outline:none;">' +
        '</div>' +
      '</div>';
    }

    // Вкладка Мерчанты
    if (isTrader) {
      html += '<div id="tab-merchants" class="settings-tab-content" style="display:none;">' +
        '<p style="font-size:13px; color:var(--text-2); margin-bottom: 12px;">Выберите, с какими мерчантами этому трейдеру разрешено работать.</p>' +
        '<div id="merchantsList" style="display:flex; flex-direction:column; gap:8px;"></div>' +
      '</div>';
    }

    html += '<div id="modalError" class="error" style="display:none;margin:0"></div>' +
      '</div>' + // конец add-check-body

      '<div class="add-check-actions">' +
        '<button type="button" class="btn-ghost" id="modalCancel">Отмена</button>' +
        '<button type="button" class="btn-primary" id="modalSave">Сохранить</button>' +
      '</div>' +
    '</div>'; // конец add-check-modal

    backdrop.innerHTML = html;
    document.body.appendChild(backdrop);
    document.body.style.overflow = 'hidden';

    const close = function() {
      backdrop.remove();
      document.body.style.overflow = '';
    };
    backdrop.querySelector('.add-check-close').addEventListener('click', close);
    backdrop.querySelector('#modalCancel').addEventListener('click', close);
    backdrop.addEventListener('click', function(e) { if (e.target === backdrop) close(); });

    // Переключение вкладок
    const tabs = backdrop.querySelectorAll('.doc-tab');
    tabs.forEach(tab => {
      tab.addEventListener('click', () => {
        tabs.forEach(t => {
          t.classList.remove('active');
          t.style.borderBottomColor = 'transparent';
          t.style.color = 'var(--text-2)';
        });
        tab.classList.add('active');
        tab.style.borderBottomColor = 'var(--green)';
        tab.style.color = 'var(--green)';

        backdrop.querySelectorAll('.settings-tab-content').forEach(c => c.style.display = 'none');
        backdrop.querySelector('#' + tab.dataset.target).style.display = 'block';
      });
    });

    // Live-пересчёт курсов
    backdrop.addEventListener('input', function(e) {
      if (!e.target.classList.contains('markup-input')) return;
      const row = e.target.closest('.rates-row');
      const base = row.dataset.base;
      const pct = parseFloat(e.target.value) || 0;
      const final = computeRate(base, pct, type);
      const finalEl = row.querySelector('[data-final]');
      finalEl.textContent = final !== null ? final.toFixed(4) + ' ₽' : '—';
    });

    // Загрузка данных
    try {
      // 1. Курсы
      const r = await fetch('/admin/api/rates/users/' + type + '/' + userId + '/markups');
      if (r.ok) {
        const markups = await r.json();
        const list = backdrop.querySelector('#ratesList');
        if (!markups.length) {
          list.innerHTML = '<div class="rates-empty" style="padding:20px 0;text-align:center;color:var(--text-2);">Нет доступных пар.</div>';
        } else {
          list.innerHTML = markups.map(m => {
            const base = m.base_rate;
            const markupBps = m.markup_bps || 0;
            const pct = (markupBps / 100);
            const pctStr = pct === 0 ? '' : (pct > 0 ? '+' : '') + pct.toFixed(2).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1');
            const finalRate = computeRate(base, pct, type);
            const finalText = finalRate !== null ? finalRate.toFixed(4) : '—';
            const baseText = base !== null ? parseFloat(base).toFixed(4) : '—';
            return '<div class="rates-row" data-pair-id="' + m.pair_id + '" data-base="' + (base || '') + '">' +
              '<div class="rates-row-top" style="display:flex;justify-content:space-between;margin-bottom:8px;">' +
                '<div><div class="rates-pair" style="font-weight:600;color:var(--text-0);">' + esc(m.pair_label) + '</div>' +
                '<div class="rates-base" style="font-size:11px;color:var(--text-2);">База: ' + baseText + ' ₽</div></div>' +
                '<div class="rates-final" data-final style="font-weight:700;color:var(--green-soft);">' + finalText + ' ₽</div>' +
              '</div>' +
              '<div class="rates-input-wrap" style="position:relative;">' +
                '<input type="text" class="markup-input" value="' + pctStr + '" placeholder="0" style="width:100%;background:var(--bg-0);border:1px solid var(--border);border-radius:6px;padding:10px 30px 10px 12px;color:var(--text-0);outline:none;">' +
                '<span style="position:absolute;right:12px;top:50%;transform:translateY(-50%);color:var(--text-2);font-weight:600;">%</span>' +
              '</div></div>';
          }).join('');
        }
      }

      // 2. Настройки (Холд + Мерчанты)
      if (isTrader) {
        const trSettings = await fetch('/admin/api/traders/' + userId + '/settings');
        if (trSettings.ok) {
          const data = await trSettings.json();
          const holdInput = backdrop.querySelector('#holdTimeInput');
          if (holdInput) holdInput.value = data.hold_time_hours || 0;

          const mList = backdrop.querySelector('#merchantsList');
          if (mList) {
            if (data.merchants.length === 0) {
              mList.innerHTML = '<p style="color:var(--text-2);font-size:13px;">Нет доступных мерчантов</p>';
            } else {
              mList.innerHTML = data.merchants.map(m => `
                <label style="display:flex;align-items:center;gap:10px;background:var(--bg-1);padding:12px;border-radius:8px;border:1px solid var(--border);cursor:pointer;margin-bottom:4px;">
                  <input type="checkbox" class="merchant-toggle" data-id="${m.id}" ${m.enabled ? 'checked' : ''} style="width:18px;height:18px;accent-color:var(--green);">
                  <div style="flex:1;">
                    <div style="font-size:14px;font-weight:600;color:var(--text-0);">${esc(m.name)}</div>
                    <div style="font-size:12px;color:var(--text-2);">${esc(m.email)}</div>
                  </div>
                </label>
              `).join('');
            }
          }
        }
      } else if (isMerchant) {
        const mSettings = await fetch('/admin/api/merchants/' + userId + '/settings');
        if (mSettings.ok) {
          const data = await mSettings.json();
          const holdInput = backdrop.querySelector('#holdTimeInput');
          if (holdInput) holdInput.value = data.hold_time_hours || 0;
        }
      }
    } catch (e) {
      backdrop.querySelector('#ratesList').innerHTML = '<p style="color:var(--red);text-align:center;">Ошибка загрузки данных</p>';
    }

    // Сохранение
    backdrop.querySelector('#modalSave').addEventListener('click', async function() {
      const saveBtn = this;
      const errEl = backdrop.querySelector('#modalError');
      errEl.style.display = 'none';
      saveBtn.disabled = true;
      saveBtn.textContent = 'Сохранение…';

      try {
        // 1. Сохраняем курсы
        const rows = backdrop.querySelectorAll('.rates-row');
        for (const row of rows) {
          const pairId = parseInt(row.dataset.pairId, 10);
          const pct = parseFloat(row.querySelector('.markup-input').value) || 0;
          const bps = Math.round(pct * 100);
          await fetch('/admin/api/rates/users/' + type + '/' + userId + '/markups', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ pair_id: pairId, markup_bps: bps }),
          });
        }

        // 2. Сохраняем холд (и мерчантов для трейдера)
        const holdInput = backdrop.querySelector('#holdTimeInput');
        const holdVal = holdInput ? (parseInt(holdInput.value) || 0) : 0;

        if (isTrader) {
          const merchants = [];
          backdrop.querySelectorAll('.merchant-toggle').forEach(chk => {
            merchants.push({ id: parseInt(chk.dataset.id), enabled: chk.checked });
          });
          await fetch('/admin/api/traders/' + userId + '/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ hold_time_hours: holdVal, merchants: merchants }),
          });
        } else if (isMerchant) {
          await fetch('/admin/api/merchants/' + userId + '/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ hold_time_hours: holdVal }),
          });
        }

        close();
        const toast = document.createElement('div');
        toast.className = 'toast-success';
        toast.innerHTML = '<svg class="icon"><use href="#i-check"/></svg> Настройки сохранены';
        document.body.appendChild(toast);
        setTimeout(() => toast.remove(), 2500);
      } catch (e) {
        errEl.textContent = 'Ошибка: ' + e.message;
        errEl.style.display = 'block';
        saveBtn.disabled = false;
        saveBtn.textContent = 'Сохранить';
      }
    });
  }

  document.addEventListener('click', function(e) {
    const btn = e.target.closest('button[data-act="rates"]');
    if (!btn) return;
    e.preventDefault();
    open(btn.dataset.type, btn.dataset.id, btn.dataset.email || '');
  });

  window.RatesModal = { open: open };
})();
