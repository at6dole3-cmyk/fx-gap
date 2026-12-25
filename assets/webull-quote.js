/* fx-gap · 위불(Webull) USDKRW 시세 파서 (브라우저·테스트 공용, 의존성 없음)
 *
 * Webull 공개 시세 API(https://quotes-gw.webullfintech.com/api/bgw/quote/realtime)가
 * 내려주는 JSON 배열을 fx-gap 카드가 쓰는 형태로 정리한다.
 *   [{"tickerId":913344371,"symbol":"USDKRW","close":"1338.40","change":"4.49",
 *     "changeRatio":"0.0034","preClose":"1333.91","open":"1334.43","high":"1338.56",
 *     "low":"1333.29","tradeTime":"2026-12-25T07:38:43.090+0000","quoteMaker":"REFINITIV", ...}]
 * 2026-12-25 브라우저(Origin: https://at6dole3-cmyk.github.io) 직접 요청에서
 * access-control-allow-origin: * 응답 확인. 실패 시 null 을 돌려주고 호출부가 직전 정상값을 지킨다.
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.FXWebull = api;
})(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : this), function () {
  'use strict';

  var TICKER_ID = 913344371; // Webull USDKRW (USD/Won, FX)
  var QUOTE_URL = 'https://quotes-gw.webullfintech.com/api/bgw/quote/realtime?ids=' + TICKER_ID +
    '&includeSecu=1&includeQuote=1&more=1';
  var MIN_PRICE = 500;   // 원/달러 정상 범위 밖이면 파싱 실패로 본다
  var MAX_PRICE = 3000;

  function numOrNull(v) {
    if (v === null || v === undefined || v === '') return null;
    var n = Number(v);
    return isFinite(n) ? n : null;
  }

  function round2(n) { return Math.round(n * 100) / 100; }
  function round4(n) { return Math.round(n * 10000) / 10000; }

  /* "2026-12-25T07:38:43.090+0000" → "2026-12-25T07:38:43.090Z" (ISO)
     Safari 등에서 "+0000" 오프셋 표기를 거부하는 경우가 있어 "+00:00" 꼴로 고친 뒤 파싱한다. */
  function parseTime(s) {
    if (!s) return null;
    var str = String(s).trim();
    if (/[+-]\d{4}$/.test(str)) str = str.replace(/([+-]\d{2})(\d{2})$/, '$1:$2');
    else if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}/.test(str)) str = str.replace(' ', 'T');
    var ms = Date.parse(str);
    if (isNaN(ms)) return null;
    return new Date(ms).toISOString();
  }

  /* 응답(배열 또는 단일 객체) → 견적 객체 또는 null */
  function parseQuote(payload) {
    if (!payload) return null;
    var arr = Array.isArray(payload) ? payload : [payload];
    var q = null;
    for (var i = 0; i < arr.length; i++) {
      var it = arr[i];
      if (it && (it.symbol === 'USDKRW' || it.disSymbol === 'USDKRW')) { q = it; break; }
    }
    if (!q && arr.length) q = arr[0];
    if (!q || typeof q !== 'object') return null;

    var price = numOrNull(q.close);
    if (price === null || price < MIN_PRICE || price > MAX_PRICE) return null;

    var prev = numOrNull(q.preClose);
    var change = numOrNull(q.change);
    if (change === null && prev !== null) change = price - prev;
    var ratio = numOrNull(q.changeRatio); // 0.0034 = +0.34%
    var pct = ratio !== null ? ratio * 100 : (prev ? (price - prev) / prev * 100 : null);
    var high = numOrNull(q.high);
    var low = numOrNull(q.low);
    var open = numOrNull(q.open);
    var maker = [q.quoteMaker, q.quoteMakerAddress].filter(function (x) { return !!x; }).join(' ');

    return {
      symbol: q.symbol || 'USDKRW',
      price: round2(price),
      prev: prev !== null ? round2(prev) : null,
      change: change !== null ? round2(change) : null,
      pct: pct !== null ? round4(pct) : null,
      high: high !== null ? round2(high) : null,
      low: low !== null ? round2(low) : null,
      open: open !== null ? round2(open) : null,
      quote_at: parseTime(q.tradeTime || q.mkTradeTime),
      raw_time: q.tradeTime || q.mkTradeTime || null,
      maker: maker,
      fetched_at: new Date().toISOString()
    };
  }

  function isValidQuote(q) {
    return !!(q && typeof q === 'object' && isFinite(Number(q.price)) &&
      Number(q.price) >= MIN_PRICE && Number(q.price) <= MAX_PRICE);
  }

  return {
    TICKER_ID: TICKER_ID,
    QUOTE_URL: QUOTE_URL,
    MIN_PRICE: MIN_PRICE,
    MAX_PRICE: MAX_PRICE,
    numOrNull: numOrNull,
    parseTime: parseTime,
    parseQuote: parseQuote,
    isValidQuote: isValidQuote
  };
});
