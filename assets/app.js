/* fx-gap — 실시간 환율 · 8개 은행 GAP 비교 */
(function () {
  'use strict';

  var cfg = window.FX_CONFIG || {};
  var SNAPSHOT_LOCAL = 'data/rates.json';
  var SNAPSHOT_LIVE = cfg.liveSnapshot || 'https://raw.githubusercontent.com/at6dole3-cmyk/fx-gap/data/data/rates.json';
  var LIVE_JSONP = cfg.liveJsonp || null; // Google Apps Script JSONP 프록시(선택)
  var TICK_MS = 30000;
  var STALE_MIN = 10;          // 스냅샷이 이보다 오래되면
  var CLIENT_EVERY_MS = 300000; // 브라우저가 은행 고시를 직접 받아오는 최소 간격(5분)
  var BANK_LIST = [['005', 'KEB하나'], ['004', '국민은행'], ['003', '기업은행'], ['020', '우리은행'],
                   ['088', '신한은행'], ['011', 'NH농협'], ['032', '부산은행'], ['023', 'SC제일']];

  var CUR = {
    USD: { name: '달러', pair: 'USD-KRW', unit: 1, sym: '$', label: 'USD', digits: 2, title: '달러 USD-KRW' },
    JPY: { name: '엔화', pair: 'JPY-KRW', unit: 100, sym: '¥', label: 'JPY', digits: 2, title: '엔 JPY-KRW (100엔)' },
    EUR: { name: '유로', pair: 'EUR-KRW', unit: 1, sym: '€', label: 'EUR', digits: 2, title: '유로 EUR-KRW' }
  };
  var ORDER = ['USD', 'JPY', 'EUR'];

  var state = {
    data: null,
    cur: 'ALL',
    auto: true,
    calcCur: 'USD',
    calcMode: 'buy',
    calcAmount: { USD: 1000, JPY: 100000, EUR: 1000 },
    discount: 50,
    nextAt: null,
    failCount: 0,
    lastOkAt: null
  };

  var $ = function (id) { return document.getElementById(id); };
  var el = function (tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  /* ── 숫자 서식 ───────────────────────── */
  function fmt(n, d) {
    if (n === null || n === undefined || isNaN(n)) return '–';
    return Number(n).toLocaleString('ko-KR', { minimumFractionDigits: d === undefined ? 2 : d, maximumFractionDigits: d === undefined ? 2 : d });
  }
  function signed(n, d) {
    if (n === null || n === undefined || isNaN(n)) return '–';
    var s = n > 0 ? '+' : (n < 0 ? '−' : '');
    return s + fmt(Math.abs(n), d);
  }
  function cls(n) { return n > 0.0001 ? 'pos' : (n < -0.0001 ? 'neg' : 'flat'); }
  function hhmm(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    return pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function ymd(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    return d.getFullYear() + '. ' + (d.getMonth() + 1) + '. ' + d.getDate() + '.';
  }
  function stampText(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    var now = new Date();
    var sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    return (sameDay ? '' : pad(d.getMonth() + 1) + '.' + pad(d.getDate()) + ' ') + hhmm(iso);
  }

  function ageMinutes(iso) {
    if (!iso) return Infinity;
    var t = new Date(iso).getTime();
    if (isNaN(t)) return Infinity;
    return (Date.now() - t) / 60000;
  }

  /* ── 데이터 ─────────────────────────── */
  function fetchJSON(url, timeoutMs) {
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 8000) : null;
    return fetch(url, { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .finally(function () { if (timer) clearTimeout(timer); });
  }

  function jsonp(url, timeoutMs) {
    return new Promise(function (resolve, reject) {
      var cb = 'fxgap_cb_' + Math.random().toString(36).slice(2);
      var s = document.createElement('script');
      var t = setTimeout(function () { cleanup(); reject(new Error('timeout')); }, timeoutMs || 8000);
      function cleanup() {
        clearTimeout(t);
        try { delete window[cb]; } catch (e) { window[cb] = undefined; }
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      window[cb] = function (payload) { cleanup(); resolve(payload); };
      s.onerror = function () { cleanup(); reject(new Error('jsonp error')); };
      s.src = url + (url.indexOf('?') >= 0 ? '&' : '?') + 'callback=' + cb;
      document.head.appendChild(s);
    });
  }

  function newer(a, b) {
    if (!b) return true;
    return (a.generated_epoch || 0) > (b.generated_epoch || 0);
  }

  function apply(data, opts) {
    if (!data || !data.market || !data.bank_list) return false;
    if (!newer(data, state.data) && !(opts && opts.force)) return false;
    if (opts && opts.source) state.source = opts.source;
    state.data = data;
    state.lastOkAt = new Date();
    state.failCount = 0;
    render();
    return true;
  }

  function load(initial) {
    setBusy(true);
    var chain;
    if (initial) {
      // 첫 화면: 같은 출처 스냅샷으로 즉시 표시
      chain = fetchJSON(SNAPSHOT_LOCAL, 5000)
        .then(function (d) { apply(d, { force: true, source: 'local' }); })
        .catch(function () { /* 아래 라이브 스냅샷으로 재시도 */ })
        .then(function () { return fetchLive(); });
    } else {
      chain = fetchLive();
    }
    return chain;
  }

  /* 스냅샷이 오래됐을 때 브라우저가 마이뱅크 은행 고시를 직접 받아온다 (CORS 허용 확인됨) */
  function fetchBankRatesDirect() {
    var started = Date.now();
    var chunks = [];
    for (var i = 0; i < BANK_LIST.length; i += 3) chunks.push(BANK_LIST.slice(i, i + 3));
    var out = [];
    function grab(group) {
      return Promise.all(group.map(function (item) {
        var ctrl = ('AbortController' in window) ? new AbortController() : null;
        var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, 12000) : null;
        return fetch('https://exchange.mibank.me/bank?bank_cd=' + item[0], { mode: 'cors', cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
          .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); })
          .then(function (html) { return parseBankHtml(item[0], item[1], html); })
          .catch(function () { return null; })
          .finally(function () { if (timer) clearTimeout(timer); });
      })).then(function (rows) { rows.forEach(function (r) { if (r) out.push(r); }); });
    }
    return chunks.reduce(function (chain, group) { return chain.then(function () { return grab(group); }); }, Promise.resolve())
      .then(function () { return out.length >= 6 ? out : null; })
      .then(function (rows) { state.lastClientAt = Date.now(); return rows; });
  }

  function parseBankHtml(code, name, html) {
    var doc = new DOMParser().parseFromString(html, 'text/html');
    var stampEl = doc.querySelector('.date');
    var date = null, time = null;
    if (stampEl) {
      var m = /(\d{4})\.(\d{2})\.(\d{2})\s*(\d{2}):(\d{2})/.exec(stampEl.textContent);
      if (m) { date = m[1] + '-' + m[2] + '-' + m[3]; time = m[4] + ':' + m[5]; }
    }
    var item = { code: code, name: name, date: date, time: time };
    var opts = doc.querySelectorAll('select[name="nation"] option');
    [].forEach.call(opts, function (opt) {
      var cur = opt.value;
      if (['USD', 'JPY', 'EUR'].indexOf(cur) < 0) return;
      var buy = parseFloat(opt.getAttribute('data-buy-rate'));
      var sell = parseFloat(opt.getAttribute('data-sell-rate'));
      if (isNaN(buy) || isNaN(sell)) return;
      item[cur] = {
        unit: parseInt(opt.getAttribute('data-input-unit') || '1', 10),
        base: Math.round((buy + sell) * 50) / 100,
        buy: buy,
        sell: sell,
        send: parseFloat(opt.getAttribute('data-send-rate')) || null
      };
    });
    if (!item.USD) return null;
    return item;
  }

  function fetchLive() {
    var tryLive = LIVE_JSONP
      ? jsonp(LIVE_JSONP + '?t=' + Date.now(), 7000).catch(function () { return null; })
      : Promise.resolve(null);
    return tryLive.then(function (payload) {
      if (payload && apply(payload)) return 'live';
      return fetchJSON(SNAPSHOT_LIVE + '?t=' + Date.now(), 8000)
        .then(function (d) { return apply(d, { source: 'snapshot' }) ? 'snapshot' : 'same'; })
        .catch(function () {
          return fetchJSON(SNAPSHOT_LOCAL + '?t=' + Date.now(), 6000)
            .then(function (d) { return apply(d, { source: 'local' }) ? 'local' : 'same'; });
        });
    }).then(function (src) {
      maybeFetchDirect();
      drawStatus();
      return src;
    }).catch(function () {
      state.failCount++;
      drawStatus();
    }).finally(function () { setBusy(false); });
  }

  function maybeFetchDirect() {
    if (!state.data) return;
    var forced = !!state.clientForce;
    state.clientForce = false;
    if (!forced && ageMinutes(state.data.generated_at) < STALE_MIN) return;
    if (state.clientBusy) return;
    var guard = forced ? 60000 : CLIENT_EVERY_MS;
    if (state.lastClientAt && (Date.now() - state.lastClientAt) < guard) return;
    state.clientBusy = true;
    fetchBankRatesDirect().then(function (rows) {
      if (!rows) return;
      var merged = {
        schema: state.data.schema || 1,
        generated_at: new Date().toISOString(),
        generated_epoch: Math.floor(Date.now() / 1000),
        market_source: state.data.market_source,
        bank_source: '마이뱅크 은행 고시(브라우저 직접)',
        currencies: state.data.currencies,
        market: state.data.market,
        bank_list: rows
      };
      apply(merged, { force: true, source: 'direct' });
    }).finally(function () { state.clientBusy = false; });
  }

  function setBusy(on) {
    var b = $('btnRefresh');
    if (b) b.setAttribute('data-busy', on ? '1' : '0');
  }

  /* ── 상태줄 ─────────────────────────── */
  function drawStatus() {
    var d = state.data;
    var dot = $('statusDot'), txt = $('statusText'), src = $('statusSrc');
    if (!d) {
      dot.className = 'dot err';
      txt.textContent = '환율을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.';
      src.textContent = '';
      return;
    }
    var age = ageMinutes(d.generated_at);
    var stale = age > 20;
    dot.className = 'dot' + (state.failCount > 0 && state.source !== 'live' && state.source !== 'snapshot' ? ' err' : (stale ? ' stale' : ''));

    var m = d.market[state.cur === 'ALL' ? 'USD' : state.cur] || d.market.USD;
    var parts = [];
    parts.push('시장 ' + stampText(m.quote_time));
    var latest = latestQuote(d.bank_list, state.cur === 'ALL' ? 'USD' : state.cur);
    if (latest) parts.push('은행 고시 ' + latest);
    parts.push('갱신 ' + hhmm(d.generated_at));
    txt.textContent = parts.join(' · ');

    var srcName = state.source === 'live' ? '실시간 프록시'
      : (state.source === 'local' ? '내장 스냅샷'
      : (state.source === 'direct' ? '브라우저 직접 수집' : '자동 수집(5분)'));
    src.textContent = 'Yahoo Finance · 마이뱅크 · ' + srcName + (stale ? ' · 수집 지연' : '');
    tickCountdown();
  }

  function latestQuote(banks, cur) {
    var best = null;
    (banks || []).forEach(function (b) {
      var q = b[cur];
      if (!q || !b.time) return;
      if (!best || String(b.date + b.time) > String(best.date + best.time)) best = { date: b.date, time: b.time };
    });
    if (!best) return null;
    var md = (best.date || '').slice(5).replace('-', '.');
    return md + ' ' + best.time;
  }

  function tickCountdown() {
    var net = $('statusNet');
    if (!net) return;
    if (!state.auto || !state.nextAt) { net.textContent = ''; return; }
    var s = Math.max(0, Math.round((state.nextAt - Date.now()) / 1000));
    net.textContent = '다음 갱신 ' + s + '초';
  }

  /* ── 화면 렌더 ───────────────────────── */
  function render() {
    var d = state.data;
    if (!d) return;
    var host = $('sections');
    host.innerHTML = '';
    ORDER.forEach(function (cur) {
      if (state.cur !== 'ALL' && state.cur !== cur) return;
      host.appendChild(buildSection(d, cur));
      if (cur === 'USD' && state.cur === 'ALL') { /* 순서 유지 */ }
    });
    drawStatus();
    renderCalc();
  }

  function buildSection(d, cur) {
    var meta = CUR[cur];
    var m = d.market[cur] || {};
    var banks = (d.bank_list || []).filter(function (b) { return b && b[cur]; });
    var priceUnit = m.unit || meta.unit;

    var sec = el('section', 'sec');
    sec.setAttribute('data-cur', cur);
    sec.setAttribute('aria-labelledby', 'sec-' + cur);

    var head = el('div', 'sec-head');
    var h = el('h2', 'sec-title');
    h.id = 'sec-' + cur;
    h.textContent = meta.title;
    if (cur === 'JPY') { var u = el('span', 'unit', '100엔 기준'); h.appendChild(u); }
    head.appendChild(h);
    var stamp = el('span', 'stamp', '시세 ' + stampText(m.quote_time));
    head.appendChild(stamp);
    sec.appendChild(head);

    var change = (m.price != null && m.prev != null) ? (m.price - m.prev) : 0;
    var pct = (m.prev ? change / m.prev * 100 : 0);
    var row = el('div', 'price-row');
    var p = el('div', 'price ' + cls(change), fmt(m.price, 2));
    p.setAttribute('aria-label', meta.name + ' ' + fmt(m.price, 2) + '원');
    row.appendChild(p);
    var chg = el('div', 'chg');
    chg.appendChild(el('span', 'v ' + cls(change), signed(change, 2)));
    chg.appendChild(el('span', 'p', signed(pct, 2) + '%'));
    row.appendChild(chg);
    sec.appendChild(row);

    var hl = el('div', 'hl');
    if (m.day_high != null) hl.innerHTML += '고가 <b>' + fmt(m.day_high, 2) + '</b>';
    if (m.day_low != null) hl.innerHTML += '저가 <b>' + fmt(m.day_low, 2) + '</b>';
    if (m.prev != null) hl.innerHTML += '전일 <b>' + fmt(m.prev, 2) + '</b>';
    hl.innerHTML += '<span style="margin-left:auto;opacity:.8">출처 ' + (m.symbol || '') + '</span>';
    sec.appendChild(hl);

    /* 표 */
    var bestBuy = null, bestSell = null;
    banks.forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      if (bestBuy === null || q.buy < bestBuy) bestBuy = q.buy;
      if (bestSell === null || q.sell > bestSell) bestSell = q.sell;
    });

    var wrap = el('div', 'tbl-wrap');
    var t = el('table', 'banks');
    t.innerHTML = '<caption>' + meta.name + ' 은행별 기준환율과 GAP</caption>' +
      '<thead><tr><th scope="col">은행</th><th scope="col">기준환율</th><th scope="col">GAP</th>' +
      '<th scope="col" class="cash">현찰 살 때</th><th scope="col" class="cash">현찰 팔 때</th>' +
      '<th scope="col">기준일자</th><th scope="col">기준시간</th></tr></thead>';
    var tb = el('tbody');
    banks.forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      var gap = (m.price != null) ? (m.price - q.base) : null;
      var tr = el('tr');
      var isBestBuy = bestBuy !== null && Math.abs(q.buy - bestBuy) < 1e-9;
      var isBestSell = bestSell !== null && Math.abs(q.sell - bestSell) < 1e-9;
      if (isBestBuy) tr.className = 'best';

      var tdName = el('td');
      var nm = el('span', 'bank-name', b.name);
      if (isBestBuy) { var b1 = el('span', 'badge buy', '살 때 유리'); nm.appendChild(b1); }
      if (isBestSell) { var b2 = el('span', 'badge sell', '팔 때 유리'); nm.appendChild(b2); }
      tdName.appendChild(nm);
      tr.appendChild(tdName);

      var tdBase = el('td', 'base', fmt(q.base, 2));
      tr.appendChild(tdBase);

      var tdGap = el('td', 'gap ' + cls(gap), signed(gap, 2));
      tr.appendChild(tdGap);

      var tdBuy = el('td', 'cash', fmt(q.buy, 2));
      var tdSell = el('td', 'cash', fmt(q.sell, 2));
      tr.appendChild(tdBuy);
      tr.appendChild(tdSell);

      tr.appendChild(el('td', 'date', (b.date || '').replace(/^\d{4}[-.]/, '').replace(/[-.]/, '.')));
      tr.appendChild(el('td', 'time', b.time || '–'));
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    wrap.appendChild(t);
    sec.appendChild(wrap);

    var foot = el('div', 'tbl-foot');
    var mAge = ageMinutes(m.quote_time);
    foot.innerHTML = '기준환율은 은행 고시 <b>현찰 살 때·팔 때의 중간값(매매기준율)</b>입니다. ' +
      'GAP = 시장 ' + fmt(m.price, 2) + ' − 은행 기준환율' +
      (mAge > 60 ? ' <b>(' + hhmm(m.quote_time) + ' 시세 기준·이후 변동 미반영)</b>' : '') + '. ' +
      '은행 고시 시각이 오래될수록 실제 창구 환율과 차이가 날 수 있습니다.';
    sec.appendChild(foot);
    return sec;
  }

  /* ── 계산기 ─────────────────────────── */
  function parseAmount(v) {
    var n = Number(String(v).replace(/[^0-9.]/g, ''));
    return isNaN(n) ? 0 : n;
  }

  function renderCalc() {
    var d = state.data;
    var body = $('calcBody');
    if (!d || !body) return;
    var cur = state.calcCur, meta = CUR[cur], mode = state.calcMode;
    var amount = state.calcAmount[cur];
    var disc = state.discount / 100;

    $('calcSymbol').textContent = meta.sym;
    $('calcUnit').textContent = cur === 'JPY' ? '엔' : meta.label;
    $('calcResultHead').textContent = mode === 'buy' ? '필요 원화' : '받는 원화';

    var rows = [];
    (d.bank_list || []).forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      var applied;
      if (mode === 'buy') applied = q.base + (q.buy - q.base) * (1 - disc);
      else applied = q.base - (q.base - q.sell) * (1 - disc);
      var krw = (amount / (q.unit || meta.unit)) * applied;
      rows.push({ name: b.name, applied: applied, krw: krw, time: b.time, date: b.date });
    });

    var best = null;
    rows.forEach(function (r) {
      if (best === null) { best = r; return; }
      if (mode === 'buy' ? r.applied < best.applied : r.applied > best.applied) best = r;
    });

    body.innerHTML = '';
    rows.forEach(function (r) {
      var tr = el('tr');
      if (best && r.name === best.name) tr.className = 'best';
      tr.appendChild(el('td', null, r.name + (best && r.name === best.name ? (mode === 'buy' ? '  최저' : '  최고') : '')));
      tr.appendChild(el('td', null, fmt(r.applied, 2)));
      tr.appendChild(el('td', null, fmt(Math.round(r.krw), 0) + '원'));
      body.appendChild(tr);
    });

    var unitNote = cur === 'JPY' ? '엔화는 100엔 기준 환율이라 입력한 엔화 금액을 100으로 나눠 계산합니다. ' : '';
    $('calcNote').textContent = unitNote +
      '우대율 ' + state.discount + '% 기준 · 적용환율 = 기준환율 ' + (mode === 'buy' ? '+ (현찰 살 때 − 기준환율)' : '− (기준환율 − 현찰 팔 때)') +
      ' × (1 − 우대율). 우대율 100%면 매매기준율, 0%면 고시 현찰가입니다. 수수료·전신료는 반영하지 않은 참고값입니다.';
  }

  /* ── 이벤트 ─────────────────────────── */
  function bind() {
    var btn = $('btnRefresh');
    if (btn) btn.addEventListener('click', function () {
      state.nextAt = Date.now() + TICK_MS;
      state.lastClientAt = 0;
      state.clientForce = true;
      load(false);
    });

    var auto = $('autoToggle');
    if (auto) auto.addEventListener('change', function () {
      state.auto = auto.checked;
      auto.closest('.auto').setAttribute('data-on', state.auto ? '1' : '0');
      if (state.auto) { state.nextAt = Date.now() + TICK_MS; tickCountdown(); }
      else { state.nextAt = null; tickCountdown(); }
    });

    document.querySelectorAll('.tab').forEach(function (tab) {
      tab.addEventListener('click', function () {
        document.querySelectorAll('.tab').forEach(function (t) { t.setAttribute('aria-selected', 'false'); });
        tab.setAttribute('aria-selected', 'true');
        state.cur = tab.getAttribute('data-cur');
        render();
        try { history.replaceState(null, '', state.cur === 'ALL' ? './' : './?cur=' + state.cur); } catch (e) {}
      });
    });

    $('calcCur').addEventListener('click', function (e) {
      var b = e.target.closest('.chip'); if (!b) return;
      state.calcCur = b.getAttribute('data-c');
      this.querySelectorAll('.chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
      $('calcAmount').value = state.calcAmount[state.calcCur].toLocaleString('ko-KR');
      renderCalc();
    });

    $('calcMode').addEventListener('click', function (e) {
      var b = e.target.closest('.chip'); if (!b) return;
      state.calcMode = b.getAttribute('data-m');
      this.querySelectorAll('.chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
      renderCalc();
    });

    var amount = $('calcAmount');
    amount.addEventListener('input', function () {
      var n = parseAmount(amount.value);
      state.calcAmount[state.calcCur] = n;
      var pos = amount.selectionStart;
      var formatted = n.toLocaleString('ko-KR');
      if (formatted !== amount.value && (amount.value.length - 0) < 18) {
        amount.value = formatted;
        try { amount.setSelectionRange(pos + (formatted.length - formatted.replace(/,/g, '').length), pos + (formatted.length - formatted.replace(/,/g, '').length)); } catch (e) {}
      }
      renderCalc();
    });

    var slider = $('calcDiscount');
    slider.addEventListener('input', function () {
      state.discount = Number(slider.value);
      $('calcDiscountOut').textContent = state.discount + '%';
      renderCalc();
    });

    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && state.auto) { state.nextAt = Date.now() + TICK_MS; load(false); }
    });
  }

  /* ── 타이머 ─────────────────────────── */
  function startLoop() {
    state.nextAt = Date.now() + TICK_MS;
    setInterval(function () {
      if (!state.auto || document.hidden) return;
      if (Date.now() >= state.nextAt) {
        state.nextAt = Date.now() + TICK_MS;
        load(false);
      }
    }, 1000);
    setInterval(tickCountdown, 1000);
  }

  /* ── 시작 ───────────────────────────── */
  function init() {
    var q = new URLSearchParams(location.search).get('cur');
    if (q && CUR[q]) {
      state.cur = q;
      document.querySelectorAll('.tab').forEach(function (t) {
        t.setAttribute('aria-selected', String(t.getAttribute('data-cur') === q));
      });
    }
    bind();
    startLoop();
    load(true);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
