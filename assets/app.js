/* fx-gap — 실시간 환율 · 8개 은행 GAP 비교 */
(function () {
  'use strict';

  var cfg = window.FX_CONFIG || {};
  var SNAPSHOT_LOCAL = 'data/rates.json';
  var SNAPSHOT_LIVE = cfg.liveSnapshot || 'https://raw.githubusercontent.com/at6dole3-cmyk/fx-gap/data/data/rates.json';
  var BROKER_SNAPSHOT_LOCAL = 'data/broker_rates.json';
  var BROKER_SNAPSHOT_LIVE = cfg.brokerSnapshot || 'https://raw.githubusercontent.com/at6dole3-cmyk/fx-gap/broker-data/data/broker_rates.json';
  /* 위불(Webull) USDKRW 시세는 broker-data 브랜치 data/broker_rates.json 의 webull 필드로 온다.
     (미니 PC가 3초마다 Webull 공개 API를 대신 읽어 싣는다 — 브라우저가 직접 부르면 Chrome의
      Priority 요청 헤더 때문에 Webull CDN이 access-control-allow-origin을 빼 CORS로 막힘, 2026-12-25 실측) */
  var WEBULL_SNAPSHOT_LIVE = cfg.webullSnapshot || BROKER_SNAPSHOT_LIVE;
  var WEBULL_TICK_MS = 5000;          // 위불 시세 확인 간격(5초)
  var WEBULL_MAX_BACKOFF_MS = 60000;  // 연속 실패 시 최대 대기 60초
  var WEBULL_TIMEOUT_MS = 8000;       // 스냅샷 응답 대기
  var WEBULL_STORE = 'fxgap.webull.v1'; // 직전 정상값 보존(localStorage)
  var BROKER_DEFAULTS = [
    { id: 'meritz', name: '메리츠증권', name_en: 'Meritz Securities' },
    { id: 'kis', name: '한국투자증권', name_en: 'Korea Investment (KIS)' },
    { id: 'kiwoom', name: '키움증권', name_en: 'Kiwoom Securities' },
    { id: 'hana', name: '하나증권', name_en: 'Hana Securities' }
  ];
  var LIVE_JSONP = cfg.liveJsonp || null; // Google Apps Script JSONP 프록시(선택)
  var TICK_MS = 5000;            // 자동 갱신 기본 간격 5초
  var MAX_BACKOFF_MS = 60000;    // 연속 실패 시 최대 대기 60초
  var LIVE_TIMEOUT_MS = 11000;   // Apps Script 응답 대기(보통 1~4초, 드물게 10초 안팎)
  var SNAP_EVERY_MS = 60000;     // 프록시가 살아 있으면 스냅샷은 60초마다
  var STALE_MIN = 10;            // 은행 고시가 이보다 오래되면 브라우저가 직접 받아온다
  var CLIENT_EVERY_MS = 300000;  // 브라우저가 은행 고시를 직접 받아오는 최소 간격(5분)
  var LOCK_HASH = '088a08c1eab92f1d8af3961f0b05ac3b53c7ad8c4c0c802d139a84603201ad26'; // 접근 키의 SHA-256 (키 자체는 저장하지 않음)
  var LOCK_KEY = 'fxgap.unlock';
  var BANK_LIST = [['005', 'KEB하나'], ['004', '국민은행'], ['003', '기업은행'], ['020', '우리은행'],
                   ['088', '신한은행'], ['011', 'NH농협'], ['032', '부산은행'], ['023', 'SC제일']];

  var CUR = {
    USD: { name: '달러', pair: 'USD-KRW', unit: 1, sym: '$', label: 'USD', digits: 2, title: '달러 USD-KRW' },
    JPY: { name: '엔화', pair: 'JPY-KRW', unit: 100, sym: '¥', label: 'JPY', digits: 2, title: '엔 JPY-KRW (100엔)' },
    EUR: { name: '유로', pair: 'EUR-KRW', unit: 1, sym: '€', label: 'EUR', digits: 2, title: '유로 EUR-KRW' }
  };
  var ORDER = ['USD', 'JPY', 'EUR'];

  /* ── 언어 (한국어 / 영문) ───────────────── */
  var LANG_KEY = 'fxgap.lang';
  var LANG = 'ko';
  var BANK_EN = {
    '005': 'KEB Hana', '004': 'KB Kookmin', '003': 'IBK', '020': 'Woori',
    '088': 'Shinhan', '011': 'NH Nonghyup', '032': 'BNK Busan', '023': 'SC First'
  };

  var I18N = {
    ko: {
      'seo.title': '환율 대시보드 · 개인용',
      'seo.desc': '달러·엔화(100엔)·유로 실시간 시장 환율과 KEB하나·국민·기업·우리·신한·NH농협·부산·SC제일 8개 은행의 기준환율을 한 화면에서 비교합니다. 은행별 GAP(시장환율-은행 기준환율)과 기준일자·기준시간, 메리츠·한국투자·키움·하나증권 달러 기준환율, 우대율 환전 계산기까지 무료로.',
      'seo.ogTitle': '실시간 환율 · 8개 은행 고시환율 GAP 비교 (달러·엔화·유로)',
      'seo.ogDesc': '시장 환율과 8개 은행 기준환율의 차이(GAP)를 한 화면에서. 달러·엔화·유로 3통화, 우대율 환전 계산기 포함.',
      'skip': '본문으로 바로가기',
      'brand.name': '실시간 환율 · 은행 GAP',
      'brand.sub': '달러 · 엔화(100엔) · 유로 / 8개 은행 비교',
      'lang.aria': '언어 선택',
      'refresh': '새로고침',
      'refresh.title': '지금 새로고침',
      'auto': '자동 5초',
      'auto.title': '5초마다 자동으로 갱신',
      'pause': '일시정지',
      'resume': '재개',
      'pause.title': '자동 갱신 일시정지 / 재개',
      'js.paused': '일시정지됨',
      'js.backoff': '연속 실패 {n}회 · 백오프 {s}초',
      'lock.title': '개인용 페이지입니다',
      'lock.sub': '접근 키를 입력해 주세요.',
      'lock.placeholder': '접근 키',
      'lock.btn': '열기',
      'lock.err': '키가 맞지 않습니다.',
      'lock.note': '검색에는 노출되지 않는 개인용 화면입니다.',
      'tabs.aria': '통화 선택',
      'tab.all': '전체 보기',
      'tab.usd': '달러 USD',
      'tab.jpy': '엔화 JPY (100엔)',
      'tab.eur': '유로 EUR',
      'status.loading': '환율을 불러오는 중입니다…',
      'status.src': 'Yahoo Finance 시세 · 마이뱅크 은행 고시',
      'calc.title': '우대율 환전 계산기',
      'calc.sub': '통화와 금액을 넣으면 8개 은행의 적용환율과 실제 부담액을 바로 비교합니다.',
      'cur.usd': '달러 USD',
      'cur.jpy': '엔화 JPY',
      'cur.eur': '유로 EUR',
      'calc.mode.buy': '내가 외화를 산다 (원화 → 외화)',
      'calc.mode.sell': '내가 외화를 판다 (외화 → 원화)',
      'calc.amount': '금액',
      'calc.discount': '우대율',
      'calc.th.bank': '은행',
      'calc.th.applied': '적용환율',
      'calc.note': '우대율 100%면 은행 기준환율(매매기준율)로, 0%면 고시된 현찰 환율로 계산됩니다. 수수료·전신료·현찰 보관 한도는 반영하지 않은 참고값입니다.',
      'guide.title': '이 화면 보는 법',
      'guide.p1': '<b>GAP</b>은 실시간 시장 환율에서 은행 <b>기준환율(매매기준율)</b>을 뺀 값입니다. 마이너스(파랑)면 은행 고시가 시장보다 높고, 플러스(빨강)면 시장보다 낮다는 뜻입니다. 기준일자·기준시간은 그 은행이 마지막으로 고시한 시각이라 은행마다 다를 수 있습니다.',
      'guide.p2': '<b>어디서 바꾸는 게 유리할까?</b> 달러를 살 때는 <b>현찰 살 때 환율이 가장 낮은 은행</b>, 달러를 팔 때는 <b>현찰 팔 때 환율이 가장 높은 은행</b>이 유리합니다. 표에서 그 은행에 <span class="badge buy">살 때 유리</span> <span class="badge sell">팔 때 유리</span> 배지를 붙였습니다. 고시 시각이 오래된 은행은 실제 창구 환율과 차이가 클 수 있습니다.',
      'guide.faq': '자주 묻는 질문',
      'guide.brokers': '<b>증권사 기준환율은?</b> 미니 PC에서 도는 메리츠·한국투자·키움·하나증권 Open API에서 달러(USD) 기준환율만 5분마다 받아 은행 표 아래에 보여 줍니다. 증권사마다 부르는 기준이 달라 구분을 함께 적었습니다.',
      'guide.toss': '<b>토스·카뱅 카드는?</b> 텔레그램 공개 채널 <b>@toss_and_kakaobank</b>에 새로 올라온 토스뱅크·카카오뱅크 달러 환율(가장 최신 것만)을 5초마다 확인해 보여 줍니다. 🟡는 토스가, 🔵는 카뱅이 더 싼 쪽이고, 초록색 <b>더 쌈</b> 배지가 붙은 쪽이 그 시점에 유리합니다.',
      'guide.webull': '<b>위불(Webull) 카드는?</b> Webull의 달러/원 공개 시세(USDKRW, Refinitiv GFX)를 미니 PC가 3초마다 읽어 울리고 화면은 5초마다 확인합니다. <b>Yahoo 대비</b>는 이 화면의 시장 환율(Yahoo Finance)과의 차이입니다.',
      'guide.q1': '<b>은행 기준환율은 언제 바뀌나요?</b> 은행마다 하루 여러 차례 고시를 갱신합니다. 주말·공휴일에는 금요일 마지막 고시가 유지됩니다.',
      'guide.q2': '<b>시장 환율은 어디서 오나요?</b> Yahoo Finance의 원달러·엔원·유로원 시세를 사용합니다. 증권·은행 앱의 표시와 전일 종가 기준이 달라 소수점 차이가 날 수 있습니다.',
      'guide.q3': '<b>은행 고시는 어디서 오나요?</b> 마이뱅크의 은행별 고시(현찰 살 때·팔 때)를 모아 기준환율을 계산하며, 몇 분 간격으로 자동 갱신됩니다.',
      'guide.q4': '<b>엔화는 왜 100엔 기준인가요?</b> 1엔 가치가 작아 국내 은행이 100엔 단위로 고시하기 때문입니다. 이 화면의 엔화 표와 계산기도 100엔 기준입니다.',
      'guide.note': '<b>면책 고지</b> 이 사이트의 환율은 공개 정보를 자동 수집한 참고값입니다. 실제 거래 환율은 은행·증권사 고시, 우대율, 수수료, 거래 시각에 따라 달라지며, 투자·환전 판단의 최종 책임은 이용자에게 있습니다. 수집 지연이나 외부 사이트 변경으로 표시값이 실제와 다를 수 있습니다.',
      'foot.brand': 'Max Drive · 환율 대시보드 (개인용)',
      'foot.lock': '🔒 잠금',
      'foot.ipo': '📈 공모주 청약 계산기',
      'foot.exam': '⚡ 전기기사·기술사 암기장',
      'foot.tools': '🗂 도구 모음',
      'foot.gaja': '🇰🇷 Gaja Korea (여행 키트)',
      'foot.privacy': '개인정보처리방침',
      'foot.line1': '시장 시세: Yahoo Finance · 위불(Webull) · 은행 고시: 마이뱅크 · 토스·카뱅: 텔레그램 공개 채널 · 자동 갱신: 5초',
      'foot.line2': '본 사이트는 정보 제공 목적이며 투자 권유가 아닙니다. 환율·환전 결과의 최종 확인은 거래 은행에서 하세요.',
      'foot.copy': '© 2026 Max Drive',
      'noscript': '이 화면은 자바스크립트로 환율을 표시합니다. 스크립트를 켜거나 <a href="data/rates.json">data/rates.json</a>에서 최신 고시값을 확인하세요.',
      'cur.name.USD': '달러',
      'cur.name.JPY': '엔화',
      'cur.name.EUR': '유로',
      'js.title.USD': '달러 USD-KRW',
      'js.title.JPY': '엔 JPY-KRW',
      'js.title.EUR': '유로 EUR-KRW',
      'js.per100': ' 100엔 기준',
      'js.quote': '시세',
      'js.high': '고가',
      'js.low': '저가',
      'js.prev': '전일',
      'js.source': '출처',
      'js.captionSuffix': ' 은행별 기준환율과 GAP',
      'js.th.bank': '은행',
      'js.th.base': '기준환율',
      'js.th.gap': 'GAP',
      'js.th.cashBuy': '현찰 살 때',
      'js.th.cashSell': '현찰 팔 때',
      'js.th.date': '기준일자',
      'js.th.time': '기준시간',
      'js.badge.buy': '살 때 유리',
      'js.badge.sell': '팔 때 유리',
      'js.foot': '기준환율은 은행 고시 <b>현찰 살 때·팔 때의 중간값(매매기준율)</b>입니다. GAP = 시장 {price} − 은행 기준환율{stale}. 은행 고시 시각이 오래될수록 실제 창구 환율과 차이가 날 수 있습니다.',
      'js.footStale': ' <b>({time} 시세 기준·이후 변동 미반영)</b>',
      'js.err': '환율을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.',
      'js.market': '시장',
      'js.bankQuote': '은행 고시',
      'js.updated': '갱신',
      'js.srcPrefix': 'Yahoo Finance · 마이뱅크 · ',
      'js.src.live': '실시간 프록시',
      'js.src.local': '내장 스냅샷',
      'js.src.direct': '브라우저 직접 수집',
      'js.src.auto': '자동 수집(5분)',
      'js.delayed': ' · 수집 지연',
      'js.next': '다음 갱신 ',
      'js.sec': '초',
      'js.calc.unitYen': '엔',
      'js.calc.headBuy': '필요 원화',
      'js.calc.headSell': '받는 원화',
      'js.calc.bestBuy': '  최저',
      'js.calc.bestSell': '  최고',
      'js.won': '원',
      'js.calc.noteYen': '엔화는 100엔 기준 환율이라 입력한 엔화 금액을 100으로 나눠 계산합니다. ',
      'js.calc.note': '{yen}우대율 {disc}% 기준 · 적용환율 = 기준환율 {formula}. 우대율 100%면 매매기준율, 0%면 고시 현찰가입니다. 수수료·전신료는 반영하지 않은 참고값입니다.',
      'js.calc.formulaBuy': '+ (현찰 살 때 − 기준환율) × (1 − 우대율)',
      'js.calc.formulaSell': '− (기준환율 − 현찰 팔 때) × (1 − 우대율)',
      'js.priceAria': '{cur} {price}원',
      'js.br.title': '증권사 기준환율 (달러)',
      'js.br.caption': '증권사 원/달러 기준환율',
      'js.br.stamp': '미니 PC 갱신 {t}',
      'js.br.waiting': '미니 PC 연동 대기',
      'js.br.th.broker': '증권사',
      'js.br.th.rate': '기준환율',
      'js.br.th.gap': 'GAP',
      'js.br.th.kind': '구분',
      'js.br.th.updated': '고시·갱신',
      'js.br.no_key': '키 없음',
      'js.br.error': '조회 실패',
      'js.br.unsupported': '미지원',
      'js.br.pending': '연동 대기',
      'js.br.foot': '증권사 기준환율은 <b>미니 PC</b>가 메리츠·한국투자·키움·하나증권 Open API에서 달러(USD)만 읽어 5분마다 올립니다. GAP = 시장 환율 − 증권사 환율. 증권사마다 기준(매매기준율·증거금 기준환율·일별 환율 등)이 달라 <b>구분</b> 칸을 함께 보세요. API 키는 공개 저장소에 저장하지 않으며, 실제 환전·환전 우대율은 증권사 앱에서 확인하세요.',
      'js.tk.title': '토스 · 카카오뱅크 달러 환율',
      'js.tk.posted': '게시',
      'js.tk.toss': '토스',
      'js.tk.kakao': '카뱅',
      'js.tk.best': '더 쌈',
      'js.tk.cheaperToss': '🟡 토스가 {gap}원 더 쌈',
      'js.tk.cheaperKakao': '🔵 카뱅이 {gap}원 더 쌈',
      'js.tk.same': '토스 · 카뱅 같은 환율',
      'js.tk.loading': '토스·카뱅 환율을 불러오는 중…',
      'js.tk.none': '토스·카뱅 환율을 아직 받지 못했습니다.',
      'js.tk.foot': '출처: 텔레그램 공개 채널 <a href="{url}" target="_blank" rel="noopener">@toss_and_kakaobank</a> · 게시 {posted} · 확인 {checked} · 5초마다 자동 확인{suspect}',
      'js.tk.suspect': ' · 이상치 {n}건 제외',
      'js.wb.title': '위불(Webull) 달러 환율',
      'js.wb.stamp': '시세 {t}',
      'js.wb.loading': '불러오는 중…',
      'js.wb.unavailable': '조회 불가',
      'js.wb.empty': '위불 환율을 불러오지 못했습니다. 자동으로 다시 시도합니다.',
      'js.wb.failKeep': '조회 불가 · 직전 정상값({t} 시세)을 표시 중입니다.',
      'js.wb.open': '시가',
      'js.wb.vs': 'Yahoo 대비 {v}',
      'js.wb.src': '출처: Webull',
      'js.wb.foot': 'Webull 공개 시세(USD/KRW, Refinitiv GFX)를 <b>미니 PC</b>가 3초마다 대신 읽어 broker-data에 올리고, 이 화면은 <b>5초마다</b> 그 값을 확인합니다. 받지 못하거나 위불 조회가 실패하면 직전 정상값과 시각을 그대로 두고 <b>조회 불가</b>로 표시하며 5→10→20→40→60초 간격으로 다시 시도합니다. <b>Yahoo 대비</b>는 이 화면의 시장 환율(Yahoo Finance)과의 차이입니다. Webull 앱 표시와 전일 종가 기준이 달라 소수점 차이가 날 수 있습니다.'
    },
    en: {
      'seo.title': 'FX Dashboard · Private',
      'seo.desc': 'Compare the live USD, JPY (per 100) and EUR market rates with the base rates of 8 Korean banks — KEB Hana, KB Kookmin, IBK, Woori, Shinhan, NH Nonghyup, BNK Busan and SC First — including each bank GAP, rate date and time, and a discount-rate exchange calculator. Free.',
      'seo.ogTitle': 'Live KRW Exchange Rate · 8 Korean Banks GAP',
      'seo.ogDesc': 'See how far each of 8 Korean bank base rates sits from the live market rate (GAP) on one screen. USD, JPY (per 100) and EUR, plus a discount-rate calculator.',
      'skip': 'Skip to content',
      'brand.name': 'Live KRW Exchange Rate',
      'brand.sub': 'USD · JPY (100) · EUR / 8 Korean banks',
      'lang.aria': 'Language',
      'refresh': 'Refresh',
      'refresh.title': 'Refresh now',
      'auto': 'Auto 5s',
      'auto.title': 'Refresh automatically every 5 seconds',
      'pause': 'Pause',
      'resume': 'Resume',
      'pause.title': 'Pause / resume auto refresh',
      'js.paused': 'Paused',
      'js.backoff': '{n} failed · backoff {s}s',
      'lock.title': 'Private page',
      'lock.sub': 'Enter your access key.',
      'lock.placeholder': 'Access key',
      'lock.btn': 'Open',
      'lock.err': 'That key is not right.',
      'lock.note': 'A personal screen that is kept out of search.',
      'tabs.aria': 'Select currency',
      'tab.all': 'All',
      'tab.usd': 'USD',
      'tab.jpy': 'JPY (100)',
      'tab.eur': 'EUR',
      'status.loading': 'Loading exchange rates…',
      'status.src': 'Yahoo Finance quotes · Mibank bank rates',
      'calc.title': 'Exchange Calculator (Discount Rate)',
      'calc.sub': 'Pick a currency and amount to compare all 8 banks by applied rate and the amount you actually pay.',
      'cur.usd': 'USD',
      'cur.jpy': 'JPY',
      'cur.eur': 'EUR',
      'calc.mode.buy': 'I buy foreign currency (KRW → FX)',
      'calc.mode.sell': 'I sell foreign currency (FX → KRW)',
      'calc.amount': 'Amount',
      'calc.discount': 'Discount',
      'calc.th.bank': 'Bank',
      'calc.th.applied': 'Applied rate',
      'calc.note': 'At a 100% discount it uses the bank base rate; at 0% the published cash rate. Fees, wire charges and cash holding limits are not included — reference only.',
      'guide.title': 'How to read this screen',
      'guide.p1': '<b>GAP</b> is the live market rate minus the bank <b>base rate</b>. A negative GAP (blue) means the bank quotes above the market; a positive GAP (red) means it quotes below. The date and time is when that bank last published, so it can differ from bank to bank.',
      'guide.p2': '<b>Where is it cheapest to exchange?</b> When you buy foreign currency, the bank with the <b>lowest cash buy rate</b> wins; when you sell, the bank with the <b>highest cash sell rate</b>. Those banks carry a <span class="badge buy">Best Buy</span> <span class="badge sell">Best Sell</span> badge in the table. A bank whose published rate is old may differ from its actual counter rate.',
      'guide.faq': 'Frequently asked questions',
      'guide.brokers': '<b>What are the broker base rates?</b> A mini PC reads only the USD/KRW base rate from the Meritz, Korea Investment (KIS), Kiwoom and Hana Open APIs every 5 minutes and shows them under the bank table. Each broker defines its rate slightly differently, so the type is shown alongside.',
      'guide.toss': '<b>Toss · Kakaobank card</b> checks the public Telegram channel <b>@toss_and_kakaobank</b> every 5 seconds for the latest Toss Bank and KakaoBank USD rate (latest only). 🟡 means Toss is cheaper, 🔵 means KakaoBank is cheaper, and the green <b>cheaper</b> badge marks the better one at that moment.',
      'guide.webull': '<b>Webull card</b>: the public Webull USD/KRW quote (USDKRW, Refinitiv GFX), read by the mini PC every 3 seconds and checked here every 5 seconds. vs Yahoo is the difference from the market rate on this page (Yahoo Finance).',
      'guide.q1': '<b>When do bank base rates change?</b> Each bank republishes several times a day. At weekends and on holidays the last Friday publication stays in place.',
      'guide.q2': '<b>Where does the market rate come from?</b> We use Yahoo Finance quotes for USD/KRW, JPY/KRW and EUR/KRW. Securities and banking apps can differ by a few decimal places because of their reference close.',
      'guide.q3': '<b>Where do the bank rates come from?</b> We collect each bank\u2019s published cash buy and sell rates from Mibank and derive the base rate, refreshed every few minutes.',
      'guide.q4': '<b>Why is JPY quoted per 100?</b> One yen is small, so Korean banks publish yen per 100. The JPY table and calculator here use 100 yen too.',
      'guide.note': '<b>Disclaimer</b> The rates on this site are reference values collected automatically from public sources. Actual transaction rates depend on the bank or broker quote, the discount rate, fees and the time of the trade; the final responsibility for investment or exchange decisions rests with you. Displayed values may differ from reality because of collection delays or changes to external sites.',
      'foot.brand': 'Max Drive · FX Dashboard (private)',
      'foot.lock': '🔒 Lock',
      'foot.ipo': '📈 IPO Subscription Calculator',
      'foot.exam': '⚡ Electrician Exam Flashcards',
      'foot.tools': '🗂 All tools',
      'foot.gaja': '🇰🇷 Gaja Korea (travel kit)',
      'foot.privacy': 'Privacy Policy',
      'foot.line1': 'Market quotes: Yahoo Finance · Webull · Bank rates: Mibank · Toss·KakaoBank: public Telegram channel · Auto update: every 5s',
      'foot.line2': 'This site is for information only and is not investment advice. Always confirm rates and exchange results with your bank.',
      'foot.copy': '© 2026 Max Drive',
      'noscript': 'This page shows exchange rates with JavaScript. Enable scripts, or check the latest published rates in <a href="data/rates.json">data/rates.json</a>.',
      'cur.name.USD': 'USD',
      'cur.name.JPY': 'JPY',
      'cur.name.EUR': 'EUR',
      'js.title.USD': 'USD-KRW',
      'js.title.JPY': 'JPY-KRW',
      'js.title.EUR': 'EUR-KRW',
      'js.per100': ' per 100 JPY',
      'js.quote': 'Quote',
      'js.high': 'High',
      'js.low': 'Low',
      'js.prev': 'Prev close',
      'js.source': 'Source',
      'js.captionSuffix': ' — bank base rates and GAP',
      'js.th.bank': 'Bank',
      'js.th.base': 'Base Rate',
      'js.th.gap': 'GAP',
      'js.th.cashBuy': 'Cash Buy',
      'js.th.cashSell': 'Cash Sell',
      'js.th.date': 'Date',
      'js.th.time': 'Time',
      'js.badge.buy': 'Best Buy',
      'js.badge.sell': 'Best Sell',
      'js.foot': 'The base rate is the midpoint of a bank\u2019s published <b>cash buy and sell rates</b>. GAP = market {price} − bank base rate{stale}. The older a bank\u2019s quote, the further its counter rate may be.',
      'js.footStale': ' <b>(as of {time}, later moves not reflected)</b>',
      'js.err': 'Could not load exchange rates. Please refresh in a moment.',
      'js.market': 'Market',
      'js.bankQuote': 'Bank quote',
      'js.updated': 'Updated',
      'js.srcPrefix': 'Yahoo Finance · Mibank · ',
      'js.src.live': 'live proxy',
      'js.src.local': 'built-in snapshot',
      'js.src.direct': 'collected in browser',
      'js.src.auto': 'auto-collected (5 min)',
      'js.delayed': ' · delayed',
      'js.next': 'Next update in ',
      'js.sec': 's',
      'js.calc.unitYen': 'JPY',
      'js.calc.headBuy': 'KRW needed',
      'js.calc.headSell': 'KRW received',
      'js.calc.bestBuy': ' · lowest',
      'js.calc.bestSell': ' · highest',
      'js.won': ' KRW',
      'js.calc.noteYen': 'Yen is quoted per 100, so your yen amount is divided by 100. ',
      'js.calc.note': '{yen}At {disc}% discount · applied rate = base rate {formula}. At 100% it is the base rate, at 0% the published cash rate. Fees and wire charges are not included — reference only.',
      'js.calc.formulaBuy': '+ (cash buy − base rate) × (1 − discount)',
      'js.calc.formulaSell': '− (base rate − cash sell) × (1 − discount)',
      'js.priceAria': '{cur} {price} KRW',
      'js.br.title': 'Broker base rates (USD)',
      'js.br.caption': 'Broker USD-KRW base rates',
      'js.br.stamp': 'Mini PC updated {t}',
      'js.br.waiting': 'Waiting for mini PC',
      'js.br.th.broker': 'Broker',
      'js.br.th.rate': 'Base rate',
      'js.br.th.gap': 'GAP',
      'js.br.th.kind': 'Type',
      'js.br.th.updated': 'Quoted',
      'js.br.no_key': 'No API key',
      'js.br.error': 'Failed',
      'js.br.unsupported': 'Not supported',
      'js.br.pending': 'Pending',
      'js.br.foot': 'Broker base rates are published by a <b>mini PC</b> that reads only the USD/KRW rate from the Meritz, Korea Investment (KIS), Kiwoom and Hana Open APIs every 5 minutes. GAP = market rate − broker rate. Each broker defines its rate a little differently (deal base rate, margin base rate, daily rate) so see the <b>Type</b> column. API keys are never stored in this public repository — confirm actual exchange rates and discounts in your broker app.',
      'js.tk.title': 'Toss · KakaoBank USD rate',
      'js.tk.posted': 'Posted',
      'js.tk.toss': 'Toss',
      'js.tk.kakao': 'KakaoBank',
      'js.tk.best': 'Cheaper',
      'js.tk.cheaperToss': '🟡 Toss is {gap} KRW cheaper',
      'js.tk.cheaperKakao': '🔵 KakaoBank is {gap} KRW cheaper',
      'js.tk.same': 'Toss and KakaoBank are the same',
      'js.tk.loading': 'Loading Toss · KakaoBank rates…',
      'js.tk.none': 'No Toss · KakaoBank rates received yet.',
      'js.tk.foot': 'Source: public Telegram channel <a href="{url}" target="_blank" rel="noopener">@toss_and_kakaobank</a> · posted {posted} · checked {checked} · auto-checked every 5s{suspect}',
      'js.tk.suspect': ' · {n} outlier(s) excluded',
      'js.wb.title': 'Webull USD rate',
      'js.wb.stamp': 'Quote {t}',
      'js.wb.loading': 'Loading…',
      'js.wb.unavailable': 'Unavailable',
      'js.wb.empty': 'Could not load the Webull rate. Retrying automatically.',
      'js.wb.failKeep': 'Unavailable · showing the last good quote ({t}).',
      'js.wb.open': 'Open',
      'js.wb.vs': 'vs Yahoo {v}',
      'js.wb.src': 'Source: Webull',
      'js.wb.foot': 'The <b>mini PC</b> reads the public Webull USD/KRW quote (Refinitiv GFX) every 3 seconds and publishes it to broker-data; this page checks that value every <b>5 seconds</b>. If it is unavailable, the last good value and time stay on screen with an Unavailable note, retrying at 5→10→20→40→60s. vs Yahoo compares it with the market rate on this page (Yahoo Finance). Decimals can differ from the Webull app because of the reference close.'
    }
  };

  function t(key, vars) {
    var dict = I18N[LANG] || I18N.ko;
    var s = (dict[key] !== undefined) ? dict[key] : I18N.ko[key];
    if (s === undefined) return '';
    if (vars) for (var p in vars) s = s.split('{' + p + '}').join(vars[p]);
    return s;
  }

  function locale() { return LANG === 'en' ? 'en-US' : 'ko-KR'; }

  function readLang() {
    var q = null;
    try { q = new URLSearchParams(location.search).get('lang'); } catch (e) {}
    if (q === 'en' || q === 'ko') {
      try { localStorage.setItem(LANG_KEY, q); } catch (e) {}
      return q;
    }
    try {
      var saved = localStorage.getItem(LANG_KEY);
      if (saved === 'en' || saved === 'ko') return saved;
    } catch (e) {}
    return 'ko';
  }

  function setMeta(attr, name, value) {
    var m = document.head.querySelector('meta[' + attr + '="' + name + '"]');
    if (m) m.setAttribute('content', value);
  }

  function applyStatic() {
    document.documentElement.setAttribute('lang', LANG === 'en' ? 'en' : 'ko');
    document.title = t('seo.title');
    setMeta('name', 'description', t('seo.desc'));
    setMeta('property', 'og:title', t('seo.ogTitle'));
    setMeta('property', 'og:description', t('seo.ogDesc'));
    setMeta('property', 'og:locale', LANG === 'en' ? 'en_US' : 'ko_KR');
    setMeta('name', 'twitter:title', t('seo.ogTitle'));
    setMeta('name', 'twitter:description', t('seo.ogDesc'));
    setMeta('name', 'application-name', LANG === 'en' ? 'KRW Exchange GAP' : '실시간 환율 GAP');
    each('[data-i18n]', function (n) { var v = t(n.getAttribute('data-i18n')); if (v) n.textContent = v; });
    each('[data-i18n-html]', function (n) { var v = t(n.getAttribute('data-i18n-html')); if (v) n.innerHTML = v; });
    each('[data-i18n-title]', function (n) { n.setAttribute('title', t(n.getAttribute('data-i18n-title'))); });
    each('[data-i18n-aria]', function (n) { n.setAttribute('aria-label', t(n.getAttribute('data-i18n-aria'))); });
    each('[data-i18n-placeholder]', function (n) { n.setAttribute('placeholder', t(n.getAttribute('data-i18n-placeholder'))); });
  }

  function each(sel, fn) {
    [].forEach.call(document.querySelectorAll(sel), fn);
  }

  function paintLangSwitch() {
    each('.lang-btn', function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-lang') === LANG));
    });
  }

  function syncUrl() {
    var p;
    try { p = new URLSearchParams(location.search); } catch (e) { return; }
    if (LANG === 'en') p.set('lang', 'en'); else p.delete('lang');
    if (state.cur === 'ALL') p.delete('cur'); else p.set('cur', state.cur);
    var qs = p.toString();
    try { history.replaceState(null, '', './' + (qs ? '?' + qs : '')); } catch (e) {}
  }

  function setLang(lang) {
    LANG = (lang === 'en') ? 'en' : 'ko';
    try { localStorage.setItem(LANG_KEY, LANG); } catch (e) {}
    applyStatic();
    paintLangSwitch();
    syncUrl();
    if (state.data) render(); else drawStatus();
  }

  function bankName(b) {
    return (LANG === 'en' && BANK_EN[b.code]) ? BANK_EN[b.code] : b.name;
  }

  /* ── 개인용 잠금 게이트 (정적 페이지 프런트 잠금) ─────────────
     키 자체는 저장하지 않고 SHA-256 해시만 비교한다.
     ?k=<키> 로 열거나 잠금 화면에 키를 넣으면 localStorage 에 해제 표시를 남긴다. */
  function sha256Hex(ascii) {
    function rr(x, n) { return (x >>> n) | (x << (32 - n)); }
    var K = [1116352408, 1899447441, 3049323471, 3921009573, 961987163, 1508970993, 2453635748, 2870763221,
      3624381080, 310598401, 607225278, 1426881987, 1925078388, 2162078206, 2614888103, 3248222580,
      3835390401, 4022224774, 264347078, 604807628, 770255983, 1249150122, 1555081692, 1996064986,
      2554220882, 2821834349, 2952996808, 3210313671, 3336571891, 3584528711, 113926993, 338241895,
      666307205, 773529912, 1294757372, 1396182291, 1695183700, 1986661051, 2177026350, 2456956037,
      2730485921, 2820302411, 3259730800, 3345764771, 3516065817, 3600352804, 4094571909, 275423344,
      430227734, 506948616, 659060556, 883997877, 958139571, 1322822218, 1537002063, 1747873779,
      1955562222, 2024104815, 2227730452, 2361852424, 2428436474, 2756734187, 3204031479, 3329325298];
    var H = [1779033703, 3144134277, 1013904242, 2773480762, 1359893119, 2600822924, 528734635, 1541459225];
    var s = unescape(encodeURIComponent(String(ascii)));
    var bytes = [];
    for (var i = 0; i < s.length; i++) bytes.push(s.charCodeAt(i));
    var bitLen = bytes.length * 8;
    bytes.push(0x80);
    while (bytes.length % 64 !== 56) bytes.push(0);
    for (var sh = 56; sh >= 0; sh -= 8) bytes.push(Math.floor(bitLen / Math.pow(2, sh)) & 0xff);
    var w = new Array(64);
    for (var off = 0; off < bytes.length; off += 64) {
      for (var j = 0; j < 16; j++) w[j] = (bytes[off + j * 4] << 24) | (bytes[off + j * 4 + 1] << 16) | (bytes[off + j * 4 + 2] << 8) | bytes[off + j * 4 + 3];
      for (var j2 = 16; j2 < 64; j2++) {
        var s0 = rr(w[j2 - 15], 7) ^ rr(w[j2 - 15], 18) ^ (w[j2 - 15] >>> 3);
        var s1 = rr(w[j2 - 2], 17) ^ rr(w[j2 - 2], 19) ^ (w[j2 - 2] >>> 10);
        w[j2] = (w[j2 - 16] + s0 + w[j2 - 7] + s1) | 0;
      }
      var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (var k = 0; k < 64; k++) {
        var S1 = rr(e, 6) ^ rr(e, 11) ^ rr(e, 25);
        var ch = (e & f) ^ (~e & g);
        var t1 = (h + S1 + ch + K[k] + w[k]) | 0;
        var S0 = rr(a, 2) ^ rr(a, 13) ^ rr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      H[0] = (H[0] + a) | 0; H[1] = (H[1] + b) | 0; H[2] = (H[2] + c) | 0; H[3] = (H[3] + d) | 0;
      H[4] = (H[4] + e) | 0; H[5] = (H[5] + f) | 0; H[6] = (H[6] + g) | 0; H[7] = (H[7] + h) | 0;
    }
    var hex = '';
    for (var n = 0; n < 8; n++) hex += ('00000000' + (H[n] >>> 0).toString(16)).slice(-8);
    return hex;
  }
  function isUnlocked() {
    try { return localStorage.getItem(LOCK_KEY) === LOCK_HASH; } catch (e) { return false; }
  }
  function persistUnlock() {
    try { localStorage.setItem(LOCK_KEY, LOCK_HASH); } catch (e) {}
  }
  function tryKey(key) {
    var k = String(key || '').trim();
    if (!k) return false;
    return sha256Hex(k) === LOCK_HASH;
  }

  var state = {
    data: null,
    brokers: null,
    brokerDigest: '',
    cur: 'ALL',
    paused: false,
    inflight: false,
    livePending: false,
    liveFailStreak: 0,
    liveSkipUntil: 0,
    liveOkAt: 0,
    lastSnapAt: 0,
    toss: null,
    webull: null,
    webullStatus: 'idle',
    webullPending: false,
    webullFailStreak: 0,
    webullNextAt: 0,
    webullOkAt: 0,
    webullDigest: '',
    marketEpoch: 0,
    bankEpoch: 0,
    banksAt: 0,
    unlocked: false,
    calcCur: 'USD',
    calcMode: 'buy',
    calcAmount: { USD: 1000, JPY: 100000, EUR: 1000 },
    discount: 50,
    nextAt: null,
    failCount: 0,
    failStreak: 0,
    lastOkAt: null
  };

  var $ = function (id) { return document.getElementById(id); };
  var el = function (tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  /* ── 숫자 서식 ───────────────────────── */
  function fmt(n, d) {
    if (n === null || n === undefined || isNaN(n)) return '–';
    return Number(n).toLocaleString(locale(), { minimumFractionDigits: d === undefined ? 2 : d, maximumFractionDigits: d === undefined ? 2 : d });
  }
  function signed(n, d) {
    if (n === null || n === undefined || isNaN(n)) return '–';
    var s = n > 0 ? '+' : (n < 0 ? '−' : '');
    return s + fmt(Math.abs(n), d);
  }
  function cls(n) { return n > 0.0001 ? 'pos' : (n < -0.0001 ? 'neg' : 'flat'); }
  function hhmm(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    return pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function hhmmss(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function ymd(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    return d.getFullYear() + '. ' + (d.getMonth() + 1) + '. ' + d.getDate() + '.';
  }
  function stampText(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    var now = new Date();
    var sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    return (sameDay ? '' : pad(d.getMonth() + 1) + '.' + pad(d.getDate()) + ' ') + hhmm(iso);
  }

  function ageMinutes(iso) {
    if (!iso) return Infinity;
    var t = new Date(iso).getTime();
    if (isNaN(t)) return Infinity;
    return (Date.now() - t) / 60000;
  }

  /* ── 데이터 ─────────────────────────── */
  function fetchJSON(url, timeoutMs) {
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 8000) : null;
    return fetch(url, { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .finally(function () { if (timer) clearTimeout(timer); });
  }

  function jsonp(url, timeoutMs) {
    return new Promise(function (resolve, reject) {
      var cb = 'fxgap_cb_' + Math.random().toString(36).slice(2);
      var s = document.createElement('script');
      var t = setTimeout(function () { cleanup(); reject(new Error('timeout')); }, timeoutMs || 8000);
      function cleanup() {
        clearTimeout(t);
        try { delete window[cb]; } catch (e) { window[cb] = undefined; }
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      window[cb] = function (payload) { cleanup(); resolve(payload); };
      s.onerror = function () { cleanup(); reject(new Error('jsonp error')); };
      s.src = url + (url.indexOf('?') >= 0 ? '&' : '?') + 'callback=' + cb;
      document.head.appendChild(s);
    });
  }

  function newer(a, b) {
    if (!b) return true;
    return (a.generated_epoch || 0) > (b.generated_epoch || 0);
  }

  /* ── 증권사 기준환율 (미니 PC가 broker-data 브랜치에 올린 JSON) ── */
  function applyBrokers(b, src) {
    if (!b || !Array.isArray(b.brokers)) return false;
    var digest = JSON.stringify(b);
    if (digest === state.brokerDigest) return false;
    if (state.brokers && (b.generated_epoch || 0) < (state.brokers.generated_epoch || 0)) return false;
    state.brokers = b;
    state.brokerDigest = digest;
    state.brokerSource = src;
    if (state.data) render();
    return true;
  }

  function loadBrokers() {
    return fetchJSON(BROKER_SNAPSHOT_LIVE + '?t=' + Date.now(), 8000)
      .then(function (b) { return applyBrokers(b, 'live'); })
      .catch(function () {
        return fetchJSON(BROKER_SNAPSHOT_LOCAL + '?t=' + Date.now(), 5000)
          .then(function (b) { return applyBrokers(b, 'local'); })
          .catch(function () { return false; });
      })
      .finally(function () { state.lastBrokerAt = Date.now(); });
  }

  function brokerList() {
    var data = (state.brokers && state.brokers.brokers) || [];
    var out = [];
    var seen = {};
    BROKER_DEFAULTS.forEach(function (d) {
      var hit = null;
      for (var i = 0; i < data.length; i++) if (data[i] && data[i].id === d.id) { hit = data[i]; break; }
      if (hit) { out.push(hit); seen[d.id] = true; }
      else out.push({ id: d.id, name: d.name, name_en: d.name_en, status: 'pending' });
    });
    data.forEach(function (b) { if (b && b.id && !seen[b.id]) out.push(b); });
    return out;
  }

  function brokerName(b) {
    if (LANG === 'en' && b.name_en) return b.name_en;
    return b.name || b.id || '';
  }

  function brokerWhen(b) {
    if (b.quoted_at) return stampText(b.quoted_at);
    if (b.quote_date) {
      var d = String(b.quote_date).slice(5).replace('-', '.');
      return d + (b.quote_time ? ' ' + String(b.quote_time).slice(0, 5) : '');
    }
    if (b.quote_time) return String(b.quote_time).slice(0, 5);
    if (state.brokers && state.brokers.generated_at) return stampText(state.brokers.generated_at);
    return '–';
  }

  function brokerStatusKey(b) {
    var s = b && b.status ? b.status : 'pending';
    if (s === 'ok') return 'ok';
    if (s === 'no_key') return 'no_key';
    if (s === 'unsupported') return 'unsupported';
    if (s === 'pending') return 'pending';
    return 'error';
  }

  function brokerStatusText(b) {
    var k = brokerStatusKey(b);
    if (k === 'ok') return '';
    if (k === 'no_key') return t('js.br.no_key');
    if (k === 'unsupported') return t('js.br.unsupported');
    if (k === 'pending') return t('js.br.pending');
    return t('js.br.error');
  }

  function buildBrokerBlock(market) {
    var usdPrice = market ? market.price : null;
    var block = el('div', 'broker-block');
    var head = el('div', 'broker-head');
    head.appendChild(el('h3', 'broker-title', t('js.br.title')));
    var stampTextVal = (state.brokers && state.brokers.generated_at)
      ? t('js.br.stamp', { t: stampText(state.brokers.generated_at) })
      : t('js.br.waiting');
    head.appendChild(el('span', 'stamp', stampTextVal));
    block.appendChild(head);

    var wrap = el('div', 'tbl-wrap');
    var tbl = el('table', 'banks brokers');
    tbl.innerHTML = '<caption>' + t('js.br.caption') + '</caption>' +
      '<thead><tr><th scope="col">' + t('js.br.th.broker') + '</th><th scope="col">' + t('js.br.th.rate') + '</th>' +
      '<th scope="col">' + t('js.br.th.gap') + '</th><th scope="col" class="kind">' + t('js.br.th.kind') + '</th>' +
      '<th scope="col" class="upd">' + t('js.br.th.updated') + '</th></tr></thead>';
    var tb = el('tbody');
    brokerList().forEach(function (b) {
      var tr = el('tr');
      var tdName = el('td');
      tdName.appendChild(el('span', 'bank-name', brokerName(b)));
      tr.appendChild(tdName);
      var rate = (b.rate === null || b.rate === undefined) ? NaN : Number(b.rate);
      var ok = b.status === 'ok' && isFinite(rate) && rate > 0;
      if (ok) {
        var gap = (usdPrice != null) ? (usdPrice - rate) : null;
        tr.appendChild(el('td', 'base', fmt(rate, 2)));
        tr.appendChild(el('td', 'gap ' + cls(gap), signed(gap, 2)));
        var kindTd = el('td', 'kind');
        var label = (LANG === 'en' && b.rate_label_en) ? b.rate_label_en : (b.rate_label || '–');
        kindTd.appendChild(el('span', 'kind-tag', label));
        if (b.message) kindTd.firstChild.setAttribute('title', b.message);
        tr.appendChild(kindTd);
        tr.appendChild(el('td', 'date upd', brokerWhen(b)));
      } else {
        var tdMsg = el('td', 'br-msg');
        tdMsg.setAttribute('colspan', '4');
        tdMsg.appendChild(el('span', 'br-status ' + brokerStatusKey(b), brokerStatusText(b)));
        if (b.message) tdMsg.appendChild(el('span', 'br-msg-text', String(b.message).slice(0, 120)));
        tr.appendChild(tdMsg);
      }
      tb.appendChild(tr);
    });
    tbl.appendChild(tb);
    wrap.appendChild(tbl);
    block.appendChild(wrap);
    var foot = el('div', 'tbl-foot');
    foot.innerHTML = t('js.br.foot');
    block.appendChild(foot);
    return block;
  }

  /* 부분 페이로드(시장만·은행만·토스만)도 받아 상태에 합친다.
     opts.force: 최초 로컬 스냅샷·브라우저 직접 수집을 강제 적용 */
  function apply(data, opts) {
    opts = opts || {};
    if (!data || typeof data !== 'object' || data.error) return false;
    var hasMarket = !!(data.market && data.market.USD);
    var hasBanks = !!(data.bank_list && data.bank_list.length);
    var hasToss = !!(data.toss_kakao && data.toss_kakao.latest);
    if (!hasMarket && !hasBanks && !hasToss) return false;
    var epoch = Number(data.generated_epoch) || 0;
    var d = state.data;
    if (!d) {
      d = state.data = {
        schema: data.schema || 2,
        currencies: data.currencies || ['USD', 'JPY', 'EUR'],
        market: null,
        bank_list: [],
        generated_at: null,
        generated_epoch: 0
      };
    }
    var changed = false;
    if (hasMarket && (!d.market || opts.force || epoch >= (state.marketEpoch || 0))) {
      var m = data.market;
      if (d.market) {
        Object.keys(d.market).forEach(function (cur) {
          var prev = d.market[cur] || {}, next = m[cur] || {};
          if (next.day_high === undefined || next.day_high === null) next.day_high = prev.day_high;
          if (next.day_low === undefined || next.day_low === null) next.day_low = prev.day_low;
        });
      }
      if (JSON.stringify(m) !== JSON.stringify(d.market)) { d.market = m; changed = true; }
      state.marketEpoch = Math.max(state.marketEpoch || 0, epoch);
      if (data.market_source) d.market_source = data.market_source;
    }
    if (hasBanks && (opts.force || !d.bank_list.length || epoch >= (state.bankEpoch || 0))) {
      if (JSON.stringify(data.bank_list) !== JSON.stringify(d.bank_list)) {
        d.bank_list = data.bank_list;
        if (data.bank_source) d.bank_source = data.bank_source;
        state.banksAt = Math.max(state.banksAt || 0, epoch ? epoch * 1000 : Date.now());
        changed = true;
      }
      state.bankEpoch = Math.max(state.bankEpoch || 0, epoch);
      if (opts.source === 'direct' && data.bank_source) {
        d.bank_source = data.bank_source;
        state.banksAt = Date.now();
        changed = true;
      }
    }
    if (hasToss && (!state.toss || opts.force || (data.toss_kakao.fetched_epoch || 0) >= (state.toss.fetched_epoch || 0))) {
      /* 과거 이력은 쓰지 않는다: 최신 값만 남기고 history 필드는 버린다 */
      var tkIn = data.toss_kakao;
      if (tkIn && tkIn.history !== undefined) {
        tkIn = {};
        for (var tkK in data.toss_kakao) { if (tkK !== 'history') tkIn[tkK] = data.toss_kakao[tkK]; }
      }
      var digest = JSON.stringify(tkIn);
      var prevDigest = state.tossDigest || '';
      if (digest !== prevDigest) { state.toss = tkIn; state.tossDigest = digest; changed = true; }
    }
    if (hasMarket && epoch > (d.generated_epoch || 0)) {
      d.generated_at = data.generated_at || new Date(epoch * 1000).toISOString();
      d.generated_epoch = epoch;
    }
    if (opts.source && (changed || opts.source === 'live' || !state.source)) state.source = opts.source;
    state.lastOkAt = new Date();
    state.failCount = 0;
    state.failStreak = 0;
    if (changed && state.unlocked) render();
    return true;
  }

  function load(initial) {
    if (state.inflight) return Promise.resolve(null);
    state.inflight = true;
    setBusy(true);
    var chain;
    if (initial) {
      // 첫 화면: 같은 출처 스냅샷으로 즉시 표시
      chain = fetchJSON(SNAPSHOT_LOCAL, 5000)
        .then(function (d) { apply(d, { force: true, source: 'local' }); })
        .catch(function () { /* 아래 라이브 스냅샷으로 재시도 */ })
        .then(function () { return fetchLive(); });
    } else {
      chain = fetchLive();
    }
    return chain.catch(function () {
      state.failCount++;
      state.failStreak++;
    }).finally(function () {
      state.inflight = false;
      if (state.failStreak > 0) state.nextAt = Date.now() + currentInterval();
      setBusy(false);
    });
  }

  /* 스냅샷이 오래됐을 때 브라우저가 마이뱅크 은행 고시를 직접 받아온다 (CORS 허용 확인됨) */
  function fetchBankRatesDirect() {
    var started = Date.now();
    var chunks = [];
    for (var i = 0; i < BANK_LIST.length; i += 3) chunks.push(BANK_LIST.slice(i, i + 3));
    var out = [];
    function grab(group) {
      return Promise.all(group.map(function (item) {
        var ctrl = ('AbortController' in window) ? new AbortController() : null;
        var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, 12000) : null;
        return fetch('https://exchange.mibank.me/bank?bank_cd=' + item[0], { mode: 'cors', cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
          .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); })
          .then(function (html) { return parseBankHtml(item[0], item[1], html); })
          .catch(function () { return null; })
          .finally(function () { if (timer) clearTimeout(timer); });
      })).then(function (rows) { rows.forEach(function (r) { if (r) out.push(r); }); });
    }
    return chunks.reduce(function (chain, group) { return chain.then(function () { return grab(group); }); }, Promise.resolve())
      .then(function () { return out.length >= 6 ? out : null; })
      .then(function (rows) { state.lastClientAt = Date.now(); return rows; });
  }

  function parseBankHtml(code, name, html) {
    var doc = new DOMParser().parseFromString(html, 'text/html');
    var stampEl = doc.querySelector('.date');
    var date = null, time = null;
    if (stampEl) {
      var m = /(\d{4})\.(\d{2})\.(\d{2})\s*(\d{2}):(\d{2})/.exec(stampEl.textContent);
      if (m) { date = m[1] + '-' + m[2] + '-' + m[3]; time = m[4] + ':' + m[5]; }
    }
    var item = { code: code, name: name, date: date, time: time };
    var opts = doc.querySelectorAll('select[name="nation"] option');
    [].forEach.call(opts, function (opt) {
      var cur = opt.value;
      if (['USD', 'JPY', 'EUR'].indexOf(cur) < 0) return;
      var buy = parseFloat(opt.getAttribute('data-buy-rate'));
      var sell = parseFloat(opt.getAttribute('data-sell-rate'));
      if (isNaN(buy) || isNaN(sell)) return;
      item[cur] = {
        unit: parseInt(opt.getAttribute('data-input-unit') || '1', 10),
        base: Math.round((buy + sell) * 50) / 100,
        buy: buy,
        sell: sell,
        send: parseFloat(opt.getAttribute('data-send-rate')) || null
      };
    });
    if (!item.USD) return null;
    return item;
  }

  function noteLiveFail() {
    state.liveFailStreak = (state.liveFailStreak || 0) + 1;
    state.liveSkipUntil = Date.now() + Math.min(TICK_MS * Math.pow(2, state.liveFailStreak), MAX_BACKOFF_MS);
  }

  function fetchLive() {
    /* light=1: Apps Script가 시장 3통화(spark 1회) + 토스·카뱅(t.me 1회)만 내려준다.
       5초마다 프록시를 사는 구조라 응답이 1~4초면 바로 반영된다.
       프록시가 살아 있으면 스냅샷은 60초에 한 번만 읽고, 프록시가 실패하면 스냅샷으로 내려간다.
       프록시 연속 실패·전체 실패는 지수 백오프(5→10→20→40→60초)로 간격을 늘린다. */
    var now = Date.now();
    var live = null;
    if (LIVE_JSONP && !state.livePending && now >= (state.liveSkipUntil || 0)) {
      state.livePending = true;
      live = jsonp(LIVE_JSONP + '?light=1&t=' + now, LIVE_TIMEOUT_MS).then(function (payload) {
        if (payload && !payload.error && apply(payload, { source: 'live' })) {
          state.liveFailStreak = 0;
          state.liveSkipUntil = 0;
          state.liveOkAt = Date.now();
          return 'live';
        }
        noteLiveFail();
        return null;
      }).catch(function () {
        noteLiveFail();
        return null;
      }).finally(function () { state.livePending = false; });
    }
    var liveHealthy = live && state.liveOkAt && (now - state.liveOkAt < 20000);
    var needSnap = !liveHealthy || (now - (state.lastSnapAt || 0) > SNAP_EVERY_MS);
    var snap = null;
    if (needSnap) {
      snap = new Promise(function (resolve) { setTimeout(resolve, live ? 1000 : 0); })
        .then(function () {
          return fetchJSON(SNAPSHOT_LIVE + '?t=' + Date.now(), 8000)
            .then(function (d) { state.lastSnapAt = Date.now(); return apply(d, { source: 'snapshot' }) ? 'snapshot' : null; })
            .catch(function () {
              return fetchJSON(SNAPSHOT_LOCAL + '?t=' + Date.now(), 6000)
                .then(function (d) { return apply(d, { source: 'local' }) ? 'local' : null; })
                .catch(function () { return null; });
            });
        });
    }
    var race;
    if (live && snap) race = Promise.race([live, snap]);
    else if (live) race = live;
    else if (snap) race = snap;
    else race = Promise.resolve(null);
    return race.then(function (src) {
      if (src) { state.failCount = 0; state.failStreak = 0; }
      else { state.failCount++; state.failStreak++; }
      maybeFetchDirect();
      drawStatus();
      return src;
    });
  }

  function maybeFetchDirect() {
    if (!state.data || !state.data.market) return;
    var forced = !!state.clientForce;
    state.clientForce = false;
    var banksAgeMin = state.banksAt ? (Date.now() - state.banksAt) / 60000 : Infinity;
    if (!forced && banksAgeMin < STALE_MIN) return;
    if (state.clientBusy) return;
    var guard = forced ? 60000 : CLIENT_EVERY_MS;
    if (state.lastClientAt && (Date.now() - state.lastClientAt) < guard) return;
    state.clientBusy = true;
    fetchBankRatesDirect().then(function (rows) {
      if (!rows) return;
      apply({
        schema: 2,
        generated_at: new Date().toISOString(),
        generated_epoch: Math.floor(Date.now() / 1000),
        bank_source: '마이뱅크 은행 고시(브라우저 직접)',
        bank_list: rows
      }, { force: true, source: 'direct' });
    }).finally(function () { state.clientBusy = false; });
  }

  function setBusy(on) {
    var b = $('btnRefresh');
    if (b) b.setAttribute('data-busy', on ? '1' : '0');
  }

  /* ── 상태줄 ─────────────────────────── */
  function drawStatus() {
    var d = state.data;
    var dot = $('statusDot'), txt = $('statusText'), src = $('statusSrc');
    if (!d) {
      dot.className = 'dot err';
      txt.textContent = t('js.err');
      src.textContent = '';
      return;
    }
    var age = ageMinutes(d.generated_at);
    var stale = age > 20;
    dot.className = 'dot' + (state.failCount > 0 && state.source !== 'live' && state.source !== 'snapshot' ? ' err' : (stale ? ' stale' : ''));

    var m = d.market[state.cur === 'ALL' ? 'USD' : state.cur] || d.market.USD;
    var parts = [];
    parts.push(t('js.market') + ' ' + stampText(m.quote_time));
    var latest = latestQuote(d.bank_list, state.cur === 'ALL' ? 'USD' : state.cur);
    if (latest) parts.push(t('js.bankQuote') + ' ' + latest);
    parts.push(t('js.updated') + ' ' + hhmm(d.generated_at));
    txt.textContent = parts.join(' · ');

    var srcKey = state.source === 'live' ? 'js.src.live'
      : (state.source === 'local' ? 'js.src.local'
      : (state.source === 'direct' ? 'js.src.direct' : 'js.src.auto'));
    src.textContent = t('js.srcPrefix') + t(srcKey) + (stale ? t('js.delayed') : '');
    tickCountdown();
  }

  function latestQuote(banks, cur) {
    var best = null;
    (banks || []).forEach(function (b) {
      var q = b[cur];
      if (!q || !b.time) return;
      if (!best || String(b.date + b.time) > String(best.date + best.time)) best = { date: b.date, time: b.time };
    });
    if (!best) return null;
    var md = (best.date || '').slice(5).replace('-', '.');
    return md + ' ' + best.time;
  }

  function currentInterval() {
    if (!state.failStreak) return TICK_MS;
    return Math.min(TICK_MS * Math.pow(2, state.failStreak), MAX_BACKOFF_MS);
  }

  function tickCountdown() {
    var net = $('statusNet');
    if (!net) return;
    var out = '';
    if (state.failStreak > 0) out += t('js.backoff', { n: state.failStreak, s: Math.round(currentInterval() / 1000) });
    if (state.paused) {
      net.textContent = (out ? out + ' · ' : '') + t('js.paused');
      return;
    }
    if (!state.nextAt) { net.textContent = out; return; }
    var s = Math.max(0, Math.ceil((state.nextAt - Date.now()) / 1000));
    net.textContent = (out ? out + ' · ' : '') + t('js.next') + s + t('js.sec');
  }

  /* ── 화면 렌더 ───────────────────────── */
  function render() {
    var d = state.data;
    if (!d) return;
    var host = $('sections');
    host.innerHTML = '';
    host.className = 'grid' + (state.cur === 'ALL' ? '' : ' single');
    if (state.cur === 'ALL' || state.cur === 'USD') host.appendChild(buildTossBlock());
    if (state.cur === 'ALL' || state.cur === 'USD') host.appendChild(buildWebullBlock());
    if (d.market) ORDER.forEach(function (cur) {
      if (state.cur !== 'ALL' && state.cur !== cur) return;
      host.appendChild(buildSection(d, cur));
    });
    drawStatus();
    renderCalc();
  }

  /* ── 위불(Webull) USDKRW — broker-data 스냅샷(미니 PC가 3초마다 수집)을 5초마다 확인 ──
     브라우저가 Webull API를 직접 부르면 Chrome의 priority 헤더 때문에 CORS로 막히므로 미니 PC가 대신 읽는다.
     받지 못하거나 webull.status가 error면 직전 정상값·시각을 보존하고 '조회 불가'로 표시하며 5→10→20→40→60초 백오프한다. */
  function stampSec(iso) {
    if (!iso) return '–';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '–';
    var now = new Date();
    var sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    return (sameDay ? '' : pad(d.getMonth() + 1) + '.' + pad(d.getDate()) + ' ') + hhmmss(iso);
  }

  function isValidWebull(q) {
    if (!q || typeof q !== 'object') return false;
    if (q.status === 'error') return false;
    var p = Number(q.price);
    return isFinite(p) && p >= 500 && p <= 3000;
  }

  /* broker_rates.json 문서 → fx-gap 위불 견적. 없거나 실패 상태면 null */
  function pickWebull(doc) {
    var w = doc && doc.webull;
    if (!isValidWebull(w)) return null;
    function optNum(v) { return (v === null || v === undefined || v === '') ? null : Number(v); }
    return {
      symbol: w.symbol || 'USDKRW',
      price: Number(w.price),
      prev: optNum(w.prev), change: optNum(w.change), pct: optNum(w.pct),
      open: optNum(w.open), high: optNum(w.high), low: optNum(w.low),
      quote_at: w.quote_at || null,
      quote_epoch: w.quote_epoch || null,
      maker: w.maker || '',
      fetched_at: w.fetched_at || null
    };
  }

  function readStoredWebull() {
    try {
      var raw = localStorage.getItem(WEBULL_STORE);
      if (!raw) return null;
      var q = JSON.parse(raw);
      if (!isValidWebull(q)) return null;
      return q;
    } catch (e) { return null; }
  }

  function storeWebull(q) {
    try { localStorage.setItem(WEBULL_STORE, JSON.stringify(q)); } catch (e) {}
  }

  function webullFailed() {
    state.webullFailStreak = (state.webullFailStreak || 0) + 1;
    state.webullStatus = 'error';
    var wait = Math.min(WEBULL_TICK_MS * Math.pow(2, state.webullFailStreak - 1), WEBULL_MAX_BACKOFF_MS);
    state.webullNextAt = Date.now() + wait;
    var digest = 'err|' + (state.webull && state.webull.quote_at ? state.webull.quote_at : '');
    if (digest !== state.webullDigest) {
      state.webullDigest = digest;
      if (state.unlocked && state.data) render();
    }
  }

  function fetchWebull() {
    if (state.webullPending) return;
    state.webullPending = true;
    if (!state.webull) state.webullStatus = 'loading';
    fetchJSON(WEBULL_SNAPSHOT_LIVE + '?t=' + Date.now(), WEBULL_TIMEOUT_MS)
      .then(function (doc) {
        var q = pickWebull(doc);
        if (!q) throw new Error('webull unavailable');
        state.webull = q;
        state.webullStatus = 'ok';
        state.webullFailStreak = 0;
        state.webullOkAt = Date.now();
        state.webullNextAt = Date.now() + WEBULL_TICK_MS;
        storeWebull(q);
        var digest = [q.price, q.change, q.pct, q.quote_at, state.webullStatus].join('|');
        if (digest !== state.webullDigest) {
          state.webullDigest = digest;
          if (state.unlocked && state.data) render();
        }
      })
      .catch(function () { webullFailed(); })
      .finally(function () { state.webullPending = false; });
  }

  function maybeFetchWebull(force) {
    if (state.webullPending) return;
    if (!force && Date.now() < (state.webullNextAt || 0)) return;
    fetchWebull();
  }

  function buildWebullBlock() {
    var w = state.webull;
    var sec = el('section', 'sec webull');
    sec.id = 'webull';
    sec.setAttribute('aria-labelledby', 'webullTitle');

    var head = el('div', 'sec-head');
    var h = el('h2', 'sec-title', t('js.wb.title'));
    h.id = 'webullTitle';
    head.appendChild(h);
    if (state.webullStatus === 'error') head.appendChild(el('span', 'wb-status error', t('js.wb.unavailable')));
    else if (!w) head.appendChild(el('span', 'wb-status loading', t('js.wb.loading')));
    head.appendChild(el('span', 'stamp', (w && w.quote_at) ? t('js.wb.stamp', { t: stampSec(w.quote_at) }) : '–'));
    sec.appendChild(head);

    if (!w) {
      sec.appendChild(el('div', 'wb-empty', state.webullStatus === 'error' ? t('js.wb.empty') : t('js.wb.loading')));
      var foot0 = el('div', 'tbl-foot');
      foot0.innerHTML = t('js.wb.foot');
      sec.appendChild(foot0);
      return sec;
    }

    var change = (w.change !== null && w.change !== undefined) ? Number(w.change)
      : ((w.prev !== null && w.prev !== undefined) ? (Number(w.price) - Number(w.prev)) : 0);
    var pct = (w.pct !== null && w.pct !== undefined) ? Number(w.pct)
      : ((w.prev ? change / Number(w.prev) * 100 : 0));

    var row = el('div', 'price-row');
    var p = el('div', 'price ' + cls(change), fmt(w.price, 2));
    p.setAttribute('aria-label', t('js.priceAria', { cur: t('cur.name.USD'), price: fmt(w.price, 2) }));
    row.appendChild(p);
    var chg = el('div', 'chg');
    chg.appendChild(el('span', 'v ' + cls(change), signed(change, 2)));
    chg.appendChild(el('span', 'p', signed(pct, 2) + '%'));
    row.appendChild(chg);
    var yh = (state.data && state.data.market && state.data.market.USD) ? state.data.market.USD.price : null;
    if (yh !== null && yh !== undefined && isFinite(yh)) {
      var diff = Number(w.price) - Number(yh);
      row.appendChild(el('div', 'wb-vs ' + cls(diff), t('js.wb.vs', { v: signed(diff, 2) })));
    }
    sec.appendChild(row);

    var hl = el('div', 'hl');
    if (w.high !== null && w.high !== undefined) hl.innerHTML += t('js.high') + ' <b>' + fmt(w.high, 2) + '</b>';
    if (w.low !== null && w.low !== undefined) hl.innerHTML += t('js.low') + ' <b>' + fmt(w.low, 2) + '</b>';
    if (w.prev !== null && w.prev !== undefined) hl.innerHTML += t('js.prev') + ' <b>' + fmt(w.prev, 2) + '</b>';
    if (w.open !== null && w.open !== undefined) hl.innerHTML += t('js.wb.open') + ' <b>' + fmt(w.open, 2) + '</b>';
    hl.appendChild(el('span', 'src', t('js.wb.src') + (w.maker ? ' (' + w.maker + ')' : '')));
    sec.appendChild(hl);

    if (state.webullStatus === 'error') {
      sec.appendChild(el('div', 'wb-warn', t('js.wb.failKeep', { t: w.quote_at ? stampSec(w.quote_at) : '–' })));
    }

    var foot = el('div', 'tbl-foot');
    foot.innerHTML = t('js.wb.foot');
    sec.appendChild(foot);
    return sec;
  }

  /* ── 토스 · 카카오뱅크 (텔레그램 @toss_and_kakaobank) ───────── */
  function buildTossBlock() {
    var tk = state.toss;
    var sec = el('section', 'sec toss');
    sec.id = 'tossKakao';
    sec.setAttribute('aria-labelledby', 'tossTitle');
    var head = el('div', 'sec-head');
    var h = el('h2', 'sec-title', t('js.tk.title'));
    h.id = 'tossTitle';
    head.appendChild(h);
    var latest = tk && tk.latest;
    if (latest) head.appendChild(el('span', 'stamp', t('js.tk.posted') + ' ' + stampText(latest.posted_at)));
    sec.appendChild(head);

    if (!latest) {
      sec.appendChild(el('div', 'tk-empty', t('js.tk.loading')));
      return sec;
    }
    var toss = Number(latest.toss), kakao = Number(latest.kakao), gap = Number(latest.gap);
    var cheaper = latest.cheaper || 'same';

    var rates = el('div', 'tk-rates');
    [['toss', t('js.tk.toss'), toss], ['kakao', t('js.tk.kakao'), kakao]].forEach(function (row) {
      var key = row[0];
      var box = el('div', 'tk-bank' + (cheaper === key ? ' win' : ''));
      var top = el('div', 'tk-bank-top');
      top.appendChild(el('span', 'tk-name', row[1]));
      if (cheaper === key) top.appendChild(el('span', 'tk-win-badge', t('js.tk.best')));
      box.appendChild(top);
      box.appendChild(el('div', 'tk-val', fmt(row[2], 2)));
      rates.appendChild(box);
    });
    sec.appendChild(rates);

    var dir = el('div', 'tk-gap ' + (cheaper === 'toss' ? 'toss' : (cheaper === 'kakao' ? 'kakao' : 'same')));
    if (cheaper === 'same') dir.textContent = t('js.tk.same');
    else dir.textContent = t(cheaper === 'toss' ? 'js.tk.cheaperToss' : 'js.tk.cheaperKakao', { gap: fmt(gap, 2) });
    sec.appendChild(dir);

    var foot = el('div', 'tbl-foot');
    var suspect = (tk.suspects_excluded > 0) ? t('js.tk.suspect', { n: tk.suspects_excluded }) : '';
    foot.innerHTML = t('js.tk.foot', {
      url: tk.channel_url || 'https://t.me/toss_and_kakaobank',
      posted: stampText(latest.posted_at),
      checked: hhmmss(tk.fetched_at),
      suspect: suspect
    });
    sec.appendChild(foot);
    return sec;
  }

  function buildSection(d, cur) {
    var meta = CUR[cur];
    var m = d.market[cur] || {};
    var banks = (d.bank_list || []).filter(function (b) { return b && b[cur]; });
    var priceUnit = m.unit || meta.unit;

    var sec = el('section', 'sec');
    sec.setAttribute('data-cur', cur);
    sec.setAttribute('aria-labelledby', 'sec-' + cur);

    var head = el('div', 'sec-head');
    var h = el('h2', 'sec-title');
    h.id = 'sec-' + cur;
    h.textContent = t('js.title.' + cur);
    if (cur === 'JPY') { var u = el('span', 'unit', t('js.per100')); h.appendChild(u); }
    head.appendChild(h);
    var stamp = el('span', 'stamp', t('js.quote') + ' ' + stampText(m.quote_time));
    head.appendChild(stamp);
    sec.appendChild(head);

    var change = (m.price != null && m.prev != null) ? (m.price - m.prev) : 0;
    var pct = (m.prev ? change / m.prev * 100 : 0);
    var row = el('div', 'price-row');
    var p = el('div', 'price ' + cls(change), fmt(m.price, 2));
    p.setAttribute('aria-label', t('js.priceAria', { cur: t('cur.name.' + cur), price: fmt(m.price, 2) }));
    row.appendChild(p);
    var chg = el('div', 'chg');
    chg.appendChild(el('span', 'v ' + cls(change), signed(change, 2)));
    chg.appendChild(el('span', 'p', signed(pct, 2) + '%'));
    row.appendChild(chg);
    sec.appendChild(row);

    var hl = el('div', 'hl');
    if (m.day_high != null) hl.innerHTML += t('js.high') + ' <b>' + fmt(m.day_high, 2) + '</b>';
    if (m.day_low != null) hl.innerHTML += t('js.low') + ' <b>' + fmt(m.day_low, 2) + '</b>';
    if (m.prev != null) hl.innerHTML += t('js.prev') + ' <b>' + fmt(m.prev, 2) + '</b>';
    hl.innerHTML += '<span class="src" style="margin-left:auto;opacity:.85">' + t('js.source') + ': Yahoo Finance' + (m.symbol ? ' (' + m.symbol + ')' : '') + '</span>';
    sec.appendChild(hl);

    /* 표 */
    var bestBuy = null, bestSell = null;
    banks.forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      if (bestBuy === null || q.buy < bestBuy) bestBuy = q.buy;
      if (bestSell === null || q.sell > bestSell) bestSell = q.sell;
    });

    var wrap = el('div', 'tbl-wrap');
    var tbl = el('table', 'banks');
    tbl.innerHTML = '<caption>' + t('cur.name.' + cur) + t('js.captionSuffix') + '</caption>' +
      '<thead><tr><th scope="col">' + t('js.th.bank') + '</th><th scope="col">' + t('js.th.base') + '</th><th scope="col">' + t('js.th.gap') + '</th>' +
      '<th scope="col" class="cash">' + t('js.th.cashBuy') + '</th><th scope="col" class="cash">' + t('js.th.cashSell') + '</th>' +
      '<th scope="col">' + t('js.th.date') + '</th><th scope="col">' + t('js.th.time') + '</th></tr></thead>';
    var tb = el('tbody');
    banks.forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      var gap = (m.price != null) ? (m.price - q.base) : null;
      var tr = el('tr');
      var isBestBuy = bestBuy !== null && Math.abs(q.buy - bestBuy) < 1e-9;
      var isBestSell = bestSell !== null && Math.abs(q.sell - bestSell) < 1e-9;
      if (isBestBuy) tr.className = 'best';

      var tdName = el('td');
      var nm = el('span', 'bank-name', bankName(b));
      if (isBestBuy) { var b1 = el('span', 'badge buy', t('js.badge.buy')); nm.appendChild(b1); }
      if (isBestSell) { var b2 = el('span', 'badge sell', t('js.badge.sell')); nm.appendChild(b2); }
      tdName.appendChild(nm);
      tr.appendChild(tdName);

      var tdBase = el('td', 'base', fmt(q.base, 2));
      tr.appendChild(tdBase);

      var tdGap = el('td', 'gap ' + cls(gap), signed(gap, 2));
      tr.appendChild(tdGap);

      var tdBuy = el('td', 'cash', fmt(q.buy, 2));
      var tdSell = el('td', 'cash', fmt(q.sell, 2));
      tr.appendChild(tdBuy);
      tr.appendChild(tdSell);

      tr.appendChild(el('td', 'date', (b.date || '').replace(/^\d{4}[-.]/, '').replace(/[-.]/, '.')));
      tr.appendChild(el('td', 'time', b.time || '–'));
      tb.appendChild(tr);
    });
    tbl.appendChild(tb);
    wrap.appendChild(tbl);
    sec.appendChild(wrap);

    var foot = el('div', 'tbl-foot');
    var mAge = ageMinutes(m.quote_time);
    var staleNote = mAge > 60 ? t('js.footStale', { time: hhmm(m.quote_time) }) : '';
    foot.innerHTML = t('js.foot', { price: fmt(m.price, 2), stale: staleNote });
    sec.appendChild(foot);
    if (cur === 'USD') sec.appendChild(buildBrokerBlock(m));
    return sec;
  }

  /* ── 계산기 ─────────────────────────── */
  function parseAmount(v) {
    var n = Number(String(v).replace(/[^0-9.]/g, ''));
    return isNaN(n) ? 0 : n;
  }

  function renderCalc() {
    var d = state.data;
    var body = $('calcBody');
    if (!d || !body) return;
    var cur = state.calcCur, meta = CUR[cur], mode = state.calcMode;
    var amount = state.calcAmount[cur];
    var disc = state.discount / 100;

    $('calcSymbol').textContent = meta.sym;
    $('calcUnit').textContent = cur === 'JPY' ? t('js.calc.unitYen') : meta.label;
    $('calcResultHead').textContent = mode === 'buy' ? t('js.calc.headBuy') : t('js.calc.headSell');

    var rows = [];
    (d.bank_list || []).forEach(function (b) {
      var q = b[cur];
      if (!q) return;
      var applied;
      if (mode === 'buy') applied = q.base + (q.buy - q.base) * (1 - disc);
      else applied = q.base - (q.base - q.sell) * (1 - disc);
      var krw = (amount / (q.unit || meta.unit)) * applied;
      rows.push({ code: b.code, name: bankName(b), applied: applied, krw: krw, time: b.time, date: b.date });
    });

    var best = null;
    rows.forEach(function (r) {
      if (best === null) { best = r; return; }
      if (mode === 'buy' ? r.applied < best.applied : r.applied > best.applied) best = r;
    });

    body.innerHTML = '';
    rows.forEach(function (r) {
      var tr = el('tr');
      if (best && r.code === best.code) tr.className = 'best';
      tr.appendChild(el('td', null, r.name + (best && r.code === best.code ? (mode === 'buy' ? t('js.calc.bestBuy') : t('js.calc.bestSell')) : '')));
      tr.appendChild(el('td', null, fmt(r.applied, 2)));
      tr.appendChild(el('td', null, fmt(Math.round(r.krw), 0) + t('js.won')));
      body.appendChild(tr);
    });

    var unitNote = cur === 'JPY' ? t('js.calc.noteYen') : '';
    $('calcNote').textContent = t('js.calc.note', {
      yen: unitNote,
      disc: state.discount,
      formula: mode === 'buy' ? t('js.calc.formulaBuy') : t('js.calc.formulaSell')
    });
  }

  /* ── 이벤트 ─────────────────────────── */
  function bind() {
    var langSwitch = $('langSwitch');
    if (langSwitch) langSwitch.addEventListener('click', function (e) {
      var b = e.target.closest('.lang-btn'); if (!b) return;
      var next = b.getAttribute('data-lang');
      if (next !== LANG) setLang(next);
    });

    var btn = $('btnRefresh');
    if (btn) btn.addEventListener('click', function () {
      state.nextAt = Date.now() + TICK_MS;
      state.lastClientAt = 0;
      state.clientForce = true;
      state.liveSkipUntil = 0;
      state.liveFailStreak = 0;
      state.webullNextAt = 0;
      state.webullFailStreak = 0;
      load(false);
      loadBrokers();
      if (state.cur === 'ALL' || state.cur === 'USD') maybeFetchWebull(true);
    });

    var pauseBtn = $('btnPause');
    if (pauseBtn) pauseBtn.addEventListener('click', function () { setPaused(!state.paused); });

    var lockBtn = $('btnLock');
    if (lockBtn) lockBtn.addEventListener('click', function () {
      try { localStorage.removeItem(LOCK_KEY); } catch (e) {}
      location.reload();
    });

    document.querySelectorAll('.tab').forEach(function (tab) {
      tab.addEventListener('click', function () {
        document.querySelectorAll('.tab').forEach(function (t) { t.setAttribute('aria-selected', 'false'); });
        tab.setAttribute('aria-selected', 'true');
        state.cur = tab.getAttribute('data-cur');
        render();
        syncUrl();
        maybeFetchWebull(false);
      });
    });

    $('calcCur').addEventListener('click', function (e) {
      var b = e.target.closest('.chip'); if (!b) return;
      state.calcCur = b.getAttribute('data-c');
      this.querySelectorAll('.chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
      $('calcAmount').value = state.calcAmount[state.calcCur].toLocaleString(locale());
      renderCalc();
    });

    $('calcMode').addEventListener('click', function (e) {
      var b = e.target.closest('.chip'); if (!b) return;
      state.calcMode = b.getAttribute('data-m');
      this.querySelectorAll('.chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
      renderCalc();
    });

    var amount = $('calcAmount');
    amount.addEventListener('input', function () {
      var n = parseAmount(amount.value);
      state.calcAmount[state.calcCur] = n;
      var pos = amount.selectionStart;
      var formatted = n.toLocaleString(locale());
      if (formatted !== amount.value && (amount.value.length - 0) < 18) {
        amount.value = formatted;
        try { amount.setSelectionRange(pos + (formatted.length - formatted.replace(/,/g, '').length), pos + (formatted.length - formatted.replace(/,/g, '').length)); } catch (e) {}
      }
      renderCalc();
    });

    var slider = $('calcDiscount');
    slider.addEventListener('input', function () {
      state.discount = Number(slider.value);
      $('calcDiscountOut').textContent = state.discount + '%';
      renderCalc();
    });

    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && !state.paused) { state.nextAt = Date.now() + TICK_MS; load(false); loadBrokers(); maybeFetchWebull(false); }
    });
  }

  function setPaused(paused) {
    state.paused = !!paused;
    var b = $('btnPause');
    if (b) b.setAttribute('aria-pressed', String(state.paused));
    var ic = $('pauseIco'), lb = $('pauseLbl');
    if (ic) ic.textContent = state.paused ? '▶' : '⏸';
    if (lb) { lb.setAttribute('data-i18n', state.paused ? 'resume' : 'pause'); lb.textContent = t(state.paused ? 'resume' : 'pause'); }
    if (state.paused) {
      state.nextAt = null;
    } else {
      state.nextAt = Date.now() + TICK_MS;
      load(false);
      maybeFetchWebull(false);
    }
    tickCountdown();
  }

  /* ── 타이머 ─────────────────────────── */
  function startLoop() {
    state.nextAt = Date.now() + TICK_MS;
    setInterval(function () {
      if (state.paused || document.hidden) return;
      if (state.cur === 'ALL' || state.cur === 'USD') maybeFetchWebull(false);
      if (state.inflight) return;
      if (Date.now() >= state.nextAt) {
        state.nextAt = Date.now() + currentInterval();
        load(false);
        if (Date.now() - (state.lastBrokerAt || 0) > 60000) loadBrokers();
      }
    }, 500);
    setInterval(tickCountdown, 500);
  }

  /* ── 시작 ───────────────────────────── */
  function showApp() {
    state.unlocked = true;
    var lock = $('lockScreen'); if (lock) lock.hidden = true;
    var root = $('appRoot'); if (root) root.hidden = false;
    LANG = readLang();
    applyStatic();
    paintLangSwitch();
    var q = new URLSearchParams(location.search).get('cur');
    if (q && CUR[q]) {
      state.cur = q;
      document.querySelectorAll('.tab').forEach(function (t) {
        t.setAttribute('aria-selected', String(t.getAttribute('data-cur') === q));
      });
    }
    var wbStored = readStoredWebull();
    if (wbStored) { state.webull = wbStored; state.webullStatus = 'idle'; }
    bind();
    startLoop();
    load(true);
    loadBrokers();
    if (state.cur === 'ALL' || state.cur === 'USD') maybeFetchWebull(true);
  }

  function init() {
    var params = null;
    try { params = new URLSearchParams(location.search); } catch (e) {}
    var k = params ? params.get('k') : null;
    var keyOk = k ? tryKey(k) : false;
    if (keyOk) persistUnlock();
    if (k) {
      try {
        params.delete('k');
        var qs = params.toString();
        history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
      } catch (e) {}
    }
    LANG = readLang();
    if (keyOk || isUnlocked()) { showApp(); return; }

    /* 잠금 화면만 표시 — 이 상태에서는 환율을 불러오지 않는다 */
    var lock = $('lockScreen'), root = $('appRoot');
    if (lock) lock.hidden = false;
    if (root) root.hidden = true;
    applyStatic();
    paintLangSwitch();
    var form = $('lockForm'), input = $('lockKey'), err = $('lockErr');
    if (k && !keyOk && err) err.hidden = false;
    if (form) form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (tryKey(input.value)) {
        persistUnlock();
        if (err) err.hidden = true;
        showApp();
      } else {
        if (err) err.hidden = false;
        try { input.select(); } catch (e) {}
      }
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
