/**
 * fx-gap 실시간 JSONP 프록시 (Google Apps Script)
 *
 * 브라우저에서 이 웹앱이 직접 Yahoo Finance / 마이뱅크를 호출하면 CORS에 막힙니다.
 * 이 스크립트를 웹앱으로 배포하면 JSON/JSONP로 실시간 값을 내려줄 수 있습니다.
 *
 * 배포: apps-script/배포방법.md 참고
 * 사용: index.html 의 FX_CONFIG.liveJsonp 에 배포 URL을 넣으면
 *       assets/app.js 가 30초마다 이 엔드포인트를 먼저 시도합니다.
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

function doGet(e) {
  var callback = e && e.parameter ? e.parameter.callback : null;
  var payload;
  try {
    payload = JSON.stringify(build_());
  } catch (err) {
    payload = JSON.stringify({ error: String(err) });
  }
  if (callback) {
    return ContentService.createTextOutput(callback + '(' + payload + ');')
      .setMimeType(ContentService.MimeType.JAVASCRIPT);
  }
  return ContentService.createTextOutput(payload).setMimeType(ContentService.MimeType.JSON);
}

function build_() {
  var now = new Date();
  var market = fetchMarket_();
  var banks = fetchBanks_();
  return {
    schema: 1,
    generated_at: Utilities.formatDate(now, 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX"),
    generated_epoch: Math.floor(now.getTime() / 1000),
    market_source: 'Yahoo Finance',
    bank_source: '마이뱅크 은행 고시',
    currencies: ['USD', 'JPY', 'EUR'],
    market: market,
    bank_list: banks
  };
}

function fetchMarket_() {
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
        quote_epoch: ts,
        quote_time: ts ? Utilities.formatDate(new Date(ts * 1000), 'Asia/Seoul', "yyyy-MM-dd'T'HH:mm:ssXXX") : null
      };
    } catch (err) {
      out[key] = { code: key, unit: meta.unit, symbol: meta.symbol, error: String(err) };
    }
  });
  return out;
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
