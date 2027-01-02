# fx-gap 증권사 기준환율 — 미니 PC 3초 감시 · 변동 푸시 · 텔레그램 즉시 알림 (fx-broker-rates)

미니 PC에서 **3초마다** 메리츠증권 · 한국투자증권 · 키움증권 · 하나증권 Open API로
**원/달러 기준환율만** 읽고, 카카오뱅크·토스 최신 환율(텔레그램 공개 채널 `@toss_and_kakaobank`)을
함께 참고해 `fx-gap` 공개 저장소의 `broker-data` 브랜치로 결과를 올리는 경량 스크립트.

- **변동 시에만 푸시**: 환율 숫자·상태 지문(`doc_fingerprint`)이 바뀐 순간에만 커밋한다.
  무변화면 푸시를 생략하고, 최소 푸시 간격 `--min-push-interval 10`(기본 10초)으로
  GitHub secondary rate limit 을 막는다. 쿨다운 안에 생긴 변동은 대기했다가 쿨다운이 끝나면 바로 올린다.
- **텔레그램 즉시 알림**: `telegram_rules.json` 규칙(목표 환율, 순간 급변동, 증권사 갭,
  한투↔카뱅·토스↔카뱅 차이)에 해당하는 순간 텔레그램 Bot API 로 즉시 보낸다.
- **원격 규칙 동기화**: 알림 규칙의 원본은 GitHub `at6dole3-cmyk/fx-gap` branch `broker-data` 의
  **`data/telegram_rules.json`**. 미니 PC가 30초마다 ETag(`If-None-Match`)로 확인해 실행 중에 자동 반영한다.
  미니 PC 파일 재설치 없이 조건을 바꿀 수 있다.
- **코드 자동 업데이트(self-update)**: `--loop` 실행 중 30초(`--update-interval-sec`)마다 GitHub `broker-data` 의
  **`fx-broker-rates/fx_broker_rates.py`** 를 ETag(`If-None-Match`, 변경 없으면 304)로 확인한다.
  바뀌면 임시 파일에 받아 `ast.parse` + `py_compile` + 필수 표식(`def main(`, `__main__`)으로 검증한 뒤
  `os.replace` 로 이 파일만 원자적 교체(원본은 `fx_broker_rates.py.bak` 로 백업)하고
  `os.execv(sys.executable, [sys.executable, *sys.argv])` 로 즉시 새 코드로 재기동한다.
  `.env`·상태 파일·토큰 캐시는 건드리지 않으며, 검증 실패·불량 다운로드·네트워크 오류면 기존 코드로 계속 동작한다.
  버전·해시 메타는 `fx-broker-rates/version.json`. 끄기: `--no-auto-update`.
- **은행 8곳 · 시장 환율 자동 갱신(2026-12-21 추가)**: `--loop` 실행 중 **별도 스레드**가 60초(`--bank-rates-interval`)마다
  시장 3통화(Yahoo Finance) + 은행 8곳 고시(마이뱅크) + 토스·카뱅 최신 글을 모아
  `scripts/fetch_rates.py` 와 **같은 schema 1 문서(`data/rates.json`)**를 만들어 `fx-gap` **`data` 브랜치**에 커밋한다.
  GitHub Actions 5분 크론이 35~45분씩 밀려도 웹앱의 KEB하나·8개 은행 환율표가 1분 안에 최신으로 유지된다.
  값이 바뀌었거나 원격 파일이 오래됐을 때만 푸시하고(409 충돌 시 sha 재조회 1회 재시도),
  3초 증권사 환율 조회·텔레그램 즉시 알림 루프와는 스레드·타임아웃·예외 격리로 분리돼 있다.
  끄기: `--no-bank-rates`.
- **위불(Webull) USDKRW 시세(2026-12-25 추가)**: 3초 루프의 `collect()` 가 증권사 조회와 **병렬**로 Webull 공개 시세 API(`quotes-gw.webullfintech.com/api/bgw/quote/realtime?ids=913344371…`)를 읽어 `broker_rates.json` 의 **`webull`** 필드에 싣는다(현재가·전일 대비·등락률·고가/저가/전일/시가·시세 시각). 값·시각이 바뀌면 같은 푸시(최소 10초 간격)에 실려 fx-gap 웹앱의 **위불 카드**가 5초마다 이 파일을 읽는다. 브라우저가 직접 부르면 Chrome 의 `priority: u=1, i` 요청 헤더가 붙을 때 Webull CDN 이 `access-control-allow-origin` 을 빼서 CORS 로 막힌다(2026-12-25 실측) → 미니 PC 가 대신 읽는다. **표시 전용**이라 텔레그램 알림 규칙 값(`build_value_map`)에는 넣지 않는다. 실패도 예외 없이 `status="error"` 로만 남기고(4초 타임아웃), 웹앱은 직전 정상값을 지킨다.
- 표준 라이브러리만 사용(pip install 불필요) · Windows / macOS / Linux 공용
- **API 키·시크릿·계좌번호·텔레그램 봇 토큰은 미니 PC `.env` 에만** 있고 올리는 JSON·로그에 남기지 않는다
- `fx-gap` main(페이지)에는 커밋하지 않는다 → GitHub Pages 재빌드 없음(`broker-data` · `data` 브랜치만 갱신)

## 증권사별로 읽는 공식 API

| 증권사 | 1순위 (기준환율) | 실패 시 대체 | 환경변수 |
|---|---|---|---|
| 메리츠증권 | `GET /forex/v1/rates?stnd_date=YYYYMMDD&crcd=USD` → `tltr_aply_slrt` (전신환 적용 매도 = 실제 적용환율). 없으면 `tltr_aply_byrt` (적용 매수), 그것도 없으면 `deal_stnd_exrt` (매매기준율). 자료 없음(5820)이면 최대 8일 전까지 | — (`message` 에 매매기준율·적용 매수 병기) | `MERITZ_APP_KEY` `MERITZ_APP_SECRET` (`MERITZ_MAC_ADDRESS` 선택) |
| 한국투자증권 | `GET /uapi/overseas-stock/v1/trading/foreign-margin` (TTTC2101R) → 미국 행 `bass_exrt` (기준환율) | `GET /uapi/overseas-price/v1/quotations/inquire-daily-chartprice` (FHKST03030100, `FID_COND_MRKT_DIV_CODE=X`, `FX@KRWKFTC`) → `ovrs_nmix_prpr` (원/달러 시세) | `KIS_APP_KEY` `KIS_APP_SECRET` `KIS_CANO` (`KIS_ACNT_PRDT_CD`, 기본 01) |
| 키움증권 | `POST /api/us/exchange` api-id `ust31301` (`exch_tp=1` 환율 조회) → `spcl_bf_exrt` (우대 전 고시환율, 없으면 `aplc_exrt` → `buy_aplc_exrt`) **+** `POST /api/us/acnt` api-id `ust21120` (`exrt_tp=0` 기준환율) → `result_list[].crnc_rt` → **97% 우대 계산** `기준 + (우대전 − 기준) × 0.03`. `rate_label`="97% 우대 적용환율". (기준환율 조회 실패 시 `ust31301` 값, 환율 조회 실패 시 `ust21120` 기준환율로 폴백) | `ust31301` 응답에 기준환율 필드(`crnc_rt`·`stnd_exrt`·`bass_exrt`·`base_exrt`·`base_rate`)가 있으면 `ust21120` 생략 | `KIWOOM_APP_KEY` `KIWOOM_APP_SECRET` |
| 하나증권 | `POST /v1/overseas/markets/candles/daily` (`symbol_type=FX`, `symbol=USDKRWSMBS`) → 최신 `close_price` (원/달러 일별 종가) | `POST /v1/domestic/markets/fx-rates/daily` → `fx_rates[0].exchange_rate` | `HANA_APP_KEY` `HANA_APP_SECRET` (또는 `HANA_CLIENT_ID` `HANA_CLIENT_SECRET`) |
| 카카오뱅크·토스 | `GET https://t.me/s/toss_and_kakaobank` 최신 글 파싱 (`토스 …`, `카뱅 …`), 갭 20원 초과 글은 제외 | 12초 캐시 유지 | — |
| 위불(Webull) | `GET https://quotes-gw.webullfintech.com/api/bgw/quote/realtime?ids=913344371&includeSecu=1&includeQuote=1&more=1` → `close`·`change`·`changeRatio`·`preClose`·`open`·`high`·`low`·`tradeTime`(UTC `+0000`)·`quoteMaker`/`quoteMakerAddress` | 실패 시 `status: error` (표시 전용) | — |

- 증권사 4곳은 기본 동시 조회(`ThreadPoolExecutor`, `--no-parallel` 로 순차 전환).
- 토큰은 `TokenStore`(메모리 + `fx_broker_rates_tokens.json`, 앱키 해시로 구분)에 저장해
  **3초 루프의 매 회차·재시작 후에도 재사용**한다. (이전에는 회차마다 새로 발급받아 한투 403 이 났다.)
- 한투 403/429/`EGW00133`(1분 1회 제한)이면 `KIS_TOKEN_BACKOFF_SEC`(기본 65초) 동안 토큰 발급을 다시 하지 않고,
  형제 폴더(`kis-magic-split`, `magic-split-4engine-launcher` 등)의 `*kis*token*.json` 캐시가 있으면 먼저 재사용한다.
  (`FX_KIS_TOKEN_FILE` 로 파일을 직접 지정할 수도 있다.)
- 하나증권은 새 토큰을 받으면 이전 토큰이 폐기되는 규칙이라 토큰을 캐시하고, 401(`EGW00121`)이면 한 번만 재발급한다.
- 푸시는 GitHub Contents API(`GH_PAT` 또는 `GITHUB_TOKEN`)로 `at6dole3-cmyk/fx-gap` 의 `broker-data` 브랜치에만 쓴다.
  브랜치나 파일이 없으면 `main` HEAD 에서 브랜치를 만들고 첫 파일을 커밋한다.
  403/429 면 30초→60→120…최대 600초 backoff.

## .env 찾는 순서

1. 프로세스 환경변수(최우선)
2. `FX_BROKER_ENV_FILE` 로 지정한 파일
3. 이 스크립트 폴더의 `.env`
4. 상위(미니 PC 폴더)의 `.env`
5. 같은 상위 폴더의 형제 폴더들 `.env` (이름에 merit·launcher·magic·split·momentum·kis·kiwoom·hana·fx 가 들어간 폴더를 먼저)

읽는 키: 증권사 키들, `GH_PAT`/`GITHUB_TOKEN`, **`TELEGRAM_BOT_TOKEN`**(필수), `TELEGRAM_CHAT_ID`(기본 `5708349511`),
`FX_KIS_TOKEN_FILE`, `KIS_TOKEN_BACKOFF_SEC`. `--loop` 는 회차마다 `.env` 를 다시 읽는다.

## 사용

```bash
python fx_broker_rates.py --loop             # 3초마다 반복 (1_환율연동_시작.bat)
python fx_broker_rates.py --once             # 지금 1회 수집·변동 푸시·텔레그램 알림 판정
python fx_broker_rates.py --once --dry-run   # 수집만 하고 JSON 출력 (푸시·텔레그램 안 함)
python fx_broker_rates.py --test-telegram    # 텔레그램 연결 테스트 발송 (5_텔레그램_테스트.bat)
python fx_broker_rates.py --status           # 자격증명·알림 규칙·마지막 푸시 확인 (비밀값은 가림)
python -m pytest -q tests                    # 단위 테스트 127개
```

주요 옵션: `--interval 3`(최소 3) · `--min-push-interval 10` · `--toss-interval 12` ·
`--rules-sync-interval 30` · `--update-interval-sec 30`(자동 업데이트 확인 주기) · `--no-auto-update` ·
`--bank-rates-interval 60`(은행·시장 환율 갱신 주기, 최소 15) · `--no-bank-rates` ·
`--rules-file PATH` · `--no-remote-rules` · `--no-telegram` ·
`--local-out PATH` · `--state-file PATH` · `--env-file PATH` · `--root DIR` · `--log PATH` · `--http-timeout 10` · `--no-parallel`.

## 은행 8곳 · 시장 환율 자동 갱신 — `data/data/rates.json`

fx-gap 웹앱은 은행 8곳 고시·시장 환율을 `at6dole3-cmyk/fx-gap` **`data` 브랜치의 `data/rates.json`**
(`https://raw.githubusercontent.com/at6dole3-cmyk/fx-gap/data/data/rates.json`)에서 60초마다 읽는다.
원래는 GitHub Actions(`refresh-rates`, `*/5 * * * *`)가 5분마다 만들었는데, 크론이 밀리면 35~45분씩 멈춰서
하나은행 등 은행 환율표가 오래된 값으로 남았다. 그래서 미니 PC가 같은 문서를 60초마다 직접 올린다.

| 항목 | 내용 |
|---|---|
| 실행 | `--loop` 를 켜면 `fx-bank-rates` **데몬 스레드**가 즉시 1회 → 60초(`--bank-rates-interval`, 최소 15)마다 반복. 3초 증권사·텔레그램 루프는 이 스레드를 기다리지 않음(요청 타임아웃 10~20초, 예외는 스레드 안에서 로그만) |
| 수집 | 시장 3통화 = Yahoo Finance chart API(`KRW=X`·`JPYKRW=X`·`EURKRW=X`, `interval=1m&range=1d`) · 은행 8곳 = 마이뱅크 `exchange.mibank.me/bank?bank_cd=…`(0.7초 간격) · 토스·카뱅 = `t.me/s/toss_and_kakaobank` 최신 글 |
| 문서 | `scripts/fetch_rates.py` 와 **같은 schema 1**: `schema`, `generated_at`, `generated_epoch`, `market_source`, `bank_source`, `currencies`, `market`(USD/JPY/EUR), `bank_list`(005 KEB하나 → 023 SC제일 8곳 전체), `toss_kakao`(최신 1건, `toss`/`kakao`/`gap`/`cheaper`/`kind`/`suspect`), `bank_changed` |
| 푸시 | `GET /repos/at6dole3-cmyk/fx-gap/contents/data/rates.json?ref=data` 로 현재 `sha`·문서를 읽어 내용 지문(`generated_at`·`fetched_at` 같은 시각만 다른 부분 제외)이 바뀌었거나 원격 파일이 120초보다 오래됐을 때만 `PUT`(`branch: data`). 값이 그대로면 커밋하지 않음 |
| 충돌 | `409`(Actions 가 동시에 `data` 브랜치를 force push 한 경우)이면 최신 `sha` 를 다시 읽어 1회 재시도. 그 사이 같은 내용이 이미 올라갔으면 `unchanged` 로 종료 |
| 실패 | 은행 1곳·통화 1개 조회 실패 → 직전 고시(원격 문서·직전 성공값)를 그대로 유지해 은행이 표에서 사라지지 않게 함. 시장 USD 와 은행 고시를 모두 못 받으면 그 회차는 건너뜀. GitHub 403/429 → 30초→60→…최대 600초 backoff |
| 흔적 | 성공 시 로그 `은행 환율 푸시: fx-gap data/data/rates.json 갱신 완료 · 은행 8곳 · 시장 3통화 …`, 마지막으로 올린 사본 `fx_bank_rates_last.json`, `--status` 에 스케줄·마지막 푸시 표시. `.env` 는 기존 `GH_PAT`(fx-gap Contents 쓰기) 그대로 사용 |

- `fx-gap` **`main` 브랜치는 건드리지 않는다**(Pages 재빌드 없음). Actions 는 그대로 5분마다 돌며 최신 고시로 덮어쓴다.
- 두 경로가 함께 `data` 브랜치를 쓰므로 `data/rates.json` 의 `generated_epoch` 은 항상 현재 시각이다(웹앱 상태줄 "지연" 표시 방지).

## 코드 자동 업데이트 — `broker-data/fx-broker-rates/fx_broker_rates.py`

미니 PC에 이번 zip을 **한 번만** 덮어쓰면, 이후에는 `work/fx-broker-rates/fx_broker_rates.py` 를 고쳐
GitHub `at6dole3-cmyk/fx-gap` `broker-data` 브랜치에 푸시하기만 해도 미니 PC가 30초 안에 자동으로 받는다.

| 단계 | 동작 |
|---|---|
| 확인 | `--loop` 중 30초마다(`--update-interval-sec 30`) `GET /repos/at6dole3-cmyk/fx-gap/contents/fx-broker-rates/fx_broker_rates.py?ref=broker-data` (`Accept: application/vnd.github.raw`, `GH_PAT` 인증 · 토큰 없거나 401/403 이면 `raw.githubusercontent.com` 으로 우회). `If-None-Match: <etag>` → 변경 없으면 **304**(내려받지 않음, 부하 0) |
| 검증 | 200 이면 현재 파일과 sha256 비교 → 다르면 `ast.parse` + `py_compile.compile(doraise=True)` + 필수 표식(`def main(`, `if __name__ == "__main__":`) 검사. 문법 오류·불완전 다운로드 거부 |
| 교체 | 같은 폴더 임시 파일에 쓰고 한 번 더 컴파일 → 기존 파일을 `fx_broker_rates.py.bak` 로 백업 → `os.replace(tmp, fx_broker_rates.py)` (원자적). `.env`·상태 파일·토큰 캐시는 그대로 |
| 재시작 | 루프 탈출 → PID 파일·잠금 소켓(47831) 정리 → `os.execv(sys.executable, [sys.executable, *sys.argv])`. Windows 에서도 같은 창·같은 인자로 재기동 |
| 실패 | 검증 실패·HTTP 오류·시간 초과면 기존 파일로 계속 동작. 오류 로그는 300초에 한 번만. 거부한 원격 ETag 는 기억해 같은 불량 파일을 반복 다운로드하지 않음 |

- 상태 메타: `fx-broker-rates/version.json` (`version`, `sha256`, `size`, `updated_at`, `path`).
- 끄기: `--no-auto-update` · 대상 파일 지정(시험용): `--update-file PATH`.
- 미니 PC `.bat` 6개는 모두 순수 ASCII + CRLF (`chcp 65001`·`PYTHONUTF8=1` 로 파이썬 한글 출력은 그대로 유지).

## 텔레그램 알림 규칙 — `broker-data/data/telegram_rules.json`

GitHub `at6dole3-cmyk/fx-gap` **branch `broker-data`**, 경로 **`data/telegram_rules.json`** 이 원본이다.
`RulesManager` 가 30초마다 GitHub Contents API(`Accept: application/vnd.github.raw`, `GH_PAT` 인증)로
`If-None-Match: <etag>` 조건 요청을 보내 304 면 그대로, 200 이면 새 규칙을 즉시 적용하고
`fx_telegram_rules_cache.json` 에 캐시한다. 우선순위는 **원격 → 마지막 원격 캐시 → 로컬 `telegram_rules.json` → 내장 기본값**.
로컬 파일에 `"prefer_local": true` 를 넣으면 원격 동기화를 끄고 로컬만 쓴다.

기본값(패키지의 `telegram_rules.json` 과 동일):

```json
{
  "schema": 1, "enabled": true, "cooldown_sec": 60,
  "target_below": {"enabled": false, "value": 1320.0, "broker": "any", "cooldown_sec": 300},
  "target_above": {"enabled": false, "value": 1350.0, "broker": "any", "cooldown_sec": 300},
  "jump_won": {"enabled": false, "threshold_won": 3.0, "broker": "any", "cooldown_sec": 120},
  "broker_gap_won": {"enabled": false, "threshold_won": 3.0, "cooldown_sec": 300},
  "cross_gap_rules": [
    {"id": "kis_vs_kakaobank_2won_morning", "enabled": true, "left": "kis", "right": "kakaobank",
     "min_abs_diff_won": 2.0, "cooldown_sec": 10, "repeat_sec": 10,
     "schedule": {"windows": [{"days": ["mon","tue","wed","thu","fri","sat"],
                               "start": "06:00", "end": "08:50"}]}},
    {"id": "kis_vs_kakaobank_2won_weekend", "enabled": true, "left": "kis", "right": "kakaobank",
     "min_abs_diff_won": 2.0, "cooldown_sec": 60, "repeat_sec": 28800, "notify_on_change": true,
     "schedule": {"windows": [{"days": ["sat"], "start": "09:00", "end": "24:00"},
                               {"days": ["sun"], "start": "00:00", "end": "24:00"},
                               {"days": ["mon"], "start": "00:00", "end": "06:00"}]}},
    {"id": "kis_vs_kakaobank_2won_other", "enabled": true, "left": "kis", "right": "kakaobank",
     "min_abs_diff_won": 2.0, "cooldown_sec": 60, "repeat_sec": 60,
     "schedule": {"windows": [{"days": ["mon","tue","wed","thu","fri"],
                               "start": "08:50", "end": "06:00"},
                               {"days": ["sat"], "start": "08:50", "end": "09:00"}]}},
    {"id": "toss_vs_kakaobank_2won", "enabled": true, "left": "toss", "right": "kakaobank",
     "min_abs_diff_won": 2.0, "cooldown_sec": 60, "repeat_sec": 60},
    {"id": "meritz_vs_kakaobank_3won", "enabled": true, "left": "meritz", "right": "kakaobank",
     "min_abs_diff_won": 3.0, "cooldown_sec": 60, "repeat_sec": 60,
     "schedule": {"windows": [{"days": ["mon","tue","wed","thu","fri"],
                               "start": "09:00", "end": "02:00"}]}}
  ]
}
```

- 한투↔카뱅 2원 갭은 한 주를 세 구간으로 나눠 빈틈·겹침 없이 알린다:
  - `..._morning` 은 **월~토 06:00~08:50 KST** (10초마다 재알림).
  - `..._weekend` 는 **토 09:00 ~ 월 06:00 KST**(토 09:00~24:00 / 일 00:00~24:00 / 월 00:00~06:00, 일요일 06:00~08:50 포함).
    조건이 되면 첫 1회 즉시 알리고, 환율이 바뀌면(쿨다운 60초 후) 다시, 변동이 없으면 **8시간(`repeat_sec` 28800)마다 1회** 알린다(`"notify_on_change": true`).
  - `..._other` 는 **월~금 08:50~익일 06:00 + 토 08:50~09:00 KST** (60초마다 재알림).
  - 세 규칙은 06:00·08:50·09:00 경계에서 겹치거나 비지 않는다. `kis_vs_kakaobank_2won` 하나로는 더 이상 쓰지 않는다.

- `target_below` / `target_above`: `value` 이하/이상 도달. `broker` 는 `any` 또는 `kis`·`meritz`·`kiwoom`·`hana`·`kakaobank`·`toss`.
- `jump_won`: 직전 성공 값 대비 `threshold_won` 이상 순간 변동. `broker` 기본 `any`(증권사 4곳).
- `broker_gap_won`: 증권사 4곳 최고-최저 차이가 `threshold_won` 이상. `brokers` 로 대상 제한 가능.
- `cross_gap_rules`: `|left − right| ≥ min_abs_diff_won`. 메시지에 두 환율, 차이(±), 방향, 시각 포함.
- `schedule`(또는 `active_windows`): 규칙별 요일·시간대 필터(KST). `{"windows": [{"days": ["mon".."fri"], "start": "09:00", "end": "02:00"}], "exclude_dates": ["2026-12-25"]}`.
  `end <= start` 면 자정을 넘어 다음 날 `end` 까지(창을 시작한 요일 기준). `days` 생략 시 매일, `start`/`end` 생략 시 `00:00`/`24:00`.
  시간대 밖에는 알림을 보내지 않고 조건형 규칙의 `active` 상태를 내려, 다음 시간대에 조건이 참이면 다시 알린다. `schedule` 이 없는 규칙은 기존과 같이 24시간 동작.
- `cooldown_sec`: 같은 이벤트 재알림 최소 간격. 조건형 규칙은 조건이 참이 된 순간 한 번 알리고 유지 중에는 반복하지 않으며,
  조건이 꺼졌다가 쿨다운 후 다시 켜지면 다시 알린다. 쿨다운 안의 재진입은 중복으로 보고 누른다. `repeat_sec` 를 주면 유지 중에도 그 간격으로 재알림.
- `notify_on_change`: 조건형 규칙의 선택 옵션(기본 꺼짐). `true` 면 조건이 유지되는 동안에도 환율 숫자(`left_rate`·`right_rate`·`rate` 등, `rule_state[규칙 id].last_values` 에 저장)가 바뀐 순간 쿨다운 경과 후 즉시 다시 알리고, 변동이 없으면 `repeat_sec` 간격으로 다시 알린다.
- 값은 `number` 하나만 적어도 된다(예: `"target_below": 1320`). 이름 별칭(`한투`→kis, `카뱅`→kakaobank, `토스`→toss 등) 지원.
- 텔레그램 전송: `POST https://api.telegram.org/bot<token>/sendMessage`(`chat_id`, 평문 `text`, `disable_web_page_preview`).
  전송 실패 시 규칙 상태를 되돌리고 30초 뒤 재시도(토큰·오류 문자열은 로그에 남기지 않음).
- **텔레그램 답장(확인) 시 반복 알림 멈춤**: `--loop` 이 `GET .../getUpdates`(`timeout=0`, 기본 3초 간격)로 봇 방의 새 메시지를 확인한다.
  `TELEGRAM_CHAT_ID` 와 같은 방에서 온 메시지는 내용을 가리지 않고 확인(ack)으로 보고(`/start`·`/help` 만 안내 답장만),
  현재 활성/마지막 알림 규칙의 현재 환율 시그니처(`left_rate`·`right_rate`·`rate` 등)를 `rule_state[규칙 id].acked` 에 저장한 뒤
  `✅ 확인됨 — 환율 변동 전까지 반복 알림을 멈춥니다.` 답장을 1회 보낸다.
  `acked` 가 있는 동안에는 환율이 그대로인 한 `repeat_sec` 반복 알림을 보내지 않는다.
  관여 환율이 **0.01원이라도 바뀌면**(허용 오차 없음, 소수점 둘째 자리 비교) `acked` 를 해제하고 즉시 다시 알린 뒤 새 기준으로 반복을 재개한다.
  (조건이 꺼지면 `acked` 도 해제.) 처리한 `update_id + 1` 은 상태 파일 `tg_offset` 에 저장해 중복 처리하지 않으며,
  처음 켤 때는 `offset=-1` 로 최신 1건만 조회하고 `tg_start_epoch` 이전 `date` 의 과거 메시지는 무시한다.
  409(다른 getUpdates 충돌)·429(`retry_after`)·네트워크 오류는 백오프만 걸고 환율 감시 루프는 계속 돈다.
  끄려면 `--no-telegram-poll`, 확인 주기는 `--tg-poll-interval 초`(기본 3).

## 올라가는 JSON (`broker-data/data/broker_rates.json`)

```json
{
 "schema": 1,
 "generated_at": "2026-12-20T16:30:00+09:00",
 "generated_epoch": 1797751800,
 "source": "미니 PC · 증권사 Open API",
 "currency": "USD",
 "brokers": [
  {"id": "meritz", "name": "메리츠증권", "name_en": "Meritz Securities", "supported": true,
   "status": "ok", "rate": 1342.3, "rate_kind": "applied",
   "rate_label": "적용환율(매도)", "rate_label_en": "Applied rate",
   "quote_date": "2026-12-21", "quote_time": "09:03:00",
   "quoted_at": "2026-12-21T09:03:00+09:00", "api": "GET /forex/v1/rates",
   "message": "매매기준율 1,340.90 · 적용 매수 1,342.30"}
 ],
 "webull": {
  "symbol": "USDKRW", "status": "ok",
  "price": 1338.4, "prev": 1333.91, "change": 4.49, "pct": 0.34,
  "open": 1334.43, "high": 1338.56, "low": 1333.29,
  "quote_at": "2026-12-25T16:38:43+09:00", "quote_epoch": 1798184323,
  "maker": "REFINITIV GFX", "fetched_at": "2026-12-25T16:45:01+09:00", "message": ""
 }
}
```

- `status`: `ok` | `no_key`(그 증권사 키 없음) | `error`(조회 실패, `message` 에 사유)
- `rate_kind`: `base`(기준환율) | `applied`(환전 적용환율) | `quote`(환율 시세) | `daily`(일별 환율)
- 카뱅·토스 값은 웹앱 푸시 JSON 에 넣지 않고 텔레그램 규칙 판정에만 쓴다.
- `webull`: 위불(Webull) USDKRW 시세(표시 전용). `price` 현재가, `prev` 전일 종가(`preClose`), `change` 전일 대비, `pct` 등락률(%), `quote_at` 시세 시각(KST), `fetched_at` 미니 PC 가 마지막으로 받은 시각. 실패 시 `status: "error"` 와 `message`. `doc_fingerprint` 가 이 값들(시각 제외)을 포함해 바뀌면 푸시한다.
- `kis_probe`(2027-01-02 임시 진단): 한투 미검증 FX 엔드포인트 4개(`tttc0869r` TTTC0869R · `ctrp6504r` CTRP6504R · `ttts3007r` TTTS3007R · `hhdfs76200200` HHDFS76200200)를 60초 캐시로 읽기 전용 조회한 참고값. 각 항목은 `status` 와 환율 숫자만 담고(`usd_frst_bltn_exrt`·`frst_bltn_exrt`·`output3_rates`·`exrt`·`t_rate`·`p_rate`), 실패 시 짧은 `error`. 기존 `kis` 대표값·텔레그램 규칙 판정에는 쓰지 않으며 확인이 끝나면 제거한다. 키·계좌번호·잔고·보유종목은 싣지 않는다.

## 문제 해결

- `TELEGRAM_BOT_TOKEN 이 .env 에 없어 알림을 보내지 못했습니다` → 기존 런처 `.env` 에 `TELEGRAM_BOT_TOKEN=...` 추가 후 `5_텔레그램_테스트.bat`
- `GH_PAT 이 없어 푸시하지 못했습니다` → 기존 런처 `.env` 의 `GH_PAT` 확인 (`data/rates.json` 커밋도 같은 `GH_PAT` 사용)
- `! 은행 환율 갱신: GitHub rates.json 커밋 실패(HTTP 403) …` → `GH_PAT` 에 fx-gap 저장소 Contents: Read and write 권한 필요. 403·429 면 30초부터 최대 600초 backoff 하며 3초 증권사 감시는 계속
- `GitHub 파일 커밋 실패(HTTP 403) …` → 토큰이 fine-grained 라면 fx-gap 저장소 Contents: Read and write 권한 / 403·429 면 자동 backoff
- `한투 토큰 발급 제한(HTTP 403) — 65초 후 재시도` → 정상 동작(1분 1회 제한 회피). 65초 뒤 자동 재시도
- `하나증권 no_key` → `.env` 에 `HANA_APP_KEY` / `HANA_APP_SECRET` 추가 후 `4_환율연동_상태.bat`
- 로그: `fx_broker_rates.log` (1MB 넘으면 뒤쪽만 남김) · 마지막 수집본 `fx_broker_rates_last.json` · 마지막 은행 환율 푸시본 `fx_bank_rates_last.json` · 상태 `fx_broker_rates_state.json`

## 파일

```
fx_broker_rates.py              수집·변동 푸시·텔레그램 알림·원격 규칙 동기화·자동 업데이트·은행/시장 환율 갱신 본체
version.json                    자동 업데이트용 버전·sha256 메타
telegram_rules.json             알림 규칙 로컬 폴백(원본은 broker-data/data/telegram_rules.json)
1_환율연동_시작.bat              3초 반복 시작(최소화 창 · 30초마다 자동 업데이트 확인)
2_지금한번_실행.bat              지금 1회 실행
3_환율연동_중지.bat              반복 실행 중지(pid 파일)
4_환율연동_상태.bat              상태 확인(자격증명·텔레그램·규칙·마지막 푸시)
5_텔레그램_테스트.bat            텔레그램 테스트 발송
README_사용법.txt               미니 PC용 안내
tests/test_fx_broker_rates.py   기본 단위 테스트 16개
tests/test_upgrade.py           업그레이드 단위 테스트 29개
tests/test_rule_schedule.py     규칙별 요일·시간대 필터 단위 테스트 11개
tests/test_weekend_notify.py    주말(토 09:00~월 06:00) 알림·notify_on_change 단위 테스트 13개
tests/test_auto_update.py       자동 업데이트 단위 테스트 18개
tests/test_telegram_ack.py      텔레그램 답장(확인) 시 반복 중지 단위 테스트 18개
tests/test_bank_rates.py        은행 8곳·시장 환율(data/rates.json) 갱신 단위 테스트 22개
tests/test_webull.py            위불(Webull) USDKRW 수집·파싱 단위 테스트 25개
```
