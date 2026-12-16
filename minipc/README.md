# fx-gap 증권사 기준환율 — 미니 PC 5분 연동 (fx-broker-rates)

미니 PC에서 **5분마다** 메리츠증권 · 한국투자증권 · 키움증권 · 하나증권 Open API로
**원/달러 기준환율만** 읽어 `fx-gap` 공개 저장소의 `broker-data` 브랜치
`data/broker_rates.json` 으로 올리는 경량 스크립트. `https://at6dole3-cmyk.github.io/fx-gap/`
의 달러(USD) 8개 은행 표 아래 **증권사 기준환율** 표가 이 파일을 읽는다.

- 표준 라이브러리만 사용(pip install 불필요) · Windows / macOS / Linux 공용
- **API 키·시크릿·계좌번호는 미니 PC `.env` 에만** 있고 올리는 JSON 에는 숫자·시각·상태만 들어간다
- `fx-gap` main(페이지)에는 커밋하지 않는다 → GitHub Pages 재빌드 없음

## 증권사별로 읽는 공식 API

| 증권사 | 1순위 (기준환율) | 실패 시 대체 | 환경변수 |
|---|---|---|---|
| 메리츠증권 | `GET /forex/v1/rates?stnd_date=YYYYMMDD&crcd=USD` → `deal_stnd_exrt` (매매기준율). 자료 없음(5820)이면 최대 8일 전까지 | — | `MERITZ_APP_KEY` `MERITZ_APP_SECRET` (`MERITZ_MAC_ADDRESS` 선택) |
| 한국투자증권 | `GET /uapi/overseas-stock/v1/trading/foreign-margin` (TTTC2101R) → 미국 행 `bass_exrt` (기준환율) | `GET /uapi/overseas-price/v1/quotations/inquire-daily-chartprice` (FHKST03030100, `FID_COND_MRKT_DIV_CODE=X`, `FX@KRWKFTC`) → `ovrs_nmix_prpr` (원/달러 시세) | `KIS_APP_KEY` `KIS_APP_SECRET` `KIS_CANO` (`KIS_ACNT_PRDT_CD`, 기본 01) |
| 키움증권 | `POST /api/us/acnt` api-id `ust21120` (`exrt_tp=0` 기준환율) → `result_list[].crnc_rt` | `POST /api/us/exchange` api-id `ust31301` (`exch_tp=1` 환율 조회) → `spcl_bf_exrt`/`aplc_exrt` (환전 적용환율 · 달러 살 때) | `KIWOOM_APP_KEY` `KIWOOM_APP_SECRET` |
| 하나증권 | `POST /v1/overseas/markets/candles/daily` (`symbol_type=FX`, `symbol=USDKRWSMBS`) → 최신 `close_price` (원/달러 일별 종가) | `POST /v1/domestic/markets/fx-rates/daily` → `fx_rates[0].exchange_rate` | `HANA_APP_KEY` `HANA_APP_SECRET` (또는 `HANA_CLIENT_ID` `HANA_CLIENT_SECRET`) |

- 한국투자·키움·메리츠 토큰은 메모리에 캐시(`--loop` 실행 중 재사용).
- 하나증권은 새 토큰을 받으면 이전 토큰이 폐기되는 규칙이라 토큰을 캐시하고, 401(`EGW00121`)이면 한 번만 재발급한다.
- 푸시는 GitHub Contents API(`GH_PAT` 또는 `GITHUB_TOKEN`)로 `at6dole3-cmyk/fx-gap` 의 `broker-data` 브랜치에만 쓴다.
  브랜치나 파일이 없으면 `main` HEAD 에서 브랜치를 만들고 첫 파일을 커밋한다.

## .env 찾는 순서

1. 프로세스 환경변수(최우선)
2. `FX_BROKER_ENV_FILE` 로 지정한 파일
3. 이 스크립트 폴더의 `.env`
4. 상위(미니 PC 폴더)의 `.env`
5. 같은 상위 폴더의 형제 폴더들 `.env` (이름에 merit·launcher·magic·split·momentum·kis·kiwoom·hana·fx 가 들어간 폴더를 먼저)
   — 기존 `meritz-minipc-launcher/.env`, `magic-split-4engine-launcher/.env`, `kis-us-launcher/.env` 를 그대로 읽는다.

하나증권 키는 기존 런처 `.env` 맨 아래에 `HANA_APP_KEY=...`, `HANA_APP_SECRET=...` 두 줄을 붙여 넣거나,
이 폴더의 `.env` 에 넣으면 된다. `--loop` 는 회차마다 `.env` 를 다시 읽으므로 키를 새로 넣으면 바로 반영된다.

## 사용

```bash
python fx_broker_rates.py --loop             # 5분마다 반복 (1_환율연동_시작.bat)
python fx_broker_rates.py --once             # 지금 1회 수집·푸시
python fx_broker_rates.py --once --dry-run   # 수집만 하고 JSON 출력 (푸시 안 함)
python fx_broker_rates.py --status           # 자격증명·마지막 수집 확인 (비밀값은 가림)
python -m pytest -q tests                    # 단위 테스트 16개
```

`--local-out PATH`, `--env-file PATH`, `--root DIR`, `--interval SEC`, `--log PATH` 옵션.

## 올라가는 JSON (`data/broker_rates.json`)

```json
{
 "schema": 1,
 "generated_at": "2026-12-16T15:05:00+09:00",
 "generated_epoch": 1797401100,
 "source": "미니 PC · 증권사 Open API",
 "currency": "USD",
 "brokers": [
  {"id": "meritz", "name": "메리츠증권", "name_en": "Meritz Securities", "supported": true,
   "status": "ok", "rate": 1325.4, "rate_kind": "base",
   "rate_label": "매매기준율", "rate_label_en": "Base rate",
   "quote_date": "2026-12-16", "quote_time": "14:50:00",
   "quoted_at": "2026-12-16T14:50:00+09:00", "api": "GET /forex/v1/rates", "message": ""}
 ]
}
```

- `status`: `ok` | `no_key`(그 증권사 키 없음) | `error`(조회 실패, `message` 에 사유)
- `rate_kind`: `base`(기준환율) | `applied`(환전 적용환율) | `quote`(환율 시세) | `daily`(일별 환율)
- 증권사마다 고시 기준이 달라 `rate_label` 을 함께 보낸다. 하나증권 일봉은 날짜만 있어 `quote_time`/`quoted_at` 이 비고 `quote_date` 만 있다.

## 문제 해결

- `GH_PAT 이 없어 푸시하지 못했습니다` → 기존 런처 `.env` 의 `GH_PAT` 확인
- `GitHub 파일 커밋 실패(HTTP 403) … fx-gap 저장소 Contents 쓰기 권한이 필요`
  → 토큰이 fine-grained 라면 fx-gap 저장소를 선택하고 Contents: Read and write 권한을 준다
- `하나증권 no_key` → `.env` 에 `HANA_APP_KEY` / `HANA_APP_SECRET` 추가 후 `4_환율연동_상태.bat`
- 로그: `fx_broker_rates.log` (1MB 넘으면 뒤쪽만 남김) · 마지막 수집본 `fx_broker_rates_last.json`

## 파일

```
fx_broker_rates.py          수집·푸시 본체
1_환율연동_시작.bat          5분 반복 시작(최소화 창)
2_지금한번_실행.bat          지금 1회 실행
3_환율연동_중지.bat          반복 실행 중지(pid 파일)
4_환율연동_상태.bat          상태 확인
README_사용법.txt           미니 PC용 안내
tests/test_fx_broker_rates.py  단위 테스트
```
