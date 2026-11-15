(async function(){
  function fmtUSDT(amount) {
    const val = (amount || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return val + ' <svg class="icon" style="width:22px; height:22px; vertical-align:-5px; margin-left:4px; color:#26A17B;"><use href="#i-usdt"/></svg>';
  }

  async function loadRates() {
    try { const r = await fetch('/auth/my-rate'); return r.ok ? await r.json() : []; }
    catch(e) { return []; }
  }

  async function loadFinance() {
    try { const r = await fetch('/auth/my-finance'); return r.ok ? await r.json() : null; }
    catch(e) { return null; }
  }

  async function render() {
    const bar = document.getElementById('rateBar');
    if (!bar) return;
    const [rates, finance] = await Promise.all([loadRates(), loadFinance()]);

    let ratesHtml = '';
    if (rates && rates.length) {
      ratesHtml = rates.map(p => {
        const rateText = p.rate ? '₽' + p.rate.toFixed(4) : '—';
        let markupHtml = '';
        if (p.markup_pct && p.markup_pct !== 0) {
          const sign = p.markup_pct > 0 ? '+' : '';
          markupHtml = '<span class="rate-bar-markup">' + sign + p.markup_pct.toFixed(2) + '%</span>';
        }
        const age = p.fetched_at ? Math.floor((Date.now() - new Date(p.fetched_at).getTime())/1000) : null;
        let ageText = '';
        if (age !== null) {
          if (age < 60) ageText = age + ' сек назад';
          else if (age < 3600) ageText = Math.floor(age/60) + ' мин назад';
          else ageText = Math.floor(age/3600) + ' ч назад';
        }
        return '<div class="rate-bar-item"><span class="rate-bar-label">' + p.pair + '</span>'
          + '<span class="rate-bar-value">' + rateText + '</span>' + markupHtml
          + (ageText ? '<span class="rate-bar-meta">' + ageText + '</span>' : '') + '</div>';
      }).join('');
    } else {
      ratesHtml = '<span style="color:#64748b;font-size:12px;">Курсы не настроены</span>';
    }

    let balanceHtml = '';
    if (finance && finance.show_balance) {
      balanceHtml = '<div class="rate-bar-balance">'
        + '<span class="rate-bar-balance-label">Баланс</span>'
        + '<span class="rate-bar-balance-value">' + fmtUSDT(finance.balance_usdt) + '</span>'
        + '</div>';
    }

    bar.innerHTML = '<div class="rate-bar-rates">' + ratesHtml + '</div>' + balanceHtml;
  }

  render();
  setInterval(render, 30000);
})();
