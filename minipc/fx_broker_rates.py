#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fx-gap 증권사 기준환율(달러) — 미니 PC 3초 수집·변동 시 최소 간격 푸시·텔레그램 즉시 알림.

미니 PC에서 3초마다 메리츠증권 · 한국투자증권 · 키움증권 · 하나증권 Open API로
원/달러 기준환율을 읽고, 카카오뱅크·토스 최신 환율(텔레그램 공개 채널 @toss_and_kakaobank)을
함께 참고해:
  · 환율 숫자·상태가 실제로 바뀐 순간에만 fx-gap 공개 저장소 broker-data 브랜치
    data/broker_rates.json 으로 푸시한다(최소 푸시 간격 기본 10초 = GitHub secondary rate limit 방어).
  · telegram_rules.json 규칙(목표 환율, 순간 급변동, 증권사 간 갭, 한투↔카뱅·토스↔카뱅·메리츠↔카뱅 차이 등)에
    해당하는 순간 텔레그램으로 즉시 푸시한다(@CurrentlyData_bot).
    규칙마다 "schedule"(요일·시간대, KST)을 넣으면 그 시간에만 알리고, 없으면 24시간 동작한다.
  · 알림 규칙은 GitHub at6dole3-cmyk/fx-gap branch broker-data 의 data/telegram_rules.json 을
    30초마다 ETag(If-None-Match)로 확인해 자동 반영한다 → 미니 PC 재설치 없이 조건 변경 가능.
  · 텔레그램 봇 방에 답장(아무 메시지: 확인 · ㅇ · /stop 등)을 보내면, 현재 활성/마지막 알림 규칙의
    현재 환율 시그니처를 acked 로 저장해 환율이 0.01원이라도 바뀌기 전까지 repeat_sec 반복 알림을
    멈춘다(getUpdates timeout=0 짧은 폴링 · update_id+1 을 상태에 저장 · 과거 메시지는 무시).
    환율이 조금이라도 변동하면 acked 가 자동 해제되고 즉시 다시 알린다.
  · 코드 자동 업데이트: --loop 실행 중 30초마다 broker-data 의 fx-broker-rates/fx_broker_rates.py 를
    ETag(If-None-Match, 변경 없으면 304)로 확인한다. 바뀌면 임시 파일에 받아 ast.parse +
    py_compile 로 검증한 뒤 os.replace 로 이 파일만 교체하고 os.execv 로 새 코드로 재시작한다.
    (.env·상태 파일·토큰 캐시는 건드리지 않는다. 검증 실패·네트워크 오류면 기존 코드로 계속 동작.)

  · 은행·시장 환율 자동 갱신(2026-12-21 추가): --loop 실행 중 별도 스레드가 60초(--bank-rates-interval)마다
    시장 3통화(Yahoo Finance) + 은행 8곳 고시(마이뱅크) + 토스·카뱅 최신 글을 모아
    scripts/fetch_rates.py 와 같은 schema 1 문서(data/rates.json)를 만들어 fx-gap data 브랜치에 커밋한다.
    값이 바뀌었거나 원격 파일이 오래됐을 때만 푸시하고(409 충돌 시 sha 재조회 1회 재시도),
    3초 증권사 환율 조회·텔레그램 즉시 알림 루프와는 스레드·타임아웃·예외 격리로 완전히 분리돼 있다.
    (GitHub Actions 5분 크론이 밀려도 fx-gap 웹앱의 하나은행·8개 은행 환율표가 1분 안에 갱신된다.)
  · API 키·시크릿·계좌번호·텔레그램 봇 토큰은 이 PC의 .env 에만 있고, 올리는 JSON·로그에 남기지 않는다.
  · fx-gap main(페이지)에는 커밋하지 않고 broker-data·data 브랜치만 갱신한다.
  · 표준 라이브러리만 쓴다(pip install 불필요). Windows / macOS / Linux 공용.

증권사별로 읽는 공식 API
  메리츠증권  GET  /forex/v1/rates?stnd_date=YYYYMMDD&crcd=USD   → tltr_aply_slrt (전신환 적용 매도, 없으면 tltr_aply_byrt → deal_stnd_exrt 매매기준율)
  한국투자    GET  /uapi/overseas-stock/v1/trading/foreign-margin  (TTTC2101R) → bass_exrt (기준환율)
              실패 시 GET /uapi/overseas-price/v1/quotations/inquire-daily-chartprice
              (FHKST03030100, FID_COND_MRKT_DIV_CODE=X, FID_INPUT_ISCD=FX@KRWKFTC) → 원/달러 시세
  키움증권    POST /api/us/exchange (api-id ust31301, exch_tp=1 환율 조회) → spcl_bf_exrt(우대 전 고시환율, 없으면 aplc_exrt)
              + POST /api/us/acnt (api-id ust21120, exrt_tp=0 기준환율) → result_list[].crnc_rt
              → 97% 우대 계산: 기준환율 + (우대전 - 기준환율) × 0.03 (스프레드의 3%만 부담)
              한쪽 실패 시: 기준환율 실패 → ust31301 값, 환율 조회 실패 → ust21120 기준환율
  하나증권    POST /v1/overseas/markets/candles/daily (symbol_type=FX, symbol=USDKRWSMBS)
              → candles[].close_price (일별 종가)
              실패 시 POST /v1/domestic/markets/fx-rates/daily → fx_rates[].exchange_rate
  카뱅·토스   GET  https://t.me/s/toss_and_kakaobank (12초 캐시) → 최신 글의 토스/카뱅 환율

쓰는 법
  python fx_broker_rates.py --loop             # 3초마다 반복 (1_환율연동_시작.bat 이 실행)
  python fx_broker_rates.py --once             # 지금 1회 수집·푸시·알림 판정
  python fx_broker_rates.py --once --dry-run   # 수집만 하고 JSON 출력 (푸시·알림 안 함)
  python fx_broker_rates.py --test-telegram    # 텔레그램 연결 테스트 발송
  python fx_broker_rates.py --status           # 설정·알림 규칙·마지막 결과 확인 (비밀값은 가림)
  python fx_broker_rates.py --loop --update-interval-sec 30   # 자동 업데이트 확인 주기(기본 30초)
  python fx_broker_rates.py --loop --no-auto-update            # 자동 업데이트 끄기
  python fx_broker_rates.py --loop --bank-rates-interval 60    # 은행·시장 환율 갱신 주기(기본 60초)
  python fx_broker_rates.py --loop --no-bank-rates             # 은행·시장 환율 갱신 끄기
"""
from __future__ import annotations

import argparse
import ast
import base64
import copy
import datetime as dt
import functools
import hashlib
import html as html_lib
import json
import math
import os
import py_compile
import re
import signal
import socket
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Mapping

KST = dt.timezone(dt.timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
DEFAULT_LOCAL_OUT = ROOT / "fx_broker_rates_last.json"
DEFAULT_LOG = ROOT / "fx_broker_rates.log"
DEFAULT_STATE = ROOT / "fx_broker_rates_state.json"
DEFAULT_TOKEN_CACHE = ROOT / "fx_broker_rates_tokens.json"
LOCAL_RULES_FILE = ROOT / "telegram_rules.json"
RULES_CACHE_FILE = ROOT / "fx_telegram_rules_cache.json"
PID_FILE = ROOT / "fx_broker_rates.pid"
LOCK_PORT = 47831                      # 반복 실행 1개만 돌게 하는 로컬 포트 표식
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fx-gap-broker-rates/2.0"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

FX_REPO = "at6dole3-cmyk/fx-gap"
FX_BRANCH = "broker-data"
FX_PATH = "data/broker_rates.json"
FX_RATES_BRANCH = "data"                       # fx-gap 웹앱이 은행 8곳·시장 환율을 읽는 스냅샷 브랜치
FX_RATES_PATH = "data/rates.json"
RULES_PATH = "data/telegram_rules.json"
UPDATE_PATH = "fx-broker-rates/fx_broker_rates.py"     # broker-data 브랜치의 미니 PC 클라이언트 원본
VERSION_PATH = "fx-broker-rates/version.json"         # 자동 업데이트용 버전·해시 메타
GITHUB_API = "https://api.github.com"
RAW_BASE = f"https://raw.githubusercontent.com/{FX_REPO}/{FX_BRANCH}"

DEFAULT_INTERVAL = 3
MIN_INTERVAL = 3
DEFAULT_MIN_PUSH_INTERVAL = 10.0       # GitHub secondary rate limit 방어 최소 푸시 간격(초)
DEFAULT_TOSS_INTERVAL = 12.0           # t.me/s/toss_and_kakaobank 페이지 캐시(초)
DEFAULT_RULES_SYNC_INTERVAL = 30.0     # 원격 telegram_rules.json 확인 주기(초)
DEFAULT_UPDATE_INTERVAL = 30.0         # 원격 fx_broker_rates.py 자동 업데이트 확인 주기(초)
DEFAULT_BANK_RATES_INTERVAL = 60.0     # 은행 8곳·시장 3통화(fx-gap data/rates.json) 갱신 주기(초)
MIN_BANK_RATES_INTERVAL = 15.0         # 너무 자주 GitHub·마이뱅크를 두드리지 않게 하는 하한(초)
BANK_RATES_STALE_SEC = 120.0           # 원격 rates.json 이 이보다 오래됐으면 값이 같아도 다시 푸시
DEFAULT_BANK_RATES_OUT = "fx_bank_rates_last.json"   # 마지막으로 올린 rates.json 로컬 사본(확인용)
UPDATE_REQUIRED_MARKERS = ("def main(", 'if __name__ == "__main__":')
DEFAULT_TELEGRAM_COOLDOWN = 60.0
DEFAULT_TELEGRAM_CHAT_ID = "5708349511"
DEFAULT_TG_POLL_INTERVAL = 3.0         # 텔레그램 getUpdates(답장 확인) 폴링 간격(초)
TG_ACK_REPLY_TEXT = "✅ 확인됨 — 환율 변동 전까지 반복 알림을 멈춥니다."
TG_ACK_NONE_REPLY_TEXT = "✅ 확인됨 — 지금 반복 중인 알림은 없습니다. 조건에 맞으면 다시 알려드립니다."
TG_HELP_REPLY_TEXT = ("🤖 fx-gap 환율 알림 봇입니다.\n"
                      "아무 메시지나 보내면(예: 확인) 환율이 0.01원이라도 바뀌기 전까지 반복 알림을 멈춥니다.")
DEFAULT_KIS_TOKEN_BACKOFF = 65.0       # 한투 토큰 발급 제한(1분 1회) 시 대기(초)
DEFAULT_HTTP_TIMEOUT = 10.0

TOSS_PAGE = "https://t.me/s/toss_and_kakaobank"
TOSS_CHANNEL_URL = "https://t.me/toss_and_kakaobank"
TOSS_SUSPECT_GAP = 20.0                # 정상 갭은 0.3~4원대. 20원 넘으면 글 오류로 제외
TOSS_SOURCE_RATES = "텔레그램 공개 채널 @toss_and_kakaobank (토스/카뱅)"   # scripts/fetch_rates.py 와 같은 문구
TOSS_HISTORY_MAX = 20                  # rates.json toss_kakao 에는 최신 1건만 싣는다(history 는 계산용)

# 위불(Webull) USDKRW 실시간 시세 — fx-gap '위불' 카드용 (broker_rates.json 의 webull 필드)
#  브라우저가 직접 부르면 Chrome 의 Priority 헤더(priority: u=1, i)가 붙을 때 Webull CDN 이
#  access-control-allow-origin 을 빼서 CORS 로 막힌다(2026-12-25 실측) → 미니 PC 가 대신 읽는다.
WEBULL_REALTIME_URL = ("https://quotes-gw.webullfintech.com/api/bgw/quote/realtime"
                       "?ids=913344371&includeSecu=1&includeQuote=1&more=1")
WEBULL_SYMBOL = "USDKRW"
WEBULL_MIN_PRICE = 500.0
WEBULL_MAX_PRICE = 3000.0
WEBULL_HTTP_TIMEOUT = 4.0

# fx-gap scripts/fetch_rates.py 가 data/rates.json 에 싣는 은행 8곳(순서 포함) · 시장 3통화
BANK_RATE_BANKS: tuple[tuple[str, str], ...] = (
    ("005", "KEB하나"), ("004", "국민은행"), ("003", "기업은행"), ("020", "우리은행"),
    ("088", "신한은행"), ("011", "NH농협"), ("032", "부산은행"), ("023", "SC제일"),
)
BANK_RATE_SYMBOLS: tuple[tuple[str, str, int, str, str], ...] = (
    ("USD", "KRW=X", 1, "달러", "USD"),
    ("JPY", "JPYKRW=X", 100, "엔화", "JPY"),
    ("EUR", "EURKRW=X", 1, "유로", "EUR"),
)
BANK_RATE_MARKET_SOURCE = "Yahoo Finance"
BANK_RATE_BANK_SOURCE = "마이뱅크 은행 고시(exchange.mibank.me)"
MIBANK_URL = "https://exchange.mibank.me/bank?bank_cd={code}"
YAHOO_CHART_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
                   "{symbol}?interval=1m&range=1d")

BROKER_META: list[dict[str, str]] = [
    {"id": "meritz", "name": "메리츠증권", "name_en": "Meritz Securities"},
    {"id": "kis", "name": "한국투자증권", "name_en": "Korea Investment (KIS)"},
    {"id": "kiwoom", "name": "키움증권", "name_en": "Kiwoom Securities"},
    {"id": "hana", "name": "하나증권", "name_en": "Hana Securities"},
]
META_BY_ID = {m["id"]: m for m in BROKER_META}
BROKER_IDS = tuple(m["id"] for m in BROKER_META)

VALUE_NAMES: dict[str, str] = {
    "meritz": "메리츠증권", "kis": "한국투자증권", "kiwoom": "키움증권", "hana": "하나증권",
    "kakaobank": "카카오뱅크", "toss": "토스",
}
VALUE_ALIASES: dict[str, str] = {
    "kakao": "kakaobank", "kakaobank": "kakaobank", "kb": "kakaobank",
    "카뱅": "kakaobank", "카카오뱅크": "kakaobank", "카카오": "kakaobank",
    "toss": "toss", "토스": "toss", "토스뱅크": "toss",
    "kis": "kis", "한투": "kis", "한국투자": "kis", "한국투자증권": "kis",
    "meritz": "meritz", "메리츠": "meritz", "메리츠증권": "meritz",
    "kiwoom": "kiwoom", "키움": "kiwoom", "키움증권": "kiwoom",
    "hana": "hana", "하나": "hana", "하나증권": "hana",
}

ENV_KEYS = (
    "MERITZ_APP_KEY", "MERITZ_APP_SECRET", "MERITZ_MAC_ADDRESS", "MERITZ_BASE_URL",
    "KIS_APP_KEY", "KIS_APP_SECRET", "KIS_CANO", "KIS_ACNT_PRDT_CD", "KIS_BASE_URL", "KIS_ENV",
    "KIWOOM_APP_KEY", "KIWOOM_APP_SECRET", "KIWOOM_BASE_URL", "KIWOOM_ENV",
    "HANA_APP_KEY", "HANA_APP_SECRET", "HANA_CLIENT_ID", "HANA_CLIENT_SECRET", "HANA_BASE_URL",
    "GH_PAT", "GITHUB_TOKEN",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "FX_KIS_TOKEN_FILE", "KIS_TOKEN_BACKOFF_SEC",
)

MERITZ_DEFAULT_BASE = "https://openapi.imeritz.com:9443"
KIS_REAL_BASE = "https://openapi.koreainvestment.com:9443"
KIS_PAPER_BASE = "https://openapivts.koreainvestment.com:29443"
KIWOOM_REAL_BASE = "https://api.kiwoom.com"
KIWOOM_PAPER_BASE = "https://mockapi.kiwoom.com"
KIWOOM_PREF_PCT = 97.0                 # 키움 환율 우대 97% — 스프레드의 3%만 부담
KIWOOM_PREF_BEAR_RATIO = (100.0 - KIWOOM_PREF_PCT) / 100.0   # 0.03
# ust31301 응답에 기준환율 필드가 함께 오면 그 값을 쓴다(공식 명세에는 없어 보통은 ust21120 호출)
KIWOOM_EXCH_BASE_FIELDS = ("crnc_rt", "stnd_exrt", "deal_stnd_exrt", "bass_exrt", "base_exrt", "base_rate")
HANA_DEFAULT_BASE = "https://openapi.hanaw.com:18443"

MERITZ_OK_CODES = {"0000", "0001", "5620", "5762", "5766", "5820", "5822"}
KIS_TOKEN_DEAD_CODES = ("EGW00121", "EGW00123")
KIS_TOKEN_RATE_CODES = {"EGW00133", "EGW00134"}

# ---------------------------------------------------------------------------
# [임시 진단 2027-01-02] 한투 4개 미검증 FX 엔드포인트 읽기 전용 조회(kis_probe)
#   broker_rates.json 최상위 kis_probe 필드에 환율 숫자·상태·짧은 오류만 싣는다.
#   기존 kis 대표값·텔레그램 규칙 판정에는 전혀 쓰지 않는다. 60초 캐시 · 엔드포인트별 독립 try/except.
#   키·시크릿·계좌번호·잔고·보유종목·토큰은 절대 싣지 않는다.
#   확인이 끝나면 이 블록과 collect() 연결, doc_fingerprint 의 kis_probe 부분만 빼면 된다.
# ---------------------------------------------------------------------------
KIS_PROBE_TTL_SEC = 60.0
KIS_PROBE_ITEM_CD = "QQQ"
KIS_PROBE_EXCG_CD = "NASD"
KIS_PROBE_EXCD = "NAS"
KIS_PROBE_ORD_UNPR = "100.00"
KIS_PROBE_ENDPOINTS = ("tttc0869r", "ctrp6504r", "ttts3007r", "hhdfs76200200")
_KIS_PROBE_CACHE: dict[str, Any] = {"key": "", "epoch": 0.0, "result": None}
_KIS_PROBE_LOCK = threading.Lock()

# data/telegram_rules.json 이 없거나 원격에서 받지 못했을 때의 기본 알림 규칙
DEFAULT_RULES: dict[str, Any] = {
    "schema": 1,
    "updated_at": "2026-12-20T23:05:00+09:00",
    "enabled": True,
    "cooldown_sec": 60,
    "note": "fx-gap 미니 PC 텔레그램 알림 규칙. GitHub at6dole3-cmyk/fx-gap · broker-data 브랜치 · data/telegram_rules.json 을 고치면 미니 PC가 30초 안에 자동 반영합니다. target_below/target_above/jump_won/broker_gap_won 은 enabled:true 로 바꾸고 숫자를 채우면 켜집니다.",
    "target_below": {"enabled": False, "value": 1320.0, "broker": "any", "cooldown_sec": 300},
    "target_above": {"enabled": False, "value": 1350.0, "broker": "any", "cooldown_sec": 300},
    "jump_won": {"enabled": False, "threshold_won": 3.0, "broker": "any", "cooldown_sec": 120},
    "broker_gap_won": {"enabled": False, "threshold_won": 3.0, "cooldown_sec": 300},
    "cross_gap_rules": [
        # 월~토 06:00~08:50: 10초마다 재알림 (한투-카뱅은 초록/보라 아이콘으로 토스-카뱅 빨강/파랑과 구분)
        {"id": "kis_vs_kakaobank_2won_morning", "enabled": True, "left": "kis", "right": "kakaobank",
         "min_abs_diff_won": 2.0, "cooldown_sec": 10, "repeat_sec": 10,
         "high_icon": "🟢", "low_icon": "🟣",
         "schedule": {"windows": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat"],
                                   "start": "06:00", "end": "08:50"}]}},
        # 토 09:00 ~ 월 06:00(주말): 첫 1회 즉시, 환율이 바뀌면(쿨다운 60초 후) 다시, 그대로면 8시간마다 1회
        {"id": "kis_vs_kakaobank_2won_weekend", "enabled": True, "left": "kis", "right": "kakaobank",
         "min_abs_diff_won": 2.0, "cooldown_sec": 60, "repeat_sec": 28800, "notify_on_change": True,
         "high_icon": "🟢", "low_icon": "🟣",
         "schedule": {"windows": [{"days": ["sat"], "start": "09:00", "end": "24:00"},
                                   {"days": ["sun"], "start": "00:00", "end": "24:00"},
                                   {"days": ["mon"], "start": "00:00", "end": "06:00"}]}},
        # 나머지: 월~금 08:50~익일 06:00 + 토 08:50~09:00: 60초마다 재알림
        {"id": "kis_vs_kakaobank_2won_other", "enabled": True, "left": "kis", "right": "kakaobank",
         "min_abs_diff_won": 2.0, "cooldown_sec": 60, "repeat_sec": 60,
         "high_icon": "🟢", "low_icon": "🟣",
         "schedule": {"windows": [{"days": ["mon", "tue", "wed", "thu", "fri"],
                                   "start": "08:50", "end": "06:00"},
                                   {"days": ["sat"], "start": "08:50", "end": "09:00"}]}},
        {"id": "toss_vs_kakaobank_2won", "enabled": True, "left": "toss", "right": "kakaobank",
         "min_abs_diff_won": 2.0, "cooldown_sec": 120, "high_icon": "🔴", "low_icon": "🔵"},
        {"id": "meritz_vs_kakaobank_3won", "enabled": True, "left": "meritz", "right": "kakaobank",
         "min_abs_diff_won": 3.0, "cooldown_sec": 60, "repeat_sec": 60,
         "high_icon": "🟠", "low_icon": "🟡",
         "schedule": {"windows": [{"days": ["mon", "tue", "wed", "thu", "fri"],
                                   "start": "09:00", "end": "02:00"}]}},
    ],
}


# ---------------------------------------------------------------------------
# HTTP (표준 라이브러리 · 테스트에서는 fake transport 로 교체)
# ---------------------------------------------------------------------------
class Resp:
    __slots__ = ("status", "text", "headers", "json")

    def __init__(self, status: int, text: str = "", headers: Mapping[str, str] | None = None,
                 json_data: Any = None):
        self.status = status
        self.text = text
        self.headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        self.json = json_data

    def json_or_none(self) -> Any:
        if self.json is not None:
            return self.json
        try:
            self.json = json.loads(self.text)
        except (ValueError, TypeError):
            self.json = None
        return self.json


def http(method: str, url: str, headers: Mapping[str, str] | None = None,
         params: Mapping[str, Any] | None = None, json_body: Any = None,
         form_body: Mapping[str, Any] | None = None,
         timeout: float = 20.0) -> Resp:
    """HTTP 1회 요청. HTTP 오류(4xx/5xx)도 예외 대신 Resp 로 돌려준다."""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    hdrs.update(dict(headers or {}))
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        qs = urllib.parse.urlencode(clean)
        url = f"{url}{'&' if '?' in url else '?'}{qs}"
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(dict(form_body)).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "replace")
            return Resp(r.status, text, dict(r.headers))
    except urllib.error.HTTPError as e:
        try:
            text = e.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            text = ""
        return Resp(int(e.code or 0), text, dict(e.headers or {}))
    except Exception as e:  # noqa: BLE001 - 네트워크 오류 · 타임아웃
        return Resp(0, f"{type(e).__name__}: {e}")


Transport = Callable[..., Resp]


# ---------------------------------------------------------------------------
# .env 찾기 — 미니 PC의 기존 런처 · 모멘텀 폴더에 있는 .env 를 그대로 재사용한다
# ---------------------------------------------------------------------------
def parse_env_text(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key:
            out[key] = value
    return out


def read_env_file(path) -> dict[str, str]:
    try:
        return parse_env_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        return {}


def candidate_env_files(root: Path) -> list[Path]:
    """이 폴더 → 상위 → 형제 폴더 순으로 .env 후보를 찾는다.

    미니pc폴더/
      meritz-minipc-launcher/.env      ← 메리츠·GitHub 키
      magic-split-4engine-launcher/.env ← 한투·키움 키 · 텔레그램 봇 토큰
      kis-us-launcher/.env
      meritz-momentum-trader/
      fx-broker-rates/                 ← 이 스크립트
    """
    root = Path(root).resolve()
    paths: list[Path] = []
    explicit = os.environ.get("FX_BROKER_ENV_FILE", "").strip()
    if explicit:
        paths.append(Path(explicit))
    paths.append(root / ".env")
    try:
        parent = root.parent
    except OSError:
        parent = root
    paths.append(parent / ".env")
    try:
        siblings = [p for p in sorted(parent.iterdir()) if p.is_dir()]
    except OSError:
        siblings = []
    hints = ("merit", "launcher", "magic", "split", "momentum", "kis", "kiwoom", "hana", "fx")
    ordered = [p for p in siblings if any(h in p.name.lower() for h in hints)]
    ordered += [p for p in siblings if p not in ordered]
    for sib in ordered:
        paths.append(sib / ".env")
    seen: set[str] = set()
    unique: list[Path] = []
    for p in paths:
        try:
            key = str(p.resolve())
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def load_env(root: Path, explicit_files: list[str] | None = None) -> dict[str, str]:
    """프로세스 환경변수가 .env 보다 우선한다. 비어 있는 값은 없는 것으로 본다."""
    values: dict[str, str] = {}
    files = [Path(p) for p in (explicit_files or [])] + candidate_env_files(root)
    for f in files:
        for k, v in read_env_file(f).items():
            if k in ENV_KEYS and v and not values.get(k):
                values[k] = v
    for k in ENV_KEYS:
        v = (os.environ.get(k) or "").strip()
        if v:
            values[k] = v
    return values


def mask(value: str, keep: int = 3) -> str:
    text = str(value or "")
    if not text:
        return "(없음)"
    if len(text) <= keep * 2:
        return "****"
    return text[:keep] + "****" + text[-keep:]


# ---------------------------------------------------------------------------
# 토큰 저장소 — 3초 루프 · 재시작에도 토큰을 재사용해 불필요한 재발급을 막는다
# ---------------------------------------------------------------------------
class TokenStore:
    """증권사 접근토큰을 메모리 + 로컬 JSON 파일에 보관한다.

    파일에는 토큰 문자열과 만료 시각만 들어가며 키/시크릿은 저장하지 않는다.
    key 는 '증권사:앱키해시' 라서 앱키를 바꾸면 이전 토큰을 재사용하지 않는다.
    """

    def __init__(self, path: Path | None = None, now_fn: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self.now_fn = now_fn
        self._lock = threading.RLock()
        self._tokens: dict[str, dict[str, float | str]] = {}
        self._backoff: dict[str, float] = {}
        self._load()

    @staticmethod
    def make_key(broker: str, app_key: str) -> str:
        digest = hashlib.sha1(str(app_key).encode("utf-8")).hexdigest()[:12]
        return f"{broker}:{digest}"

    def _load(self) -> None:
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        toks = data.get("tokens")
        if isinstance(toks, dict):
            for k, v in toks.items():
                if isinstance(v, dict) and v.get("token") and isinstance(v.get("expires_at"), (int, float)):
                    self._tokens[str(k)] = {"token": str(v["token"]), "expires_at": float(v["expires_at"])}
        back = data.get("backoff")
        if isinstance(back, dict):
            for k, v in back.items():
                if isinstance(v, (int, float)):
                    self._backoff[str(k)] = float(v)

    def _save(self) -> None:
        if not self.path:
            return
        payload = {
            "schema": 1,
            "note": "증권사 접근토큰 로컬 캐시 — 이 PC 밖으로 내보내지 않는다",
            "tokens": self._tokens,
            "backoff": self._backoff,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
        except OSError:
            pass

    def get(self, key: str) -> tuple[str, float] | None:
        with self._lock:
            hit = self._tokens.get(key)
            if not hit:
                return None
            exp = float(hit.get("expires_at") or 0.0)
            if exp <= self.now_fn() + 5.0:
                self._tokens.pop(key, None)
                self._save()
                return None
            return str(hit.get("token")), exp

    def set(self, key: str, token: str, expires_at: float) -> None:
        with self._lock:
            self._tokens[key] = {"token": str(token), "expires_at": float(expires_at)}
            self._save()

    def drop(self, key: str) -> None:
        with self._lock:
            if self._tokens.pop(key, None) is not None:
                self._save()

    def set_backoff(self, key: str, until_epoch: float) -> None:
        with self._lock:
            self._backoff[key] = float(until_epoch)
            self._save()

    def clear_backoff(self, key: str) -> None:
        with self._lock:
            if self._backoff.pop(key, None) is not None:
                self._save()

    def backoff_remaining(self, key: str) -> float:
        with self._lock:
            until = float(self._backoff.get(key) or 0.0)
            now = float(self.now_fn())
            if until <= now:
                if key in self._backoff:
                    self._backoff.pop(key, None)
                    self._save()
                return 0.0
            return until - now


def _parse_iso_epoch(text: Any) -> float | None:
    if not isinstance(text, str) or not text.strip():
        return None
    raw = text.strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d.timestamp()


def parse_shared_token_file(path: Path, now_epoch: float | None = None) -> tuple[str, float] | None:
    """다른 런처·매직스플릿 폴더에 저장된 한투 토큰 캐시 파일을 읽는다.

    지원하는 모양(예): {"access_token": "...", "expires_at": 1797...} 또는
    {"token": "...", "expires_dt": "20261221153000"} 등.
    """
    now = time.time() if now_epoch is None else now_epoch
    try:
        raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        data = json.loads(raw)
    except (OSError, ValueError):
        return None
    candidates: list[dict[str, Any]] = []

    def walk(obj: Any, depth: int = 0) -> None:
        if depth > 2:
            return
        if isinstance(obj, dict):
            if any(k in obj for k in ("access_token", "token", "kis_access_token")):
                candidates.append(obj)
            for v in obj.values():
                if isinstance(v, dict):
                    walk(v, depth + 1)

    walk(data)

    def first_num(obj: Mapping[str, Any], keys: tuple[str, ...]) -> float | None:
        for k in keys:
            v = obj.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
            if isinstance(v, str):
                try:
                    return float(v.replace(",", "").strip())
                except ValueError:
                    pass
        return None

    try:
        mtime = Path(path).stat().st_mtime
    except OSError:
        mtime = now

    for obj in candidates:
        token = ""
        for k in ("access_token", "token", "kis_access_token", "value"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                token = v.strip()
                break
        if not token:
            continue
        exp: float | None = None
        num = first_num(obj, ("expires_at", "expiresAt", "expiry", "exp", "expire_at", "expires_epoch"))
        if num is not None:
            exp = num / 1000.0 if num > 1e11 else num
        if exp is None:
            for k in ("expires_at_iso", "expires_iso", "expiresAtIso"):
                exp = _parse_iso_epoch(obj.get(k))
                if exp is not None:
                    break
        if exp is None:
            raw_dt = str(obj.get("expires_dt") or "").strip()
            if len(raw_dt) >= 14 and raw_dt[:14].isdigit():
                try:
                    when = dt.datetime.strptime(raw_dt[:14], "%Y%m%d%H%M%S").replace(tzinfo=KST)
                    exp = when.timestamp()
                except ValueError:
                    exp = None
        if exp is None:
            ttl = first_num(obj, ("expires_in", "ttl"))
            if ttl is not None and ttl > 0:
                exp = mtime + max(60.0, min(86400.0, ttl) - 600.0)
        if exp is None:
            issued = first_num(obj, ("issued_at", "issued_epoch", "issuedAt"))
            if issued is not None:
                if issued > 1e11:
                    issued /= 1000.0
                exp = issued + 86400.0 - 600.0
        if exp is None:
            exp = mtime + 23 * 3600.0
        if exp > now + 60.0:
            return token, exp
    return None


def shared_kis_token_files(root: Path) -> list[Path]:
    """이 스크립트 폴더와 형제 런처·매직스플릿 폴더에서 한투 토큰 캐시 파일을 찾는다."""
    base = Path(root).resolve()
    dirs: list[Path] = [base]
    try:
        parent = base.parent
        dirs.append(parent)
        try:
            siblings = sorted(p for p in parent.iterdir() if p.is_dir())
        except OSError:
            siblings = []
        hints = ("kis", "magic", "split", "launcher", "momentum", "fx")
        dirs += [p for p in siblings if any(h in p.name.lower() for h in hints)]
        dirs += [p for p in siblings if p not in dirs]
    except OSError:
        pass
    seen_dirs: set[str] = set()
    found: list[Path] = []
    seen_files: set[str] = set()
    for d in dirs:
        try:
            key = str(d.resolve())
        except OSError:
            continue
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for p in entries:
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            nm = p.name.lower()
            if "kis" in nm and "token" in nm and (
                    nm.endswith(".json") or nm.endswith(".txt") or ".kis" in nm
                    or "token" in nm and nm.endswith(".cache")):
                try:
                    fp = str(p.resolve())
                except OSError:
                    continue
                if fp not in seen_files:
                    seen_files.add(fp)
                    found.append(p)
    return found


# ---------------------------------------------------------------------------
# 수집
# ---------------------------------------------------------------------------
class FetchError(RuntimeError):
    """증권사 API 호출·해석 실패(사람이 읽을 짧은 사유)."""


def _num(v: Any) -> float:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0


def _hhmmss(text: Any) -> str | None:
    s = str(text or "").strip()
    if len(s) == 6 and s.isdigit():
        return f"{s[:2]}:{s[2:4]}:{s[4:6]}"
    if len(s) == 14 and s.isdigit():     # YYYYMMDDHHMMSS
        return f"{s[8:10]}:{s[10:12]}:{s[12:14]}"
    return None


def _date_dash(text: Any) -> str | None:
    s = str(text or "").strip().replace("-", "")
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return None


def _iso(date_s: str | None, time_s: str | None) -> str | None:
    if date_s and time_s:
        return f"{date_s}T{time_s}+09:00"
    return None


# --- kis_probe 도우미(임시 진단) ---------------------------------------------
def _probe_num(v: Any) -> float | None:
    """환율 숫자만 통과(양수 유한값). 4자리 반올림."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if f != f or f <= 0 or f == float("inf"):
        return None
    return round(f, 4)


def _probe_rate_any(v: Any) -> float | None:
    """0 도 통과(장 마감·미제공 시 0을 돌려주는 t_rate/p_rate 용)."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if f != f or f < 0 or f == float("inf"):
        return None
    return round(f, 4)


def _probe_iter_rows(*objs: Any):
    """output/output1~3 처럼 dict 또는 dict 목록을 순서대로 펼친다."""
    for obj in objs:
        if isinstance(obj, Mapping):
            yield obj
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, Mapping):
                    yield it


def _probe_find_first(data: Mapping[str, Any], key: str) -> float | None:
    """응답의 output/output1~3 에서 key 필드의 첫 양수 환율을 찾는다."""
    for section in ("output", "output1", "output2", "output3"):
        for row in _probe_iter_rows(data.get(section)):
            val = _probe_num(row.get(key))
            if val is not None:
                return val
    return None


def _probe_rate_fields(obj: Any, limit: int = 12) -> dict[str, float]:
    """이름에 exrt·rate 가 들어간 양수 환율 필드만 뽑는다(잔고·금액 필드는 제외)."""
    out: dict[str, float] = {}
    for row in _probe_iter_rows(obj):
        for k, v in row.items():
            lk = str(k).lower()
            if "exrt" not in lk and "rate" not in lk:
                continue
            val = _probe_num(v)
            if val is not None and str(k) not in out:
                out[str(k)] = val
                if len(out) >= limit:
                    return out
    return out


def _probe_sanitize(msg: Any, cfg: Mapping[str, str]) -> str:
    """오류 문구에서 키·시크릿·계좌번호로 보이는 값을 지우고 짧게 자른다."""
    text = str(msg or "").strip()
    for k in ("KIS_APP_KEY", "KIS_APP_SECRET", "KIS_CANO"):
        secret = str(cfg.get(k) or "").strip()
        if secret and len(secret) >= 4:
            text = text.replace(secret, "***")
    text = re.sub(r"\d{6,}", "****", text)
    text = re.sub(r"\s+", " ", text)
    return text[:140]


def _kis_probe_signature(probe: Mapping[str, Any]) -> dict[str, Any]:
    """kis_probe 지문용 — 환율 숫자·상태만 반영(조회 시각·오류 문구 변화는 푸시하지 않음)."""
    sig: dict[str, Any] = {"status": probe.get("status")}
    for name in KIS_PROBE_ENDPOINTS:
        e = probe.get(name)
        if not isinstance(e, Mapping):
            continue
        item: dict[str, Any] = {"status": e.get("status")}
        for k, v in e.items():
            if k in ("status", "error"):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                item[str(k)] = round(float(v), 4)
            elif isinstance(v, Mapping):
                item[str(k)] = {str(kk): round(float(vv), 4) for kk, vv in v.items()
                                if isinstance(vv, (int, float)) and not isinstance(vv, bool)}
        sig[name] = item
    return sig


def _base_entry(bid: str, status: str, **kw: Any) -> dict[str, Any]:
    meta = META_BY_ID[bid]
    e: dict[str, Any] = {
        "id": bid,
        "name": meta["name"],
        "name_en": meta["name_en"],
        "supported": True,
        "status": status,
        "rate": None,
        "rate_kind": None,          # base | applied | quote | daily
        "rate_label": None,
        "rate_label_en": None,
        "quote_date": None,
        "quote_time": None,
        "quoted_at": None,
        "api": "",
        "message": "",
    }
    e.update(kw)
    return e


class BrokerFetcher:
    """증권사 4곳에서 원/달러 기준환율을 읽는다. 토큰은 TokenStore(메모리+파일)에 캐시한다."""

    def __init__(self, cfg: Mapping[str, str], transport: Transport = http,
                 now_fn: Callable[[], dt.datetime] | None = None,
                 token_store: TokenStore | None = None,
                 shared_root: Path | None = None):
        self.cfg = dict(cfg or {})
        self.http = transport
        self.now_fn = now_fn or (lambda: dt.datetime.now(KST))
        self._token_store = token_store or TokenStore(None)
        self.shared_root = Path(shared_root) if shared_root else ROOT

    # -- 공통 ---------------------------------------------------------------
    def now(self) -> dt.datetime:
        v = self.now_fn()
        return v.replace(tzinfo=KST) if v.tzinfo is None else v.astimezone(KST)

    @staticmethod
    def _json(resp: Resp) -> Any:
        payload = resp.json_or_none()
        return payload

    def _token_key(self, broker: str) -> str:
        app_key = ""
        if broker == "meritz":
            app_key = self.cfg.get("MERITZ_APP_KEY", "")
        elif broker == "kis":
            app_key = self.cfg.get("KIS_APP_KEY", "")
        elif broker == "kiwoom":
            app_key = self.cfg.get("KIWOOM_APP_KEY", "")
        elif broker == "hana":
            app_key = self._hana_creds()[0]
        return TokenStore.make_key(broker, app_key)

    def _cached_token(self, broker: str, issue: Callable[[], tuple[str, float]]) -> str:
        key = self._token_key(broker)
        hit = self._token_store.get(key)
        if hit:
            return hit[0]
        if broker == "kis":
            shared = self._shared_kis_token()
            if shared:
                token, exp = shared
                self._token_store.set(key, token, exp)
                self._token_store.clear_backoff(key)
                return token
            remain = self._token_store.backoff_remaining(key)
            if remain > 0:
                raise FetchError(
                    f"한투 토큰 발급 제한(HTTP 403) — {int(remain) + 1}초 후 재시도")
        token, exp = issue()
        self._token_store.set(key, token, exp)
        if broker == "kis":
            self._token_store.clear_backoff(key)
        return token

    def _drop_token(self, broker: str) -> None:
        self._token_store.drop(self._token_key(broker))

    def _shared_kis_token(self) -> tuple[str, float] | None:
        explicit = (self.cfg.get("FX_KIS_TOKEN_FILE") or "").strip()
        if explicit:
            parsed = parse_shared_token_file(Path(explicit))
            if parsed:
                return parsed
        for path in shared_kis_token_files(self.shared_root):
            parsed = parse_shared_token_file(path)
            if parsed:
                return parsed
        return None

    # -- 메리츠증권 -----------------------------------------------------------
    def _meritz_token(self, base: str) -> str:
        key = self.cfg.get("MERITZ_APP_KEY", "")
        secret = self.cfg.get("MERITZ_APP_SECRET", "")

        def issue() -> tuple[str, float]:
            r = self.http("POST", f"{base}/oauth2/token",
                          headers={"content-type": "application/x-www-form-urlencoded"},
                          form_body={"grant_type": "client_credentials", "client_id": key,
                                     "client_secret": secret, "scope": "login"})
            data = self._json(r) or {}
            token = data.get("access_token") if isinstance(data, dict) else None
            if not token:
                code = data.get("rsp_cd") or data.get("error") or "" if isinstance(data, dict) else ""
                msg = data.get("rsp_msg") or data.get("error_description") or "" if isinstance(data, dict) else ""
                raise FetchError(f"메리츠 토큰 발급 실패(HTTP {r.status}) {code} {msg}".strip())
            ttl = _num(data.get("expires_in")) or 43200.0
            return str(token), time.time() + max(60.0, ttl - 120.0)

        return self._cached_token("meritz", issue)

    def meritz(self) -> dict[str, Any]:
        bid = "meritz"
        key = self.cfg.get("MERITZ_APP_KEY", "")
        secret = self.cfg.get("MERITZ_APP_SECRET", "")
        if not (key and secret):
            return _base_entry(bid, "no_key", message=".env 에 MERITZ_APP_KEY / MERITZ_APP_SECRET 없음")
        base = (self.cfg.get("MERITZ_BASE_URL") or MERITZ_DEFAULT_BASE).rstrip("/")
        mac = (self.cfg.get("MERITZ_MAC_ADDRESS") or "").strip().upper()
        if len(mac) != 12:
            mac = hashlib.sha1(f"meritz-magic-split:{key}".encode("utf-8")).hexdigest()[:12].upper()
        now = self.now()
        for back in range(0, 8):
            day = (now - dt.timedelta(days=back)).strftime("%Y%m%d")
            token = self._meritz_token(base)
            r = self.http("GET", f"{base}/forex/v1/rates",
                          headers={"authorization": f"Bearer {token}", "mac_address": mac},
                          params={"stnd_date": day, "crcd": "USD"})
            payload = self._json(r)
            if not isinstance(payload, dict):
                raise FetchError(f"메리츠 고시환율 응답 해석 실패(HTTP {r.status})")
            code = str(payload.get("rsp_cd") or "").strip()
            rows = payload.get("data") if isinstance(payload.get("data"), list) else []
            if code not in MERITZ_OK_CODES and code:
                msg = str(payload.get("rsp_msg") or "").strip()
                if code in ("EGW00121", "EGW00123"):
                    self._drop_token("meritz")
                raise FetchError(f"메리츠 고시환율 오류 {code} {msg}".strip())
            row = next((x for x in rows if isinstance(x, dict)
                        and str(x.get("crcd") or "").upper() == "USD"), None)
            if not row:
                continue                       # 5820(자료 없음) · 휴장일 → 전날로
            base_rate = _num(row.get("deal_stnd_exrt")) or _num(row.get("stnd_exrt"))
            # 대표 환율 = 실제 전신환 적용 환율(매도 우선 → 매수 → 매매기준율 폴백).
            # 메리츠 고시환율 API 필드: tltr_aply_slrt(전신환적용매도율)·tltr_aply_byrt(전신환적용매입율),
            # tt_sell_exrt/tt_buy_exrt 는 같은 값의 다른 표기(문서/버전에 따라)라 함께 받아 둔다.
            sell = _num(row.get("tt_sell_exrt")) or _num(row.get("tltr_aply_slrt"))
            buy = _num(row.get("tt_buy_exrt")) or _num(row.get("tltr_aply_byrt"))
            rate = sell or buy or base_rate
            if rate <= 0:
                continue
            date_s = _date_dash(row.get("tr_date")) or _date_dash(day)
            time_s = _hhmmss(row.get("pros_hour"))
            msg_parts = []
            if base_rate > 0:
                msg_parts.append(f"매매기준율 {base_rate:,.2f}")
            if buy > 0:
                msg_parts.append(f"적용 매수 {buy:,.2f}")
            if sell > 0:
                kind, label, label_en = "applied", "적용환율(매도)", "Applied rate"
            elif buy > 0:
                kind, label, label_en = "applied", "적용환율(매수)", "Applied rate"
                msg_parts.append("적용 매도 없음 → 적용 매수 사용")
            else:
                kind, label, label_en = "base", "매매기준율", "Base rate"
                msg_parts.append("전신환 적용환율 없음 → 매매기준율")
            return _base_entry(
                bid, "ok", rate=round(rate, 4), rate_kind=kind,
                rate_label=label, rate_label_en=label_en,
                quote_date=date_s, quote_time=time_s, quoted_at=_iso(date_s, time_s),
                api="GET /forex/v1/rates",
                message=" · ".join(msg_parts),
            )
        raise FetchError("메리츠 고시환율 없음(최근 8일)")

    # -- 한국투자증권 -----------------------------------------------------------
    def _kis_base(self) -> str:
        env = (self.cfg.get("KIS_ENV") or "REAL").strip().upper()
        default = KIS_PAPER_BASE if env == "PAPER" else KIS_REAL_BASE
        return (self.cfg.get("KIS_BASE_URL") or default).rstrip("/")

    def _kis_token(self, base: str) -> str:
        key = self.cfg.get("KIS_APP_KEY", "")
        secret = self.cfg.get("KIS_APP_SECRET", "")
        token_key = self._token_key("kis")

        def issue() -> tuple[str, float]:
            r = self.http("POST", f"{base}/oauth2/tokenP",
                          headers={"content-type": "application/json; charset=utf-8"},
                          json_body={"grant_type": "client_credentials", "appkey": key,
                                     "appsecret": secret})
            data = self._json(r) or {}
            token = data.get("access_token") if isinstance(data, dict) else None
            if not token:
                code = str(data.get("msg_cd") or data.get("error") or "") if isinstance(data, dict) else ""
                msg = str(data.get("msg1") or data.get("error_description") or "") if isinstance(data, dict) else ""
                limited = r.status in (403, 429) or code in KIS_TOKEN_RATE_CODES
                if limited:
                    backoff = _num(self.cfg.get("KIS_TOKEN_BACKOFF_SEC")) or DEFAULT_KIS_TOKEN_BACKOFF
                    backoff = max(5.0, backoff)
                    self._token_store.set_backoff(token_key, time.time() + backoff)
                    detail = f" {code}" if code else ""
                    raise FetchError(
                        f"한투 토큰 발급 제한(HTTP {r.status}{detail}) — {int(backoff)}초 후 재시도")
                raise FetchError(f"한투 토큰 발급 실패(HTTP {r.status}) {code} {msg}".strip())
            ttl = _num(data.get("expires_in")) or 86400.0
            return str(token), time.time() + max(60.0, min(ttl, 86400.0) - 600.0)

        return self._cached_token("kis", issue)

    def _kis_headers(self, base: str, tr_id: str) -> dict[str, str]:
        return {
            "content-type": "application/json; charset=utf-8",
            "appkey": self.cfg.get("KIS_APP_KEY", ""),
            "appsecret": self.cfg.get("KIS_APP_SECRET", ""),
            "custtype": "P",
            "tr_id": tr_id,
            "authorization": f"Bearer {self._kis_token(base)}",
        }

    def _kis_get(self, base: str, path: str, tr_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        for attempt in (0, 1):
            r = self.http("GET", f"{base}{path}", headers=self._kis_headers(base, tr_id),
                          params=params)
            data = self._json(r)
            if not isinstance(data, dict):
                raise FetchError(f"한투 응답 해석 실패({tr_id}, HTTP {r.status})")
            code = str(data.get("msg_cd") or "")
            rt_cd = str(data.get("rt_cd") if data.get("rt_cd") is not None else "0")
            if code in KIS_TOKEN_DEAD_CODES and attempt == 0:
                self._drop_token("kis")
                continue
            if r.status >= 400 or rt_cd != "0":
                raise FetchError(f"한투 {tr_id} 오류 {code}: {str(data.get('msg1') or '')[:80]}".strip())
            return data
        raise FetchError(f"한투 {tr_id} 토큰 재시도 실패")

    def kis(self) -> dict[str, Any]:
        bid = "kis"
        key = self.cfg.get("KIS_APP_KEY", "")
        secret = self.cfg.get("KIS_APP_SECRET", "")
        cano = self.cfg.get("KIS_CANO", "")
        if not (key and secret and cano):
            return _base_entry(bid, "no_key",
                               message=".env 에 KIS_APP_KEY / KIS_APP_SECRET / KIS_CANO 없음")
        base = self._kis_base()
        prdt = (self.cfg.get("KIS_ACNT_PRDT_CD") or "01").strip()
        first_err = ""
        # 1순위: 해외증거금 통화별조회(TTTC2101R) — '기준환율(bass_exrt)'
        try:
            data = self._kis_get(base, "/uapi/overseas-stock/v1/trading/foreign-margin",
                                 "TTTC2101R", {"CANO": cano, "ACNT_PRDT_CD": prdt})
            rows = data.get("output") if isinstance(data.get("output"), list) else []
            rows = [x for x in rows if isinstance(x, dict)]
            row = next((x for x in rows if any(k in str(x.get("natn_name") or "")
                                               for k in ("미국", "USD", "달러", "美"))), None)
            if row is None and len(rows) == 1:
                row = rows[0]
            rate = _num(row.get("bass_exrt")) if row else 0.0
            if rate > 0:
                return _base_entry(
                    bid, "ok", rate=round(rate, 4), rate_kind="base",
                    rate_label="기준환율", rate_label_en="Base rate",
                    api="TTTC2101R · /uapi/overseas-stock/v1/trading/foreign-margin",
                    message="",
                )
            first_err = "미국 기준환율 행 없음"
        except FetchError as exc:
            first_err = str(exc)

        # 2순위: 해외주식 종목/지수/환율 기간별시세(FHKST03030100) — 원/달러 시세
        try:
            today = self.now().strftime("%Y%m%d")
            data = self._kis_get(base, "/uapi/overseas-price/v1/quotations/inquire-daily-chartprice",
                                 "FHKST03030100",
                                 {"FID_COND_MRKT_DIV_CODE": "X", "FID_INPUT_ISCD": "FX@KRWKFTC",
                                  "FID_INPUT_DATE_1": today, "FID_INPUT_DATE_2": today,
                                  "FID_PERIOD_DIV_CODE": "D"})
            out1 = data.get("output1") if isinstance(data.get("output1"), dict) else {}
            rate = _num(out1.get("ovrs_nmix_prpr"))
            if rate <= 0:
                out2 = data.get("output2") if isinstance(data.get("output2"), list) else []
                if out2 and isinstance(out2[0], dict):
                    rate = _num(out2[0].get("ovrs_nmix_prpr"))
            if rate > 0:
                return _base_entry(
                    bid, "ok", rate=round(rate, 4), rate_kind="quote",
                    rate_label="원/달러 시세", rate_label_en="USD-KRW quote",
                    api="FHKST03030100 · /uapi/overseas-price/v1/quotations/inquire-daily-chartprice",
                    message=f"증거금 기준환율 조회 실패({first_err[:60]}) → 일별 환율 시세",
                )
            raise FetchError("한투 환율 시세 0")
        except FetchError as exc:
            raise FetchError(f"{first_err[:90]} / 대체 시세도 실패: {exc}"[:200])

    # -- 한투 4개 미검증 FX 엔드포인트 임시 진단(kis_probe · 읽기 전용) ------------
    def _kis_probe_call(self, base: str, path: str, tr_id: str, params: Mapping[str, Any],
                        extract: Callable[[Mapping[str, Any]], dict[str, Any]]) -> dict[str, Any]:
        """엔드포인트 1개 조회 → 환율 숫자·상태만 담은 짧은 항목. 실패도 예외 없이 항목으로."""
        try:
            data = self._kis_get(base, path, tr_id, params)
        except FetchError as exc:
            return {"status": "error", "error": _probe_sanitize(exc, self.cfg)}
        except Exception as exc:  # noqa: BLE001 - 진단 한 곳 실패가 나머지·본 루프를 막지 않는다
            return {"status": "error",
                    "error": _probe_sanitize(f"{type(exc).__name__}: {exc}", self.cfg)}
        try:
            entry = extract(data)
        except Exception as exc:  # noqa: BLE001
            return {"status": "error",
                    "error": _probe_sanitize(f"해석 오류 {type(exc).__name__}: {exc}", self.cfg)}
        if entry.get("status") != "ok":
            entry["status"] = "error"
            entry["error"] = _probe_sanitize(entry.get("error") or "환율 필드 없음", self.cfg)
        else:
            entry.pop("error", None)
        return entry

    def _kis_probe_run(self, base: str, cano: str, prdt: str, at: str) -> dict[str, Any]:
        """4개 엔드포인트를 동시에 조회해 kis_probe 문서를 만든다(각각 독립 try/except)."""
        def ex_0869(d: Mapping[str, Any]) -> dict[str, Any]:
            v = _probe_find_first(d, "usd_frst_bltn_exrt")
            if v is None:
                return {"status": "error", "error": "usd_frst_bltn_exrt 없음"}
            return {"status": "ok", "usd_frst_bltn_exrt": v}

        def ex_6504(d: Mapping[str, Any]) -> dict[str, Any]:
            rows = list(_probe_iter_rows(d.get("output2")))
            row = next((r for r in rows
                        if str(r.get("crcy_cd") or "").upper() == "USD"), None)
            if row is None and rows:
                row = rows[0]
            v = _probe_num(row.get("frst_bltn_exrt")) if row else None
            entry: dict[str, Any] = ({"status": "ok", "frst_bltn_exrt": v} if v is not None
                                     else {"status": "error", "error": "output2 frst_bltn_exrt 없음"})
            o3 = _probe_rate_fields(d.get("output3"))
            if o3:
                entry["output3_rates"] = o3
            return entry

        def ex_3007(d: Mapping[str, Any]) -> dict[str, Any]:
            v = _probe_find_first(d, "exrt")
            if v is None:
                return {"status": "error", "error": "output exrt 없음"}
            return {"status": "ok", "exrt": v}

        def ex_2002(d: Mapping[str, Any]) -> dict[str, Any]:
            rows = list(_probe_iter_rows(d.get("output"), d.get("output1")))
            entry: dict[str, Any] = {"status": "ok"}
            found = False
            for key in ("t_rate", "p_rate"):
                for row in rows:
                    if key in row:
                        val = _probe_rate_any(row.get(key))
                        if val is not None:
                            entry[key] = val
                            found = True
                        break
            if not found:
                return {"status": "error", "error": "output t_rate/p_rate 없음"}
            return entry

        jobs: dict[str, tuple[str, str, dict[str, Any], Callable[[Mapping[str, Any]], dict[str, Any]]]] = {
            "tttc0869r": ("/uapi/domestic-stock/v1/trading/intgr-margin", "TTTC0869R", {
                "CANO": cano, "ACNT_PRDT_CD": prdt, "CMA_EVLU_AMT_ICLD_YN": "N",
                "WCRC_FRCR_DVSN_CD": "01", "FWEX_CTRT_FRCR_DVSN_CD": "01"}, ex_0869),
            "ctrp6504r": ("/uapi/overseas-stock/v1/trading/inquire-present-balance", "CTRP6504R", {
                "CANO": cano, "ACNT_PRDT_CD": prdt, "WCRC_FRCR_DVSN_CD": "01",
                "NATN_CD": "840", "TR_MKET_CD": "01", "INQR_DVSN_CD": "00"}, ex_6504),
            "ttts3007r": ("/uapi/overseas-stock/v1/trading/inquire-psamount", "TTTS3007R", {
                "CANO": cano, "ACNT_PRDT_CD": prdt, "OVRS_EXCG_CD": KIS_PROBE_EXCG_CD,
                "OVRS_ORD_UNPR": KIS_PROBE_ORD_UNPR, "ITEM_CD": KIS_PROBE_ITEM_CD}, ex_3007),
            "hhdfs76200200": ("/uapi/overseas-price/v1/quotations/price-detail", "HHDFS76200200", {
                "AUTH": "", "EXCD": KIS_PROBE_EXCD, "SYMB": KIS_PROBE_ITEM_CD}, ex_2002),
        }
        results: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                name: pool.submit(self._kis_probe_call, base, path, tr_id, params, extract)
                for name, (path, tr_id, params, extract) in jobs.items()
            }
            for name in KIS_PROBE_ENDPOINTS:
                fut = futures.get(name)
                try:
                    results[name] = (fut.result() if fut is not None
                                     else {"status": "error", "error": "요청 없음"})
                except Exception as exc:  # noqa: BLE001
                    results[name] = {"status": "error",
                                     "error": _probe_sanitize(f"{type(exc).__name__}: {exc}", self.cfg)}
        ok_count = sum(1 for name in KIS_PROBE_ENDPOINTS
                       if results.get(name, {}).get("status") == "ok")
        status = ("ok" if ok_count == len(KIS_PROBE_ENDPOINTS)
                  else ("partial" if ok_count else "error"))
        doc_out: dict[str, Any] = {"status": status, "at": at, "ttl_sec": int(KIS_PROBE_TTL_SEC)}
        for name in KIS_PROBE_ENDPOINTS:
            doc_out[name] = results.get(name) or {"status": "error", "error": "응답 없음"}
        return doc_out

    def kis_probe(self, now_epoch: float | None = None, force: bool = False) -> dict[str, Any]:
        """한투 4개 미검증 FX 엔드포인트 참고값(60초 캐시 · 읽기 전용 · 실패해도 예외 없음)."""
        now_dt = self.now()
        at = now_dt.isoformat(timespec="seconds")
        key = self.cfg.get("KIS_APP_KEY", "")
        secret = self.cfg.get("KIS_APP_SECRET", "")
        cano = self.cfg.get("KIS_CANO", "")
        if not (key and secret and cano):
            return {"status": "no_key", "at": at}
        base = self._kis_base()
        prdt = (self.cfg.get("KIS_ACNT_PRDT_CD") or "01").strip()
        epoch = float(now_epoch) if now_epoch is not None else float(now_dt.timestamp())
        cache_key = "|".join((base, cano, prdt,
                              hashlib.sha1((key + "\n" + secret).encode("utf-8")).hexdigest()[:10]))
        with _KIS_PROBE_LOCK:
            cached = _KIS_PROBE_CACHE.get("result")
            age = epoch - float(_KIS_PROBE_CACHE.get("epoch") or 0.0)
            if (not force and isinstance(cached, Mapping)
                    and _KIS_PROBE_CACHE.get("key") == cache_key
                    and 0.0 <= age < KIS_PROBE_TTL_SEC):
                return copy.deepcopy(dict(cached))
        result = self._kis_probe_run(base, cano, prdt, at)
        with _KIS_PROBE_LOCK:
            _KIS_PROBE_CACHE["key"] = cache_key
            _KIS_PROBE_CACHE["epoch"] = epoch
            _KIS_PROBE_CACHE["result"] = copy.deepcopy(result)
        return result

    # -- 키움증권 ---------------------------------------------------------------
    def _kiwoom_base(self) -> str:
        env = (self.cfg.get("KIWOOM_ENV") or "REAL").strip().upper()
        default = KIWOOM_PAPER_BASE if env == "PAPER" else KIWOOM_REAL_BASE
        return (self.cfg.get("KIWOOM_BASE_URL") or default).rstrip("/")

    def _kiwoom_token(self, base: str) -> str:
        key = self.cfg.get("KIWOOM_APP_KEY", "")
        secret = self.cfg.get("KIWOOM_APP_SECRET", "")

        def issue() -> tuple[str, float]:
            r = self.http("POST", f"{base}/oauth2/token",
                          headers={"content-type": "application/json;charset=UTF-8"},
                          json_body={"grant_type": "client_credentials", "appkey": key,
                                     "secretkey": secret})
            data = self._json(r) or {}
            token = data.get("token") if isinstance(data, dict) else None
            if not token:
                raise FetchError(
                    f"키움 토큰 발급 실패(HTTP {r.status}) "
                    f"{data.get('return_code') if isinstance(data, dict) else ''} "
                    f"{data.get('return_msg') if isinstance(data, dict) else ''}".strip())
            exp = time.time() + 6 * 3600
            raw = str(data.get("expires_dt") or "").strip()
            if len(raw) >= 14:
                try:
                    when = dt.datetime.strptime(raw[:14], "%Y%m%d%H%M%S").replace(tzinfo=KST)
                    exp = when.timestamp() - 600
                except ValueError:
                    pass
            return str(token), exp

        return self._cached_token("kiwoom", issue)

    def _kiwoom_post(self, base: str, path: str, api_id: str, body: Mapping[str, Any]) -> dict[str, Any]:
        for attempt in (0, 1):
            r = self.http("POST", f"{base}{path}", headers={
                "content-type": "application/json;charset=UTF-8",
                "authorization": f"Bearer {self._kiwoom_token(base)}",
                "api-id": api_id, "cont-yn": "N", "next-key": "",
            }, json_body=dict(body))
            data = self._json(r)
            if not isinstance(data, dict):
                raise FetchError(f"키움 응답 해석 실패({api_id}, HTTP {r.status})")
            code = str(data.get("return_code", "0")).strip()
            if (r.status == 401 or code in ("8005", "8006", "8007", "8010", "8011", "3")) and attempt == 0:
                self._drop_token("kiwoom")
                continue
            if r.status >= 400 or code != "0":
                raise FetchError(f"키움 {api_id} 오류 {code}: {str(data.get('return_msg') or '')[:80]}".strip())
            return data
        raise FetchError(f"키움 {api_id} 토큰 재시도 실패")

    @staticmethod
    def _kiwoom_exchange_base_rate(data: Mapping[str, Any] | None) -> float:
        """ust31301 응답에 기준환율 필드가 함께 있으면 뽑는다(없으면 0 → ust21120 조회)."""
        if not isinstance(data, Mapping):
            return 0.0
        for key in KIWOOM_EXCH_BASE_FIELDS:
            rate = _num(data.get(key))
            if rate > 0:
                return rate
        return 0.0

    def kiwoom(self) -> dict[str, Any]:
        bid = "kiwoom"
        key = self.cfg.get("KIWOOM_APP_KEY", "")
        secret = self.cfg.get("KIWOOM_APP_SECRET", "")
        if not (key and secret):
            return _base_entry(bid, "no_key", message=".env 에 KIWOOM_APP_KEY / KIWOOM_APP_SECRET 없음")
        base = self._kiwoom_base()
        exch_err = ""
        exch: dict[str, Any] | None = None
        # 1) 환율 조회(ust31301) · exch_tp=1 원화→달러(달러 살 때)
        #    spcl_bf_exrt = 우대율 적용 전 고시환율, aplc_exrt = 실제 적용환율(우대 반영)
        try:
            data = self._kiwoom_post(base, "/api/us/exchange", "ust31301", {"exch_tp": "1"})
            before_rate = (_num(data.get("spcl_bf_exrt"))
                           or _num(data.get("aplc_exrt")) or _num(data.get("buy_aplc_exrt")))
            applied_rate = (_num(data.get("aplc_exrt")) or _num(data.get("buy_aplc_exrt"))
                            or _num(data.get("spcl_bf_exrt")))
            if before_rate > 0 and applied_rate > 0:
                exch = data
            else:
                exch_err = "환율 조회 0"
        except FetchError as exc:
            exch_err = str(exc)

        # 2) 기준환율: ust31301 응답에 기준환율 필드가 있으면 그 값, 없으면 ust21120 → USD crnc_rt
        base_rate = self._kiwoom_exchange_base_rate(exch)
        base_from_exch = base_rate > 0
        base_err = ""
        if not base_from_exch:
            try:
                data = self._kiwoom_post(base, "/api/us/acnt", "ust21120",
                                         {"cmsn_incl_tp": "0", "exrt_tp": "0"})
                rows = data.get("result_list") if isinstance(data.get("result_list"), list) else []
                row = next((x for x in rows if isinstance(x, dict)
                            and str(x.get("crnc_code") or "").upper() == "USD"), None)
                base_rate = _num(row.get("crnc_rt")) if row else 0.0
                if base_rate <= 0:
                    base_err = "USD 기준환율 없음"
            except FetchError as exc:
                base_err = str(exc)

        # 둘 다 실패 → 오류
        if exch is None and base_rate <= 0:
            raise FetchError(
                f"환전 적용환율 조회 실패: {exch_err[:90]} / 기준환율도 실패: {base_err[:120]}"[:200])

        # 환율 조회(ust31301) 실패 → 기준환율(ust21120)로 폴백
        if exch is None:
            return _base_entry(
                bid, "ok", rate=round(base_rate, 4), rate_kind="base",
                rate_label="기준환율", rate_label_en="Base rate",
                api="ust21120 · /api/us/acnt (exrt_tp=0)",
                message=f"환전 적용환율 조회 실패 → 기준환율 사용: {exch_err[:90]}"[:200],
            )

        kind_nm = str(exch.get("exrt_tp_nm") or "").strip()
        kind_suffix = f" ({kind_nm})" if kind_nm and kind_nm != "고시환율" else ""
        before_rate = (_num(exch.get("spcl_bf_exrt"))
                       or _num(exch.get("aplc_exrt")) or _num(exch.get("buy_aplc_exrt")))
        applied_rate = (_num(exch.get("aplc_exrt")) or _num(exch.get("buy_aplc_exrt"))
                        or _num(exch.get("spcl_bf_exrt")))
        api_used = ("ust31301 · /api/us/exchange (exch_tp=1)" if base_from_exch else
                    "ust31301 + ust21120 · /api/us/exchange + /api/us/acnt (exch_tp=1, exrt_tp=0)")

        # 기준환율 조회 실패 → 가용한 ust31301 값을 그대로 쓴다
        if base_rate <= 0:
            return _base_entry(
                bid, "ok", rate=round(applied_rate, 4), rate_kind="applied",
                rate_label="환전 적용환율(달러 살 때)", rate_label_en="FX applied rate (buy USD)",
                api="ust31301 · /api/us/exchange (exch_tp=1)",
                message=f"기준환율 조회 실패 → 환전 적용환율 사용: {base_err[:90]}{kind_suffix}"[:200],
            )

        # 97% 우대 = 스프레드(우대전 - 기준)의 3%만 부담: 기준 + (우대전 - 기준) × 0.03
        if before_rate > base_rate:
            spread = before_rate - base_rate
            rate = round(base_rate + spread * KIWOOM_PREF_BEAR_RATIO, 2)
            return _base_entry(
                bid, "ok", rate=round(rate, 4), rate_kind="applied",
                rate_label="97% 우대 적용환율", rate_label_en="Applied rate (97% pref.)",
                api=api_used,
                message=(f"기준 {base_rate:,.2f} · 우대전 {before_rate:,.2f} · "
                         f"97% 우대 계산{kind_suffix}"),
            )

        # 우대 전 환율이 기준환율 이하(스프레드 없음) → 97% 계산을 적용하지 않고 값을 그대로 쓴다
        return _base_entry(
            bid, "ok", rate=round(applied_rate, 4), rate_kind="applied",
            rate_label="환전 적용환율(달러 살 때)", rate_label_en="FX applied rate (buy USD)",
            api=api_used,
            message=(f"기준 {base_rate:,.2f} · 우대전 {before_rate:,.2f} · "
                     f"스프레드 없음 → 97% 계산 미적용{kind_suffix}"),
        )

    # -- 하나증권 ---------------------------------------------------------------
    def _hana_base(self) -> str:
        return (self.cfg.get("HANA_BASE_URL") or HANA_DEFAULT_BASE).rstrip("/")

    def _hana_creds(self) -> tuple[str, str]:
        key = self.cfg.get("HANA_APP_KEY") or self.cfg.get("HANA_CLIENT_ID") or ""
        secret = self.cfg.get("HANA_APP_SECRET") or self.cfg.get("HANA_CLIENT_SECRET") or ""
        return key.strip(), secret.strip()

    def _hana_token(self, base: str) -> str:
        key, secret = self._hana_creds()

        def issue() -> tuple[str, float]:
            r = self.http("POST", f"{base}/v1/oauth2/token",
                          form_body={"grant_type": "client_credentials", "client_id": key,
                                     "client_secret": secret, "scope": "login"})
            data = self._json(r) or {}
            token = data.get("access_token") if isinstance(data, dict) else None
            if not token:
                code = data.get("code") if isinstance(data, dict) else ""
                msg = data.get("message") if isinstance(data, dict) else ""
                raise FetchError(f"하나 토큰 발급 실패(HTTP {r.status}) {code} {msg}".strip())
            ttl = _num(data.get("expires_in")) or 86400.0
            return str(token), time.time() + max(60.0, min(ttl, 86400.0) - 600.0)

        return self._cached_token("hana", issue)

    def _hana_post(self, base: str, path: str, body: Mapping[str, Any]) -> dict[str, Any]:
        for attempt in (0, 1):
            r = self.http("POST", f"{base}{path}", headers={
                "Authorization": f"Bearer {self._hana_token(base)}",
                "Content-Type": "application/json",
            }, json_body=dict(body))
            data = self._json(r)
            if not isinstance(data, dict):
                raise FetchError(f"하나 응답 해석 실패({path}, HTTP {r.status})")
            code = str(data.get("code") or "")
            if code in ("EGW00121", "EGW00122") and attempt == 0:
                self._drop_token("hana")     # 토큰 무효 → 새로 발급(이전 토큰은 폐기됨)
                continue
            if r.status >= 400 or (code and code != "MC0000"):
                raise FetchError(f"하나 {path} 오류 {code}: {str(data.get('message') or '')[:80]}".strip())
            if r.status == 0:
                raise FetchError(f"하나 연결 실패: {r.text[:80]}")
            return data
        raise FetchError(f"하나 {path} 토큰 재시도 실패")

    def hana(self) -> dict[str, Any]:
        bid = "hana"
        key, secret = self._hana_creds()
        if not (key and secret):
            return _base_entry(bid, "no_key",
                               message=".env 에 HANA_APP_KEY / HANA_APP_SECRET 없음")
        base = self._hana_base()
        first_err = ""
        # 1순위: 해외지수·환율 일봉 조회(FX) — 날짜가 있는 일별 종가
        for symbol in ("USDKRWSMBS", "USDKRWCOMP"):
            try:
                data = self._hana_post(base, "/v1/overseas/markets/candles/daily",
                                       {"symbol_type": "FX", "symbol": symbol})
                candles = data.get("candles") if isinstance(data.get("candles"), list) else []
                candles = [x for x in candles if isinstance(x, dict) and _num(x.get("close_price")) > 0]
                if not candles:
                    first_err = f"{symbol} 일봉 없음"
                    continue
                # 응답은 최신일이 앞이지만 순서에 기대지 않고 날짜 최대값을 고른다
                row = max(candles, key=lambda x: str(x.get("date") or ""))
                date_s = _date_dash(row.get("date"))
                return _base_entry(
                    bid, "ok", rate=round(_num(row.get("close_price")), 4), rate_kind="daily",
                    rate_label="원/달러 일별 환율", rate_label_en="USD-KRW daily rate",
                    quote_date=date_s, quoted_at=None,
                    api=f"POST /v1/overseas/markets/candles/daily (FX · {symbol})",
                    message="일봉 종가 · 당일 행은 조회 시점 값",
                )
            except FetchError as exc:
                first_err = str(exc)
        # 2순위: 국내시장 환율 일별 시세 조회(날짜 미포함)
        try:
            today = self.now().strftime("%Y%m%d")
            data = self._hana_post(base, "/v1/domestic/markets/fx-rates/daily",
                                   {"symbol": "USDKRWSMBS", "base_date": today})
            rows = data.get("fx_rates") if isinstance(data.get("fx_rates"), list) else []
            rate = _num(rows[0].get("exchange_rate")) if rows and isinstance(rows[0], dict) else 0.0
            if rate > 0:
                return _base_entry(
                    bid, "ok", rate=round(rate, 4), rate_kind="daily",
                    rate_label="원/달러 일별 환율", rate_label_en="USD-KRW daily rate",
                    quote_date=None, quoted_at=None,
                    api="POST /v1/domestic/markets/fx-rates/daily (USDKRWSMBS)",
                    message=f"기준일 {today} · 환율 일별 시세",
                )
            raise FetchError("환율 일별 시세 0")
        except FetchError as exc:
            raise FetchError(f"{first_err[:90]} / 대체 일별 시세도 실패: {exc}"[:200])


def _fetch_entry_safe(bid: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        entry = fn()
    except FetchError as exc:
        entry = _base_entry(bid, "error", message=str(exc)[:200])
    except Exception as exc:  # noqa: BLE001 - 한 곳 실패가 다른 증권사를 막지 않게
        entry = _base_entry(bid, "error", message=f"{type(exc).__name__}: {exc}"[:200])
    entry["id"] = bid
    return entry


# ---------------------------------------------------------------------------
# 위불(Webull) USDKRW 실시간 시세 (fx-gap 웹앱 '위불' 카드 · broker_rates.json 의 webull 필드)
#   - Webull 공개 시세 API: quotes-gw.webullfintech.com/api/bgw/quote/realtime?ids=913344371...
#   - 3초 루프마다 증권사 조회와 병렬로 읽고, 값·시각이 바뀌면 같은 broker_rates.json 푸시에 실린다.
#   - 실패해도 예외 없이 status='error' 항목을 돌려주며, 웹앱은 직전 정상값을 지키고 '조회 불가'를 표시한다.
# ---------------------------------------------------------------------------
_WEBULL_TZ_RE = re.compile(r"([+-]\d{2})(\d{2})$")


def _webull_num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def parse_webull_time(text: Any) -> dt.datetime | None:
    """Webull tradeTime("2026-12-25T07:38:43.090+0000") → UTC 인식 datetime(또는 None)."""
    if not text:
        return None
    s = str(text).strip()
    s = _WEBULL_TZ_RE.sub(r"\1:\2", s)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def _round_or_none(v: float | None, digits: int = 2) -> float | None:
    return round(v, digits) if isinstance(v, (int, float)) else None


def _webull_error(message: str, fetched_at: str) -> dict[str, Any]:
    return {
        "symbol": WEBULL_SYMBOL,
        "status": "error",
        "price": None, "prev": None, "change": None, "pct": None,
        "open": None, "high": None, "low": None,
        "quote_at": None, "quote_epoch": None,
        "maker": "", "fetched_at": fetched_at, "message": str(message)[:200],
    }


def parse_webull_quote(payload: Any, fetched_at: str | None = None) -> dict[str, Any] | None:
    """Webull realtime 응답(1건 JSON 배열/객체/텍스트) → fx-gap webull 항목. 형식이 어긋나면 None.

    close=현재가, preClose=전일 종가, change=전일 대비, changeRatio=등락률(0.0034 = +0.34%),
    tradeTime=시세 시각(UTC +0000). 값이 500원 미만·3,000원 초과이면 잘못된 응답으로 본다.
    """
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except (ValueError, TypeError):
            return None
    if isinstance(payload, Mapping):
        arr: list[Any] = [payload]
    elif isinstance(payload, list):
        arr = payload
    else:
        return None
    q: Mapping[str, Any] | None = None
    for it in arr:
        if isinstance(it, Mapping) and (it.get("symbol") == WEBULL_SYMBOL or it.get("disSymbol") == WEBULL_SYMBOL):
            q = it
            break
    if q is None and arr and isinstance(arr[0], Mapping):
        q = arr[0]
    if q is None:
        return None
    price = _webull_num(q.get("close"))
    if price is None or not (WEBULL_MIN_PRICE <= price <= WEBULL_MAX_PRICE):
        return None
    prev = _webull_num(q.get("preClose"))
    change = _webull_num(q.get("change"))
    if change is None and prev is not None:
        change = price - prev
    ratio = _webull_num(q.get("changeRatio"))
    if ratio is not None:
        pct: float | None = ratio * 100.0
    elif prev:
        pct = (price - prev) / prev * 100.0
    else:
        pct = None
    when = parse_webull_time(q.get("tradeTime") or q.get("mkTradeTime"))
    maker = " ".join(x for x in (str(q.get("quoteMaker") or "").strip(),
                                 str(q.get("quoteMakerAddress") or "").strip()) if x)
    stamp = fetched_at or dt.datetime.now(KST).isoformat(timespec="seconds")
    return {
        "symbol": str(q.get("symbol") or WEBULL_SYMBOL),
        "status": "ok",
        "price": round(price, 2),
        "prev": _round_or_none(prev),
        "change": _round_or_none(change),
        "pct": _round_or_none(pct, 4),
        "open": _round_or_none(_webull_num(q.get("open"))),
        "high": _round_or_none(_webull_num(q.get("high"))),
        "low": _round_or_none(_webull_num(q.get("low"))),
        "quote_at": when.astimezone(KST).isoformat(timespec="seconds") if when else None,
        "quote_epoch": int(when.timestamp()) if when else None,
        "maker": maker,
        "fetched_at": stamp,
        "message": "",
    }


def fetch_webull_quote(transport: Transport = http, fetched_at: str | None = None) -> dict[str, Any]:
    """Webull USDKRW 1회 조회. 어떤 실패도 예외 없이 status='error' 항목으로 돌려준다."""
    stamp = fetched_at or dt.datetime.now(KST).isoformat(timespec="seconds")
    try:
        r = transport("GET", WEBULL_REALTIME_URL, headers={"Accept": "application/json"},
                      timeout=WEBULL_HTTP_TIMEOUT)
        status = int(getattr(r, "status", 0) or 0)
        if status != 200:
            return _webull_error(f"Webull HTTP {status}", stamp)
        payload = r.json_or_none()
        entry = parse_webull_quote(payload if payload is not None else (getattr(r, "text", "") or ""), stamp)
        if entry is None:
            return _webull_error("Webull 응답 해석 실패", stamp)
        return entry
    except Exception as exc:  # noqa: BLE001 - 위불 실패가 증권사 조회·알림을 막지 않게
        return _webull_error(f"{type(exc).__name__}: {exc}", stamp)


def collect(cfg: Mapping[str, str], transport: Transport = http,
            now_fn: Callable[[], dt.datetime] | None = None,
            token_store: TokenStore | None = None,
            shared_root: Path | None = None,
            parallel: bool = False) -> dict[str, Any]:
    """증권사 4곳 + 위불(Webull) USDKRW 시세를 모아 fx-gap broker_rates.json 문서를 만든다."""
    fetcher = BrokerFetcher(cfg, transport=transport, now_fn=now_fn,
                            token_store=token_store, shared_root=shared_root)
    now = fetcher.now()
    stamp = now.isoformat(timespec="seconds")
    calls = (("meritz", fetcher.meritz), ("kis", fetcher.kis),
             ("kiwoom", fetcher.kiwoom), ("hana", fetcher.hana))
    entries: list[dict[str, Any]] = []
    if parallel:
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [(bid, pool.submit(_fetch_entry_safe, bid, fn)) for bid, fn in calls]
            webull_future = pool.submit(fetch_webull_quote, transport, stamp)
            for _bid, fut in futures:
                entries.append(fut.result())
            webull = webull_future.result()
    else:
        for bid, fn in calls:
            entries.append(_fetch_entry_safe(bid, fn))
        webull = fetch_webull_quote(transport, stamp)
    # [임시 진단] 한투 4개 엔드포인트 참고값 — 실패해도 본 수집·푸시·알림은 그대로
    try:
        kis_probe = fetcher.kis_probe(now_epoch=float(now.timestamp()))
    except Exception as exc:  # noqa: BLE001
        kis_probe = {"status": "error", "at": stamp,
                     "error": _probe_sanitize(f"{type(exc).__name__}: {exc}", cfg)}
    return {
        "schema": 1,
        "generated_at": stamp,
        "generated_epoch": int(now.timestamp()),
        "source": "미니 PC · 증권사 Open API",
        "currency": "USD",
        "brokers": entries,
        "webull": webull,
        "kis_probe": kis_probe,
    }


def run_webull_alert_worker(runtime: Any, cfg_loader: Callable[[], dict[str, str]],
                            stop: threading.Event, log_path: Path | None = None,
                            no_telegram: bool = False) -> None:
    """1초마다 위불 USDKRW 실시간 시세를 읽어 작은 변동도 즉시 텔레그램으로 보낸다."""
    last_price: float | None = None
    last_sent_at = 0.0
    last_err_log = ""
    last_err_at = 0.0
    while not stop.is_set():
        started = time.time()
        poll_sec = 1.0
        try:
            rules = runtime.rules_manager.rules if runtime and runtime.rules_manager else {}
            wa = rules.get("webull_alert") if isinstance(rules, Mapping) else None
            if not isinstance(wa, Mapping) or not _item_enabled(wa):
                last_price = None
                stop.wait(2.0)
                continue
            poll_sec = max(0.5, float(_first_num(wa.get("poll_sec"), 1.0) or 1.0))
            min_diff = max(0.01, float(_first_num(wa.get("min_diff_won"), 0.01) or 0.01))
            big_diff = max(min_diff, float(_first_num(wa.get("big_diff_won"), 3.0) or 3.0))
            cooldown = max(0.0, float(_first_num(wa.get("cooldown_sec"), 1.0) or 1.0))
            if not schedule_is_active(wa.get("schedule"), started):
                stop.wait(min(2.0, poll_sec))
                continue
            cfg = cfg_loader() or {}
            tg_token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
            tg_chat = telegram_chat_id(cfg)
            q = fetch_webull_quote(transport=runtime.http)
            if q.get("status") != "ok" or not isinstance(q.get("price"), (int, float)):
                msg = str(q.get("message") or "status!=ok")
                if msg != last_err_log or started - last_err_at >= 300:
                    last_err_log = msg
                    last_err_at = started
                    log_line(f"! 위불 1초 감시 오류: {msg[:120]}", log_path)
                stop.wait(max(2.0, poll_sec))
                continue
            price = float(q["price"])
            if last_price is None:
                last_price = price
                log_line(f"위불 1초 감시 시작 — 기준가 {price:,.2f}원 (변동 ≥{min_diff:g}원, 쿨다운 {cooldown:g}초)", log_path)
            else:
                diff = price - last_price
                if abs(diff) + 1e-9 >= min_diff and (started - last_sent_at) >= cooldown:
                    q_at = str(q.get("quote_at") or "")
                    stamp = q_at[11:19] if len(q_at) >= 19 else dt.datetime.fromtimestamp(started, KST).strftime("%H:%M:%S")
                    if abs(diff) + 1e-9 >= big_diff:
                        arrow = "급등" if diff > 0 else "급락"
                        icon = "🚨🚨"
                        text = (
                            f"{icon} <b>[위불 {big_diff:g}원+ {arrow}!]</b> {last_price:,.2f}원 → <b>{price:,.2f}원</b> "
                            f"(<b>{diff:+.2f}원</b>) · {stamp}\n"
                            f"⚡ 순간 {abs(diff):.2f}원 변동 감지"
                        )
                    else:
                        icon = "🔴" if diff > 0 else "🔵"
                        text = (
                            f"{icon} <b>[위불 실시간]</b> {last_price:,.2f}원 → <b>{price:,.2f}원</b> "
                            f"(<b>{diff:+.2f}원</b>) · {stamp}"
                        )
                    if not no_telegram and tg_token:
                        ok, msg = send_telegram(text, tg_token, tg_chat, transport=runtime.http)
                        if ok:
                            last_price = price
                            last_sent_at = started
                            log_line(f"위불 1초 알림 전송: {last_price:,.2f}원 ({diff:+.2f}원)", log_path)
                        else:
                            if msg != last_err_log or started - last_err_at >= 60:
                                last_err_log = msg
                                last_err_at = started
                                log_line(f"! 위불 1초 텔레그램 실패: {msg[:120]}", log_path)
                    else:
                        last_price = price
                        last_sent_at = started
        except Exception as exc:  # noqa: BLE001 - 워커는 절대 죽지 않는다
            msg = f"{type(exc).__name__}: {exc}"
            if msg != last_err_log or started - last_err_at >= 300:
                last_err_log = msg
                last_err_at = started
                log_line(f"! 위불 1초 감시 예외: {msg[:120]}", log_path)
        wait = poll_sec - (time.time() - started)
        if wait > 0:
            stop.wait(wait)


def doc_fingerprint(doc: Mapping[str, Any]) -> str:
    """환율 숫자·상태가 실제로 바뀌었는지 비교하는 지문(시각 변화는 무시)."""
    items = []
    for b in doc.get("brokers", []):
        if not isinstance(b, Mapping):
            continue
        items.append([
            b.get("id"), b.get("status"),
            b.get("rate"), b.get("rate_kind"),
            b.get("rate_label"), b.get("quote_date"), b.get("quote_time"),
        ])
    w = doc.get("webull")
    if isinstance(w, Mapping):
        items.append([
            "webull", w.get("status"),
            w.get("price"), w.get("change"), w.get("quote_at"),
        ])
    p = doc.get("kis_probe")
    if isinstance(p, Mapping):
        # [임시 진단] kis_probe 환율 숫자·상태가 바뀌면 푸시되도록 지문에 포함(시각·오류 문구는 제외)
        items.append(["kis_probe", _kis_probe_signature(p)])
    blob = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 카카오뱅크 · 토스 최신 환율 (텔레그램 공개 채널 @toss_and_kakaobank 파싱)
# ---------------------------------------------------------------------------
_TOSS_BLOCK_SPLIT = re.compile(r'(?=<div class="tgme_widget_message[^"]*"[^>]*data-post=)')
_TOSS_POST_RE = re.compile(r'data-post="toss_and_kakaobank/(\d+)"')
_TOSS_TIME_RE = re.compile(r'<time datetime="([^"]+)"')
_TOSS_TEXT_RE = re.compile(r'class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>')
_TOSS_TOSS_RE = re.compile(r'토스[ \t]*([0-9]+(?:\.[0-9]+)?)')
_TOSS_KAKAO_RE = re.compile(r'카뱅[ \t]*([0-9]+(?:\.[0-9]+)?)')


def parse_toss_page(html_text: str) -> dict[str, Any] | None:
    """t.me/s/toss_and_kakaobank HTML 에서 가장 최근의 정상(갭 20원 미만) 글을 뽑는다."""
    if not html_text:
        return None
    blocks = _TOSS_BLOCK_SPLIT.split(html_text)
    items: list[dict[str, Any]] = []
    for block in blocks:
        pm = _TOSS_POST_RE.search(block)
        if not pm:
            continue
        tm = _TOSS_TIME_RE.search(block)
        tx = _TOSS_TEXT_RE.search(block)
        if not (tm and tx):
            continue
        text = re.sub(r"<br\s*/?>", "\n", tx.group(1))
        text = re.sub(r"<[^>]+>", "", text)
        text = html_lib.unescape(text)
        mt = _TOSS_TOSS_RE.search(text)
        mk = _TOSS_KAKAO_RE.search(text)
        if not (mt and mk):
            continue
        try:
            toss = float(mt.group(1))
            kakao = float(mk.group(1))
            raw_time = tm.group(1).strip().replace("Z", "+00:00")
            posted = dt.datetime.fromisoformat(raw_time)
        except ValueError:
            continue
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=dt.timezone.utc)
        posted = posted.astimezone(KST)
        gap = round(abs(toss - kakao), 2)
        suspect = (gap >= TOSS_SUSPECT_GAP or toss < 500 or toss > 3000
                   or kakao < 500 or kakao > 3000)
        items.append({
            "post_id": int(pm.group(1)),
            "url": f"{TOSS_CHANNEL_URL}/{pm.group(1)}",
            "posted_at": posted.isoformat(timespec="seconds"),
            "posted_epoch": int(posted.timestamp()),
            "toss": toss,
            "kakaobank": kakao,
            "gap": gap,
            "cheaper": "toss" if toss < kakao else ("kakaobank" if kakao < toss else "same"),
            "kind": "shrink" if "작아졌" in text else "gap",
            "suspect": suspect,
        })
    sane = [x for x in items if not x["suspect"]]
    if not sane:
        return None
    sane.sort(key=lambda x: x["post_id"])
    return sane[-1]


class TossKakaoMonitor:
    """t.me/s/toss_and_kakaobank 를 10~15초 간격으로만 다시 읽는다(3초 루프에서 매번 부르지 않음)."""

    def __init__(self, interval: float = DEFAULT_TOSS_INTERVAL, transport: Transport = http,
                 page_url: str = TOSS_PAGE, now_fn: Callable[[], float] = time.time):
        self.interval = max(3.0, float(interval))
        self.transport = transport
        self.page_url = page_url
        self.now_fn = now_fn
        self.latest: dict[str, Any] | None = None
        self.fetched_epoch = 0.0
        self.last_attempt = 0.0
        self.error = ""

    def _refresh(self) -> None:
        self.last_attempt = float(self.now_fn())
        r = self.transport("GET", self.page_url, headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ko-KR,ko;q=0.9",
        }, timeout=10.0)
        if r.status != 200:
            self.error = f"t.me 조회 실패(HTTP {r.status})"
            return
        parsed = parse_toss_page(r.text)
        if not parsed:
            self.error = "t.me 글 파싱 실패(토스/카뱅 숫자 없음)"
            return
        if self.latest is None or parsed["post_id"] >= self.latest.get("post_id", 0):
            self.latest = parsed
        self.fetched_epoch = float(self.now_fn())
        self.error = ""

    def get(self, force: bool = False) -> dict[str, Any] | None:
        now = float(self.now_fn())
        due = self.latest is None or (now - self.fetched_epoch) >= self.interval
        if force:
            due = True
        if due and (force or now - self.last_attempt >= min(3.0, self.interval)):
            try:
                self._refresh()
            except Exception as exc:  # noqa: BLE001
                self.error = f"{type(exc).__name__}: {exc}"[:160]
        if self.latest is None:
            return None
        return {
            "latest": dict(self.latest),
            "fetched_epoch": self.fetched_epoch,
            "stale": (now - self.fetched_epoch) > max(60.0, self.interval * 5),
            "error": self.error,
        }


def _value_alias(name: Any) -> str:
    raw = str(name or "").strip().lower()
    return VALUE_ALIASES.get(raw, raw)


def build_value_map(doc: Mapping[str, Any],
                    toss_kakao: Mapping[str, Any] | None = None) -> dict[str, float]:
    """규칙 판정에 쓰는 환율 값 모음(증권사 + 카카오뱅크 + 토스)."""
    values: dict[str, float] = {}
    for b in doc.get("brokers", []) if isinstance(doc, Mapping) else []:
        if not isinstance(b, Mapping):
            continue
        rate = b.get("rate")
        if b.get("status") == "ok" and isinstance(rate, (int, float)) and rate > 0:
            values[str(b.get("id"))] = float(rate)
    latest = (toss_kakao or {}).get("latest") if isinstance(toss_kakao, Mapping) else None
    if isinstance(latest, Mapping):
        for k in ("toss", "kakaobank"):
            v = latest.get(k)
            if isinstance(v, (int, float)) and v > 0:
                values[k] = float(v)
    return values


# ---------------------------------------------------------------------------
# 텔레그램 알림 규칙
# ---------------------------------------------------------------------------
def _to_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("원", "").strip())
    except ValueError:
        return None


def _first_num(*vals: Any) -> float | None:
    for v in vals:
        f = _to_float(v)
        if f is not None:
            return f
    return None


def _rule_items(value: Any) -> list[Any]:
    if value is None or value is False:
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [{"value": value}]
    if isinstance(value, Mapping):
        if "rules" in value and isinstance(value.get("rules"), list):
            out: list[Any] = []
            for x in value["rules"]:
                out.extend(_rule_items(x))
            return out
        return [value]
    if isinstance(value, list):
        out = []
        for x in value:
            out.extend(_rule_items(x))
        return out
    return []


def _item_enabled(item: Mapping[str, Any]) -> bool:
    v = item.get("enabled", True)
    if isinstance(v, str):
        return v.strip().lower() not in ("false", "0", "no", "off")
    return bool(v)


def _flag_true(v: Any) -> bool:
    """선택 옵션 불리언(JSON true · "true" · 1 등) 판정."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes", "on", "y")
    return bool(v)


# ---------------------------------------------------------------------------
# 규칙별 요일·시간대 필터 (KST) — telegram_rules.json 의 "schedule" / "active_windows"
#   "schedule": {"windows": [{"days": ["mon",..,"fri"], "start": "09:00", "end": "02:00"}],
#                "exclude_dates": ["2026-12-25"]}
#   · end <= start 이면 자정을 넘어 다음 날 end 시각까지 (창을 시작한 요일 기준).
#   · days 생략 시 매일, start 생략 시 00:00, end 생략 시 24:00.
#   · schedule 이 없으면 24시간 동작(기존 규칙과 동일).
# ---------------------------------------------------------------------------
_ALL_DAYS = (0, 1, 2, 3, 4, 5, 6)
_WEEKDAY_KO = ("월", "화", "수", "목", "금", "토", "일")
_WEEKDAY_NAMES: dict[str, int] = {}
for _i, (_ko, _en) in enumerate(zip(_WEEKDAY_KO, ("mon", "tue", "wed", "thu", "fri", "sat", "sun"))):
    _WEEKDAY_NAMES[_ko] = _i
    _WEEKDAY_NAMES[_ko + "요일"] = _i
    _WEEKDAY_NAMES[_en] = _i
_WEEKDAY_NAMES.update({
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
    "saturday": 5, "sunday": 6, "tues": 1, "weds": 2, "thur": 3, "thurs": 3,
})


def _weekday_num(tok: Any) -> int | None:
    if isinstance(tok, bool) or tok is None:
        return None
    if isinstance(tok, (int, float)):
        n = int(tok)
        return n if 0 <= n <= 6 else None
    s = str(tok).strip().lower()
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        return n if 0 <= n <= 6 else None
    if s in _WEEKDAY_NAMES:
        return _WEEKDAY_NAMES[s]
    if s[:3] in _WEEKDAY_NAMES:
        return _WEEKDAY_NAMES[s[:3]]
    if s[0] in _WEEKDAY_NAMES:
        return _WEEKDAY_NAMES[s[0]]
    return None


def _parse_weekdays(value: Any) -> tuple[int, ...] | None:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip().lower()
        if not s or s in ("*", "all", "daily", "everyday", "always", "매일"):
            return _ALL_DAYS
        if s in ("weekday", "weekdays", "평일", "영업일"):
            return (0, 1, 2, 3, 4)
        if s in ("weekend", "weekends", "주말"):
            return (5, 6)
        items: list[Any] = [x for x in re.split(r"[\s,;/]+", s) if x]
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        items = [value]
    days: set[int] = set()
    for x in items:
        if isinstance(x, str) and ("-" in x or "~" in x):
            a, _, b = x.replace("~", "-").partition("-")
            da, db = _weekday_num(a), _weekday_num(b)
            if da is None or db is None:
                continue
            d = da
            for _ in range(7):
                days.add(d)
                if d == db:
                    break
                d = (d + 1) % 7
            continue
        d = _weekday_num(x)
        if d is not None:
            days.add(d)
    return tuple(sorted(days))


def _parse_clock_seconds(value: Any) -> int | None:
    """"09:00" · "24:00" · 9(시) → 자정부터의 초. 잘못된 값은 None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        h = int(value)
        return h * 3600 if 0 <= h <= 24 else None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?", s)
    if m:
        h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    elif re.fullmatch(r"\d{1,2}", s):
        h, mi, se = int(s), 0, 0
    else:
        return None
    if not (0 <= mi < 60 and 0 <= se < 60):
        return None
    if h == 24 and (mi or se):
        return None
    if not (0 <= h <= 24):
        return None
    return h * 3600 + mi * 60 + se


def _parse_date_set(value: Any) -> set[str]:
    """제외 날짜(예: 공휴일) 목록을 "YYYY-MM-DD" 문자열 집합으로."""
    out: set[str] = set()
    if value is None or value is False:
        return out
    items = value if isinstance(value, (list, tuple, set)) else [value]
    for x in items:
        if not isinstance(x, str):
            continue
        s = x.strip().replace(".", "-").replace("/", "-")
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if not m:
            continue
        try:
            d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        out.add(d.isoformat())
    return out


def _normalize_window(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    days_raw = None
    for k in ("days", "weekdays", "day"):
        if k in raw:
            days_raw = raw[k]
            break
    days = _parse_weekdays(days_raw)
    if days is None:
        days = _ALL_DAYS
    if not days:
        return None
    start_raw = None
    for k in ("start", "from", "start_time", "begin"):
        if k in raw:
            start_raw = raw[k]
            break
    end_raw = None
    for k in ("end", "to", "end_time", "until"):
        if k in raw:
            end_raw = raw[k]
            break
    start = 0 if start_raw is None else _parse_clock_seconds(start_raw)
    end = 86400 if end_raw is None else _parse_clock_seconds(end_raw)
    if start is None or end is None or start >= 86400:
        return None
    return {"days": days, "start": start, "end": end}


def normalize_schedule(raw: Any) -> dict[str, Any] | None:
    """schedule / active_windows 필드를 내부 표현으로 정규화한다. 없거나 비면 None(24시간)."""
    if not raw:
        return None
    if isinstance(raw, str):
        return None  # 문자열 약어는 지원하지 않음(제한 없음으로 처리)
    exclude: set[str] = set()
    include: set[str] = set()
    windows_raw: list[Any] = []
    if isinstance(raw, Mapping):
        if raw.get("normalized"):
            return raw  # 이미 정규화된 값
        for k in ("exclude_dates", "holidays", "off_dates"):
            if k in raw:
                exclude |= _parse_date_set(raw.get(k))
        for k in ("only_dates", "include_dates"):
            if k in raw:
                include |= _parse_date_set(raw.get(k))
        w: Any = None
        for k in ("windows", "active_windows", "sessions", "ranges", "periods"):
            if k in raw:
                w = raw.get(k)
                break
        if w is None and any(k in raw for k in ("days", "weekdays", "day", "start", "from",
                                                 "start_time", "begin", "end", "to", "end_time", "until")):
            w = [raw]
        if isinstance(w, (list, tuple)):
            windows_raw = list(w)
        elif w is not None:
            windows_raw = [w]
    elif isinstance(raw, (list, tuple)):
        windows_raw = list(raw)
    else:
        return None
    windows: list[dict[str, Any]] = []
    for item in windows_raw:
        if isinstance(item, Mapping):
            for k in ("exclude_dates", "holidays", "off_dates"):
                if k in item:
                    exclude |= _parse_date_set(item.get(k))
            for k in ("only_dates", "include_dates"):
                if k in item:
                    include |= _parse_date_set(item.get(k))
        win = _normalize_window(item)
        if win:
            windows.append(win)
    if not windows:
        return None
    out: dict[str, Any] = {"normalized": True, "windows": tuple(windows), "exclude_dates": frozenset(exclude)}
    if include:
        out["only_dates"] = frozenset(include)
    return out


def schedule_is_active(schedule: Any, now_epoch: float) -> bool:
    """schedule 이 now_epoch(KST)에 활성인지. schedule 이 없으면 항상 True(24시간)."""
    if not schedule:
        return True
    norm = schedule if (isinstance(schedule, Mapping) and schedule.get("normalized")) \
        else normalize_schedule(schedule)
    if not norm:
        return True
    now = dt.datetime.fromtimestamp(float(now_epoch), KST)
    t = now.hour * 3600 + now.minute * 60 + now.second + now.microsecond / 1_000_000.0
    wd = now.weekday()
    today = now.date().isoformat()
    yday = (now.date() - dt.timedelta(days=1)).isoformat()
    excl = norm.get("exclude_dates") or frozenset()
    only = norm.get("only_dates")
    if only is not None and today not in only:
        return False
    for w in norm["windows"]:
        days, start, end = w["days"], w["start"], w["end"]
        if end <= start:  # 자정을 넘김 (start == end 이면 24시간)
            if wd in days and t >= start and today not in excl:
                return True
            if ((wd - 1) % 7) in days and t < end and yday not in excl and today not in excl:
                return True
        elif wd in days and start <= t < end and today not in excl:
            return True
    return False


def _fmt_clock(sec: int) -> str:
    if sec >= 86400:
        return "24:00"
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}"


def _days_label(days: tuple[int, ...]) -> str:
    ds = list(days)
    if ds == list(_ALL_DAYS):
        return "매일"
    runs: list[tuple[int, int]] = []
    a = prev = ds[0]
    for d in ds[1:]:
        if d == prev + 1:
            prev = d
        else:
            runs.append((a, prev))
            a = prev = d
    runs.append((a, prev))
    parts = []
    for a, b in runs:
        if a == b:
            parts.append(_WEEKDAY_KO[a])
        elif b == a + 1:
            parts.append(_WEEKDAY_KO[a] + _WEEKDAY_KO[b])
        else:
            parts.append(_WEEKDAY_KO[a] + "~" + _WEEKDAY_KO[b])
    return ",".join(parts)


def describe_schedule(schedule: Any) -> str:
    """상태 화면·요약용 시간대 설명(예: "월~금 09:00~익일 02:00")."""
    norm = schedule if (isinstance(schedule, Mapping) and schedule.get("normalized")) \
        else normalize_schedule(schedule)
    if not norm:
        return "24시간"
    parts = []
    for w in norm["windows"]:
        days = _days_label(w["days"])
        a, b = _fmt_clock(w["start"]), _fmt_clock(w["end"])
        if w["end"] <= w["start"]:
            parts.append(f"{days} {a}~익일 {b}")
        else:
            parts.append(f"{days} {a}~{b}")
    txt = " / ".join(parts)
    excl = norm.get("exclude_dates") or frozenset()
    if excl:
        txt += " (제외 " + ",".join(sorted(excl)) + ")"
    return txt


def _attach_schedule(spec: dict[str, Any], item: Mapping[str, Any]) -> dict[str, Any]:
    raw = None
    for k in ("schedule", "active_windows"):
        if k in item:
            raw = item.get(k)
            break
    sched = normalize_schedule(raw)
    if sched:
        spec["schedule"] = sched
        spec["schedule_text"] = describe_schedule(sched)
    return spec


def _attach_notify_change(spec: dict[str, Any], item: Mapping[str, Any]) -> dict[str, Any]:
    """선택 옵션 notify_on_change: 조건이 유지되는 중에도 환율이 바뀌면(쿨다운 후) 즉시 재알림."""
    if _flag_true(item.get("notify_on_change")):
        spec["notify_on_change"] = True
    return spec


def _icon_option(value: Any, default: str) -> str:
    """선택 옵션 high_icon / low_icon: 비어 있지 않은 문자열이면 그 아이콘, 아니면 기본값."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def normalize_rules(rules: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """telegram_rules.json 을 내부 규칙 목록으로 바꾼다(꺼진 규칙은 건너뜀)."""
    if not isinstance(rules, Mapping):
        return []
    if not _item_enabled(rules):
        return []
    default_cd = _first_num(rules.get("cooldown_sec"), DEFAULT_TELEGRAM_COOLDOWN) or DEFAULT_TELEGRAM_COOLDOWN
    specs: list[dict[str, Any]] = []

    for kind in ("target_below", "target_above"):
        for item in _rule_items(rules.get(kind)):
            if not isinstance(item, Mapping) or not _item_enabled(item):
                continue
            value = _first_num(item.get("value"), item.get("rate"), item.get("target"), item.get("won"))
            if value is None:
                continue
            broker = _value_alias(item.get("broker") or "any")
            rid = str(item.get("id") or f"{kind}:{broker}:{value:g}")
            cd = _first_num(item.get("cooldown_sec"), default_cd) or default_cd
            specs.append(_attach_notify_change(_attach_schedule({
                "type": kind, "id": rid, "enabled": True, "value": value, "broker": broker,
                "cooldown_sec": cd, "repeat_sec": _first_num(item.get("repeat_sec"), 0.0) or 0.0,
            }, item), item))

    for kind in ("jump_won", "broker_gap_won"):
        for item in _rule_items(rules.get(kind)):
            if not isinstance(item, Mapping) or not _item_enabled(item):
                continue
            threshold = _first_num(item.get("threshold_won"), item.get("won"), item.get("value"))
            if threshold is None or threshold <= 0:
                continue
            broker = _value_alias(item.get("broker") or "any")
            rid = str(item.get("id") or f"{kind}:{broker}:{threshold:g}")
            cd = _first_num(item.get("cooldown_sec"), default_cd) or default_cd
            spec: dict[str, Any] = {
                "type": kind, "id": rid, "enabled": True, "threshold_won": threshold,
                "broker": broker, "cooldown_sec": cd,
            }
            if kind == "jump_won":
                spec["window_sec"] = _first_num(item.get("window_sec"), 0.0) or 0.0
            else:
                brokers = item.get("brokers")
                if isinstance(brokers, list) and brokers:
                    spec["brokers"] = [_value_alias(b) for b in brokers]
            specs.append(_attach_notify_change(_attach_schedule(spec, item), item))

    for item in _rule_items(rules.get("cross_gap_rules")):
        if not isinstance(item, Mapping) or not _item_enabled(item):
            continue
        left = _value_alias(item.get("left"))
        right = _value_alias(item.get("right"))
        min_diff = _first_num(item.get("min_abs_diff_won"), item.get("min_won"),
                              item.get("won"), item.get("value"))
        if not left or not right or left == right or min_diff is None or min_diff < 0:
            continue
        rid = str(item.get("id") or f"{left}_vs_{right}_{min_diff:g}won")
        cd = _first_num(item.get("cooldown_sec"), default_cd) or default_cd
        specs.append(_attach_notify_change(_attach_schedule({
            "type": "cross_gap", "id": rid, "enabled": True, "left": left, "right": right,
            "min_abs_diff_won": min_diff, "cooldown_sec": cd,
            "repeat_sec": _first_num(item.get("repeat_sec"), 0.0) or 0.0,
            "high_icon": _icon_option(item.get("high_icon"), "🔴"),
            "low_icon": _icon_option(item.get("low_icon"), "🔵"),
        }, item), item))
    return specs


SHORT_VALUE_NAMES = {
    "meritz": "메리츠",
    "kis": "한투",
    "kiwoom": "키움",
    "hana": "하나",
    "kakaobank": "카뱅",
    "toss": "토스",
}


def _vname(key: str) -> str:
    return VALUE_NAMES.get(key, key)


def _sname(key: str) -> str:
    return SHORT_VALUE_NAMES.get(key, _vname(key))


def _won(v: float) -> str:
    return f"{v:,.2f}원"


def _kst_stamp(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, KST).strftime("%Y-%m-%d %H:%M:%S KST")


def _check_condition(spec: Mapping[str, Any], values: Mapping[str, float]
                     ) -> tuple[bool, dict[str, Any] | None]:
    kind = spec["type"]
    if kind in ("target_below", "target_above"):
        value = float(spec["value"])
        broker = str(spec.get("broker") or "any")
        below = kind == "target_below"
        if broker != "any":
            rate = values.get(broker)
            if rate is None:
                return False, None
            hit = rate <= value + 1e-9 if below else rate >= value - 1e-9
            return (hit, {"broker": broker, "rate": rate}) if hit else (False, None)
        hits = [(k, r) for k, r in values.items()
                if (r <= value + 1e-9 if below else r >= value - 1e-9)]
        if not hits:
            return False, None
        pick = min(hits, key=lambda kv: kv[1]) if below else max(hits, key=lambda kv: kv[1])
        return True, {"broker": pick[0], "rate": pick[1]}
    if kind == "broker_gap_won":
        ids = [str(x) for x in (spec.get("brokers") or BROKER_IDS)]
        pairs = [(b, values[b]) for b in ids if b in values]
        if len(pairs) < 2:
            return False, None
        hi = max(pairs, key=lambda kv: kv[1])
        lo = min(pairs, key=lambda kv: kv[1])
        gap = hi[1] - lo[1]
        if gap + 1e-9 < float(spec["threshold_won"]):
            return False, None
        return True, {"hi": hi[0], "hi_rate": hi[1], "lo": lo[0], "lo_rate": lo[1], "gap": gap}
    if kind == "cross_gap":
        left = values.get(spec["left"])
        right = values.get(spec["right"])
        if left is None or right is None:
            return False, None
        diff = left - right
        if abs(diff) + 1e-9 < float(spec["min_abs_diff_won"]):
            return False, None
        return True, {"left": spec["left"], "right": spec["right"],
                      "left_rate": left, "right_rate": right, "diff": diff}
    return False, None


def _make_event(spec: Mapping[str, Any], payload: Mapping[str, Any], now_epoch: float) -> dict[str, Any]:
    kind = spec["type"]
    stamp = _kst_stamp(now_epoch)
    if kind == "cross_gap":
        left, right = payload["left"], payload["right"]
        lr, rr, diff = payload["left_rate"], payload["right_rate"], payload["diff"]
        if diff >= 0:
            icon = _icon_option(spec.get("high_icon"), "🔴")
            hi_name, hi_rate = _sname(left), lr
            lo_name, lo_rate = _sname(right), rr
        else:
            icon = _icon_option(spec.get("low_icon"), "🔵")
            hi_name, hi_rate = _sname(right), rr
            lo_name, lo_rate = _sname(left), lr
        title = f"{icon} 갭 {abs(diff):,.2f}원 · {hi_name} {hi_rate:,.2f} · {lo_name} {lo_rate:,.2f}"
        lines = [title]
    elif kind in ("target_below", "target_above"):
        broker, rate, value = payload["broker"], payload["rate"], float(spec["value"])
        word = "이하" if kind == "target_below" else "이상"
        title = f"목표 환율 {_won(value)} {word} 도달"
        lines = [f"⚡ {title}", f"{_vname(broker)} {_won(rate)}", f"시각 {stamp}"]
    elif kind == "jump_won":
        broker = payload["broker"]
        prev, cur = payload["prev"], payload["cur"]
        delta = cur - prev
        title = f"순간 급변동 {delta:+,.2f}원 (기준 ±{spec['threshold_won']:g}원)"
        lines = [
            f"⚡ {title}",
            f"{_vname(broker)} {_won(prev)} → {_won(cur)}",
            f"변동 {delta:+,.2f}원",
            f"시각 {stamp}",
        ]
    else:  # broker_gap_won
        title = f"증권사 간 환율 차이 {payload['gap']:,.2f}원 (기준 {spec['threshold_won']:g}원)"
        lines = [
            f"⚡ {title}",
            f"최고 {_vname(payload['hi'])} {_won(payload['hi_rate'])}",
            f"최저 {_vname(payload['lo'])} {_won(payload['lo_rate'])}",
            f"시각 {stamp}",
        ]
    return {
        "rule_id": spec["id"], "type": kind, "title": title,
        "text": "\n".join(lines), "now": now_epoch,
    }


def _rate_snapshot(payload: Mapping[str, Any]) -> dict[str, float]:
    """조건형 규칙 payload 에서 환율 숫자(rate · left_rate · right_rate 등)만 뽑는다."""
    snap: dict[str, float] = {}
    for k, v in payload.items():
        if not isinstance(k, str):
            continue
        if k == "rate" or k.endswith("_rate"):
            num = _to_float(v)
            if num is not None:
                snap[k] = num
    return snap


def _rates_changed(prev: Any, cur: Mapping[str, float]) -> bool:
    """직전에 알린 환율 숫자(last_values)와 현재 값이 다른지."""
    if not isinstance(prev, Mapping) or not prev or not cur:
        return False
    if set(prev.keys()) != set(cur.keys()):
        return True
    for k, v in cur.items():
        p = _to_float(prev.get(k))
        if p is None or abs(p - v) > 1e-9:
            return True
    return False


def rule_rate_signature(payload: Mapping[str, Any]) -> dict[str, float]:
    """규칙 payload 의 관여 환율을 소수점 둘째 자리로 반올림한 시그니처(acked 비교용)."""
    out: dict[str, float] = {}
    for k, v in _rate_snapshot(payload).items():
        out[k] = round(float(v), 2)
    return out


def signature_changed(acked: Any, current: Mapping[str, float]) -> bool:
    """답장(확인) 때의 acked 시그니처와 현재 관여 환율이 달라졌는지.

    허용 오차 없음 — 어느 쪽이든 0.01원이라도 바뀌면 True(즉시 재알림).
    """
    if not isinstance(acked, Mapping) or not acked or not current:
        return True
    if set(acked.keys()) != set(current.keys()):
        return True
    for k, v in current.items():
        a = _to_float(acked.get(k))
        if a is None or round(a, 2) != round(float(v), 2):
            return True
    return False


def ack_active_rules(rules: Mapping[str, Any] | None, values: Mapping[str, float],
                     rule_state: dict[str, dict[str, Any]]) -> list[str]:
    """텔레그램 답장(확인) 시: 현재 활성(active) 이거나 마지막 알림이 간 조건형 규칙의
    현재 환율 시그니처를 acked 로 기록한다. 환율이 0.01원이라도 바뀌면 evaluate_rules 가
    acked 를 해제하고 즉시 다시 알린다."""
    acked: list[str] = []
    if not isinstance(rule_state, dict) or not values:
        return acked
    for spec in normalize_rules(rules):
        if spec["type"] == "jump_won":
            continue                    # 순간 급변동은 1회성이라 반복 알림이 없다
        rid = spec["id"]
        st = rule_state.get(rid)
        if not isinstance(st, dict):
            continue
        if not (st.get("active") or _to_float(st.get("last_sent"))):
            continue
        cond, payload = _check_condition(spec, values)
        if not cond or payload is None:
            continue
        sig = rule_rate_signature(payload)
        if not sig:
            continue
        nst = dict(st)
        nst["acked"] = sig
        rule_state[rid] = nst
        acked.append(rid)
    return acked


def evaluate_rules(rules: Mapping[str, Any] | None, values: Mapping[str, float],
                   prev_rates: Mapping[str, float] | None,
                   rule_state: dict[str, dict[str, Any]], now_epoch: float) -> list[dict[str, Any]]:
    """규칙을 평가해 새로 알림을 보낼 이벤트 목록을 돌려준다.

    조건형 규칙(target_below/above, broker_gap_won, cross_gap)은 조건이 참이 되는 순간
    한 번 알리고, 계속 참이면 반복하지 않는다(조건이 꺼졌다 다시 켜지고 쿨다운이 지나면 다시 알림).
    "notify_on_change": true 옵션이 붙은 조건형 규칙은 조건이 유지되는 동안에도
      · 환율 숫자(last_values: left_rate · right_rate · rate 등)가 바뀌면 쿨다운 경과 후 즉시 다시 알리고,
      · 바뀐 것이 없으면 repeat_sec(예: 28800초 = 8시간) 경과 시 다시 알린다.
    텔레그램 답장(확인)으로 rule_state[rid]["acked"] 에 현재 환율 시그니처가 저장된 규칙은,
      관여 환율(left_rate · right_rate · rate 등)이 소수점 둘째 자리까지 그대로인 동안
      repeat_sec 반복 알림을 보내지 않는다. 환율이 0.01원이라도 바뀌면 acked 를 해제하고
      즉시 1회 다시 알린 뒤 새 기준으로 반복을 재개한다.
    jump_won 은 직전 값 대비 순간 변동 이벤트라 변동이 생긴 순간 쿨다운 안에서만 한 번 알린다.
    """
    events: list[dict[str, Any]] = []
    specs = normalize_rules(rules)
    if not isinstance(rules, Mapping) or rules.get("enabled") is False:
        return events
    prev_rates = prev_rates or {}
    for spec in specs:
        rid = spec["id"]
        cd = float(spec.get("cooldown_sec") or 0.0)
        kind = spec["type"]
        sched = spec.get("schedule")
        if sched is not None and not schedule_is_active(sched, now_epoch):
            # 시간대 밖: 알림을 보내지 않는다. 조건형 규칙은 '꺼짐'으로 되돌려
            # 다음 시간대가 열렸을 때 조건이 참이면 다시 알린다.
            if kind != "jump_won":
                st = rule_state.get(rid)
                if isinstance(st, dict) and (st.get("active") or st.get("acked")):
                    st = dict(st)
                    st["active"] = False
                    st.pop("acked", None)
                    rule_state[rid] = st
            continue
        if kind == "jump_won":
            broker = str(spec.get("broker") or "any")
            targets = [broker] if broker != "any" else list(BROKER_IDS)
            for b in targets:
                cur = values.get(b)
                prev = _to_float(prev_rates.get(b))
                if cur is None or prev is None or abs(cur - prev) < 1e-9:
                    continue
                delta = cur - prev
                if abs(delta) + 1e-9 < float(spec["threshold_won"]):
                    continue
                key = f"{rid}:{b}"
                st = rule_state.get(key) or {"active": False, "last_sent": 0.0}
                last_sent = float(st.get("last_sent") or 0.0)
                if last_sent and (now_epoch - last_sent) < cd:
                    continue
                ev = _make_event(spec, {"broker": b, "prev": prev, "cur": cur}, now_epoch)
                ev["state_key"] = key
                ev["prev_state"] = copy.deepcopy(st)
                events.append(ev)
                rule_state[key] = {"active": True, "last_sent": now_epoch}
            continue

        cond, payload = _check_condition(spec, values)
        st = rule_state.get(rid) or {"active": False, "last_sent": 0.0}
        if not cond or payload is None:
            if st.get("active") or st.get("acked"):
                st = dict(st)
                st["active"] = False
                st.pop("acked", None)          # 조건이 꺼지면 확인(acked)도 해제
                rule_state[rid] = st
            continue
        last_sent = float(st.get("last_sent") or 0.0)
        notify_change = bool(spec.get("notify_on_change"))
        snap = _rate_snapshot(payload) if notify_change else {}
        if st.get("active"):
            acked = st.get("acked")
            if isinstance(acked, Mapping) and acked:
                # 텔레그램 답장(확인) 이후: 관여 환율이 0.01원이라도 바뀌어야 다시 알린다.
                # 그대로면 repeat_sec 반복 알림을 보내지 않는다.
                if not signature_changed(acked, rule_rate_signature(payload)):
                    continue
                # 환율이 조금이라도 변동 → acked 해제 후 즉시 1회 재알림(새 기준으로 반복 재개)
                ev = _make_event(spec, payload, now_epoch)
                ev["state_key"] = rid
                ev["prev_state"] = copy.deepcopy(st)
                ev["acked_released"] = True
                events.append(ev)
                new_st: dict[str, Any] = {"active": True, "last_sent": now_epoch}
                if notify_change and snap:
                    new_st["last_values"] = snap
                rule_state[rid] = new_st
                continue
            repeat = float(spec.get("repeat_sec") or 0.0)
            changed = notify_change and _rates_changed(st.get("last_values"), snap)
            due_change = changed and (now_epoch - last_sent) >= cd
            due_repeat = bool(repeat) and not changed and (now_epoch - last_sent) >= repeat
            if due_change or due_repeat:
                ev = _make_event(spec, payload, now_epoch)
                ev["state_key"] = rid
                ev["prev_state"] = copy.deepcopy(st)
                events.append(ev)
                new_st: dict[str, Any] = {"active": True, "last_sent": now_epoch}
                if notify_change and snap:
                    new_st["last_values"] = snap
                rule_state[rid] = new_st
            continue
        if last_sent and (now_epoch - last_sent) < cd:
            # 같은 조건이 쿨다운 안에 다시 켜짐 → 같은 이벤트로 보고 중복 알림하지 않는다
            st = dict(st)
            st["active"] = True
            rule_state[rid] = st
            continue
        ev = _make_event(spec, payload, now_epoch)
        ev["state_key"] = rid
        ev["prev_state"] = copy.deepcopy(st)
        events.append(ev)
        new_st = {"active": True, "last_sent": now_epoch}
        if notify_change and snap:
            new_st["last_values"] = snap
        rule_state[rid] = new_st
    # kakaobank_alert: 카뱅 USD/KRW 환율이 직전 기준가 대비 min_diff_won 이상 바뀔 때마다 지속 알림
    ka = rules.get("kakaobank_alert") if isinstance(rules, Mapping) else None
    if isinstance(ka, Mapping) and _item_enabled(ka):
        kakao_val = values.get("kakaobank")
        if isinstance(kakao_val, (int, float)) and not isinstance(kakao_val, bool):
            if schedule_is_active(ka.get("schedule"), now_epoch):
                rid = "kakaobank_alert"
                min_diff = max(0.01, float(_first_num(ka.get("min_diff_won"), 0.01) or 0.01))
                cd = max(0.0, float(_first_num(ka.get("cooldown_sec"), 10.0) or 10.0))
                st = rule_state.get(rid) or {}
                last_price = st.get("last_price")
                last_sent = float(st.get("last_sent") or 0.0)
                if not isinstance(last_price, (int, float)):
                    # 최초 기동 시 기준가만 저장 (스팸 방지)
                    rule_state[rid] = {"last_price": float(kakao_val), "last_sent": 0.0}
                else:
                    diff = float(kakao_val) - float(last_price)
                    if abs(diff) + 1e-9 >= min_diff and (now_epoch - last_sent) >= cd:
                        icon = "🔴" if diff > 0 else "🔵"
                        arrow = "상승" if diff > 0 else "하락"
                        toss_val = values.get("toss")
                        stamp = dt.datetime.fromtimestamp(now_epoch, KST).strftime("%H:%M:%S")
                        text = (
                            f"{icon} [카뱅 환율 {arrow}!] {float(last_price):,.2f}원 → {float(kakao_val):,.2f}원 "
                            f"({diff:+.2f}원) · {stamp}"
                        )
                        if isinstance(toss_val, (int, float)) and not isinstance(toss_val, bool):
                            gap = float(toss_val) - float(kakao_val)
                            text += f"\n토스 {float(toss_val):,.2f}원 (갭 {gap:+.2f}원)"
                        ev = {
                            "rule_id": rid,
                            "type": "kakaobank_alert",
                            "title": f"카뱅 환율 {arrow} {float(last_price):,.2f}→{float(kakao_val):,.2f} ({diff:+.2f}원)",
                            "text": text,
                            "at": now_epoch,
                            "state_key": rid,
                            "prev_state": copy.deepcopy(st),
                        }
                        events.append(ev)
                        rule_state[rid] = {"last_price": float(kakao_val), "last_sent": now_epoch}
    return events


def rollback_event_state(rule_state: dict[str, dict[str, Any]], ev: Mapping[str, Any]) -> None:
    """텔레그램 전송 실패 시 규칙 상태를 되돌려 다음 회차에 다시 시도하게 한다."""
    key = ev.get("state_key")
    prev = ev.get("prev_state")
    if key and isinstance(prev, Mapping):
        rule_state[str(key)] = copy.deepcopy(dict(prev))


# ---------------------------------------------------------------------------
# 텔레그램 전송
# ---------------------------------------------------------------------------
def telegram_chat_id(cfg: Mapping[str, str]) -> str:
    return (cfg.get("TELEGRAM_CHAT_ID") or "").strip() or DEFAULT_TELEGRAM_CHAT_ID


def send_telegram(text: str, token: str, chat_id: str = DEFAULT_TELEGRAM_CHAT_ID,
                  transport: Transport = http, timeout: float = 10.0) -> tuple[bool, str]:
    """텔레그램 Bot API sendMessage. 토큰은 어떤 메시지·로그에도 남기지 않는다."""
    token = (token or "").strip()
    chat_id = (chat_id or "").strip() or DEFAULT_TELEGRAM_CHAT_ID
    if not token:
        return False, "TELEGRAM_BOT_TOKEN 없음(.env)"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    r = transport("POST", url, json_body={
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }, timeout=timeout)
    data = r.json_or_none()
    if r.status == 200 and (not isinstance(data, dict) or data.get("ok") is not False):
        return True, ""
    desc = ""
    if isinstance(data, dict):
        desc = str(data.get("description") or "")
    if not desc:
        desc = r.text[:120] if r.status else "네트워크 오류"
    return False, f"HTTP {r.status} {desc}".strip()


# ---------------------------------------------------------------------------
# 텔레그램 답장(확인) 수신 — getUpdates 짧은 폴링 · 답장 시 반복 알림 중지
# ---------------------------------------------------------------------------
def get_telegram_updates(token: str, offset: int = 0, transport: Transport = http,
                         timeout: float = 10.0) -> dict[str, Any]:
    """텔레그램 Bot API getUpdates (timeout=0 짧은 폴링).

    offset 이 0 이면 offset=-1 로 보내 최신 업데이트 1건만 받는다 → 처음 켤 때 예전 미처리
    메시지가 한꺼번에 처리되지 않는다. 돌려주는 값: updates · error · status · retry_after.
    """
    token = (token or "").strip()
    out: dict[str, Any] = {"updates": [], "error": "", "status": 0, "retry_after": 0.0}
    if not token:
        out["error"] = "TELEGRAM_BOT_TOKEN 없음"
        return out
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    params: dict[str, Any] = {
        "timeout": 0, "limit": 20, "allowed_updates": json.dumps(["message"]),
        "offset": int(offset) if offset else -1,
    }
    try:
        r = transport("GET", url, params=params, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 답장 확인 실패가 환율 감시를 막지 않는다
        out["error"] = f"{type(exc).__name__}: {exc}"[:160]
        return out
    out["status"] = int(r.status or 0)
    data = r.json_or_none()
    if r.status == 200 and isinstance(data, dict) and data.get("ok") is not False:
        result = data.get("result")
        out["updates"] = result if isinstance(result, list) else []
        return out
    desc = ""
    if isinstance(data, dict):
        desc = str(data.get("description") or "")
        params_obj = data.get("parameters")
        if isinstance(params_obj, Mapping):
            ra = _to_float(params_obj.get("retry_after"))
            if ra is not None:
                out["retry_after"] = ra
    if not desc:
        desc = (r.text or "")[:120] if r.status else "네트워크 오류"
    out["error"] = f"HTTP {r.status} {desc}".strip()
    return out


def poll_telegram_acks(runtime: "FxRuntime", cfg: Mapping[str, str], values: Mapping[str, float],
                       token: str, chat_id: str, now_epoch: float,
                       log_path: Path | None = None) -> dict[str, Any]:
    """--loop 한 회차에서 텔레그램 답장을 확인한다.

    · TELEGRAM_CHAT_ID 와 같은 방에서 온 새 메시지는 종류를 가리지 않고 확인(ack)으로 본다.
      (/start · /help 만 안내 답장만 하고 ack 하지 않는다)
    · ack 을 받으면 현재 활성/마지막 알림 규칙들의 현재 환율 시그니처를 rule_state.acked 로
      저장하고, 확인 답장을 1회 보낸다. 환율이 0.01원이라도 바뀌면 evaluate_rules 가 즉시 재알림.
    · update_id + 1 을 state.tg_offset 에 저장해 같은 메시지를 다시 처리하지 않는다.
    · 409/429/네트워크 오류는 백오프만 걸고 예외를 밖으로 내보내지 않는다.
    """
    out: dict[str, Any] = {"polled": False, "messages": 0, "acked": [], "replied": 0, "error": ""}
    if not token:
        return out
    if not getattr(runtime, "tg_poll_enabled", True):
        return out
    poll_interval = float(getattr(runtime, "tg_poll_interval", DEFAULT_TG_POLL_INTERVAL)
                          or DEFAULT_TG_POLL_INTERVAL)
    if runtime.tg_last_poll and (now_epoch - runtime.tg_last_poll) < poll_interval:
        return out
    if now_epoch < runtime.tg_poll_backoff_until:
        return out
    runtime.tg_last_poll = now_epoch
    out["polled"] = True
    state = runtime.state
    if not state.get("tg_start_epoch"):
        state["tg_start_epoch"] = now_epoch
    start_epoch = float(state.get("tg_start_epoch") or 0.0)
    try:
        offset = int(state.get("tg_offset") or 0)
    except (TypeError, ValueError):
        offset = 0
    res = get_telegram_updates(token, offset, transport=runtime.http)
    if res["error"]:
        out["error"] = str(res["error"])
        status = int(res.get("status") or 0)
        if status == 429:
            backoff = float(res.get("retry_after") or 0.0) or 5.0
        elif status == 409:
            backoff = 30.0
        elif status == 0:
            backoff = 5.0
        else:
            backoff = 30.0
        runtime.tg_poll_backoff_until = now_epoch + backoff
        err = out["error"]
        if err != runtime.tg_poll_error_log and now_epoch - runtime.tg_poll_error_at >= 300.0:
            runtime.tg_poll_error_log = err
            runtime.tg_poll_error_at = now_epoch
            log_line(f"! 텔레그램 답장 확인 실패: {err[:140]} ({backoff:.0f}초 후 재시도) — 환율 감시는 계속",
                     log_path)
        return out
    runtime.tg_poll_error_log = ""
    updates = res["updates"]
    max_id: int | None = None
    ack_messages = 0
    need_help = False
    rule_state = state.setdefault("rule_state", {})
    if not isinstance(rule_state, dict):
        rule_state = state["rule_state"] = {}
    for upd in updates:
        if not isinstance(upd, Mapping):
            continue
        uid = upd.get("update_id")
        if isinstance(uid, int) and not isinstance(uid, bool):
            max_id = uid if max_id is None else max(max_id, uid)
        msg = upd.get("message")
        if not isinstance(msg, Mapping):
            continue
        chat = msg.get("chat") if isinstance(msg.get("chat"), Mapping) else {}
        if str(chat.get("id") or "") != str(chat_id):
            continue                    # 다른 사람/방 메시지는 무시
        try:
            msg_date = float(msg.get("date") or 0)
        except (TypeError, ValueError):
            msg_date = 0.0
        if msg_date and msg_date < start_epoch:
            continue                    # 루프 시작 전에 쌓여 있던 예전 메시지 무시
        text = str(msg.get("text") or msg.get("caption") or "").strip()
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if cmd in ("/start", "/help"):
            need_help = True
            continue
        # 어떤 메시지든(텍스트·스티커·/stop 등) 확인(ack)으로 처리
        ack_messages += 1
        acked = ack_active_rules(runtime.rules_manager.rules, values, rule_state)
        out["acked"] = sorted(set(out["acked"]) | set(acked))
    if max_id is not None:
        state["tg_offset"] = max_id + 1
    out["messages"] = ack_messages + (1 if need_help else 0)
    if ack_messages:
        reply = TG_ACK_REPLY_TEXT if out["acked"] else TG_ACK_NONE_REPLY_TEXT
        ok, msg = send_telegram(reply, token, chat_id, transport=runtime.http)
        if ok:
            out["replied"] += 1
            log_line(f"텔레그램 답장 수신 — 반복 알림 중지({', '.join(out['acked']) or '활성 규칙 없음'})", log_path)
        else:
            log_line(f"! 텔레그램 확인 답장 전송 실패: {msg[:120]}", log_path)
    if need_help:
        ok, msg = send_telegram(TG_HELP_REPLY_TEXT, token, chat_id, transport=runtime.http)
        if ok:
            out["replied"] += 1
        else:
            log_line(f"! 텔레그램 도움말 답장 실패: {msg[:120]}", log_path)
    return out


# ---------------------------------------------------------------------------
# 원격 알림 규칙 (broker-data/data/telegram_rules.json · ETag/If-None-Match)
# ---------------------------------------------------------------------------
class RulesManager:
    """텔레그램 규칙을 GitHub broker-data 브랜치에서 30초마다 받아온다.

    우선순위: 원격(broker-data/data/telegram_rules.json) → 마지막 원격 캐시
              → 로컬 telegram_rules.json → 내장 DEFAULT_RULES.
    로컬 telegram_rules.json 에 "prefer_local": true 를 넣으면 원격 동기화를 끄고 로컬을 쓴다.
    """

    def __init__(self, transport: Transport = http, api: str = GITHUB_API, repo: str = FX_REPO,
                 branch: str = FX_BRANCH, path: str = RULES_PATH,
                 local_file: Path | None = LOCAL_RULES_FILE,
                 cache_file: Path | None = RULES_CACHE_FILE,
                 sync_interval: float = DEFAULT_RULES_SYNC_INTERVAL,
                 use_remote: bool = True,
                 now_fn: Callable[[], float] = time.time):
        self.transport = transport
        self.api = api.rstrip("/")
        self.repo = repo
        self.branch = branch
        self.path = path
        self.local_file = Path(local_file) if local_file else None
        self.cache_file = Path(cache_file) if cache_file else None
        self.sync_interval = max(5.0, float(sync_interval))
        self.use_remote = bool(use_remote)
        self.now_fn = now_fn
        self.rules: dict[str, Any] = copy.deepcopy(DEFAULT_RULES)
        self.source = "default"
        self.updated_at = str(DEFAULT_RULES.get("updated_at") or "")
        self.etag = ""
        self.last_attempt = 0.0
        self.last_ok = 0.0
        self.error = ""
        self.raw_text = ""
        self._load_fallback()

    def _apply_text(self, text: str, source: str) -> bool:
        try:
            data = json.loads(text)
        except ValueError:
            return False
        if not isinstance(data, dict):
            return False
        self.rules = data
        self.raw_text = text
        self.source = source
        self.updated_at = str(data.get("updated_at") or "")
        return True

    def _load_fallback(self) -> None:
        if self.local_file and self.local_file.exists():
            try:
                text = self.local_file.read_text(encoding="utf-8-sig")
                if self._apply_text(text, "local"):
                    try:
                        data = json.loads(text)
                        if isinstance(data, dict) and data.get("prefer_local") is True:
                            self.use_remote = False
                    except ValueError:
                        pass
            except OSError:
                pass
        if self.cache_file and self.cache_file.exists():
            try:
                text = self.cache_file.read_text(encoding="utf-8-sig")
                cached = json.loads(text)
                # 로컬 prefer_local 이 아니면 마지막 원격 캐시가 우선(재시작 직후 원격 확인 전까지)
                if self.use_remote and isinstance(cached, dict):
                    if self._apply_text(text, "remote"):
                        self.last_ok = 0.0
            except (OSError, ValueError):
                pass

    def summary(self) -> str:
        specs = normalize_rules(self.rules)
        parts = [f"{s['id']}({s['schedule_text']})" if s.get("schedule_text") else s["id"]
                 for s in specs]
        ids = ", ".join(parts) or "없음"
        when = f" · updated_at {self.updated_at}" if self.updated_at else ""
        return f"출처 {self.source}{when} · 켜진 규칙 {len(specs)}개 [{ids}]"

    def sync(self, token: str = "", force: bool = False) -> bool:
        """원격 규칙을 확인한다. 내용이 바뀌었으면 True."""
        if not self.use_remote:
            return False
        now = float(self.now_fn())
        if not force and (now - self.last_attempt) < self.sync_interval:
            return False
        self.last_attempt = now
        token = (token or "").strip()
        headers: dict[str, str] = {}
        params: dict[str, Any] | None = None
        if token:
            url = f"{self.api}/repos/{self.repo}/contents/{self.path}"
            params = {"ref": self.branch}
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github.raw",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": USER_AGENT,
            }
        else:
            url = f"{RAW_BASE}/{self.path}"
            headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if self.etag:
            headers["If-None-Match"] = self.etag
        try:
            r = self.transport("GET", url, headers=headers, params=params, timeout=10.0)
        except Exception as exc:  # noqa: BLE001
            self.error = f"원격 규칙 조회 오류: {type(exc).__name__}"
            return False
        if r.status == 304:
            self.last_ok = now
            self.error = ""
            if self.source == "cache":
                self.source = "remote"
            return False
        if r.status == 200:
            text = r.text or ""
            prev_text = self.raw_text
            try:
                parsed = json.loads(text)
            except ValueError:
                self.error = "원격 규칙 JSON 해석 실패"
                return False
            if not isinstance(parsed, dict):
                self.error = "원격 규칙이 JSON 객체가 아님"
                return False
            etag = r.headers.get("etag") or ""
            self.etag = etag or self.etag
            if not self._apply_text(text, "remote"):
                return False
            self.last_ok = now
            self.error = ""
            if self.cache_file:
                try:
                    self.cache_file.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_file.write_text(text, encoding="utf-8")
                except OSError:
                    pass
            return text != prev_text
        if r.status == 404:
            self.error = "원격 규칙 파일 없음(404)"
        else:
            self.error = f"원격 규칙 조회 실패(HTTP {r.status})"
        return False


# ---------------------------------------------------------------------------
# 자동 업데이트 (broker-data/fx-broker-rates/fx_broker_rates.py · ETag/If-None-Match)
# ---------------------------------------------------------------------------
def file_sha256(path) -> str:
    """파일 바이트의 sha256(없거나 읽을 수 없으면 빈 문자열)."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def validate_update_source(text: str) -> tuple[bool, str]:
    """원격에서 받은 파이썬 소스가 문법 오류·불완전 다운로드 없이 온전한지 검증한다."""
    if not text or len(text.encode("utf-8")) < 200:
        return False, "내용이 비어 있거나 너무 짧음(불완전 다운로드)"
    for marker in UPDATE_REQUIRED_MARKERS:
        if marker not in text:
            return False, f"필수 표식 없음: {marker}"
    try:
        ast.parse(text, filename=UPDATE_PATH)
    except SyntaxError as exc:
        return False, f"문법 오류(SyntaxError) line {exc.lineno}: {exc.msg}"
    except ValueError as exc:
        return False, f"소스 해석 오류: {exc}"[:160]
    tmp_path: Path | None = None
    pyc_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", suffix=".py", prefix="fx_validate_", delete=False) as fh:
            fh.write(text.encode("utf-8"))
            tmp_path = Path(fh.name)
        pyc_path = tmp_path.with_name(tmp_path.name + "c")
        py_compile.compile(str(tmp_path), cfile=str(pyc_path), doraise=True)
    except py_compile.PyCompileError as exc:
        lines = [ln for ln in str(exc).splitlines() if ln.strip()]
        return False, f"py_compile 실패: {(lines[-1] if lines else 'compile error')[:140]}"
    except (OSError, SyntaxError, UnicodeError, ValueError) as exc:
        return False, f"py_compile 오류: {type(exc).__name__}: {exc}"[:160]
    finally:
        for p in (tmp_path, pyc_path):
            if p is not None:
                try:
                    p.unlink()
                except OSError:
                    pass
    return True, ""


class SelfUpdater:
    """--loop 실행 중 원격 fx_broker_rates.py 변경을 30초마다 ETag 로 확인해 스스로 교체한다.

    - 변경 없음(HTTP 304) → 아무 일도 하지 않는다(If-None-Match 로 부하 0).
    - HTTP 200 → ast.parse + py_compile 검증 → 현재 파일과 해시 비교 →
      다르면 같은 폴더 임시 파일에 쓰고 os.replace 로 원자적 교체(True 반환 → 루프가 재시작).
    - 문법 오류·불완전 다운로드·네트워크 오류면 기존 파일을 그대로 두고 error 만 남긴다.
    - .env·상태 파일·토큰 캐시는 건드리지 않는다.
    """

    def __init__(self, transport: Transport = http, api: str = GITHUB_API, repo: str = FX_REPO,
                 branch: str = FX_BRANCH, path: str = UPDATE_PATH,
                 local_file: Path | str | None = None,
                 interval: float = DEFAULT_UPDATE_INTERVAL,
                 use_remote: bool = True,
                 now_fn: Callable[[], float] = time.time):
        self.transport = transport
        self.api = api.rstrip("/")
        self.repo = repo
        self.branch = branch
        self.path = path
        self.local_file = Path(local_file) if local_file else Path(__file__).resolve()
        self.interval = max(5.0, float(interval or DEFAULT_UPDATE_INTERVAL))
        self.use_remote = bool(use_remote)
        self.now_fn = now_fn
        self.etag = ""
        self.last_attempt = 0.0
        self.last_ok = 0.0
        self.last_changed = 0.0
        self.last_status = 0
        self.error = ""
        self.updated_sha = ""          # 마지막으로 교체 설치한 파일의 sha256
        self.remote_sha = ""           # 마지막으로 받은 원격 파일의 sha256
        self.rejected_sha = ""         # 문법 검증에서 거부한 원격 파일의 sha256
        self.token_disabled = False     # Contents API 토큰이 401/403 이면 이번 실행은 raw URL 로 우회

    def _request(self, token: str) -> Resp:
        headers: dict[str, str] = {"User-Agent": USER_AGENT}
        params: dict[str, Any] | None = None
        if token:
            url = f"{self.api}/repos/{self.repo}/contents/{self.path}"
            params = {"ref": self.branch}
            headers.update({
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github.raw",
                "X-GitHub-Api-Version": "2022-11-28",
            })
        else:
            url = f"{RAW_BASE}/{self.path}"
            headers["Accept"] = "text/plain"
        if self.etag:
            headers["If-None-Match"] = self.etag
        return self.transport("GET", url, headers=headers, params=params, timeout=10.0)

    def sync(self, token: str = "", force: bool = False) -> bool:
        """원격 코드를 확인한다. 새 코드로 교체했으면 True(재시작 필요)."""
        if not self.use_remote:
            return False
        now = float(self.now_fn())
        if not force and (now - self.last_attempt) < self.interval:
            return False
        self.last_attempt = now
        token = (token or "").strip()
        if self.token_disabled:
            token = ""
        try:
            r = self._request(token)
            if token and r.status in (401, 403):
                # GH_PAT 이 Contents 읽기에 못 쓰는 토큰이면 토큰 없이 공개 raw URL 로 우회
                self.token_disabled = True
                self.etag = ""
                token = ""
                r = self._request(token)
        except Exception as exc:  # noqa: BLE001
            self.error = f"원격 코드 조회 오류: {type(exc).__name__}: {exc}"[:160]
            self.last_status = 0
            return False
        self.last_status = int(r.status or 0)
        if r.status == 304:
            self.last_ok = now
            self.error = ""
            return False
        if r.status != 200:
            self.error = (f"원격 코드 없음(404): {self.path}" if r.status == 404
                          else f"원격 코드 조회 실패(HTTP {r.status})")
            return False
        text = r.text or ""
        etag = r.headers.get("etag") or ""
        if etag:
            self.etag = etag
        self.last_ok = now
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.remote_sha = sha
        local_sha = file_sha256(self.local_file)
        if local_sha and sha == local_sha:
            self.error = ""
            return False                                   # 이미 같은 코드 — 교체·재시작 없음
        ok, reason = validate_update_source(text)
        if not ok:
            self.error = f"새 코드 검증 실패 — {reason} (기존 코드 유지)"
            self.rejected_sha = sha
            return False
        try:
            self._install(text, local_sha)
        except OSError as exc:
            self.error = f"새 코드 교체 실패: {type(exc).__name__}: {exc}"[:160]
            return False
        self.updated_sha = sha
        self.last_changed = now
        self.error = ""
        return True

    def _install(self, text: str, local_sha: str) -> None:
        """같은 폴더의 임시 파일에 쓰고 다시 컴파일해 확인한 뒤 os.replace 로 교체한다."""
        data = text.encode("utf-8")
        parent = self.local_file.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=self.local_file.name + ".", suffix=".new",
                                        dir=str(parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            pyc_path = Path(tmp_name + "c")
            try:
                py_compile.compile(str(tmp_path), cfile=str(pyc_path), doraise=True)
            except py_compile.PyCompileError as exc:
                raise OSError(f"임시 파일 컴파일 실패: {exc}") from exc
            finally:
                try:
                    pyc_path.unlink()
                except OSError:
                    pass
            if local_sha and self.local_file.exists():
                try:
                    self.local_file.with_name(self.local_file.name + ".bak").write_bytes(
                        self.local_file.read_bytes())
                except OSError:
                    pass
            os.replace(tmp_path, self.local_file)
        except Exception:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise


def check_self_update(runtime: "FxRuntime", cfg: Mapping[str, str], args: argparse.Namespace,
                      log_path: Path | None = DEFAULT_LOG) -> bool:
    """한 회차분 자동 업데이트를 확인한다. 새 코드로 교체됐으면 True(루프가 재시작)."""
    updater = getattr(runtime, "updater", None)
    if updater is None or bool(getattr(args, "no_auto_update", False)):
        return False
    token = (cfg.get("GH_PAT") or cfg.get("GITHUB_TOKEN") or "").strip()
    try:
        updated = updater.sync(token)
    except Exception as exc:  # noqa: BLE001 - 업데이트 실패가 본 루프를 막지 않는다
        updater.error = f"{type(exc).__name__}: {exc}"[:160]
        updated = False
    if updated:
        log_line(f"자동 업데이트: 원격 {updater.path} 변경({updater.updated_sha[:12]}) → "
                 f"문법 검증 통과 → 교체 완료 → 새 코드로 재시작합니다", log_path)
        return True
    err = updater.error
    now = float(runtime.now_fn())
    if err and err != runtime.last_update_error_log and now - runtime.last_update_error_at >= 300.0:
        runtime.last_update_error_log = err
        runtime.last_update_error_at = now
        log_line(f"! 자동 업데이트 확인: {err} → 기존 코드로 계속 동작", log_path)
    return False


def restart_process(argv: list[str] | None = None,
                    exec_fn: Callable[[str, list[str]], Any] | None = None,
                    python: str | None = None) -> None:
    """새 코드로 현재 프로세스를 다시 실행한다(os.execv — Windows 에서도 같은 창에서 재기동)."""
    py = python or sys.executable or "python"
    cmd = [py, *list(sys.argv if argv is None else argv)]
    if exec_fn is not None:
        exec_fn(py, cmd)
        return
    os.execv(py, cmd)


# ---------------------------------------------------------------------------
# GitHub 푸시 (fx-gap broker-data 브랜치 · Contents API)
# ---------------------------------------------------------------------------
class PushError(RuntimeError):
    pass


def _gh_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
        "content-type": "application/json; charset=utf-8",
    }


def _gh_error(what: str, r: Resp) -> str:
    payload = r.json_or_none() if r.text else None
    msg = payload.get("message") if isinstance(payload, dict) else ""
    extra = ""
    if r.status == 401:
        extra = " — GH_PAT 이 비었거나 만료됨"
    elif r.status == 403:
        if r.headers.get("x-ratelimit-remaining") == "0":
            extra = " — GitHub API 호출 한도 초과(잠시 뒤 재시도)"
        else:
            extra = " — GH_PAT 에 fx-gap 저장소 Contents 쓰기 권한이 필요(또는 secondary rate limit)"
    elif r.status == 404:
        extra = " — 저장소/파일/토큰 권한(fx-gap) 확인"
    elif r.status == 429:
        extra = " — GitHub 요청 과다(잠시 뒤 재시도)"
    return f"GitHub {what} 실패(HTTP {r.status}) {str(msg)[:120]}{extra}".strip()


def push_broker_rates(doc: Mapping[str, Any], token: str, transport: Transport = http,
                      api: str = GITHUB_API, repo: str = FX_REPO,
                      branch: str = FX_BRANCH, path: str = FX_PATH) -> tuple[bool, str]:
    """broker-data 브랜치에 data/broker_rates.json 을 커밋한다(main·Pages 건드리지 않음)."""
    if not token:
        return False, "GH_PAT 이 없어 푸시하지 못했습니다(.env 에 GH_PAT 필요)"
    base = api.rstrip("/")
    hdrs = _gh_headers(token)
    # 1) 브랜치 확인, 없으면 main HEAD 에서 만든다
    r = transport("GET", f"{base}/repos/{repo}/git/ref/heads/{branch}", headers=hdrs)
    if r.status == 404:
        r_main = transport("GET", f"{base}/repos/{repo}/git/ref/heads/main", headers=hdrs)
        main = r_main.json_or_none() if r_main.status == 200 else None
        if r_main.status != 200 or not isinstance(main, dict):
            return False, _gh_error("main 브랜치 조회", r_main)
        sha_main = str((main.get("object") or {}).get("sha") or "")
        r_new = transport("POST", f"{base}/repos/{repo}/git/refs", headers=hdrs,
                          json_body={"ref": f"refs/heads/{branch}", "sha": sha_main})
        if r_new.status not in (201, 422):          # 422 = 이미 생김(경합)
            return False, _gh_error("broker-data 브랜치 생성", r_new)
    elif r.status != 200:
        return False, _gh_error("브랜치 조회", r)

    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    content = base64.b64encode(text.encode("utf-8")).decode("ascii")
    stamp = dt.datetime.now(KST).strftime("%m-%d %H:%M")

    # 2) 현재 파일 sha 조회 → 없으면 새 파일, 있으면 sha 를 붙여 갱신 (409 면 sha 다시 받아 1회 재시도)
    for attempt in (0, 1):
        r_get = transport("GET", f"{base}/repos/{repo}/contents/{path}", headers=hdrs,
                          params={"ref": branch})
        sha = ""
        if r_get.status == 200:
            cur = r_get.json_or_none()
            if isinstance(cur, dict):
                sha = str(cur.get("sha") or "")
        elif r_get.status != 404:
            return False, _gh_error("파일 조회", r_get)
        body: dict[str, Any] = {"message": f"fx: broker rates · {stamp} KST", "content": content,
                                "branch": branch}
        if sha:
            body["sha"] = sha
        r_put = transport("PUT", f"{base}/repos/{repo}/contents/{path}", headers=hdrs, json_body=body)
        if r_put.status in (200, 201):
            return True, f"fx-gap {branch}/{path} 갱신 완료"
        if r_put.status == 409 and attempt == 0:
            continue
        return False, _gh_error("파일 커밋", r_put)
    return False, "GitHub 파일 커밋 재시도 실패"


# ---------------------------------------------------------------------------
# 은행 8곳 · 시장 환율 (fx-gap data 브랜치 data/rates.json · scripts/fetch_rates.py 와 같은 스키마)
# ---------------------------------------------------------------------------
_RATE_BANK_OPT_RE = re.compile(r'<option value="(USD|JPY|EUR)"(.*?)</option>', re.S)
_RATE_BANK_ATTR_RE = re.compile(r'data-(input-unit|buy-rate|sell-rate|send-rate)="([\d.]+)"')
_RATE_BANK_DATE_RE = re.compile(r'<span class="date">\s*([\d.\s:]+?)\s*기준')
_RATE_BANK_DATE_FALLBACK_RE = re.compile(r'<span class="date">([^<]+)</span>')
_RATE_BANK_STAMP_RE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})\s*(\d{2}):(\d{2})")


def parse_mibank_page(html_text: str) -> dict[str, Any]:
    """마이뱅크 은행 고시 HTML(은행 1곳) → 날짜·시각·통화별 환율.

    scripts/fetch_rates.py 의 parse_bank 와 같은 규칙: 현찰 살 때·팔 때 중간값 = 기준환율(매매기준율).
    """
    html_text = html_text or ""
    date = _RATE_BANK_DATE_RE.search(html_text) or _RATE_BANK_DATE_FALLBACK_RE.search(html_text)
    stamp = None
    date_s = time_s = None
    if date:
        m = _RATE_BANK_STAMP_RE.search(date.group(1))
        if m:
            date_s = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            time_s = f"{m.group(4)}:{m.group(5)}"
            stamp = f"{date_s}T{time_s}:00+09:00"
        else:
            date_s = date.group(1).strip()
    rates: dict[str, Any] = {}
    for m in _RATE_BANK_OPT_RE.finditer(html_text):
        code, body = m.group(1), m.group(2)
        a = dict(_RATE_BANK_ATTR_RE.findall(body))
        try:
            buy = float(a["buy-rate"])
            sell = float(a["sell-rate"])
        except (KeyError, ValueError):
            continue
        try:
            unit = int(float(a.get("input-unit", 1)))
        except (TypeError, ValueError):
            unit = 1
        rates[code] = {
            "unit": unit,
            "base": round((buy + sell) / 2, 2),
            "buy": buy,
            "sell": sell,
            "send": float(a["send-rate"]) if "send-rate" in a else None,
        }
    name = re.search(r'<strong class="bank_name">([^<]+)</strong>', html_text)
    return {
        "display_name": name.group(1).strip() if name else None,
        "date": date_s,
        "time": time_s,
        "quoted_at": stamp,
        "rates": rates,
    }


def parse_toss_page_rates(html_text: str) -> dict[str, Any]:
    """t.me/s/toss_and_kakaobank HTML → fx-gap data/rates.json 의 toss_kakao 포맷.

    scripts/fetch_rates.py 와 같은 필드(토스·카뱅 숫자, cheaper 는 "toss"/"kakao"/"same", history 최신순)를 만든다.
    알림용 parse_toss_page(키 "kakaobank")와는 따로 둔다.
    """
    items: list[dict[str, Any]] = []
    for block in _TOSS_BLOCK_SPLIT.split(html_text or ""):
        pm = _TOSS_POST_RE.search(block)
        if not pm:
            continue
        tm = _TOSS_TIME_RE.search(block)
        tx = _TOSS_TEXT_RE.search(block)
        if not (tm and tx):
            continue
        text = re.sub(r"<br\s*/?>", "\n", tx.group(1))
        text = html_lib.unescape(re.sub(r"<[^>]+>", "", text))
        mt = _TOSS_TOSS_RE.search(text)
        mk = _TOSS_KAKAO_RE.search(text)
        if not (mt and mk):
            continue
        try:
            toss = float(mt.group(1))
            kakao = float(mk.group(1))
            raw_time = tm.group(1).strip().replace("Z", "+00:00")
            posted = dt.datetime.fromisoformat(raw_time)
        except ValueError:
            continue
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=dt.timezone.utc)
        posted = posted.astimezone(KST)
        gap = round(abs(toss - kakao), 2)
        suspect = (gap >= TOSS_SUSPECT_GAP or toss < 500 or toss > 3000
                   or kakao < 500 or kakao > 3000)
        items.append({
            "post_id": int(pm.group(1)),
            "url": f"{TOSS_CHANNEL_URL}/{pm.group(1)}",
            "posted_at": posted.isoformat(timespec="seconds"),
            "toss": toss,
            "kakao": kakao,
            "gap": gap,
            "cheaper": "toss" if toss < kakao else ("kakao" if kakao < toss else "same"),
            "kind": "shrink" if "작아졌" in text else "gap",
            "suspect": suspect,
        })
    items.sort(key=lambda x: x["post_id"])
    sane = [x for x in items if not x["suspect"]]
    return {"history": list(reversed(sane))[:TOSS_HISTORY_MAX],
            "suspects_excluded": len(items) - len(sane)}


class BankRatesPublisher:
    """미니 PC에서 주기(기본 60초)마다 fx-gap data 브랜치 data/rates.json 전체를 만든다.

    - 시장 3통화(Yahoo Finance) + 은행 8곳 고시(마이뱅크) + 토스·카뱅 최신 글 → scripts/fetch_rates.py 와 같은
      schema 1 문서(generated_at · market · bank_list · toss_kakao · bank_changed … 빠짐없이).
    - 시장·은행 고시·토스/카뱅 값이 바뀌었거나 원격 파일이 오래됐으면 GitHub Contents API 로 data 브랜치에 커밋한다.
      (값이 그대로면 커밋하지 않는다. GitHub Actions 5분 크론이 밀려도 웹앱 스냅샷이 1분 안에 최신 유지)
    - 409 충돌(동시에 Actions 가 data 브랜치를 force push 한 경우)이면 sha 를 다시 읽어 1회 재시도.
    - 403/429 는 30초→60→…최대 600초 backoff. 어떤 실패도 예외를 밖으로 내보내지 않는다.
    """

    def __init__(self, transport: Transport = http, api: str = GITHUB_API, repo: str = FX_REPO,
                 branch: str = FX_RATES_BRANCH, path: str = FX_RATES_PATH,
                 interval: float = DEFAULT_BANK_RATES_INTERVAL,
                 bank_delay: float = 0.7,
                 local_out: Path | str | None = None,
                 now_fn: Callable[[], float] = time.time):
        self.transport = transport
        self.api = api.rstrip("/")
        self.repo = repo
        self.branch = branch
        self.path = path
        try:
            self.interval = max(MIN_BANK_RATES_INTERVAL,
                                float(interval if interval is not None else DEFAULT_BANK_RATES_INTERVAL))
        except (TypeError, ValueError):
            self.interval = DEFAULT_BANK_RATES_INTERVAL
        self.bank_delay = max(0.0, float(bank_delay or 0.0))
        self.local_out = Path(local_out) if local_out else None
        self.now_fn = now_fn
        self.prev_market: dict[str, Any] = {}
        self.last_fingerprint = ""
        self.last_ok_epoch = 0.0
        self.last_push_epoch = 0.0
        self.last_status = ""               # pushed | unchanged | backoff | error
        self.last_message = ""
        self.last_error = ""
        self.push_fail_count = 0
        self.backoff_until = 0.0
        self.rounds = 0
        self.pushes = 0

    # ── 수집 ────────────────────────────────────────────────────────────
    def fetch_market(self) -> dict[str, Any]:
        """Yahoo Finance chart API 3통화 → scripts/fetch_rates.py fetch_market 과 같은 필드."""
        out: dict[str, Any] = {}
        hdrs = {"User-Agent": BROWSER_UA, "Accept": "application/json"}
        for key, symbol, unit, label, code in BANK_RATE_SYMBOLS:
            url = YAHOO_CHART_URL.format(symbol=urllib.parse.quote(symbol))
            try:
                r = self.transport("GET", url, headers=hdrs, timeout=10.0)
                if r.status != 200:
                    continue
                d = json.loads(r.text)["chart"]["result"][0]
                m = d["meta"]
                price = m.get("regularMarketPrice")
                prev = m.get("previousClose") or m.get("chartPreviousClose")
                ts = m.get("regularMarketTime")
                if price is None:
                    continue
                price_u = price * unit
                prev_u = (prev * unit) if prev else None
                change = (price_u - prev_u) if prev_u else 0.0
                pct = (change / prev_u * 100) if prev_u else 0.0
                out[key] = {
                    "code": code,
                    "label": label,
                    "unit": unit,
                    "symbol": symbol,
                    "price": round(price_u, 4),
                    "prev": round(prev_u, 4) if prev_u else None,
                    "change": round(change, 4),
                    "pct": round(pct, 4),
                    "day_high": round(m["regularMarketDayHigh"] * unit, 4)
                    if m.get("regularMarketDayHigh") else None,
                    "day_low": round(m["regularMarketDayLow"] * unit, 4)
                    if m.get("regularMarketDayLow") else None,
                    "quote_epoch": ts,
                    "quote_time": dt.datetime.fromtimestamp(ts, KST).isoformat() if ts else None,
                }
            except Exception:  # noqa: BLE001 - 통화 1개 실패는 다음 통화·다음 회차로
                continue
        return out

    def fetch_banks(self) -> dict[str, dict[str, Any]]:
        """마이뱅크 8개 은행 고시 → scripts/fetch_rates.py build 의 bank_list 항목 모양."""
        banks: dict[str, dict[str, Any]] = {}
        hdrs = {"User-Agent": BROWSER_UA, "Accept-Language": "ko-KR,ko;q=0.9"}
        for i, (code, name) in enumerate(BANK_RATE_BANKS):
            if i and self.bank_delay:
                time.sleep(self.bank_delay)          # 별도 스레드라 3초 증권사 루프는 기다리지 않는다
            try:
                r = self.transport("GET", MIBANK_URL.format(code=code), headers=hdrs, timeout=15.0)
                if r.status != 200:
                    continue
                parsed = parse_mibank_page(r.text)
            except Exception:  # noqa: BLE001
                continue
            if not parsed["rates"]:
                continue
            banks[code] = {
                "code": code,
                "name": name,
                "date": parsed["date"],
                "time": parsed["time"],
                "quoted_at": parsed["quoted_at"],
                "USD": parsed["rates"].get("USD"),
                "JPY": parsed["rates"].get("JPY"),
                "EUR": parsed["rates"].get("EUR"),
            }
        return banks

    def fetch_toss_kakao(self, now_dt: dt.datetime) -> dict[str, Any] | None:
        """t.me/s/toss_and_kakaobank → rates.json 의 toss_kakao 블록(최신 1건)."""
        try:
            r = self.transport("GET", TOSS_PAGE, headers={
                "User-Agent": BROWSER_UA,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "ko-KR,ko;q=0.9",
            }, timeout=15.0)
            if r.status != 200:
                return None
            parsed = parse_toss_page_rates(r.text)
        except Exception:  # noqa: BLE001
            return None
        if not parsed["history"]:
            return None
        return {
            "source": TOSS_SOURCE_RATES,
            "channel_url": TOSS_CHANNEL_URL,
            "page_url": TOSS_PAGE,
            "fetched_at": now_dt.isoformat(timespec="seconds"),
            "fetched_epoch": int(now_dt.timestamp()),
            "latest": parsed["history"][0],
            "suspects_excluded": parsed["suspects_excluded"],
        }

    def build(self, prev_doc: Mapping[str, Any] | None,
              now_dt: dt.datetime) -> dict[str, Any] | None:
        """시장 3통화 + 은행 8곳 + 토스/카뱅 → data/rates.json 문서.

        은행·시장 일부 조회가 실패하면 직전 고시(prev_doc 또는 직전 성공값)를 그대로 유지해
        은행이 표에서 사라지지 않게 한다. 시장 USD 와 은행 고시를 모두 못 받으면 None.
        """
        prev_map = prev_doc if isinstance(prev_doc, Mapping) else {}
        market = self.fetch_market()
        prev_market = prev_map.get("market") if isinstance(prev_map.get("market"), Mapping) else {}
        for key, *_ in BANK_RATE_SYMBOLS:
            if key in market:
                continue
            fallback = self.prev_market.get(key)
            if not fallback:
                fallback = prev_market.get(key)
            if isinstance(fallback, Mapping) and fallback.get("price") is not None:
                market[key] = dict(fallback)
        for key, val in market.items():
            self.prev_market[key] = val
        if "USD" not in market:
            return None
        banks = self.fetch_banks()
        prev_by_code: dict[str, Mapping[str, Any]] = {}
        for b in prev_map.get("bank_list") or []:
            if isinstance(b, Mapping) and b.get("code"):
                prev_by_code[str(b["code"])] = b
        for code, _name in BANK_RATE_BANKS:
            if code not in banks and code in prev_by_code:
                banks[code] = dict(prev_by_code[code])
        if not banks:
            return None
        toss = self.fetch_toss_kakao(now_dt)
        if toss is None:
            prev_toss = prev_map.get("toss_kakao")
            toss = dict(prev_toss) if isinstance(prev_toss, Mapping) else None
        data: dict[str, Any] = {
            "schema": 1,
            "generated_at": now_dt.isoformat(timespec="seconds"),
            "generated_epoch": int(now_dt.timestamp()),
            "market_source": BANK_RATE_MARKET_SOURCE,
            "bank_source": BANK_RATE_BANK_SOURCE,
            "currencies": [k for k, *_ in BANK_RATE_SYMBOLS],
            "market": market,
            "bank_list": [banks[code] for code, _ in BANK_RATE_BANKS if code in banks],
            "toss_kakao": toss,
            "bank_changed": True,
        }
        if prev_map:
            try:
                old = {(b["code"], b["USD"]["base"] if isinstance(b.get("USD"), Mapping) else None)
                       for b in prev_map.get("bank_list", []) if isinstance(b, Mapping)}
                new = {(b["code"], b["USD"]["base"] if isinstance(b.get("USD"), Mapping) else None)
                       for b in data["bank_list"]}
                data["bank_changed"] = old != new
            except Exception:  # noqa: BLE001
                data["bank_changed"] = True
        return data

    @staticmethod
    def content_fingerprint(doc: Mapping[str, Any] | None) -> str:
        """generated_at·fetched_at 처럼 시각만 바뀐 부분을 뺀 내용 지문(값이 바뀌었는지 판단)."""
        if not isinstance(doc, Mapping):
            return ""
        market = doc.get("market") if isinstance(doc.get("market"), Mapping) else {}
        market_core: dict[str, Any] = {}
        for k in sorted(market):
            v = market.get(k)
            if isinstance(v, Mapping):
                market_core[k] = {kk: v.get(kk) for kk in (
                    "price", "prev", "change", "pct", "day_high", "day_low", "quote_epoch")}
        tk = doc.get("toss_kakao") if isinstance(doc.get("toss_kakao"), Mapping) else {}
        latest = tk.get("latest") if isinstance(tk.get("latest"), Mapping) else {}
        toss_core = {k: latest.get(k) for k in (
            "post_id", "toss", "kakao", "posted_at", "gap", "cheaper", "kind")}
        core = {"market": market_core, "bank_list": doc.get("bank_list"), "toss_latest": toss_core}
        blob = json.dumps(core, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ── GitHub data 브랜치 ──────────────────────────────────────────────
    def _get_remote(self, token: str,
                    transport: Transport | None = None
                    ) -> tuple[bool, str, dict[str, Any] | None, int]:
        """data 브랜치의 현재 data/rates.json → (ok, error, {sha, doc} | None, HTTP status)."""
        tr = transport or self.transport
        try:
            r = tr("GET", f"{self.api}/repos/{self.repo}/contents/{self.path}",
                   headers=_gh_headers(token), params={"ref": self.branch}, timeout=15.0)
        except Exception as exc:  # noqa: BLE001
            return False, f"원격 rates.json 조회 오류: {type(exc).__name__}: {exc}"[:160], None, 0
        if r.status == 404:
            return True, "", None, 404
        if r.status != 200:
            return False, _gh_error("rates.json 조회", r), None, r.status
        payload = r.json_or_none()
        if not isinstance(payload, dict):
            return False, "원격 rates.json 응답 형식 오류", None, r.status
        sha = str(payload.get("sha") or "")
        doc: Any = None
        content = payload.get("content")
        if isinstance(content, str) and content.strip():
            try:
                doc = json.loads(base64.b64decode(content).decode("utf-8"))
            except Exception:  # noqa: BLE001
                doc = None
        return True, "", {"sha": sha, "doc": doc if isinstance(doc, dict) else None}, 200

    def _put_remote(self, doc: Mapping[str, Any], token: str, sha: str,
                    transport: Transport | None = None) -> tuple[bool, str, int]:
        tr = transport or self.transport
        text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        content = base64.b64encode(text.encode("utf-8")).decode("ascii")
        stamp = dt.datetime.now(KST).strftime("%m-%d %H:%M")
        body: dict[str, Any] = {"message": f"rates: 미니PC {stamp} KST", "content": content,
                                "branch": self.branch}
        if sha:
            body["sha"] = sha
        try:
            r = tr("PUT", f"{self.api}/repos/{self.repo}/contents/{self.path}",
                   headers=_gh_headers(token), json_body=body, timeout=20.0)
        except Exception as exc:  # noqa: BLE001
            return False, f"rates.json 커밋 오류: {type(exc).__name__}: {exc}"[:160], 0
        if r.status in (200, 201):
            return True, f"fx-gap {self.branch}/{self.path} 갱신 완료", r.status
        return False, _gh_error("rates.json 커밋", r), r.status

    def _fail(self, msg: str, status: int, now: float) -> None:
        self.last_status = "error"
        self.last_error = msg
        self.last_message = msg
        if status in (403, 429) or any(x in msg for x in ("HTTP 403", "HTTP 429", "한도", "rate limit")):
            self.push_fail_count += 1
            backoff = min(600.0, 30.0 * (2 ** (self.push_fail_count - 1)))
            self.backoff_until = now + backoff

    def _save_local(self, doc: Mapping[str, Any]) -> None:
        if self.local_out is None:
            return
        try:
            self.local_out.parent.mkdir(parents=True, exist_ok=True)
            self.local_out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8")
        except OSError:
            pass

    def refresh_once(self, token: str) -> str:
        """1회: 원격 rates.json 읽기 → 시장 3통화·은행 8곳·토스/카뱅 수집 → 바뀌었거나 오래됐으면 data 브랜치에 커밋."""
        now = float(self.now_fn())
        self.rounds += 1
        if now < self.backoff_until:
            self.last_status = "backoff"
            self.last_message = f"GitHub 백오프 {self.backoff_until - now:.0f}초 남음"
            return self.last_status
        token = (token or "").strip()
        if not token:
            self.last_status = "error"
            self.last_error = "GH_PAT 이 없어 data/rates.json 을 올리지 못했습니다(.env 에 GH_PAT 필요)"
            self.last_message = self.last_error
            return self.last_status
        ok, err, remote, status = self._get_remote(token)
        if not ok:
            self._fail(err, status, now)
            return self.last_status
        prev_doc = (remote or {}).get("doc")
        doc = self.build(prev_doc, dt.datetime.fromtimestamp(now, KST))
        if doc is None:
            self._fail("은행 고시·시장 환율을 하나도 받지 못해 이번 회차는 건너뜁니다", 0, now)
            return self.last_status
        fp = self.content_fingerprint(doc)
        remote_fp = self.content_fingerprint(prev_doc) if prev_doc else ""
        try:
            remote_epoch = float((prev_doc or {}).get("generated_epoch") or 0)
        except (TypeError, ValueError):
            remote_epoch = 0.0
        stale = (now - remote_epoch) >= max(BANK_RATES_STALE_SEC, self.interval * 2)
        if prev_doc is not None and remote_fp == fp and not stale:
            self.last_ok_epoch = now
            self.last_fingerprint = fp
            self.last_status = "unchanged"
            self.last_message = "변경 없음 · 원격 최신"
            self.last_error = ""
            return self.last_status
        sha = (remote or {}).get("sha") or ""
        for attempt in (0, 1):
            ok, msg, st = self._put_remote(doc, token, sha)
            if ok:
                self.pushes += 1
                self.push_fail_count = 0
                self.backoff_until = 0.0
                self.last_push_epoch = now
                self.last_ok_epoch = now
                self.last_fingerprint = fp
                self.last_status = "pushed"
                self.last_message = (f"{msg} · 은행 {len(doc.get('bank_list') or [])}곳 · "
                                     f"시장 {len(doc.get('market') or {})}통화 · "
                                     f"토스/카뱅 {'OK' if doc.get('toss_kakao') else '없음'}")
                self.last_error = ""
                self._save_local(doc)
                return self.last_status
            if st == 409 and attempt == 0:
                # 동시에 GitHub Actions 가 data 브랜치를 force push 한 경우 → 최신 sha 로 1회 재시도
                ok2, _err2, remote2, _st2 = self._get_remote(token)
                if ok2 and remote2:
                    sha = remote2.get("sha") or ""
                    if self.content_fingerprint(remote2.get("doc")) == fp:
                        self.last_ok_epoch = now
                        self.last_fingerprint = fp
                        self.last_status = "unchanged"
                        self.last_message = "동시 커밋으로 이미 같은 내용이 반영됨"
                        self.last_error = ""
                        return self.last_status
                    continue
            self._fail(msg, st, now)
            return self.last_status
        self._fail("rates.json 커밋 재시도 실패", 409, now)
        return self.last_status


def run_bank_rates_worker(publisher: BankRatesPublisher,
                          cfg_loader: Callable[[], Mapping[str, str]],
                          stop: threading.Event,
                          log_path: Path | None = DEFAULT_LOG,
                          log_fn: Callable[..., None] | None = None) -> None:
    """별도 스레드에서 은행·시장 환율(data/rates.json)을 주기(기본 60초)마다 갱신한다.

    3초 증권사 환율·텔레그램 루프와 완전히 분리된 스레드라, 여기서 오래 걸리거나 예외가 나도
    본 루프는 멈추지 않는다. stop 이 세트되면 대기 중 바로 끝난다.
    """
    log = log_fn or log_line
    try:
        log(f"은행 환율 갱신 스레드 시작 — {publisher.interval:g}초마다 시장 3통화 · 은행 "
            f"{len(BANK_RATE_BANKS)}곳 고시를 fx-gap {publisher.branch}/{publisher.path} 로 올립니다"
            f"(증권사 3초 조회와 별도 스레드)", log_path)
    except Exception:  # noqa: BLE001
        pass
    last_err_log = ""
    last_err_at = 0.0
    last_status = ""
    last_heartbeat = 0.0
    while not stop.is_set():
        started = time.time()
        try:
            cfg = cfg_loader() or {}
            token = (cfg.get("GH_PAT") or cfg.get("GITHUB_TOKEN") or "").strip()
            status = publisher.refresh_once(token)
            now = time.time()
            if status == "pushed":
                log(f"은행 환율 푸시: {publisher.last_message}", log_path)
                last_err_log = ""
            elif status == "error":
                err = publisher.last_error or publisher.last_message
                if err != last_err_log or now - last_err_at >= 300.0:
                    last_err_log, last_err_at = err, now
                    log(f"! 은행 환율 갱신: {err} → 다음 주기에 재시도(증권사 3초 감시는 계속)", log_path)
            elif status == "unchanged" and last_status == "pushed":
                log("은행 환율 변경 없음 — 원격 rates.json 최신 유지", log_path)
            last_status = status
            if now - last_heartbeat >= 600.0:
                last_heartbeat = now
                if status != "pushed":
                    log(f"은행 환율 상태: {status} · {publisher.last_message}", log_path)
        except Exception as exc:  # noqa: BLE001 - 무슨 일이 있어도 스레드는 계속 돈다
            now = time.time()
            msg = f"{type(exc).__name__}: {exc}"[:160]
            if msg != last_err_log or now - last_err_at >= 300.0:
                last_err_log, last_err_at = msg, now
                log(f"! 은행 환율 갱신 오류: {msg} → 다음 주기에 재시도", log_path)
        deadline = started + publisher.interval
        while not stop.is_set():
            left = deadline - time.time()
            if left <= 0:
                break
            stop.wait(min(0.25, left))


# ---------------------------------------------------------------------------
# 상태 파일
# ---------------------------------------------------------------------------
def load_state(path) -> dict[str, Any]:
    data: Any = {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    defaults: dict[str, Any] = {
        "fingerprint": "", "last_push_epoch": 0.0, "push_backoff_until": 0.0,
        "push_fail_count": 0, "last_rates": {}, "rule_state": {}, "rules": {},
        "tg_offset": 0, "tg_start_epoch": 0.0,
    }
    for k, v in defaults.items():
        data.setdefault(k, v)
    for k in ("last_rates", "rule_state", "rules"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    if not isinstance(data.get("tg_offset"), int) or isinstance(data.get("tg_offset"), bool):
        data["tg_offset"] = 0
    try:
        data["tg_start_epoch"] = float(data.get("tg_start_epoch") or 0.0)
    except (TypeError, ValueError):
        data["tg_start_epoch"] = 0.0
    return data


def save_state(path, state: Mapping[str, Any]) -> None:
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 로그 · 실행
# ---------------------------------------------------------------------------
def log_line(msg: str, log_path: Path | None = DEFAULT_LOG) -> None:
    stamp = dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    if log_path is None:
        return
    try:
        if log_path.exists() and log_path.stat().st_size > 1024 * 1024:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-250_000:]
            log_path.write_text(tail, encoding="utf-8")
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def summarize(doc: Mapping[str, Any]) -> str:
    parts = []
    for b in doc.get("brokers", []):
        if b.get("status") == "ok" and b.get("rate"):
            parts.append(f"{b['name']} {b['rate']:,.2f}")
        else:
            parts.append(f"{b['name']} {b.get('status')}")
    w = doc.get("webull")
    if isinstance(w, Mapping):
        if w.get("status") == "ok" and w.get("price"):
            parts.append(f"위불 {w['price']:,.2f}")
        else:
            parts.append(f"위불 {w.get('status') or 'error'}")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# 실행 런타임 · 한 회차 처리
# ---------------------------------------------------------------------------
class FxRuntime:
    """--loop 동안 유지되는 상태(토큰 저장소 · 규칙 관리자 · 토스/카뱅 캐시 · 상태 파일)."""

    def __init__(self, args: argparse.Namespace, root: Path | None = None,
                 transport: Transport = http, now_fn: Callable[[], float] = time.time):
        self.root = Path(root) if root else ROOT
        self.http = transport
        self.now_fn = now_fn
        self.state_path = Path(args.state_file) if getattr(args, "state_file", "") else self.root / DEFAULT_STATE.name
        self.token_cache_path = self.root / DEFAULT_TOKEN_CACHE.name
        self.state = load_state(self.state_path)
        self.token_store = TokenStore(self.token_cache_path, now_fn=now_fn)
        local_rules = Path(args.rules_file) if getattr(args, "rules_file", "") else self.root / LOCAL_RULES_FILE.name
        self.rules_manager = RulesManager(
            transport=transport,
            local_file=local_rules,
            cache_file=self.root / RULES_CACHE_FILE.name,
            sync_interval=float(getattr(args, "rules_sync_interval", DEFAULT_RULES_SYNC_INTERVAL) or DEFAULT_RULES_SYNC_INTERVAL),
            use_remote=not (bool(getattr(args, "no_remote_rules", False))
                            or bool(getattr(args, "rules_file", ""))),
            now_fn=now_fn,
        )
        saved = self.state.get("rules") or {}
        if isinstance(saved, dict) and saved.get("etag"):
            self.rules_manager.etag = str(saved.get("etag"))
        self.toss = TossKakaoMonitor(
            interval=float(getattr(args, "toss_interval", DEFAULT_TOSS_INTERVAL) or DEFAULT_TOSS_INTERVAL),
            transport=transport, now_fn=now_fn)
        self.last_summary = ""
        self.last_error_sig = ""
        self.last_heartbeat = 0.0
        self.last_deferred_log = 0.0
        self.last_rules_error_log = ""
        self.last_rules_error_at = 0.0
        self.tg_backoff_until = 0.0
        self.tg_fail_logged = ""
        self.tg_missing_logged = False
        self.cycles = 0
        update_target = getattr(args, "update_file", "") or ""
        self.updater = SelfUpdater(
            transport=transport,
            local_file=Path(update_target) if update_target else Path(__file__).resolve(),
            interval=float(getattr(args, "update_interval_sec", DEFAULT_UPDATE_INTERVAL)
                           or DEFAULT_UPDATE_INTERVAL),
            use_remote=not bool(getattr(args, "no_auto_update", False)),
            now_fn=now_fn,
        )
        self.last_update_error_log = ""
        self.last_update_error_at = 0.0
        # 텔레그램 답장(확인) 수신 — getUpdates 짧은 폴링
        self.tg_last_poll = 0.0
        self.tg_poll_backoff_until = 0.0
        self.tg_poll_error_log = ""
        self.tg_poll_error_at = 0.0
        self.tg_poll_interval = float(getattr(args, "tg_poll_interval", DEFAULT_TG_POLL_INTERVAL)
                                     or DEFAULT_TG_POLL_INTERVAL)
        self.tg_poll_enabled = not bool(getattr(args, "no_telegram_poll", False))
        self.last_values: dict[str, float] = {}


def run_cycle(runtime: FxRuntime, cfg: Mapping[str, str], args: argparse.Namespace, *,
              mode: str = "loop", log_path: Path | None = None) -> dict[str, Any]:
    """3초 루프의 한 회차(또는 --once): 규칙 동기화 → 수집 → 규칙 판정 → 텔레그램 → 변동 시 푸시."""
    now_epoch = float(runtime.now_fn())
    now_dt = dt.datetime.fromtimestamp(now_epoch, KST)
    dry = bool(getattr(args, "dry_run", False) or getattr(args, "no_push", False))
    state_before = json.dumps(runtime.state, ensure_ascii=False, sort_keys=True, default=str)
    result: dict[str, Any] = {
        "doc": None, "changed": False, "pushed": False, "push_msg": "",
        "events": [], "telegram": [], "rules_changed": False, "telegram_acks": {},
    }

    # 1) 원격 알림 규칙 동기화 (30초 주기 · ETag)
    if not getattr(args, "no_remote_rules", False):
        token = (cfg.get("GH_PAT") or cfg.get("GITHUB_TOKEN") or "").strip()
        try:
            changed = runtime.rules_manager.sync(token, force=(mode == "once"))
        except Exception as exc:  # noqa: BLE001
            changed = False
            runtime.rules_manager.error = f"{type(exc).__name__}: {exc}"[:160]
        if changed:
            result["rules_changed"] = True
            if not dry:
                log_line(f"텔레그램 규칙 원격 갱신 — {runtime.rules_manager.summary()}", log_path)
        err = runtime.rules_manager.error
        if err and err != runtime.last_rules_error_log and now_epoch - runtime.last_rules_error_at >= 300:
            runtime.last_rules_error_log = err
            runtime.last_rules_error_at = now_epoch
            if not dry:
                log_line(f"! 알림 규칙 원격 확인: {err} → {runtime.rules_manager.source} 규칙으로 동작", log_path)

    # 2) 증권사 환율 + 카뱅·토스 최신 환율 수집
    transport = runtime.http
    if transport is http and getattr(args, "http_timeout", 0):
        transport = functools.partial(http, timeout=float(args.http_timeout))
    doc = collect(cfg, transport=transport, now_fn=lambda: now_dt,
                  token_store=runtime.token_store, shared_root=runtime.root,
                  parallel=bool(getattr(args, "parallel", True)))
    result["doc"] = doc
    fp = doc_fingerprint(doc)
    state = runtime.state
    fp_changed = fp != state.get("fingerprint", "")
    result["changed"] = fp_changed

    if dry:
        return result

    toss_kakao = runtime.toss.get(force=(mode == "once"))
    values = build_value_map(doc, toss_kakao)
    runtime.last_values = dict(values)
    prev_rates = state.get("last_rates") or {}
    rule_state = state.setdefault("rule_state", {})
    tg_token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    tg_chat = telegram_chat_id(cfg)
    # 2.5) 텔레그램 답장(확인) 수신 — 답장이 오면 현재 환율 시그니처를 acked 로 저장해
    #      환율이 0.01원이라도 바뀌기 전까지 반복 알림을 멈춘다(실패해도 환율 감시는 계속)
    if tg_token and not getattr(args, "no_telegram", False):
        try:
            result["telegram_acks"] = poll_telegram_acks(
                runtime, cfg, values, tg_token, tg_chat, now_epoch, log_path)
        except Exception as exc:  # noqa: BLE001
            result["telegram_acks"] = {"error": f"{type(exc).__name__}: {exc}"[:160]}
            log_line(f"! 텔레그램 답장 확인 오류: {type(exc).__name__}: {exc}", log_path)
    events = evaluate_rules(runtime.rules_manager.rules, values, prev_rates, rule_state, now_epoch)
    result["events"] = events
    # jump_won 비교용 직전 성공 환율(증권사)
    new_prev = dict(prev_rates)
    for b in doc.get("brokers", []):
        if b.get("status") == "ok" and isinstance(b.get("rate"), (int, float)):
            new_prev[str(b.get("id"))] = float(b["rate"])
    state["last_rates"] = new_prev

    # 3) 텔레그램 즉시 푸시
    if events:
        if getattr(args, "no_telegram", False):
            for ev in events:
                rollback_event_state(rule_state, ev)
        elif not tg_token:
            for ev in events:
                rollback_event_state(rule_state, ev)
            if not runtime.tg_missing_logged:
                runtime.tg_missing_logged = True
                log_line("! 텔레그램 TELEGRAM_BOT_TOKEN 이 .env 에 없어 알림을 보내지 못했습니다"
                         f"(chat_id {tg_chat})", log_path)
        elif now_epoch < runtime.tg_backoff_until:
            for ev in events:
                rollback_event_state(rule_state, ev)
        else:
            for ev in events:
                ok, msg = send_telegram(ev["text"], tg_token, tg_chat, transport=runtime.http)
                result["telegram"].append({"rule_id": ev["rule_id"], "ok": ok, "msg": msg,
                                           "title": ev["title"]})
                if ok:
                    log_line(f"텔레그램 전송: {ev['title']}", log_path)
                    runtime.tg_fail_logged = ""
                else:
                    rollback_event_state(rule_state, ev)
                    runtime.tg_backoff_until = now_epoch + 30.0
                    if msg != runtime.tg_fail_logged:
                        runtime.tg_fail_logged = msg
                        log_line(f"텔레그램 실패: {msg[:160]} (30초 후 재시도)", log_path)
                    break

    # 4) 변동 시에만 · 최소 간격(기본 10초) 지켜 fx-gap broker-data 로 푸시
    if fp_changed:
        token = (cfg.get("GH_PAT") or cfg.get("GITHUB_TOKEN") or "").strip()
        wait = float(getattr(args, "min_push_interval", DEFAULT_MIN_PUSH_INTERVAL)) - (
            now_epoch - float(state.get("last_push_epoch") or 0.0))
        backoff_left = float(state.get("push_backoff_until") or 0.0) - now_epoch
        if wait > 0:
            if now_epoch - runtime.last_deferred_log >= 30:
                runtime.last_deferred_log = now_epoch
                log_line(f"환율 변동 감지 — 최소 푸시 간격까지 {wait:.1f}초 대기", log_path)
        elif backoff_left > 0:
            if now_epoch - runtime.last_deferred_log >= 30:
                runtime.last_deferred_log = now_epoch
                log_line(f"GitHub 푸시 백오프 — {backoff_left:.0f}초 뒤 재시도", log_path)
        else:
            ok, msg = push_broker_rates(doc, token, transport=runtime.http)
            if ok:
                state["fingerprint"] = fp
                state["last_push_epoch"] = now_epoch
                state["push_backoff_until"] = 0.0
                state["push_fail_count"] = 0
                result["pushed"] = True
                result["push_msg"] = msg
                log_line(f"푸시: {msg}", log_path)
            else:
                result["push_msg"] = msg
                log_line(f"푸시 실패: {msg}", log_path)
                if any(x in msg for x in ("HTTP 403", "HTTP 429", "한도", "rate limit")):
                    fails = int(state.get("push_fail_count") or 0) + 1
                    backoff = min(600.0, 30.0 * (2 ** (fails - 1)))
                    state["push_backoff_until"] = now_epoch + backoff
                    state["push_fail_count"] = fails
                    log_line(f"GitHub 푸시 백오프 {backoff:.0f}초 적용", log_path)

    # 5) 로그(3초마다 같은 줄을 남기지 않게 변경·오류·하트비트 때만)
    summary = summarize(doc)
    err_sig = "|".join(f"{b['id']}:{b.get('message')}" for b in doc.get("brokers", [])
                       if b.get("status") == "error")
    if mode == "once":
        log_line("수집: " + summary, log_path)
        if toss_kakao and toss_kakao.get("latest"):
            lat = toss_kakao["latest"]
            log_line(f"  카뱅 {lat['kakaobank']:,.2f} · 토스 {lat['toss']:,.2f} "
                     f"(글 {lat['post_id']}, {lat['posted_at']})", log_path)
        for b in doc.get("brokers", []):
            if b.get("status") == "error":
                log_line(f"  ! {b['name']}: {b.get('message')}", log_path)
        if not fp_changed:
            log_line("환율 변동 없음 — 웹앱 푸시 생략", log_path)
    else:
        if fp_changed or runtime.cycles == 0:
            log_line("수집: " + summary, log_path)
            if toss_kakao and toss_kakao.get("latest"):
                lat = toss_kakao["latest"]
                log_line(f"  카뱅 {lat['kakaobank']:,.2f} · 토스 {lat['toss']:,.2f} "
                         f"(글 {lat['post_id']})", log_path)
        if err_sig and err_sig != runtime.last_error_sig:
            for b in doc.get("brokers", []):
                if b.get("status") == "error":
                    log_line(f"  ! {b['name']}: {b.get('message')}", log_path)
        if now_epoch - runtime.last_heartbeat >= 300.0:
            runtime.last_heartbeat = now_epoch
            log_line("하트비트: " + summary, log_path)
    runtime.last_summary = summary
    runtime.last_error_sig = err_sig
    runtime.cycles += 1

    # 6) 상태 저장(바뀐 게 있을 때만 — 3초마다 같은 내용을 다시 쓰지 않는다)
    rm = runtime.rules_manager
    state["rules"] = {"etag": rm.etag, "source": rm.source, "updated_at": rm.updated_at}
    state_after = json.dumps(state, ensure_ascii=False, sort_keys=True, default=str)
    if state_after != state_before:
        save_state(runtime.state_path, state)
    return result


def test_telegram_message(runtime_rules: RulesManager | None = None) -> str:
    stamp = dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")
    lines = ["✅ fx-gap 증권사 환율 텔레그램 연결 테스트", f"시각 {stamp}"]
    if runtime_rules is not None:
        lines.append(f"규칙 출처 {runtime_rules.source} · {runtime_rules.summary()}")
    lines.append("이 메시지가 보이면 특정 이벤트 순간 알림이 정상 동작합니다.")
    return "\n".join(lines)


def cmd_test_telegram(cfg: Mapping[str, str]) -> int:
    token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = telegram_chat_id(cfg)
    print(f"텔레그램 테스트 — chat_id {chat} · TELEGRAM_BOT_TOKEN {mask(token)}")
    if not token:
        print("  TELEGRAM_BOT_TOKEN 이 .env 에 없습니다. 기존 런처 .env(예: magic-split-4engine-launcher/.env)에")
        print("  TELEGRAM_BOT_TOKEN=... 한 줄을 넣거나 fx-broker-rates/.env 에 넣은 뒤 다시 실행하세요.")
        return 1
    rm = RulesManager(use_remote=False)
    ok, msg = send_telegram(test_telegram_message(rm), token, chat)
    if ok:
        print("  전송 성공! 텔레그램에서 확인하세요.")
        return 0
    print(f"  전송 실패: {msg}")
    return 1


def status_lines(cfg: Mapping[str, str], root: Path | None = None) -> list[str]:
    lines: list[str] = []
    checks = [
        ("메리츠증권", "MERITZ_APP_KEY", "MERITZ_APP_SECRET"),
        ("한국투자증권", "KIS_APP_KEY", "KIS_APP_SECRET"),
        ("키움증권", "KIWOOM_APP_KEY", "KIWOOM_APP_SECRET"),
        ("하나증권", "HANA_APP_KEY", "HANA_APP_SECRET"),
    ]
    for name, k1, k2 in checks:
        a = cfg.get(k1) or (cfg.get("HANA_CLIENT_ID") if k1 == "HANA_APP_KEY" else "")
        b = cfg.get(k2) or (cfg.get("HANA_CLIENT_SECRET") if k2 == "HANA_APP_SECRET" else "")
        lines.append(f"  {name:6s} 키 {mask(a or '')} / 시크릿 {mask(b or '')}"
                     f" → {'사용 가능' if (a and b) else '없음(그 증권사는 no_key 로 표시)'}")
    lines.append(f"  KIS_CANO  {mask(cfg.get('KIS_CANO', ''), 2)}")
    lines.append(f"  GH_PAT    {mask(cfg.get('GH_PAT', cfg.get('GITHUB_TOKEN', '')))}"
                 f" → {'사용 가능' if (cfg.get('GH_PAT') or cfg.get('GITHUB_TOKEN')) else '없음'}")
    tg_token = (cfg.get("TELEGRAM_BOT_TOKEN") or "").strip()
    lines.append(f"  텔레그램  토큰 {mask(tg_token)} · chat_id {telegram_chat_id(cfg)}"
                 f" → {'사용 가능' if tg_token else '없음(.env 에 TELEGRAM_BOT_TOKEN 필요)'}")
    lines.append(f"  자동 업데이트  {FX_REPO} {FX_BRANCH}/{UPDATE_PATH} · "
                 f"--loop 중 {DEFAULT_UPDATE_INTERVAL:g}초마다 ETag 확인(변경 시 검증 후 재시작)")
    lines.append(f"  은행 환율 갱신  {FX_REPO} {FX_RATES_BRANCH}/{FX_RATES_PATH} · --loop 중 "
                 f"{DEFAULT_BANK_RATES_INTERVAL:g}초마다 시장 3통화·은행 {len(BANK_RATE_BANKS)}곳 고시 갱신"
                 f"(바뀌었거나 오래됐을 때 푸시 · 별도 스레드)")
    base = Path(root) if root else ROOT
    bank_last_path = base / DEFAULT_BANK_RATES_OUT
    if bank_last_path.exists():
        try:
            bank_last = json.loads(bank_last_path.read_text(encoding="utf-8"))
            lines.append(f"  마지막 은행 환율 푸시 {bank_last.get('generated_at')} · "
                         f"은행 {len(bank_last.get('bank_list') or [])}곳 · "
                         f"시장 {len(bank_last.get('market') or {})}통화")
        except Exception:  # noqa: BLE001
            pass
    last_path = base / DEFAULT_LOCAL_OUT.name
    if last_path.exists():
        try:
            last = json.loads(last_path.read_text(encoding="utf-8"))
            lines.append(f"  마지막 수집 {last.get('generated_at')}: {summarize(last)}")
        except Exception:  # noqa: BLE001
            pass
    state_path = base / DEFAULT_STATE.name
    if state_path.exists():
        try:
            st = load_state(state_path)
            lp = float(st.get("last_push_epoch") or 0.0)
            if lp:
                lines.append(f"  마지막 웹앱 푸시 {dt.datetime.fromtimestamp(lp, KST).strftime('%Y-%m-%d %H:%M:%S')}"
                             f" (지문 {str(st.get('fingerprint') or '')[:10]})")
            acked = [k for k, v in (st.get("rule_state") or {}).items()
                     if isinstance(v, dict) and isinstance(v.get("acked"), dict) and v.get("acked")]
            if acked:
                lines.append(f"  텔레그램 답장(확인)으로 반복 중지 중: {', '.join(acked)} — 환율이 0.01원이라도 바뀌면 다시 알림")
        except Exception:  # noqa: BLE001
            pass
    try:
        rm = RulesManager(use_remote=False, local_file=base / LOCAL_RULES_FILE.name,
                          cache_file=base / RULES_CACHE_FILE.name)
        lines.append("  알림 규칙: " + rm.summary())
    except Exception as exc:  # noqa: BLE001
        lines.append(f"  알림 규칙 확인 실패: {exc}")
    return lines


def effective_interval(value: Any) -> int:
    """반복 간격을 최소 하한(3초) 이상으로 맞춘다."""
    try:
        return max(MIN_INTERVAL, int(value))
    except (TypeError, ValueError):
        return DEFAULT_INTERVAL


def _acquire_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


def run_loop(args: argparse.Namespace, cfg_loader: Callable[[], dict[str, str]],
             log_path: Path | None, root: Path | None = None) -> int:
    lock = _acquire_lock()
    if lock is None:
        log_line("이미 다른 창에서 환율 연동이 돌고 있습니다(잠금 포트 사용 중).", log_path)
        return 3
    stop = {"flag": False}

    def _stop(*_a: Any) -> None:
        stop["flag"] = True

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _stop)
            except (ValueError, OSError):
                pass
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    interval = effective_interval(args.interval)
    runtime = FxRuntime(args, root=root, transport=http)
    extra = ""
    if not bool(getattr(args, "no_bank_rates", False)):
        extra = (f" · 별도 스레드로 {float(getattr(args, 'bank_rates_interval', DEFAULT_BANK_RATES_INTERVAL) or DEFAULT_BANK_RATES_INTERVAL):g}"
                 f"초마다 은행 {len(BANK_RATE_BANKS)}곳·시장 환율(fx-gap data/rates.json)도 갱신")
    log_line(f"환율 연동 시작 — {interval}초마다 메리츠·한투·키움·하나 기준환율을 조회해 "
             f"변동 시에만(최소 {float(args.min_push_interval):.0f}초 간격) fx-gap 으로 올리고, "
             f"텔레그램 규칙({runtime.rules_manager.source})에 해당하면 즉시 알립니다.{extra} "
             f"(중지: 창 닫기 또는 3_환율연동_중지.bat)", log_path)
    if int(args.interval) < MIN_INTERVAL:
        log_line(f"! --interval {args.interval} → 최소 {MIN_INTERVAL}초로 조정했습니다.", log_path)
    # 은행 8곳·시장 환율(data/rates.json) 갱신은 별도 스레드 — 3초 증권사 조회·텔레그램 루프를 막지 않는다
    bank_stop = threading.Event()
    bank_thread: threading.Thread | None = None
    if not bool(getattr(args, "no_bank_rates", False)):
        try:
            bank_pub = BankRatesPublisher(
                transport=http,
                interval=float(getattr(args, "bank_rates_interval", DEFAULT_BANK_RATES_INTERVAL)
                               or DEFAULT_BANK_RATES_INTERVAL),
                local_out=(Path(root) if root else ROOT) / DEFAULT_BANK_RATES_OUT,
                now_fn=time.time)
            bank_thread = threading.Thread(
                target=run_bank_rates_worker, name="fx-bank-rates", daemon=True,
                kwargs=dict(publisher=bank_pub, cfg_loader=cfg_loader, stop=bank_stop,
                            log_path=log_path))
            bank_thread.start()
        except Exception as exc:  # noqa: BLE001 - 스레드를 못 띄워도 증권사 3초 루프는 계속
            log_line(f"! 은행 환율 갱신 스레드를 시작하지 못했습니다: {type(exc).__name__}: {exc}", log_path)
    # 위불(Webull) 1초 실시간 변동 알림은 별도 스레드 — 증권사 3초 루프를 막지 않는다
    webull_stop = threading.Event()
    webull_thread: threading.Thread | None = None
    try:
        webull_thread = threading.Thread(
            target=run_webull_alert_worker, name="fx-webull-watch", daemon=True,
            kwargs=dict(runtime=runtime, cfg_loader=cfg_loader, stop=webull_stop,
                        log_path=log_path, no_telegram=bool(getattr(args, "no_telegram", False))))
        webull_thread.start()
    except Exception as exc:  # noqa: BLE001
        log_line(f"! 위불 1초 감시 스레드를 시작하지 못했습니다: {type(exc).__name__}: {exc}", log_path)
    restart = {"flag": False}
    try:
        while not stop["flag"]:
            started = time.time()
            cfg_now: dict[str, str] = {}
            try:
                # .env 는 매 회차 다시 읽는다(미니 PC에서 키를 새로 넣으면 바로 반영)
                cfg_now = cfg_loader()
                run_cycle(runtime, cfg_now, args, mode="loop", log_path=log_path)
            except Exception as exc:  # noqa: BLE001 - 루프는 무슨 일이 있어도 죽지 않는다
                log_line(f"오류: {type(exc).__name__}: {exc}", log_path)
                try:
                    log_line(traceback.format_exc(limit=4).strip()[-500:], log_path)
                except Exception:  # noqa: BLE001
                    pass
            # 30초마다(ETag) 원격 fx_broker_rates.py 변경 확인 → 바뀌었으면 교체 후 재시작
            try:
                if check_self_update(runtime, cfg_now, args, log_path=log_path):
                    restart["flag"] = True
                    break
            except Exception as exc:  # noqa: BLE001
                log_line(f"자동 업데이트 오류: {type(exc).__name__}: {exc}", log_path)
            deadline = started + interval
            if deadline <= time.time():
                deadline = time.time() + 0.3
            while time.time() < deadline and not stop["flag"]:
                time.sleep(min(0.25, max(0.05, deadline - time.time())))
    finally:
        bank_stop.set()
        webull_stop.set()
        if bank_thread is not None:
            try:
                bank_thread.join(timeout=1.5)
            except Exception:  # noqa: BLE001
                pass
        if webull_thread is not None:
            try:
                webull_thread.join(timeout=1.0)
            except Exception:  # noqa: BLE001
                pass
        try:
            PID_FILE.unlink()
        except OSError:
            pass
        lock.close()
    if restart["flag"]:
        # 잠금 소켓을 먼저 닫은 뒤 execv 해야 새 프로세스가 같은 포트를 잡고 바로 시작한다
        log_line("자동 업데이트 완료 — 새 코드로 재시작합니다.", log_path)
        restart_process()
        return 0
    log_line("환율 연동을 멈췄습니다.", log_path)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="fx-gap 증권사 기준환율 미니 PC 3초 수집·변동 푸시·텔레그램 알림")
    p.add_argument("--loop", action="store_true", help="반복 실행(기본 3초 간격)")
    p.add_argument("--once", action="store_true", help="지금 1회만 수집·푸시·알림 판정(기본)")
    p.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                   help=f"반복 간격(초, 최소 {MIN_INTERVAL}, 기본 {DEFAULT_INTERVAL})")
    p.add_argument("--min-push-interval", type=float, default=DEFAULT_MIN_PUSH_INTERVAL,
                   help=f"fx-gap 최소 푸시 간격(초, 기본 {DEFAULT_MIN_PUSH_INTERVAL:g})")
    p.add_argument("--toss-interval", type=float, default=DEFAULT_TOSS_INTERVAL,
                   help=f"t.me/s/toss_and_kakaobank 조회 캐시 간격(초, 기본 {DEFAULT_TOSS_INTERVAL:g})")
    p.add_argument("--rules-sync-interval", type=float, default=DEFAULT_RULES_SYNC_INTERVAL,
                   help=f"원격 telegram_rules.json 확인 주기(초, 기본 {DEFAULT_RULES_SYNC_INTERVAL:g})")
    p.add_argument("--rules-file", default="",
                   help="이 로컬 규칙 파일을 강제로 쓴다(원격 동기화를 끈다)")
    p.add_argument("--no-remote-rules", action="store_true",
                   help="GitHub 원격 규칙 동기화를 끄고 로컬 telegram_rules.json 만 쓴다")
    p.add_argument("--update-interval-sec", type=float, default=DEFAULT_UPDATE_INTERVAL,
                   help=f"원격 fx_broker_rates.py 자동 업데이트 확인 주기(초, 기본 {DEFAULT_UPDATE_INTERVAL:g})")
    p.add_argument("--no-auto-update", action="store_true",
                   help="GitHub 원격 코드 자동 업데이트(30초 ETag 확인)를 끈다")
    p.add_argument("--bank-rates-interval", type=float, default=DEFAULT_BANK_RATES_INTERVAL,
                   help=f"은행·시장 환율(fx-gap data/rates.json) 갱신 주기(초, 최소 {MIN_BANK_RATES_INTERVAL:g}, "
                        f"기본 {DEFAULT_BANK_RATES_INTERVAL:g})")
    p.add_argument("--no-bank-rates", action="store_true",
                   help="은행 8곳·시장 환율 자동 갱신(data 브랜치 data/rates.json)을 끈다")
    p.add_argument("--update-file", default="",
                   help="자동 업데이트 대상 파일 경로(기본 이 스크립트 자신)")
    p.add_argument("--test-telegram", action="store_true", help="텔레그램 연결 테스트 메시지 발송")
    p.add_argument("--no-telegram", action="store_true", help="텔레그램 알림 발송을 끈다")
    p.add_argument("--tg-poll-interval", type=float, default=DEFAULT_TG_POLL_INTERVAL,
                   help=f"텔레그램 답장(getUpdates) 확인 주기(초, 기본 {DEFAULT_TG_POLL_INTERVAL:g})")
    p.add_argument("--no-telegram-poll", action="store_true",
                   help="텔레그램 답장(확인) 수신을 끈다(기본 켜짐)")
    p.add_argument("--dry-run", action="store_true", help="수집만 하고 출력(푸시·텔레그램 안 함)")
    p.add_argument("--no-push", action="store_true", help="--dry-run 과 같음")
    p.add_argument("--local-out", default="", help="로컬 JSON 저장 경로(기본 fx_broker_rates_last.json)")
    p.add_argument("--state-file", default="", help="상태 파일 경로(기본 fx_broker_rates_state.json)")
    p.add_argument("--status", action="store_true", help="설정·마지막 결과 확인(비밀값 가림)")
    p.add_argument("--env-file", action="append", default=[], help="추가로 읽을 .env 경로")
    p.add_argument("--root", default="", help=".env·상태 파일을 찾을 기준 폴더(기본 이 스크립트 폴더)")
    p.add_argument("--log", default="", help="로그 파일 경로(빈 문자열이면 로그 파일 없음, '-' 는 파일 없음)")
    p.add_argument("--http-timeout", type=float, default=DEFAULT_HTTP_TIMEOUT,
                   help=f"증권사 API 요청 타임아웃(초, 기본 {DEFAULT_HTTP_TIMEOUT:g})")
    p.add_argument("--no-parallel", dest="parallel", action="store_false", default=True,
                   help="증권사 4곳을 순차 조회(기본: 동시 조회)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root) if args.root else ROOT
    log_path = None if args.log == "-" else (Path(args.log) if args.log else root / DEFAULT_LOG.name)

    def cfg_loader() -> dict[str, str]:
        return load_env(root, args.env_file)

    cfg = cfg_loader()
    if args.status:
        print("fx-gap 증권사 환율 연동 상태")
        for line in status_lines(cfg, root=root):
            print(line)
        probe = _acquire_lock()
        if probe is not None:
            probe.close()          # 잠금을 잡을 수 있었음 = 반복 실행 중이 아님
            running = False
        else:
            running = True
        print(f"  반복 실행 중: {'예' if running else '아니오'}")
        return 0
    if args.test_telegram:
        return cmd_test_telegram(cfg)
    if args.loop:
        return run_loop(args, cfg_loader, log_path, root=root)
    try:
        runtime = FxRuntime(args, root=root, transport=http)
        res = run_cycle(runtime, cfg, args, mode="once", log_path=log_path)
        out_path = Path(args.local_out) if args.local_out else root / DEFAULT_LOCAL_OUT.name
        doc = res.get("doc")
        if doc:
            try:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            except OSError as exc:
                log_line(f"로컬 기록 실패: {exc}", log_path)
        if args.dry_run or args.no_push:
            print(json.dumps(doc, ensure_ascii=False, indent=1))
            return 0
        if res.get("pushed"):
            return 0
        if not res.get("changed"):
            return 0
        return 1
    except Exception as exc:  # noqa: BLE001
        log_line(f"오류: {type(exc).__name__}: {exc}", log_path)
        return 1


if __name__ == "__main__":
    sys.exit(main())
