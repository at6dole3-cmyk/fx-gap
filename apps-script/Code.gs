/**
 * fx-gap 실시간 JSONP 프록시 (Google Apps Script) — schema 2
 *
 * 브라우저에서 이 웹앱이 직접 Yahoo Finance / 마이뱅크 / 텔레그램을 호출하면 CORS에 막힙니다.
 * 이 스크립트를 웹앱으로 배포하면 JSON/JSONP로 실시간 값을 내려줄 수 있습니다.
 *
 * 배포: apps-script/배포방법.md 참고
 * 사용: index.html 의 FX_CONFIG.liveJsonp 에 배포 URL을 넣으면
 *       assets/app.js 가 5초마다 이 엔드포인트를 먼저 시도합니다.
 *
 * 모드
 *   ?light=1  시장 환율(Yahoo spark 1회) + 토스·카뱅(텔레그램 1회)만 내려준다. 5초 폴링용(UrlFetch 2회/요청).
 *   (기본)    위 값 + 8개 은행 고시. 은행 고시는 5분간 CacheService 에 캐시한다.
 */
var BANKS = [
  ['005', 'KEB하나'],
  ['004', '국민은행'],
  ['003', '기업은행'],
  ['020', '우리은행'],
  ['088', '신한은행'],
  ['011', 'NH농협'],
  ['032', '부산은행'],
  ['023', 'SC제일']
];

var SYMBOLS = {
  USD: { symbol: 'KRW=X', unit: 1 },
  JPY: { symbol: 'JPYKRW=X', unit: 100 },
  EUR: { symbol: 'EURKRW=X', unit: 1 }
};

var TOSS_PAGE = 'https://t.me/s/toss_and_kakaobank';
var TOSS_CHANNEL_URL = 'https://t.me/toss_and_kakaobank';
var TOSS_SOURCE = '텔레그램 공개 채널 @toss_and_kakaobank (토스/카뱅)';
var TOSS_HISTORY_MAX = 20;
var TOSS_SUSPECT_GAP = 20;   // 정상 갭은 0.3~4원대. 20원이 넘으면 글 오류로 보고 제외
var BANK_CACHE_SEC = 300;    // 은행 고시 캐시 5분

function doGet(e) {
  var p = (e && e.parameter) || {};
  var callback = p.callback || null;
  var light = p.light === '1';
  var payload;
  try {
    payload = JSON.stringify(build_(light));
  } catch (err) {
    payload = JSON.stringify({ error: String(err) });
  }
  if (callback) {
    return ContentService.createTextOutput(callback + '(' + payload + ');')
      .setMimeType(ContentService.MimeType.JAVASCRIPT);
  }
  return ContentService.createTextOutput(payload).setMimeType(ContentService.MimeType.JSON);
}

function build_(light) {
  var now = new Date();
  var out = {
    schema: 2,
    generated_at: Utilities.formatDate(now, 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX"),
    generated_epoch: Math.floor(now.getTime() / 1000),
    market_source: 'Yahoo Finance',
    bank_source: '마이뱅크 은행 고시',
    currencies: ['USD', 'JPY', 'EUR'],
    market: fetchMarketFast_(),
    toss_kakao: fetchTossKakao_()
  };
  if (!light) out.bank_list = fetchBanksCached_();
  return out;
}

/* ── 시장 환율: spark 1회 호출(3통화) → 실패 시 통화별 chart API ── */
function fetchMarketFast_() {
  var out = {};
  try {
    var syms = ['KRW=X', 'JPYKRW=X', 'EURKRW=X'];
    var url = 'https://query1.finance.yahoo.com/v8/finance/spark?symbols=' +
      encodeURIComponent(syms.join(',')) + '&range=1d&interval=1m';
    var res = UrlFetchApp.fetch(url, { muteHttpExceptions: true, headers: { 'User-Agent': 'Mozilla/5.0' } });
    if (res.getResponseCode() === 200) {
      var d = JSON.parse(res.getContentText());
      Object.keys(SYMBOLS).forEach(function (key) {
        var meta = SYMBOLS[key];
        var q = d[meta.symbol];
        if (!q) return;
        var closes = (q.close || []).filter(function (x) { return x !== null && x !== undefined; });
        var price = q.fulldayPrice;
        if (price === null || price === undefined) price = closes.length ? closes[closes.length - 1] : null;
        if (price === null || price === undefined) return;
        var prev = q.previousClose || q.chartPreviousClose;
        var unit = meta.unit;
        var tsList = q.timestamp || [];
        var ts = tsList.length ? tsList[tsList.length - 1] : null;
        out[key] = {
          code: key,
          unit: unit,
          symbol: meta.symbol,
          price: price * unit,
          prev: prev ? prev * unit : null,
          change: prev ? (price - prev) * unit : 0,
          pct: prev ? (price - prev) / prev * 100 : 0,
          day_high: closes.length ? Math.max.apply(null, closes) * unit : null,
          day_low: closes.length ? Math.min.apply(null, closes) * unit : null,
          quote_epoch: ts,
          quote_time: ts ? Utilities.formatDate(new Date(ts * 1000), 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX") : null
        };
      });
      if (out.USD && out.JPY && out.EUR) return out;
    }
  } catch (err) { /* 아래 통화별 chart API로 재시도 */ }
  return fetchMarketPerSymbol_();
}

function fetchMarketPerSymbol_() {
  var out = {};
  Object.keys(SYMBOLS).forEach(function (key) {
    var meta = SYMBOLS[key];
    try {
      var url = 'https://query1.finance.yahoo.com/v8/finance/chart/' + encodeURIComponent(meta.symbol) +
        '?interval=1m&range=1d';
      var res = UrlFetchApp.fetch(url, { muteHttpExceptions: true, headers: { 'User-Agent': 'Mozilla/5.0' } });
      var d = JSON.parse(res.getContentText()).chart.result[0].meta;
      var price = d.regularMarketPrice;
      var prev = d.previousClose || d.chartPreviousClose;
      var ts = d.regularMarketTime;
      var unit = meta.unit;
      out[key] = {
        code: key,
        unit: unit,
        symbol: meta.symbol,
        price: price * unit,
        prev: prev ? prev * unit : null,
        change: prev ? (price - prev) * unit : 0,
        pct: prev ? (price - prev) / prev * 100 : 0,
        day_high: d.regularMarketDayHigh ? d.regularMarketDayHigh * unit : null,
        day_low: d.regularMarketDayLow ? d.regularMarketDayLow * unit : null,
        quote_epoch: ts,
        quote_time: ts ? Utilities.formatDate(new Date(ts * 1000), 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX") : null
      };
    } catch (err) {
      out[key] = { code: key, unit: meta.unit, symbol: meta.symbol, error: String(err) };
    }
  });
  return out;
}

/* ── 토스·카뱅: 텔레그램 공개 미리보기 HTML 파싱 ── */
function fetchTossKakao_() {
  try {
    var res = UrlFetchApp.fetch(TOSS_PAGE, {
      muteHttpExceptions: true,
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36',
        'Accept-Language': 'ko-KR,ko;q=0.9'
      }
    });
    if (res.getResponseCode() !== 200) return null;
    return parseTossPage_(res.getContentText());
  } catch (err) {
    return null;
  }
}

function parseTossPage_(html) {
  var blocks = html.split(/(?=<div class="tgme_widget_message[^"]*"[^>]*data-post=)/);
  var items = [];
  for (var i = 0; i < blocks.length; i++) {
    var b = blocks[i];
    var pm = /data-post="toss_and_kakaobank\/(\d+)"/.exec(b);
    if (!pm) continue;
    var tm = /<time datetime="([^"]+)"/.exec(b);
    var tx = /class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<\/div>/.exec(b);
    if (!tm || !tx) continue;
    var txt = tx[1].replace(/<br\s*\/?>/g, '\n').replace(/<[^>]+>/g, '');
    txt = txt.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"').replace(/&#39;/g, "'");
    var mt = /토스[ \t]*([0-9]+(?:\.[0-9]+)?)/.exec(txt);
    var mk = /카뱅[ \t]*([0-9]+(?:\.[0-9]+)?)/.exec(txt);
    if (!mt || !mk) continue;
    var toss = parseFloat(mt[1]), kakao = parseFloat(mk[1]);
    var dt = new Date(tm[1]);
    if (isNaN(toss) || isNaN(kakao) || isNaN(dt.getTime())) continue;
    var gap = Math.round(Math.abs(toss - kakao) * 100) / 100;
    var suspect = gap >= TOSS_SUSPECT_GAP || toss < 500 || toss > 3000 || kakao < 500 || kakao > 3000;
    items.push({
      post_id: parseInt(pm[1], 10),
      url: TOSS_CHANNEL_URL + '/' + pm[1],
      posted_at: Utilities.formatDate(dt, 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX"),
      toss: toss,
      kakao: kakao,
      gap: gap,
      cheaper: toss < kakao ? 'toss' : (kakao < toss ? 'kakao' : 'same'),
      kind: txt.indexOf('작아졌') >= 0 ? 'shrink' : 'gap',
      suspect: suspect
    });
  }
  items.sort(function (a, b) { return a.post_id - b.post_id; });
  var sane = items.filter(function (x) { return !x.suspect; });
  var hist = sane.slice().reverse().slice(0, TOSS_HISTORY_MAX);
  if (!hist.length) return null;
  var now = new Date();
  return {
    source: TOSS_SOURCE,
    channel_url: TOSS_CHANNEL_URL,
    page_url: TOSS_PAGE,
    fetched_at: Utilities.formatDate(now, 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX"),
    fetched_epoch: Math.floor(now.getTime() / 1000),
    latest: hist[0],
    history: hist,
    suspects_excluded: items.length - sane.length
  };
}

/* ── 8개 은행 고시 (5분 캐시) ── */
function fetchBanksCached_() {
  var cache = null;
  try { cache = CacheService.getScriptCache(); } catch (err) {}
  if (cache) {
    try {
      var hit = cache.get('fx_banks_v1');
      if (hit) return JSON.parse(hit);
    } catch (err) {}
  }
  var banks = fetchBanks_();
  var okCount = 0;
  (banks || []).forEach(function (b) { if (b && b.USD) okCount++; });
  if (cache && okCount >= 6) {
    try { cache.put('fx_banks_v1', JSON.stringify(banks), BANK_CACHE_SEC); } catch (err) {}
  }
  return banks;
}

var OPT_RE = /<option value="(USD|JPY|EUR)"([\s\S]*?)<\/option>/g;
var ATTR_RE = /data-(input-unit|buy-rate|sell-rate|send-rate)="([\d.]+)"/g;

function fetchBanks_() {
  var list = [];
  for (var i = 0; i < BANKS.length; i++) {
    var code = BANKS[i][0], name = BANKS[i][1];
    try {
      var res = UrlFetchApp.fetch('https://exchange.mibank.me/bank?bank_cd=' + code, {
        muteHttpExceptions: true,
        headers: { 'User-Agent': 'Mozilla/5.0' }
      });
      var html = res.getContentText();
      var stamp = /<span class="date">\s*([\d.\s:]+?)\s*기준/.exec(html);
      var dateS = null, timeS = null, iso = null;
      if (stamp) {
        var m = /(\d{4})\.(\d{2})\.(\d{2})\s*(\d{2}):(\d{2})/.exec(stamp[1]);
        if (m) {
          dateS = m[1] + '-' + m[2] + '-' + m[3];
          timeS = m[4] + ':' + m[5];
          iso = dateS + 'T' + timeS + ':00+09:00';
        }
      }
      var item = { code: code, name: name, date: dateS, time: timeS, quoted_at: iso };
      var m2, re = new RegExp(OPT_RE.source, 'g');
      while ((m2 = re.exec(html)) !== null) {
        var cur = m2[1], body = m2[2], a = {}, m3, re2 = new RegExp(ATTR_RE.source, 'g');
        while ((m3 = re2.exec(body)) !== null) a[m3[1]] = m3[2];
        if (!a['buy-rate'] || !a['sell-rate']) continue;
        var buy = parseFloat(a['buy-rate']), sell = parseFloat(a['sell-rate']);
        item[cur] = {
          unit: parseInt(a['input-unit'] || '1', 10),
          base: Math.round((buy + sell) * 50) / 100,
          buy: buy,
          sell: sell,
          send: a['send-rate'] ? parseFloat(a['send-rate']) : null
        };
      }
      list.push(item);
    } catch (err) {
      list.push({ code: code, name: name, error: String(err) });
    }
  }
  return list;
}
