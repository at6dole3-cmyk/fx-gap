# 실시간 환율 · 8개 은행 GAP 비교 (fx-gap) — 개인용·비공개

달러(USD-KRW)·엔화(JPY-KRW 100엔)·유로(EUR-KRW) **실시간 시장 환율**과
KEB하나·국민·기업·우리·신한·NH농협·부산·SC제일 **8개 은행 기준환율**, 텔레그램 공개 채널 `@toss_and_kakaobank`의 **토스뱅크·카카오뱅크 달러 환율**을 한 화면에서 비교하는 개인용 웹앱입니다.

- 라이브: https://at6dole3-cmyk.github.io/fx-gap/ (잠금 화면 → 개인 접근 키 필요)
- 저장소: https://github.com/at6dole3-cmyk/fx-gap
- **비공개 처리(2026-12-20)**: `noindex, nofollow`, `robots.txt` 전면 Disallow, `sitemap.xml` 삭제, 루트 홈·다른 앱의 링크 제거, AdSense·GA4 제거. 잠금 해제 키는 저장소에 적지 않으며 `assets/app.js`에는 SHA-256 해시만 둔다(`?k=<키>` 또는 잠금 화면 입력, localStorage 유지). 정적 GitHub Pages라 서버 인증이 아니라 프런트 잠금임에 주의.

## 화면

- **토스 · 카카오뱅크 달러 환율 카드**(상단, 전체 보기·달러 탭): 텔레그램 공개 채널 `@toss_and_kakaobank`의 **가장 최신** 토스·카뱅 환율, 토스-카뱅 갭(원), 방향(🟡 토스 쌈 / 🔵 카뱅 쌈), 게시 시각·확인 시각만 표시한다. 과거 이력 목록과 하나은행 대비 차이는 2026-12-20 사용자 지시로 제거했다. 갭 20원 이상인 글은 봇 오류(이상치)로 보고 제외한다.
- **위불(Webull) 달러 환율 카드**(토스·카뱅 카드 아래, 전체 보기·달러 탭, 2026-12-25 추가): Webull 공개 시세 API의 USD/KRW 시세(`USDKRW`, Refinitiv GFX)를 **미니 PC가 3초마다 대신 읽어** `broker-data/data/broker_rates.json` 의 `webull` 필드에 싣고, 화면은 그 파일을 **5초마다** 확인해 현재가·전일 대비·등락률·고가/저가/전일/시가·시세 시각(초)·Yahoo 대비 차이를 보여 준다. 받지 못하거나 위불 조회가 실패(`webull.status: "error"`)하면 직전 정상값과 시각을 그대로 두고 빨간 `조회 불가` 배지와 안내 줄을 띄우며 5→10→20→40→60초 간격으로 다시 시도한다. 직전 정상값은 `localStorage(fxgap.webull.v1)`에도 남겨 새로고침 직후에도 보존한다. 전일 종가 기준은 `preClose`다.
- 통화 탭(전체 / 달러 / 엔화 100엔 / 유로) — 첫 화면은 3통화 전체
- 통화별 시세 카드: 현재가·전일 대비·등락률·고가/저가·시세 시각
- 은행 표: **은행 | 기준환율 | GAP | 현찰 살 때 | 현찰 팔 때 | 기준일자 | 기준시간**
  - GAP = 시장 환율 − 은행 기준환율 (마이너스 파랑 / 플러스 빨강)
  - 현찰 살 때 최저 은행 `살 때 유리`, 현찰 팔 때 최고 은행 `팔 때 유리` 배지
- 새로고침 버튼 + **자동 갱신 5초**(일시정지/재개 버튼). 화면이 보일 때만 동작하고, 연속 실패 시 5→10→20→40→60초 지수 백오프
- **증권사 기준환율 (달러)** — 8개 은행 표 아래에 메리츠·한국투자·키움·하나증권의 원/달러 기준환율을 GAP·구분·고시 시각과 함께 표시(달러 USD 섹션에만). 미니 PC가 5분마다 각 증권사 Open API에서 기준환율만 읽어 `broker-data` 브랜치로 올린다
- 우대율 환전 계산기: 통화·살 때/팔 때·금액·우대율(0~100%) → 8개 은행 적용환율과 필요/받는 원화 비교

## 데이터가 오는 길

| 값 | 출처 | 갱신 |
|---|---|---|
| 시장 환율 (USD/JPY/EUR) | Yahoo Finance (프록시는 spark API 1회, 스냅샷은 chart API) | 프록시 5초(light) / 스냅샷 5분 수집 |
| 토스·카뱅 달러 환율 | 텔레그램 공개 미리보기 `https://t.me/s/toss_and_kakaobank` HTML 파싱 | 프록시 5초(light) / 스냅샷 Actions 수집 |
| 은행 고시 | 마이뱅크 `exchange.mibank.me/bank?bank_cd=…` (8개 은행) | 프록시는 5분 캐시, 브라우저 직접 수집, Actions 수집 |
| 기준환율(매매기준율) | `(현찰 살 때 + 현찰 팔 때) / 2` — 은행 고시 두 값의 중간값 | 위와 같음 |
| 증권사 기준환율 (USD) | 미니 PC가 메리츠(`GET /forex/v1/rates` → `deal_stnd_exrt`) · 한국투자(`TTTC2101R` → `bass_exrt`, 실패 시 `TTTC0869R` `usd_frst_bltn_exrt` 미국 최초고시 기준환율, 둘 다 실패 시 `FHKST03030100` 원/달러 시세) · 키움(`ust21120` `crnc_rt` 기준환율, 실패 시 `ust31301` 환전 적용환율) · 하나(`POST /v1/overseas/markets/candles/daily` FX `USDKRWSMBS` 일별 종가) Open API 호출 | 미니 PC에서 5분마다 → `broker-data` 브랜치 `data/broker_rates.json` |
| 위불(Webull) 달러 환율 | 미니 PC가 Webull 공개 시세 API `https://quotes-gw.webullfintech.com/api/bgw/quote/realtime?ids=913344371&includeSecu=1&includeQuote=1&more=1` (`USDKRW`, Refinitiv GFX) 호출 → `broker-data` 브랜치 `data/broker_rates.json` 의 `webull` 필드 | 미니 PC 3초 주기·변동 시 푸시(최소 10초) → 화면은 5초마다 그 파일 확인. 실패 시 5→10→20→40→60초 백오프 |

- **브라우저 직접 수집**: 스냅샷이 10분 넘게 오래되면 페이지가 마이뱅크 은행별 고시를 직접 받아온다(마이뱅크는 CORS `*` 허용). 새로고침 버튼을 누르면 즉시 다시 받아온다. 그래서 은행 표는 GitHub 스케줄이 밀려도 계속 최신이다.
- **시장 시세는 스냅샷에 실린 Yahoo 값**을 쓴다(브라우저에서 Yahoo는 CORS로 막힘). 시세 시각을 카드에 표시하고, 60분 넘게 지난 값이면 표 아래에 `시세 기준·이후 변동 미반영`을 붙인다.
- **위불(Webull) 시세는 미니 PC가 대신 읽는다**: Webull 공개 API는 요청에 Chrome의 `priority: u=1, i` 헤더가 붙으면 `access-control-allow-origin` 을 빼고 응답해 브라우저 직접 fetch가 CORS로 막힌다(2026-12-25 실측 · 같은 요청도 헤더가 없으면 `*`). 그래서 `fx-broker-rates` 미니 PC가 3초 루프의 `collect()` 에서 증권사 조회와 병렬로 Webull API(응답 `close`·`change`·`changeRatio`(`0.0034`=+0.34%)·`preClose`·`open`·`high`·`low`·`tradeTime`(UTC `+0000`)·`quoteMaker`)를 읽어 `broker_rates.json` 의 `webull` 필드로 올린다(값·시각이 바뀌면 기존 푸시에 함께 실림). 화면은 `state.brokers` 갱신(60초, 증권사 표)과 별개로 그 파일을 5초마다 읽어 `webull` 만 갱신한다. 실패·누락·비정상 값(500원 미만/3,000원 초과)이면 `state.webull`의 직전 정상값을 지키고 `조회 불가`를 표시하며, 성공하면 다시 5초 주기로 돌아온다. 위불 카드는 다른 카드·은행 표·증권사 표·알림·텔레그램 푸시와 코드 경로가 분리돼 있어 위불이 실패해도 나머지 화면은 그대로 동작한다. 이용자가 `달러 USD`·`전체 보기` 탭을 보고 있을 때만 요청한다(엔화·유로 탭에서는 쉬는).
- **실시간 프록시(Apps Script)는 `?light=1` 모드**를 쓴다: Yahoo spark 1회 + 텔레그램 1회 = UrlFetch 2회/요청. 5초 폴링은 하루 20,000회 한도 안에서 쓰도록 화면을 볼 때만 돌고, 프록시가 연속 실패하면 60초까지 백오프하며 스냅샷으로 내려간다. 은행 고시(마이뱅크 8회)는 프록시에서 5분간 CacheService 캐시. 병합 로직은 `assets/app.js`의 `apply()` 참고.

- 깃허브 스케줄은 부하가 크면 실행을 건너뛴다(공개 저장소의 `*/5` 워크플로가 하루 수십 번만 도는 사례가 보고됨). 5초 시세는 Apps Script 프록시가 담당한다.
- `data/rates.json` — 사이트가 읽는 스냅샷. `.github/workflows/refresh.yml`이 **5분마다** `data` 브랜치에 단일 커밋으로 밀어 넣고(force push, Pages 빌드 없음), 사이트는 `raw.githubusercontent.com/.../data/data/rates.json`을 읽는다. 실패하면 같은 출처의 `data/rates.json`(main, 마지막 은행 고시 변동 시점)으로 되돌아간다.
- `main` 커밋은 **은행 고시가 실제로 바뀐 때만** 일어난다(Pages 빌드 10회/시간 한도 보호).
- **증권사 기준환율 `data/broker_rates.json`**: 사이트는 `raw.githubusercontent.com/.../broker-data/data/broker_rates.json`을 먼저 읽고, 없으면 같은 출처의 `data/broker_rates.json`(main, '연동 대기' 기본값)으로 떨어진다. `broker-data` 브랜치는 미니 PC 스크립트(`minipc/fx_broker_rates.py`)가 GitHub Contents API로 갱신하며 main·Pages 빌드는 건드리지 않는다. **API 키·시크릿·계좌번호는 JSON에 넣지 않고 숫자·종류·시각·상태만 올린다.**
- `projects/ipo-calc`, `projects/electric-exam-hub`는 건드리지 않는다.

## 화면 옵션

- `?cur=USD|JPY|EUR` — 특정 통화만 보기
- `?theme=dark` — 기기 설정과 무관하게 다크 테마 강제 (기본은 기기 설정을 따름)
- `?lang=ko|en` — 화면 언어
- `?k=<개인 접근 키>` — 잠금 해제 링크(키는 저장소·README에 적지 않음). 한 번 열면 localStorage(`fxgap.unlock`)에 해제 표시가 남고 주소의 `k`는 지워진다. 푸터 `🔒 잠금`으로 다시 잠글 수 있다.

## 비공개·잠금

- `index.html`·`privacy.html`: `<meta name="robots" content="noindex, nofollow, noarchive">`
- `robots.txt`: `User-agent: * / Disallow: /`, `sitemap.xml` 삭제
- 상단 토스·카뱅 카드와 기본 화면은 잠금 전에는 불러오지 않는다. 다만 **서버 인증이 아닌 프런트 잠금**이며, GitHub Pages·공개 저장소의 한계상 소스와 `data` 브랜치 JSON은 직접 주소를 알면 읽을 수 있다(데이터 용량·실질 보안은 아님).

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
manifest.webmanifest / robots.txt (sitemap.xml 은 비공개 처리로 삭제)
```

## 비공개 처리(2026-12-20)

- 루트 홈(`at6dole3-cmyk.github.io`)의 소개 카드·푸터 링크·sitemap에서 제거
- `gaja-korea`의 fx-gap 링크 제거(데이터 피드 자체는 그대로 사용)
- `fx-gap`: noindex + robots Disallow + sitemap 삭제 + 외부 푸터 링크·AdSense·GA4 제거 + 프런트 잠금
- GitHub Actions 스냅샷(`data` 브랜치)은 `gaja-korea`가 환율 피드로 계속 읽으므로 유지한다.

## 주의

- 은행 고시는 주말·공휴일에도 금요일 마지막 고시가 유지된다. 표의 기준시간이 오래된 은행은 실제 창구 환율과 차이가 날 수 있다.
- Yahoo Finance의 전일 종가 기준은 증권·은행 앱과 달라 등락폭이 조금 다르게 보일 수 있다.
- 수집원(마이뱅크·Yahoo)의 HTML/응답 구조가 바뀌면 파서 수정이 필요하다.
