#!/usr/bin/env python3
"""fx-gap 데이터 수집기.

- 시장 환율: Yahoo Finance chart API (KRW=X, JPYKRW=X, EURKRW=X)
- 은행 고시환율: 마이뱅크(exchange.mibank.me/bank) 은행별 현찰 살 때/팔 때 → 기준환율(매매기준율)은 두 값의 중간값

결과는 data/rates.json 에 쓴다. 은행 데이터를 하나도 못 받으면 기존 파일을 건드리지 않고 종료코드 2로 끝난다.
"""
import json
import re
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "rates.json"

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}

SYMBOLS = {
    "USD": {"symbol": "KRW=X", "unit": 1, "label": "달러", "code": "USD"},
    "JPY": {"symbol": "JPYKRW=X", "unit": 100, "label": "엔화", "code": "JPY"},
    "EUR": {"symbol": "EURKRW=X", "unit": 1, "label": "유로", "code": "EUR"},
}

BANKS = [
    ("005", "KEB하나"),
    ("004", "국민은행"),
    ("003", "기업은행"),
    ("020", "우리은행"),
    ("088", "신한은행"),
    ("011", "NH농협"),
    ("032", "부산은행"),
    ("023", "SC제일"),
]


def http_get(url, timeout=25, tries=3):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (attempt + 1))
    raise last


def fetch_market():
    out = {}
    for key, meta in SYMBOLS.items():
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{urllib.parse.quote(meta['symbol'])}?interval=1m&range=1d"
        )
        raw = http_get(url)
        d = json.loads(raw)["chart"]["result"][0]
        m = d["meta"]
        price = m.get("regularMarketPrice")
        prev = m.get("previousClose") or m.get("chartPreviousClose")
        ts = m.get("regularMarketTime")
        if price is None:
            continue
        unit = meta["unit"]
        price_u = price * unit
        prev_u = (prev * unit) if prev else None
        change = (price_u - prev_u) if prev_u else 0.0
        pct = (change / prev_u * 100) if prev_u else 0.0
        out[key] = {
            "code": meta["code"],
            "label": meta["label"],
            "unit": unit,
            "symbol": meta["symbol"],
            "price": round(price_u, 4),
            "prev": round(prev_u, 4) if prev_u else None,
            "change": round(change, 4),
            "pct": round(pct, 4),
            "day_high": round(m["regularMarketDayHigh"] * unit, 4) if m.get("regularMarketDayHigh") else None,
            "day_low": round(m["regularMarketDayLow"] * unit, 4) if m.get("regularMarketDayLow") else None,
            "quote_epoch": ts,
            "quote_time": datetime.fromtimestamp(ts, KST).isoformat() if ts else None,
        }
    return out


OPT_RE = re.compile(r'<option value="(USD|JPY|EUR)"(.*?)</option>', re.S)
ATTR_RE = re.compile(r'data-(input-unit|buy-rate|sell-rate|send-rate)="([\d.]+)"')


def parse_bank(html):
    name = re.search(r'<strong class="bank_name">([^<]+)</strong>', html)
    date = re.search(r'<span class="date">\s*([\d.\s:]+?)\s*기준', html)
    if not date:
        date = re.search(r'<span class="date">([^<]+)</span>', html)
    stamp = None
    date_s = time_s = None
    if date:
        m = re.search(r"(\d{4})\.(\d{2})\.(\d{2})\s*(\d{2}):(\d{2})", date.group(1))
        if m:
            date_s = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            time_s = f"{m.group(4)}:{m.group(5)}"
            stamp = f"{date_s}T{time_s}:00+09:00"
        else:
            date_s = date.group(1).strip()

    rates = {}
    for m in OPT_RE.finditer(html):
        code, body = m.group(1), m.group(2)
        a = dict(ATTR_RE.findall(body))
        try:
            buy = float(a["buy-rate"])
            sell = float(a["sell-rate"])
        except (KeyError, ValueError):
            continue
        unit = int(float(a.get("input-unit", 1)))
        rates[code] = {
            "unit": unit,
            "base": round((buy + sell) / 2, 2),
            "buy": buy,
            "sell": sell,
            "send": float(a["send-rate"]) if "send-rate" in a else None,
        }
    return {
        "display_name": name.group(1).strip() if name else None,
        "date": date_s,
        "time": time_s,
        "quoted_at": stamp,
        "rates": rates,
    }


def fetch_banks():
    banks = {}
    for i, (code, name) in enumerate(BANKS):
        if i:
            time.sleep(0.7)
        url = f"https://exchange.mibank.me/bank?bank_cd={code}"
        try:
            html = http_get(url).decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            print(f"  ! {name} 수집 실패: {e}", file=sys.stderr)
            continue
        parsed = parse_bank(html)
        if not parsed["rates"]:
            print(f"  ! {name} 환율 파싱 실패", file=sys.stderr)
            continue
        banks[code] = {
            "code": code,
            "name": name,
            "date": parsed["date"],
            "time": parsed["time"],
            "quoted_at": parsed["quoted_at"],
            "rates": parsed["rates"],
        }
        print(f"  · {name} {parsed['date']} {parsed['time']} USD {parsed['rates'].get('USD', {}).get('base')}")
    return banks


def build(prev=None):
    now = datetime.now(KST)
    market = fetch_market()
    banks = fetch_banks()
    if not banks:
        return None
    data = {
        "schema": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_epoch": int(now.timestamp()),
        "market_source": "Yahoo Finance",
        "bank_source": "마이뱅크 은행 고시(exchange.mibank.me)",
        "currencies": list(SYMBOLS.keys()),
        "market": market,
        "bank_list": [
            {
                "code": c,
                "name": n,
                "date": b["date"],
                "time": b["time"],
                "quoted_at": b["quoted_at"],
                "USD": b["rates"].get("USD"),
                "JPY": b["rates"].get("JPY"),
                "EUR": b["rates"].get("EUR"),
            }
            for c, n in BANKS
            if (b := banks.get(c))
        ],
    }
    # 이전 파일과 은행 고시가 같으면 admin 갱신 시각만 남기고 changed=false 표시
    data["bank_changed"] = True
    if prev:
        try:
            old = {(b["code"], b["USD"]["base"] if b.get("USD") else None) for b in prev.get("bank_list", [])}
            new = {(b["code"], b["USD"]["base"] if b.get("USD") else None) for b in data["bank_list"]}
            data["bank_changed"] = old != new
        except Exception:  # noqa: BLE001
            pass
    return data


def main():
    prev = None
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            prev = None
    print("시장 환율 수집…")
    data = build(prev)
    if data is None:
        print("은행 고시를 하나도 받지 못했습니다. 기존 파일을 유지합니다.", file=sys.stderr)
        return 2
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"저장 완료: {OUT} ({len(data['bank_list'])}개 은행, {len(data['market'])}개 통화)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
