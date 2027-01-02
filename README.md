# 실시간 환율 · 8개 은행 GAP 비교 (fx-gap)

달러(USD-KRW)·엔화(JPY-KRW 100엔)·유로(EUR-KRW) **실시간 시장 환율**과
KEB하나·국민·기업·우리·신한·NH농협·부산·SC제일 **8개 은행 기준환율**을 한 화면에서 비교하는 무료 웹앱입니다.

- 라이브: https://at6dole3-cmyk.github.io/fx-gap/
- 저장소: https://github.com/at6dole3-cmyk/fx-gap

## 화면

- 통화 탭(전체 / 달러 / 엔화 100엔 / 유로) — 첫 화면은 3통화 전체
- 통화별 시세 카드: 현재가·전일 대비·등락률·고가/저가·시세 시각
- 은행 표: **은행 | 기준환율 | GAP | 현찰 살 때 | 현찰 팔 때 | 기준일자 | 기준시간**
  - GAP = 시장 환율 − 은행 기준환율 (마이너스 파랑 / 플러스 빨강)
  - 현찰 살 때 최저 은행 `살 때 유리`, 현찰 팔 때 최고 은행 `팔 때 유리` 배지
- 새로고침 버튼 + **자동 갱신 30초** 토글(화면이 보일 때만 동작)
- **증권사 기준환율 (달러)** — 8개 은행 표 아래에 메리츠·한국투자·키움·하나증권의 원/달러 기준환율을 GAP·구분·고시 시각과 함께 표시(달러 USD 섹션에만). 미니 PC가 5분마다 각 증권사 Open API에서 기준환율만 읽어 `broker-data` 브랜치로 올린다
- 우대율 환전 계산기: 통화·살 때/팔 때·금액·우대율(0~100%) → 8개 은행 적용환율과 필요/받는 원화 비교

## 데이터가 오는 길

| 값 | 출처 | 갱신 |
|---|---|---|
| 시장 환율 (USD/JPY/EUR) | Yahoo Finance chart API (`KRW=X`, `JPYKRW=X`, `EURKRW=X`) | 5분마다 수집(시세 자체는 실시간 값) |
| 은행 고시 | 마이뱅크 `exchange.mibank.me/bank?bank_cd=…` (8개 은행) | 5분마다 수집 |
| 기준환율(매매기준율) | `(현찰 살 때 + 현찰 팔 때) / 2` — 은행 고시 두 값의 중간값 | 위와 같음 |
| 증권사 기준환율 (USD) | 미니 PC가 메리츠(`GET /forex/v1/rates` → `deal_stnd_exrt`) · 한국투자(`TTTC2101R` → `bass_exrt`, 실패 시 `TTTC0869R` `usd_frst_bltn_exrt` 미국 최초고시 기준환율, 둘 다 실패 시 `FHKST03030100` 원/달러 시세) · 키움(`ust21120` `crnc_rt` 기준환율, 실패 시 `ust31301` 환전 적용환율) · 하나(`POST /v1/overseas/markets/candles/daily` FX `USDKRWSMBS` 일별 종가) Open API 호출 | 미니 PC에서 5분마다 → `broker-data` 브랜치 `data/broker_rates.json` |

- **브라우저 직접 수집**: 스냅샷이 10분 넘게 오래되면 페이지가 마이뱅크 은행별 고시를 직접 받아온다(마이뱅크는 CORS `*` 허용). 새로고침 버튼을 누르면 즉시 다시 받아온다. 그래서 은행 표는 GitHub 스케줄이 밀려도 계속 최신이다.
- **시장 시세는 스냅샷에 실린 Yahoo 값**을 쓴다(브라우저에서 Yahoo는 CORS로 막힘). 시세 시각을 카드에 표시하고, 60분 넘게 지난 값이면 표 아래에 `시세 기준·이후 변동 미반영`을 붙인다.
- 깃허브 스케줄은 부하가 크면 실행을 건너뛴다(공개 저장소의 `*/5` 워크플로가 하루 수십 번만 도는 사례가 보고됨). 시장 시세를 촘촘히 갱신하려면 아래 Apps Script 프록시를 붙이는 쪽이 확실하다.
- `data/rates.json` — 사이트가 읽는 스냅샷. `.github/workflows/refresh.yml`이 **5분마다** `data` 브랜치에 단일 커밋으로 밀어 넣고(force push, Pages 빌드 없음), 사이트는 `raw.githubusercontent.com/.../data/data/rates.json`을 읽는다. 실패하면 같은 출처의 `data/rates.json`(main, 마지막 은행 고시 변동 시점)으로 되돌아간다.
- `main` 커밋은 **은행 고시가 실제로 바뀐 때만** 일어난다(Pages 빌드 10회/시간 한도 보호).
- **증권사 기준환율 `data/broker_rates.json`**: 사이트는 `raw.githubusercontent.com/.../broker-data/data/broker_rates.json`을 먼저 읽고, 없으면 같은 출처의 `data/broker_rates.json`(main, '연동 대기' 기본값)으로 떨어진다. `broker-data` 브랜치는 미니 PC 스크립트(`minipc/fx_broker_rates.py`)가 GitHub Contents API로 갱신하며 main·Pages 빌드는 건드리지 않는다. **API 키·시크릿·계좌번호는 JSON에 넣지 않고 숫자·종류·시각·상태만 올린다.**
- `projects/ipo-calc`, `projects/electric-exam-hub`는 건드리지 않는다.

## 화면 옵션

- `?cur=USD|JPY|EUR` — 특정 통화만 보기
- `?theme=dark` — 기기 설정과 무관하게 다크 테마 강제 (기본은 기기 설정을 따름)
- `?lang=ko|en` — 화면 언어. `?lang=en`으로 영문 화면을 바로 열고, 토글로 바꾼 언어는 `localStorage`(`fxgap.lang`)에 저장된다. 예: https://at6dole3-cmyk.github.io/fx-gap/?lang=en

## 언어(한국어/영문)

- 헤더 새로고침·자동 갱신 옆 `KO / EN` 토글로 전환한다. `<html lang>`, `<title>`, 설명·OG 메타, 화면 문구, 은행명, 표 헤더, 배지, 계산기, 면책·푸터가 함께 바뀐다.
- 문구는 `assets/app.js`의 `I18N.ko` / `I18N.en` 사전에 모여 있고, 정적 문구는 `index.html`의 `data-i18n`·`data-i18n-html`·`data-i18n-title`·`data-i18n-aria` 속성으로 연결된다.
- 시장 시세 출처는 카드마다 `출처: Yahoo Finance`(영문 `Source: Yahoo Finance`)로 적는다.

## 실시간 JSONP 프록시(선택)

브라우저에서 Yahoo/마이뱅크를 직접 부르면 CORS에 막히므로, 더 잦은 갱신이 필요하면 Google Apps Script 웹앱을 프록시로 붙인다.
`apps-script/Code.gs` + `apps-script/배포방법.md` 참고. 배포 후 `index.html`의

```html
<script>window.FX_CONFIG = { liveJsonp: "https://script.google.com/macros/s/…/exec" };</script>
```

에 URL을 넣으면 `assets/app.js`가 30초마다 이 엔드포인트를 먼저 시도하고, 실패하면 스냅샷으로 자동 복귀한다.

## 파일

```
index.html            화면
assets/style.css      스타일 (다크/라이트 자동)
assets/app.js         데이터 로딩·렌더·계산기
data/rates.json       스냅샷
data/broker_rates.json  증권사 기준환율 스냅샷(기본값 '연동 대기' · 실제값은 broker-data 브랜치)
minipc/fx_broker_rates.py  미니 PC 5분 수집·푸시 스크립트(표준 라이브러리만 · 키는 .env 에만)
minipc/README.md      증권사별 API·.env·사용법
scripts/fetch_rates.py 수집기 (Actions에서 실행, 로컬 테스트 가능)
.github/workflows/refresh.yml  5분 주기 갱신
apps-script/Code.gs   선택: JSONP 프록시
privacy.html          개인정보처리방침
manifest.webmanifest / sitemap.xml / robots.txt
```

## SEO·수익화

GA4 `G-SS4XHXTT4M`, AdSense `ca-pub-5570971405350442`, 네이버 서치어드바이저 메타,
JSON-LD(`WebApplication`·`FAQPage`), `sitemap.xml`, `robots.txt` 포함.

## 주의

- 은행 고시는 주말·공휴일에도 금요일 마지막 고시가 유지된다. 표의 기준시간이 오래된 은행은 실제 창구 환율과 차이가 날 수 있다.
- Yahoo Finance의 전일 종가 기준은 증권·은행 앱과 달라 등락폭이 조금 다르게 보일 수 있다.
- 수집원(마이뱅크·Yahoo)의 HTML/응답 구조가 바뀌면 파서 수정이 필요하다.
