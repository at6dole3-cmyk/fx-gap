#!/usr/bin/env python3
"""fx-gap 위불(Webull) USDKRW 파서 단위 테스트.

assets/webull-quote.js 를 브라우저 엔진(Playwright Chromium)에서 그대로 실행해 검증한다.

    python3 tests/test_webull_quote.py            # 단위 테스트만
    FX_WEBULL_LIVE=1 python3 tests/test_webull_quote.py   # 실제 API 라이브 응답도 검증

Playwright 가 없으면 단위 테스트는 건너뛴다(정적 검사만 실행).
"""
import json
import os
import sys
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARSER_JS = ROOT / "assets" / "webull-quote.js"
QUOTE_URL = ("https://quotes-gw.webullfintech.com/api/bgw/quote/realtime"
             "?ids=913344371&includeSecu=1&includeQuote=1&more=1")

# 2026-12-25 16:38:43 KST 실측 응답 (quotes-gw.webullfintech.com)
LIVE_FIXTURE = [{
    "tickerId": 913344371, "exchangeId": 55, "type": 6, "regionId": 6, "regionCode": "US",
    "name": "USD/Won", "symbol": "USDKRW", "disSymbol": "USDKRW", "disExchangeCode": "FX",
    "exchangeCode": "CURRENCY", "listStatus": 1, "template": "forex",
    "mkTradeTime": "2026-12-25T07:38:43.090+0000", "tradeTime": "2026-12-25T07:38:43.090+0000",
    "status": "T", "close": "1338.40", "change": "4.49", "changeRatio": "0.0034",
    "preClose": "1333.91", "open": "1334.43", "high": "1338.56", "low": "1333.29",
    "quoteMaker": "REFINITIV", "quoteMakerAddress": "GFX", "currencyCode": "KRW", "lotSize": "1"
}]


class _Browser:
    """Playwright Chromium 페이지 하나를 열어 webull-quote.js 를 주입한다."""
    pw = None
    browser = None
    page = None

    @classmethod
    def start(cls):
        if cls.page is not None:
            return cls.page
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # pragma: no cover
            raise unittest.SkipTest("playwright 없음: %s" % exc)
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(args=["--no-sandbox"])
            cls.page = cls.browser.new_page()
            cls.page.set_content("<html><body></body></html>")
            cls.page.add_script_tag(path=str(PARSER_JS))
        except Exception as exc:  # pragma: no cover
            cls.stop()
            raise unittest.SkipTest("Chromium 실행 불가: %s" % exc)
        return cls.page

    @classmethod
    def stop(cls):
        try:
            if cls.browser:
                cls.browser.close()
            if cls.pw:
                cls.pw.stop()
        except Exception:
            pass
        cls.pw = cls.browser = cls.page = None


def tearDownModule():
    _Browser.stop()


class WebullParserTest(unittest.TestCase):
    def setUp(self):
        self.page = _Browser.start()

    def parse(self, payload):
        return self.page.evaluate("(p) => window.FXWebull.parseQuote(p)", payload)

    def test_live_fixture(self):
        q = self.parse(LIVE_FIXTURE)
        self.assertEqual(q["symbol"], "USDKRW")
        self.assertEqual(q["price"], 1338.40)
        self.assertEqual(q["change"], 4.49)
        self.assertEqual(q["pct"], 0.34)          # changeRatio 0.0034 → +0.34%
        self.assertEqual(q["prev"], 1333.91)
        self.assertEqual(q["open"], 1334.43)
        self.assertEqual(q["high"], 1338.56)
        self.assertEqual(q["low"], 1333.29)
        self.assertEqual(q["quote_at"], "2026-12-25T07:38:43.090Z")  # UTC +0000 → ISO Z
        self.assertEqual(q["maker"], "REFINITIV GFX")

    def test_bad_payloads_return_null(self):
        for bad in ([], None, {}, {"error": "x"}, "oops"):
            self.assertIsNone(self.parse(bad), bad)

    def test_bad_price_return_null(self):
        self.assertIsNone(self.parse([{"symbol": "USDKRW", "close": "abc"}]))
        self.assertIsNone(self.parse([{"symbol": "USDKRW", "close": "10"}]))
        self.assertIsNone(self.parse([{"symbol": "USDKRW", "close": "99999"}]))

    def test_missing_ratio_is_computed(self):
        q = self.parse([{"symbol": "USDKRW", "close": "1340.00", "preClose": "1330.00"}])
        self.assertEqual(q["change"], 10.0)
        self.assertEqual(q["pct"], round(10 / 1330 * 100, 4))

    def test_picks_usdkrw_from_list(self):
        q = self.parse([
            {"symbol": "EURUSD", "close": "1.08"},
            {"symbol": "USDKRW", "close": "1339.55", "change": "1.1", "changeRatio": "0.0008",
             "preClose": "1338.45", "tradeTime": "2026-12-25T08:00:01.500+0000"},
        ])
        self.assertEqual(q["price"], 1339.55)
        self.assertEqual(q["quote_at"], "2026-12-25T08:00:01.500Z")

    def test_parse_time_variants(self):
        t = self.page.evaluate("""() => {
            const W = window.FXWebull;
            return {
                z: W.parseTime('2026-12-25T07:38:43.090Z'),
                off: W.parseTime('2026-12-25T07:38:43.090+0900'),
                bad: W.parseTime('not-a-time'),
                none: W.parseTime(null)
            };
        }""")
        self.assertEqual(t["z"], "2026-12-25T07:38:43.090Z")
        self.assertEqual(t["off"], "2026-12-24T22:38:43.090Z")
        self.assertIsNone(t["bad"])
        self.assertIsNone(t["none"])

    def test_is_valid_quote(self):
        q = self.parse(LIVE_FIXTURE)
        ok = self.page.evaluate("(q) => window.FXWebull.isValidQuote(q)", q)
        self.assertTrue(ok)

    def test_quote_url_constant(self):
        url = self.page.evaluate("() => window.FXWebull.QUOTE_URL")
        self.assertEqual(url, QUOTE_URL)


class StaticWiringTest(unittest.TestCase):
    def test_index_loads_parser_before_app(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("assets/webull-quote.js", html)
        self.assertLess(html.index("assets/webull-quote.js"), html.index("assets/app.js"))

    def test_app_has_webull_card_and_fallback(self):
        js = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")
        for needle in ("buildWebullBlock", "WEBULL_STORE", "maybeFetchWebull",
                       "js.wb.unavailable", "js.wb.failKeep", "js.wb.title"):
            self.assertIn(needle, js)


@unittest.skipUnless(os.environ.get("FX_WEBULL_LIVE") == "1", "FX_WEBULL_LIVE=1 일 때만 라이브 API 확인")
class WebullLiveTest(unittest.TestCase):
    def test_live_api(self):
        page = _Browser.start()
        req = urllib.request.Request(QUOTE_URL, headers={
            "User-Agent": "Mozilla/5.0", "Origin": "https://at6dole3-cmyk.github.io"})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8")
            self.assertEqual(r.headers.get("access-control-allow-origin"), "*")
        payload = json.loads(body)
        q = page.evaluate("(p) => window.FXWebull.parseQuote(p)", payload)
        self.assertIsNotNone(q)
        self.assertEqual(q["symbol"], "USDKRW")
        self.assertTrue(500 < q["price"] < 3000)
        print("\nLIVE Webull USDKRW:", q)


if __name__ == "__main__":
    unittest.main(verbosity=2)
