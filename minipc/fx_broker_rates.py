#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fx-gap 증권사 기준환율(달러) — 미니 PC 5분 수집·푸시.

미니 PC에서 5분마다 메리츠증권 · 한국투자증권 · 키움증권 · 하나증권 Open API로
원/달러 기준환율만 읽어, fx-gap 공개 저장소의 broker-data 브랜치
data/broker_rates.json 으로 올린다.

  · API 키·시크릿·계좌번호는 이 PC의 .env 에만 있고, 올리는 JSON 에는 절대 넣지 않는다.
    올리는 것은 환율 숫자 · 환율 종류 · 고시 시각 · 상태 문구 뿐이다.
  · fx-gap main(페이지)에는 커밋하지 않고 broker-data 브랜치만 갱신한다
    (GitHub Pages 재빌드 없음 · 페이지는 raw.githubusercontent.com/.../broker-data/... 를 읽는다).
  · 표준 라이브러리만 쓴다(pip install 불필요). Windows / macOS / Linux 공용.

증권사별로 읽는 공식 API
  메리츠증권  GET  /forex/v1/rates?stnd_date=YYYYMMDD&crcd=USD   → deal_stnd_exrt (매매기준율)
  한국투자    GET  /uapi/overseas-stock/v1/trading/foreign-margin  (TTTC2101R) → bass_exrt (기준환율)
              실패 시 GET /uapi/overseas-price/v1/quotations/inquire-daily-chartprice
              (FHKST03030100, FID_COND_MRKT_DIV_CODE=X, FID_INPUT_ISCD=FX@KRWKFTC) → 원/달러 시세
  키움증권    POST /api/us/acnt   (api-id ust21120, exrt_tp=0 기준환율) → result_list[].crnc_rt
              실패 시 POST /api/us/exchange (api-id ust31301, 환율 조회) → 환전 적용환율
  하나증권    POST /v1/overseas/markets/candles/daily (symbol_type=FX, symbol=USDKRWSMBS)
              → candles[].close_price (일별 종가)
              실패 시 POST /v1/domestic/markets/fx-rates/daily → fx_rates[].exchange_rate

쓰는 법
  python fx_broker_rates.py --loop          # 5분마다 반복 (1_환율연동_시작.bat 이 실행)
  python fx_broker_rates.py --once          # 지금 1회 수집·푸시
  python fx_broker_rates.py --once --dry-run  # 수집만 하고 JSON 출력 (푸시 안 함)
  python fx_broker_rates.py --status        # 설정·마지막 결과 확인 (비밀값은 가림)
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import signal
import socket
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

KST = dt.timezone(dt.timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
DEFAULT_LOCAL_OUT = ROOT / "fx_broker_rates_last.json"
DEFAULT_LOG = ROOT / "fx_broker_rates.log"
PID_FILE = ROOT / "fx_broker_rates.pid"
LOCK_PORT = 47831                      # 반복 실행 1개만 돌게 하는 로컬 포트 표식
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fx-gap-broker-rates/1.0"

FX_REPO = "at6dole3-cmyk/fx-gap"
FX_BRANCH = "broker-data"
FX_PATH = "data/broker_rates.json"
GITHUB_API = "https://api.github.com"

DEFAULT_INTERVAL = 300

BROKER_META: list[dict[str, str]] = [
    {"id": "meritz", "name": "메리츠증권", "name_en": "Meritz Securities"},
    {"id": "kis", "name": "한국투자증권", "name_en": "Korea Investment (KIS)"},
    {"id": "kiwoom", "name": "키움증권", "name_en": "Kiwoom Securities"},
    {"id": "hana", "name": "하나증권", "name_en": "Hana Securities"},
]
META_BY_ID = {m["id"]: m for m in BROKER_META}

ENV_KEYS = (
    "MERITZ_APP_KEY", "MERITZ_APP_SECRET", "MERITZ_MAC_ADDRESS", "MERITZ_BASE_URL",
    "KIS_APP_KEY", "KIS_APP_SECRET", "KIS_CANO", "KIS_ACNT_PRDT_CD", "KIS_BASE_URL", "KIS_ENV",
    "KIWOOM_APP_KEY", "KIWOOM_APP_SECRET", "KIWOOM_BASE_URL", "KIWOOM_ENV",
    "HANA_APP_KEY", "HANA_APP_SECRET", "HANA_CLIENT_ID", "HANA_CLIENT_SECRET", "HANA_BASE_URL",
    "GH_PAT", "GITHUB_TOKEN",
)

MERITZ_DEFAULT_BASE = "https://openapi.imeritz.com:9443"
KIS_REAL_BASE = "https://openapi.koreainvestment.com:9443"
KIS_PAPER_BASE = "https://openapivts.koreainvestment.com:29443"
KIWOOM_REAL_BASE = "https://api.kiwoom.com"
KIWOOM_PAPER_BASE = "https://mockapi.kiwoom.com"
HANA_DEFAULT_BASE = "https://openapi.hanaw.com:18443"

MERITZ_OK_CODES = {"0000", "0001", "5620", "5762", "5766", "5820", "5822"}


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
      magic-split-4engine-launcher/.env ← 한투·키움 키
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
    """증권사 4곳에서 원/달러 기준환율을 읽는다. 토큰은 메모리에 캐시한다."""

    def __init__(self, cfg: Mapping[str, str], transport: Transport = http,
                 now_fn: Callable[[], dt.datetime] | None = None):
        self.cfg = dict(cfg or {})
        self.http = transport
        self.now_fn = now_fn or (lambda: dt.datetime.now(KST))
        self._tokens: dict[str, tuple[str, float]] = {}

    # -- 공통 ---------------------------------------------------------------
    def now(self) -> dt.datetime:
        v = self.now_fn()
        return v.replace(tzinfo=KST) if v.tzinfo is None else v.astimezone(KST)

    @staticmethod
    def _json(resp: Resp) -> Any:
        payload = resp.json_or_none()
        return payload

    def _cached_token(self, key: str, issue: Callable[[], tuple[str, float]]) -> str:
        token, exp = self._tokens.get(key, ("", 0.0))
        if token and time.time() < exp:
            return token
        token, exp = issue()
        self._tokens[key] = (token, exp)
        return token

    def _drop_token(self, key: str) -> None:
        self._tokens.pop(key, None)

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
            rate = _num(row.get("deal_stnd_exrt")) or _num(row.get("stnd_exrt"))
            if rate <= 0:
                continue
            date_s = _date_dash(row.get("tr_date")) or _date_dash(day)
            time_s = _hhmmss(row.get("pros_hour"))
            lo, hi = _num(row.get("tltr_aply_slrt")), _num(row.get("tltr_aply_byrt"))
            return _base_entry(
                bid, "ok", rate=round(rate, 4), rate_kind="base",
                rate_label="매매기준율", rate_label_en="Base rate",
                quote_date=date_s, quote_time=time_s, quoted_at=_iso(date_s, time_s),
                api="GET /forex/v1/rates",
                message=(f"전신환 적용 매도 {lo:,.2f} · 매수 {hi:,.2f}" if lo and hi else ""),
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

        def issue() -> tuple[str, float]:
            r = self.http("POST", f"{base}/oauth2/tokenP",
                          headers={"content-type": "application/json; charset=utf-8"},
                          json_body={"grant_type": "client_credentials", "appkey": key,
                                     "appsecret": secret})
            data = self._json(r) or {}
            token = data.get("access_token") if isinstance(data, dict) else None
            if not token:
                code = data.get("msg_cd") if isinstance(data, dict) else ""
                msg = data.get("msg1") if isinstance(data, dict) else ""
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
            if code in ("EGW00121", "EGW00123") and attempt == 0:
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

    def kiwoom(self) -> dict[str, Any]:
        bid = "kiwoom"
        key = self.cfg.get("KIWOOM_APP_KEY", "")
        secret = self.cfg.get("KIWOOM_APP_SECRET", "")
        if not (key and secret):
            return _base_entry(bid, "no_key", message=".env 에 KIWOOM_APP_KEY / KIWOOM_APP_SECRET 없음")
        base = self._kiwoom_base()
        first_err = ""
        # 1순위: 통화별 예수금 및 증권 평가금현황(ust21120) · exrt_tp=0 기준환율 → crnc_rt
        try:
            data = self._kiwoom_post(base, "/api/us/acnt", "ust21120",
                                     {"cmsn_incl_tp": "0", "exrt_tp": "0"})
            rows = data.get("result_list") if isinstance(data.get("result_list"), list) else []
            row = next((x for x in rows if isinstance(x, dict)
                        and str(x.get("crnc_code") or "").upper() == "USD"), None)
            rate = _num(row.get("crnc_rt")) if row else 0.0
            if rate > 0:
                return _base_entry(
                    bid, "ok", rate=round(rate, 4), rate_kind="base",
                    rate_label="기준환율", rate_label_en="Base rate",
                    api="ust21120 · /api/us/acnt (exrt_tp=0)",
                    message="",
                )
            first_err = "USD 기준환율 없음"
        except FetchError as exc:
            first_err = str(exc)

        # 2순위: 환율 조회(ust31301) · 환전 적용환율(달러 살 때)
        try:
            data = self._kiwoom_post(base, "/api/us/exchange", "ust31301", {"exch_tp": "1"})
            rate = (_num(data.get("spcl_bf_exrt")) or _num(data.get("aplc_exrt"))
                    or _num(data.get("buy_aplc_exrt")))
            if rate > 0:
                kind_nm = str(data.get("exrt_tp_nm") or "").strip()
                return _base_entry(
                    bid, "ok", rate=round(rate, 4), rate_kind="applied",
                    rate_label="환전 적용환율(달러 살 때)", rate_label_en="FX applied rate (buy USD)",
                    api="ust31301 · /api/us/exchange (exch_tp=1)",
                    message=f"기준환율 조회 실패 → 환율 조회 사용" + (f" · {kind_nm}" if kind_nm else ""),
                )
            raise FetchError("환율 조회 0")
        except FetchError as exc:
            raise FetchError(f"{first_err[:90]} / 대체 환율 조회도 실패: {exc}"[:200])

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


def collect(cfg: Mapping[str, str], transport: Transport = http,
            now_fn: Callable[[], dt.datetime] | None = None) -> dict[str, Any]:
    """증권사 4곳에서 환율을 모아 fx-gap broker_rates.json 문서를 만든다."""
    fetcher = BrokerFetcher(cfg, transport=transport, now_fn=now_fn)
    now = fetcher.now()
    entries: list[dict[str, Any]] = []
    calls = (("meritz", fetcher.meritz), ("kis", fetcher.kis),
             ("kiwoom", fetcher.kiwoom), ("hana", fetcher.hana))
    for bid, fn in calls:
        try:
            entry = fn()
        except FetchError as exc:
            entry = _base_entry(bid, "error", message=str(exc)[:200])
        except Exception as exc:  # noqa: BLE001 - 한 곳 실패가 다른 증권사를 막지 않게
            entry = _base_entry(bid, "error", message=f"{type(exc).__name__}: {exc}"[:200])
        entry["id"] = bid
        entries.append(entry)
    return {
        "schema": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_epoch": int(now.timestamp()),
        "source": "미니 PC · 증권사 Open API",
        "currency": "USD",
        "brokers": entries,
    }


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
            extra = " — GH_PAT 에 fx-gap 저장소 Contents 쓰기 권한이 필요"
    elif r.status == 404:
        extra = " — 저장소/파일/토큰 권한(fx-gap) 확인"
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
    return " · ".join(parts)


def run_once(args: argparse.Namespace, cfg: Mapping[str, str], log_path: Path | None) -> int:
    doc = collect(cfg)
    out_path = Path(args.local_out) if args.local_out else DEFAULT_LOCAL_OUT
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except OSError as exc:
        log_line(f"로컬 기록 실패: {exc}", log_path)
    log_line("수집: " + summarize(doc), log_path)
    for b in doc.get("brokers", []):
        if b.get("status") == "error":
            log_line(f"  ! {b['name']}: {b.get('message')}", log_path)
    if args.dry_run or args.no_push:
        print(json.dumps(doc, ensure_ascii=False, indent=1))
        return 0
    token = (cfg.get("GH_PAT") or cfg.get("GITHUB_TOKEN") or "").strip()
    ok, msg = push_broker_rates(doc, token)
    log_line(("푸시: " if ok else "푸시 실패: ") + msg, log_path)
    return 0 if ok else 1


def status_lines(cfg: Mapping[str, str]) -> list[str]:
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
    if DEFAULT_LOCAL_OUT.exists():
        try:
            last = json.loads(DEFAULT_LOCAL_OUT.read_text(encoding="utf-8"))
            lines.append(f"  마지막 수집 {last.get('generated_at')}: {summarize(last)}")
        except Exception:  # noqa: BLE001
            pass
    return lines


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
             log_path: Path | None) -> int:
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
    interval = max(60, int(args.interval))
    log_line(f"환율 연동 시작 — {interval}초마다 메리츠·한투·키움·하나 기준환율을 fx-gap 으로 올립니다. "
             f"(중지: 창 닫기 또는 3_환율연동_중지.bat)", log_path)
    try:
        while not stop["flag"]:
            try:
                # .env 는 매 회차 다시 읽는다(미니 PC에서 키를 새로 넣으면 바로 반영)
                run_once(args, cfg_loader(), log_path)
            except Exception as exc:  # noqa: BLE001 - 루프는 무슨 일이 있어도 죽지 않는다
                log_line(f"오류: {type(exc).__name__}: {exc}", log_path)
                try:
                    log_line(traceback.format_exc(limit=4).strip()[-500:], log_path)
                except Exception:  # noqa: BLE001
                    pass
            deadline = time.time() + interval
            while time.time() < deadline and not stop["flag"]:
                time.sleep(min(1.0, max(0.05, deadline - time.time())))
    finally:
        try:
            PID_FILE.unlink()
        except OSError:
            pass
        lock.close()
        log_line("환율 연동을 멈췄습니다.", log_path)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="fx-gap 증권사 기준환율 미니 PC 수집·푸시")
    p.add_argument("--loop", action="store_true", help="반복 실행(기본 300초 간격)")
    p.add_argument("--once", action="store_true", help="지금 1회만 수집·푸시(기본)")
    p.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="반복 간격(초, 기본 300)")
    p.add_argument("--dry-run", action="store_true", help="수집만 하고 출력(푸시 안 함)")
    p.add_argument("--no-push", action="store_true", help="--dry-run 과 같음")
    p.add_argument("--local-out", default="", help="로컬 JSON 저장 경로(기본 fx_broker_rates_last.json)")
    p.add_argument("--status", action="store_true", help="설정·마지막 결과 확인(비밀값 가림)")
    p.add_argument("--env-file", action="append", default=[], help="추가로 읽을 .env 경로")
    p.add_argument("--root", default="", help=".env 를 찾을 기준 폴더(기본 이 스크립트 폴더)")
    p.add_argument("--log", default="", help="로그 파일 경로(빈 문자열이면 로그 파일 없음)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root) if args.root else ROOT
    log_path = None if args.log == "-" else (Path(args.log) if args.log else DEFAULT_LOG)

    def cfg_loader() -> dict[str, str]:
        return load_env(root, args.env_file)

    cfg = cfg_loader()
    if args.status:
        print("fx-gap 증권사 환율 연동 상태")
        for line in status_lines(cfg):
            print(line)
        probe = _acquire_lock()
        if probe is not None:
            probe.close()          # 잠금을 잡을 수 있었음 = 반복 실행 중이 아님
            running = False
        else:
            running = True
        print(f"  반복 실행 중: {'예' if running else '아니오'}")
        return 0
    if args.loop:
        return run_loop(args, cfg_loader, log_path)
    try:
        return run_once(args, cfg, log_path)
    except Exception as exc:  # noqa: BLE001
        log_line(f"오류: {type(exc).__name__}: {exc}", log_path)
        return 1


if __name__ == "__main__":
    sys.exit(main())
