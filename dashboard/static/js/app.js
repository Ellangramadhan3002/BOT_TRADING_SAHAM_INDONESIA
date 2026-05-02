// AutoTrader IDX — Dashboard JS (Harga REAL dari Yahoo Finance via Backend)
const WS_URL = `ws://${location.host}/ws`;
let ws, chart, candleSeries, currentTicker = 'BBRI.JK';
let currentSignal = null, sentimentChart = null;
let state = { watchlist: [], signals: [], portfolio: {}, mode: 'paper', auto_execute: false };
let priceCache = {};
let priceRefreshTimer = null;

// ===== WebSocket =====
function connectWS() {
  ws = new WebSocket(WS_URL);
  ws.onopen = () => {
    document.querySelector('.conn-dot').className = 'conn-dot connected';
    document.querySelector('#conn-status span:last-child').textContent = 'ONLINE';
    addLog('Terhubung ke server AutoTrader IDX');
    fetchAPIData();
    loadBrokerStatus();
    loadChartReal(currentTicker);
  };
  ws.onmessage = (e) => handleMessage(JSON.parse(e.data));
  ws.onclose = () => {
    document.querySelector('.conn-dot').className = 'conn-dot disconnected';
    document.querySelector('#conn-status span:last-child').textContent = 'OFFLINE';
    setTimeout(connectWS, 3000);
  };
  ws.onerror = () => ws.close();
}
function sendWS(data) { if (ws?.readyState === 1) ws.send(JSON.stringify(data)); }

function handleMessage(msg) {
  switch(msg.type) {
    case 'init': applyState(msg.data); break;
    case 'signals_update': renderSignals(msg.data.signals || []); break;
    case 'portfolio_update': renderPortfolio(msg.data); break;
    case 'news_update': renderNews(msg.data.news || []); break;
    case 'sentiment_update': renderSentiment(msg.data); break;
    case 'watchlist_update':
      state.watchlist = msg.watchlist || [];
      renderWatchlist(state.watchlist);
      refreshPrices();
      break;
    case 'mode_change':
      if (msg.auto_execute !== undefined) updateAutoLabel(msg.auto_execute);
      if (msg.mode) updateModeBtn(msg.mode);
      break;
    case 'order_ack': showToast(msg.msg, 'success'); addLog(msg.msg, 'buy'); break;
    case 'info': addLog(msg.msg); break;
  }
}

function applyState(s) {
  state = { ...state, ...s };
  renderWatchlist(state.watchlist || []);
  renderSignals(state.signals || []);
  renderPortfolio(state.portfolio || {});
  renderNews(state.news || []);
  if (state.sentiment) renderSentiment(state.sentiment);
  updateAutoLabel(state.auto_execute);
  updateModeBtn(state.mode);
  updateMarketStatus();
  if (state.watchlist?.length) refreshPrices();
}

// ===== REST API =====
async function fetchAPIData() {
  try {
    const res = await fetch('/api/state');
    applyState(await res.json());
  } catch(e) {}
}

async function loadBrokerStatus() {
  try {
    const res = await fetch('/api/broker_status');
    const d = await res.json();
    const note = d.connected ? 'LIVE BROKER CONNECTED' :
                 d.has_credentials ? 'CREDS SET (simulation)' : 'PAPER MODE - broker belum terhubung';
    addLog(`Broker: ${(d.broker||'').toUpperCase()} | ${note}`);
    addLog(`Sumber data: ${d.data_source}`);
  } catch(e) {}
}

// ===== HARGA REAL dari Yahoo Finance =====
async function refreshPrices() {
  const wl = state.watchlist;
  if (!wl || !wl.length) return;
  try {
    const res = await fetch(`/api/prices?tickers=${encodeURIComponent(wl.join(','))}`);
    const prices = await res.json();
    prices.forEach(p => { priceCache[p.ticker] = p; });
    renderWatchlist(wl);
    // Update IHSG jika ada
    const ihsg = priceCache['^JKSE'];
    if (ihsg && ihsg.price > 0) {
      document.getElementById('ihsg-price').textContent = ihsg.price.toLocaleString('id-ID');
      const chgEl = document.getElementById('ihsg-change');
      chgEl.textContent = `${ihsg.change_pct >= 0 ? '+' : ''}${ihsg.change_pct}%`;
      chgEl.className = `ihsg-change ${ihsg.change_pct >= 0 ? 'up' : 'down'}`;
    }
  } catch(e) { console.error('Price refresh error:', e); }
}
function startPriceRefreshLoop() {
  if (priceRefreshTimer) clearInterval(priceRefreshTimer);
  priceRefreshTimer = setInterval(refreshPrices, 60000);
}

// ===== CHART - DATA REAL =====
function initChart() {
  const container = document.getElementById('main-chart');
  chart = LightweightCharts.createChart(container, {
    width: container.clientWidth, height: container.clientHeight || 320,
    layout: { background: { color: '#0a0e1a' }, textColor: '#546e7a' },
    grid: { vertLines: { color: '#1e2d45' }, horzLines: { color: '#1e2d45' } },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
    rightPriceScale: { borderColor: '#1e2d45' },
    timeScale: { borderColor: '#1e2d45', timeVisible: true },
  });
  candleSeries = chart.addCandlestickSeries({
    upColor: '#00e676', downColor: '#ff1744',
    borderUpColor: '#00e676', borderDownColor: '#ff1744',
    wickUpColor: '#00e676', wickDownColor: '#ff1744',
  });
  
  new ResizeObserver(() => {
    chart.applyOptions({ height: container.clientHeight, width: container.clientWidth });
  }).observe(container);
}

async function loadChartReal(ticker, interval='1d', period='3mo') {
  currentTicker = ticker;
  const sel = document.getElementById('chart-ticker');
  if (sel) sel.value = ticker;
  const info = document.getElementById('chart-price-info');
  if (info) info.textContent = `${ticker} - Memuat data real...`;
  try {
    const res = await fetch(`/api/chart_data/${encodeURIComponent(ticker)}?interval=${interval}&period=${period}`);
    const data = await res.json();
    const candles = (data.candles || []).sort((a, b) => a.time - b.time);
    if (!candles.length) { if(info) info.textContent = `${ticker} - Tidak ada data`; return; }
    candleSeries.setData(candles);
    const last = candles[candles.length - 1];
    const prev = candles.length > 1 ? candles[candles.length - 2] : last;
    const chgPct = prev.close > 0 ? ((last.close - prev.close) / prev.close * 100).toFixed(2) : 0;
    if (info) info.textContent =
      `${ticker}  O:${last.open.toLocaleString('id-ID')}  H:${last.high.toLocaleString('id-ID')}  L:${last.low.toLocaleString('id-ID')}  C:${last.close.toLocaleString('id-ID')}  ${chgPct >= 0 ? '+' : ''}${chgPct}%`;
    priceCache[ticker] = { price: last.close, change_pct: parseFloat(chgPct) };
    const sig = state.signals?.find(s => s.ticker === ticker);
    if (sig) updateIndicatorBar(sig);
    // Update watchlist item aktif
    renderWatchlist(state.watchlist);
  } catch(e) { if(info) info.textContent = `${ticker} - Error: ${e.message}`; }
}

function loadChart(ticker) { loadChartReal(ticker); }
function setTimeframe(interval, period) {
  document.querySelectorAll('.tf-btn').forEach(b => b.classList.remove('active'));
  event.target.classList.add('active');
  loadChartReal(currentTicker, interval, period);
}

// ===== WATCHLIST (Harga dari priceCache = REAL) =====
function renderWatchlist(list) {
  state.watchlist = list;
  const container = document.getElementById('watchlist-list');
  const sel = document.getElementById('chart-ticker');
  if (sel) sel.innerHTML = '';
  if (!list.length) { container.innerHTML = '<div class="empty-state">Tambah saham dulu (+)</div>'; return; }
  container.innerHTML = list.map(ticker => {
    const cached = priceCache[ticker];
    const price = cached ? cached.price : 0;
    const chg = cached ? cached.change_pct : 0;
    const priceStr = price > 0 ? `Rp ${price.toLocaleString('id-ID')}` : 'Memuat...';
    const chgStr = price > 0 ? `${chg >= 0 ? '+' : ''}${chg}%` : '';
    const dir = chg >= 0 ? 'up' : 'down';
    const sig = state.signals?.find(s => s.ticker === ticker);
    const sigLabel = sig ? sig.action.replace('STRONG_', '') : 'HOLD';
    if (sel) sel.innerHTML += `<option value="${ticker}">${ticker}</option>`;
    return `<div class="watchlist-item${ticker === currentTicker ? ' active' : ''}" onclick="loadChart('${ticker}')">
      <div><div class="wl-ticker">${ticker.replace('.JK', '')}</div>
        <div class="wl-price">${priceStr}</div></div>
      <div style="display:flex;flex-direction:column;align-items:flex-end;gap:3px">
        ${price > 0 ? `<span class="wl-change ${dir}">${chgStr}</span>` : ''}
        <span class="wl-signal ${sigLabel.toLowerCase()}">${sigLabel}</span>
      </div>
      <button class="wl-remove" onclick="removeWatchlist('${ticker}',event)">x</button>
    </div>`;
  }).join('');
}

function showAddWatchlist() {
  const f = document.getElementById('add-form');
  f.style.display = f.style.display === 'none' ? 'flex' : 'none';
  if (f.style.display === 'flex') document.getElementById('ticker-input').focus();
}

function addWatchlist() {
  let t = document.getElementById('ticker-input').value.trim().toUpperCase();
  if (!t) return;
  if (!t.endsWith('.JK')) t += '.JK';
  if (!state.watchlist.includes(t)) {
    state.watchlist.push(t);
    sendWS({ action: 'add_watchlist', ticker: t });
    renderWatchlist(state.watchlist);
    fetch(`/api/price/${encodeURIComponent(t)}`).then(r => r.json()).then(p => {
      priceCache[t] = p;
      renderWatchlist(state.watchlist);
    });
    showToast(`${t} ditambahkan ke watchlist`, 'success');
    addLog(`Watchlist: ${t} ditambahkan`);
  }
  document.getElementById('ticker-input').value = '';
  document.getElementById('add-form').style.display = 'none';
}

function removeWatchlist(ticker, e) {
  e.stopPropagation();
  state.watchlist = state.watchlist.filter(t => t !== ticker);
  sendWS({ action: 'remove_watchlist', ticker });
  renderWatchlist(state.watchlist);
  showToast(`${ticker} dihapus`, 'info');
}

// ===== SIGNALS =====
function renderSignals(signals) {
  state.signals = signals;
  const grid = document.getElementById('signals-grid');
  document.getElementById('signal-count').textContent = `${signals.length} sinyal`;
  if (!signals.length) {
    grid.innerHTML = `<div class="empty-signal"><div class="empty-icon">&#x1F50D;</div><div>Klik SCAN PASAR untuk analisis semua saham di watchlist</div></div>`;
    return;
  }
  grid.innerHTML = signals.map((sig, i) => {
    const isBull = sig.action.includes('BUY');
    const cls = sig.action.toLowerCase().replace('_', '-');
    const conf = sig.confidence || sig.overall_score || 0;
    return `<div class="signal-card ${cls}" onclick="openSignalModal(${i})">
      <div class="sc-header">
        <span class="sc-ticker">${sig.ticker?.replace('.JK', '')}</span>
        <span class="sc-action ${sig.action}">${sig.action.replace('_', ' ')}</span>
      </div>
      <div class="sc-price">Rp ${(sig.entry_price || 0).toLocaleString('id-ID')}</div>
      <div class="sc-levels">
        <div class="sc-level sl"><div class="sc-level-label">SL</div>
          <div class="sc-level-val">Rp ${(sig.stop_loss || 0).toLocaleString('id-ID')}</div></div>
        <div class="sc-level tp"><div class="sc-level-label">TP</div>
          <div class="sc-level-val">Rp ${(sig.take_profit || 0).toLocaleString('id-ID')}</div></div>
      </div>
      <div class="confidence-bar-wrap">
        <div class="confidence-bar"><div class="confidence-fill ${isBull ? 'bull' : 'bear'}" style="width:${conf}%"></div></div>
        <div class="confidence-text">${conf.toFixed(0)}% confidence | ${sig.lots_recommended || 1} lot</div>
      </div>
    </div>`;
  }).join('');
}

function openSignalModal(idx) {
  const sig = state.signals[idx];
  if (!sig) return;
  currentSignal = sig;
  document.getElementById('modal-title').textContent = `${sig.action?.replace('_', ' ')} - ${sig.ticker}`;
  const reasons = (sig.reasons || []).map(r => `<li>${r}</li>`).join('');
  const warnings = (sig.warnings || []).map(w => `<li style="color:#ff6d00">${w}</li>`).join('');
  document.getElementById('modal-body').innerHTML = `
    <div class="modal-row"><span class="modal-row-label">Entry</span><span class="modal-row-val">Rp ${(sig.entry_price||0).toLocaleString('id-ID')}</span></div>
    <div class="modal-row"><span class="modal-row-label">Stop Loss</span><span class="modal-row-val" style="color:#ff1744">Rp ${(sig.stop_loss||0).toLocaleString('id-ID')}</span></div>
    <div class="modal-row"><span class="modal-row-label">Take Profit</span><span class="modal-row-val" style="color:#00e676">Rp ${(sig.take_profit||0).toLocaleString('id-ID')}</span></div>
    <div class="modal-row"><span class="modal-row-label">Lots</span><span class="modal-row-val">${sig.lots_recommended||1} lot</span></div>
    <div class="modal-row"><span class="modal-row-label">Risiko</span><span class="modal-row-val" style="color:#ff6d00">Rp ${(sig.risk_amount||0).toLocaleString('id-ID')}</span></div>
    <div class="modal-row"><span class="modal-row-label">Potensi Profit</span><span class="modal-row-val" style="color:#00e676">Rp ${(sig.reward_amount||0).toLocaleString('id-ID')}</span></div>
    <div class="modal-row"><span class="modal-row-label">Confidence</span><span class="modal-row-val">${(sig.confidence||0).toFixed(1)}%</span></div>
    <div class="modal-row"><span class="modal-row-label">Tech Score</span><span class="modal-row-val">${(sig.tech_score||0).toFixed(1)}/100</span></div>
    <div class="modal-row"><span class="modal-row-label">Sentiment</span><span class="modal-row-val">${(sig.sentiment_score||0).toFixed(1)}/100</span></div>
    <div class="modal-reasons"><h4>Analisis:</h4><ul>${reasons}${warnings}</ul></div>`;
  const isBull = sig.action?.includes('BUY');
  document.getElementById('modal-buy-btn').style.display = isBull ? 'block' : 'none';
  document.getElementById('modal-sell-btn').style.display = isBull ? 'none' : 'block';
  document.getElementById('modal-overlay').classList.add('open');
}
function closeModal() { document.getElementById('modal-overlay').classList.remove('open'); }
function executeFromModal(action) {
  if (!currentSignal) return;
  const sig = currentSignal;
  sendWS({ action: action === 'BUY' ? 'manual_buy' : 'manual_sell',
           ticker: sig.ticker, lots: sig.lots_recommended, price: sig.entry_price });
  showToast(`${action} ${sig.lots_recommended} lot ${sig.ticker} dikirim`, 'success');
  addLog(`${action} ${sig.lots_recommended}lot ${sig.ticker}`, action.toLowerCase());
  closeModal();
}

// ===== PORTFOLIO =====
function renderPortfolio(p) {
  state.portfolio = p;
  const fmt = n => `Rp ${Math.abs(n || 0).toLocaleString('id-ID')}`;
  document.getElementById('pf-capital').textContent = fmt(p.capital || 2000000);
  document.getElementById('pf-value').textContent = fmt(p.portfolio_value || p.capital || 2000000);
  const pd = document.getElementById('pf-daily-pnl');
  pd.textContent = (p.daily_pnl >= 0 ? '+' : '-') + fmt(p.daily_pnl || 0);
  pd.className = 'pf-val ' + (p.daily_pnl >= 0 ? 'green' : 'red');
  const pt = document.getElementById('pf-total-pnl');
  pt.textContent = (p.total_pnl >= 0 ? '+' : '-') + fmt(p.total_pnl || 0);
  pt.className = 'pf-val ' + (p.total_pnl >= 0 ? 'green' : 'red');
  document.getElementById('pf-winrate').textContent = `${p.winrate || 0}%`;
  document.getElementById('pf-trades').textContent = p.total_trades || 0;
}

// ===== SENTIMENT =====
function renderSentiment(sent) {
  const score = sent.score || 50;
  document.getElementById('sent-score-label').textContent = score.toFixed(0);
  const action = score >= 65 ? 'BULLISH' : score <= 35 ? 'BEARISH' : 'NEUTRAL';
  const col = score >= 65 ? '#00e676' : score <= 35 ? '#ff1744' : '#546e7a';
  const actEl = document.getElementById('sent-action');
  actEl.textContent = action; actEl.style.color = col;
  document.getElementById('sent-indo').textContent =
    (sent.indonesia_sentiment || 0) > 0.1 ? 'Positif' :
    (sent.indonesia_sentiment || 0) < -0.1 ? 'Negatif' : 'Netral';
  document.getElementById('sent-global').textContent =
    (sent.global_sentiment || 0) > 0.1 ? 'Positif' :
    (sent.global_sentiment || 0) < -0.1 ? 'Negatif' : 'Netral';
  const geoMap = { low: 'LOW', medium: 'MEDIUM', high: 'HIGH', critical: 'CRITICAL' };
  document.getElementById('sent-geo').textContent = geoMap[sent.geopolitical_risk || 'low'];
  document.getElementById('sent-summary').textContent = sent.summary || '';
  if (!sentimentChart) {
    sentimentChart = new Chart(document.getElementById('sentiment-gauge').getContext('2d'), {
      type: 'doughnut',
      data: { datasets: [{ data: [score, 100 - score], backgroundColor: [col, '#1e2d45'], borderWidth: 0 }] },
      options: { circumference: 180, rotation: -90, cutout: '75%',
                 plugins: { legend: { display: false }, tooltip: { enabled: false } }, responsive: false }
    });
  } else {
    sentimentChart.data.datasets[0].data = [score, 100 - score];
    sentimentChart.data.datasets[0].backgroundColor[0] = col;
    sentimentChart.update();
  }
  const risk = sent.geopolitical_risk || 'low';
  document.getElementById('geo-risk').className = `geo-risk-badge ${risk}`;
  document.getElementById('geo-text').textContent = `GEO: ${risk.toUpperCase()}`;
}

// ===== NEWS =====
function renderNews(news) {
  const feed = document.getElementById('news-feed');
  if (!news.length) { feed.innerHTML = '<div class="news-loading">Tidak ada berita terbaru</div>'; return; }
  feed.innerHTML = news.map(n => {
    const s = n.sentiment || 0;
    const cls = s > 0.1 ? 'bull' : s < -0.1 ? 'bear' : '';
    return `<div class="news-item ${cls}">
      <div class="news-title">${n.title || ''}</div>
      <div class="news-meta"><span>${n.source || ''}</span>
        <span class="news-sentiment ${cls}">${s > 0.1 ? 'Positif' : s < -0.1 ? 'Negatif' : 'Netral'}</span></div></div>`;
  }).join('');
}

// ===== INDICATOR BAR =====
function updateIndicatorBar(sig) {
  const t = sig.tech || {};
  const set = (id, val, cls) => { const el = document.getElementById(id); if (el) { el.textContent = val; el.className = `ind-val ${cls}`; } };
  set('ind-rsi', t.rsi || '--', t.rsi_signal === 'oversold' ? 'bull' : t.rsi_signal === 'overbought' ? 'bear' : '');
  set('ind-macd', t.macd_signal || '--', (t.macd_signal?.includes('bull') || t.macd_signal === 'golden_cross') ? 'bull' : (t.macd_signal?.includes('bear') || t.macd_signal === 'death_cross') ? 'bear' : '');
  set('ind-bb', t.bb_signal || '--', t.bb_signal?.includes('lower') ? 'bull' : t.bb_signal?.includes('upper') ? 'bear' : '');
  set('ind-ema', t.ema_trend || '--', t.ema_trend?.includes('up') ? 'bull' : t.ema_trend?.includes('down') ? 'bear' : '');
  set('ind-vol', `${t.volume_ratio || 0}x`, t.volume_signal === 'surge' ? 'bull' : t.volume_signal === 'low' ? 'bear' : '');
  set('ind-pattern', t.pattern || '--', '');
  set('ind-score', `${sig.tech_score || 0}`, (sig.tech_score || 0) >= 65 ? 'bull' : (sig.tech_score || 0) <= 35 ? 'bear' : '');
}

// ===== CONTROLS =====
function setMode(mode) {
  state.mode = mode; sendWS({ action: 'set_mode', mode });
  updateModeBtn(mode); showToast(`Mode: ${mode.toUpperCase()}`, 'info');
}
function updateModeBtn(mode) {
  document.getElementById('btn-paper').classList.toggle('active', mode === 'paper');
  document.getElementById('btn-live').classList.toggle('active', mode === 'live');
}
function toggleAuto(cb) {
  state.auto_execute = cb.checked; sendWS({ action: 'toggle_auto' });
  updateAutoLabel(cb.checked);
  showToast(cb.checked ? 'AUTO EXECUTE ON' : 'AUTO EXECUTE OFF', cb.checked ? 'success' : 'info');
}
function updateAutoLabel(val) {
  const cb = document.getElementById('auto-checkbox');
  if (cb) cb.checked = val;
  const lbl = document.getElementById('auto-label');
  if (lbl) { lbl.textContent = val ? 'AUTO ON' : 'AUTO OFF'; lbl.style.color = val ? '#00e676' : ''; }
}

async function triggerScan() {
  const btn = document.getElementById('scan-btn');
  const icon = document.getElementById('scan-icon');
  btn.classList.add('scanning'); icon.textContent = 'Scanning...'; btn.disabled = true;
  sendWS({ action: 'force_scan' });
  addLog('Scanning semua saham di watchlist...');
  showToast('Scan dimulai (~1-2 menit)...', 'info');
  let attempts = 0;
  const timer = setInterval(async () => {
    try {
      const res = await fetch('/api/signals');
      const sigs = await res.json();
      if (sigs.length > 0) {
        renderSignals(sigs);
        showToast(`Scan selesai: ${sigs.length} sinyal`, 'success');
        addLog(`${sigs.length} sinyal aktif ditemukan`);
      }
    } catch(e) {}
    if (++attempts >= 18) { clearInterval(timer); btn.classList.remove('scanning'); icon.textContent = 'Scan'; btn.disabled = false; }
  }, 10000);
  setTimeout(() => { btn.classList.remove('scanning'); icon.textContent = 'Scan'; btn.disabled = false; }, 180000);
}

// ===== MARKET STATUS =====
function updateMarketStatus() {
  const now = new Date();
  const h = now.getHours(), m = now.getMinutes();
  const isWeekday = now.getDay() >= 1 && now.getDay() <= 5;
  const isOpen = isWeekday && ((h === 9 && m >= 0) || (h > 9 && h < 15) || (h === 15 && m <= 45));
  const dot = document.getElementById('status-dot');
  const txt = document.getElementById('status-text');
  if (dot) dot.className = 'status-dot' + (isOpen ? '' : ' closed');
  if (txt) txt.textContent = isOpen ? 'MARKET BUKA' : 'MARKET TUTUP';
}

// ===== UTILITIES =====
function showToast(msg, type = 'info') {
  const cont = document.getElementById('toast-container');
  const t = document.createElement('div');
  t.className = `toast ${type}`; t.textContent = msg; cont.appendChild(t);
  setTimeout(() => { t.style.opacity = '0'; t.style.transform = 'translateX(100%)'; t.style.transition = '.3s'; setTimeout(() => t.remove(), 300); }, 3500);
}
function addLog(msg, type = '') {
  const log = document.getElementById('alert-log');
  const e = document.createElement('div');
  e.className = `log-entry ${type}`;
  e.textContent = `[${new Date().toLocaleTimeString('id-ID')}] ${msg}`;
  log.insertBefore(e, log.firstChild);
  if (log.children.length > 50) log.removeChild(log.lastChild);
}

// ===== INIT =====
document.addEventListener('DOMContentLoaded', () => {
  initChart();
  connectWS();
  updateMarketStatus();
  setInterval(updateMarketStatus, 60000);
  startPriceRefreshLoop();

  const defaultWL = ['BBRI.JK', 'BBCA.JK', 'TLKM.JK', 'GOTO.JK', 'ANTM.JK',
                     'BMRI.JK', 'ASII.JK', 'PTBA.JK', 'EXCL.JK', 'HMSP.JK'];
  state.watchlist = defaultWL;
  renderWatchlist(defaultWL);  // Render dulu (harga "Memuat...")
  refreshPrices();             // Load harga REAL dari Yahoo Finance
  loadChartReal(currentTicker);

  document.getElementById('ticker-input')?.addEventListener('keypress', e => {
    if (e.key === 'Enter') addWatchlist();
  });
  
  initResizers();
});

// ===== RESIZERS (IDE STYLE SPLITTERS) =====
function initResizers() {
  // Horizontal Resizers (X)
  const resizerX = document.querySelectorAll('.resizer-x');
  resizerX.forEach(resizer => {
    resizer.addEventListener('mousedown', function(e) {
      e.preventDefault();
      const prevPanel = resizer.previousElementSibling;
      const nextPanel = resizer.nextElementSibling;
      let startX = e.clientX;
      let prevWidth = prevPanel.getBoundingClientRect().width;
      let nextWidth = nextPanel ? nextPanel.getBoundingClientRect().width : 0;
      
      const isLeft = resizer.id === 'resizer-left';
      resizer.classList.add('active');
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none'; // Prevent text selection

      const mouseMoveHandler = function(e) {
        const dx = e.clientX - startX;
        if (isLeft) {
          prevPanel.style.width = `${prevWidth + dx}px`;
          prevPanel.style.flex = 'none';
        } else {
          nextPanel.style.width = `${nextWidth - dx}px`;
          nextPanel.style.flex = 'none';
        }
      };

      const mouseUpHandler = function() {
        resizer.classList.remove('active');
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        document.removeEventListener('mousemove', mouseMoveHandler);
        document.removeEventListener('mouseup', mouseUpHandler);
      };

      document.addEventListener('mousemove', mouseMoveHandler);
      document.addEventListener('mouseup', mouseUpHandler);
    });
  });

  // Vertical Resizers (Y)
  const resizerY = document.querySelectorAll('.resizer-y');
  resizerY.forEach(resizer => {
    resizer.addEventListener('mousedown', function(e) {
      e.preventDefault();
      
      let prevPanel = resizer.previousElementSibling;
      let nextPanel = resizer.nextElementSibling;
      
      // Khusus untuk center panel karena ada indicator bar di tengahnya
      if (prevPanel && prevPanel.classList.contains('indicator-bar')) {
        prevPanel = prevPanel.previousElementSibling; // Ambil chart-wrapper
      }

      if (!prevPanel || !nextPanel) return;

      let startY = e.clientY;
      let prevHeight = prevPanel.getBoundingClientRect().height;
      let nextHeight = nextPanel.getBoundingClientRect().height;

      resizer.classList.add('active');
      document.body.style.cursor = 'row-resize';
      document.body.style.userSelect = 'none'; // Prevent text selection

      const mouseMoveHandler = function(e) {
        const dy = e.clientY - startY;
        const newPrevHeight = Math.max(50, prevHeight + dy);
        
        // Gunakan flex basis untuk panel atas, dan biarkan panel bawah mengisi sisanya (flex: 1)
        // Ini mencegah adanya ruang kosong (empty space) di bawah.
        prevPanel.style.flex = `0 0 ${newPrevHeight}px`;
        nextPanel.style.flex = '1 1 0%';
        
        // Paksa resize chart jika ada chart di panel atas atau bawah
        if (typeof chart !== 'undefined') {
          const chartContainer = document.getElementById('main-chart');
          if (chartContainer) chart.applyOptions({ width: chartContainer.clientWidth });
        }
      };

      const mouseUpHandler = function() {
        resizer.classList.remove('active');
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        document.removeEventListener('mousemove', mouseMoveHandler);
        document.removeEventListener('mouseup', mouseUpHandler);
      };

      document.addEventListener('mousemove', mouseMoveHandler);
      document.addEventListener('mouseup', mouseUpHandler);
    });
  });
}
