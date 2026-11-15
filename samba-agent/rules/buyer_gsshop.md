# 구매 에이전트 — GS샵

공통 규칙([buyer_default.md](buyer_default.md))을 잇는다. 여기에는 이 소싱처만의 차이만 적는다.
실화면 근거: [gsshop_recon_1115.md](gsshop_recon_1115.md) · 설계서 `samba-wave/docs/superpowers/specs/2026-11-15-gsshop-auto-purchase-design.md`.

## 상태(2026-11-16)
- 스크립트 1단계 작성 완료, 라이브 검증 전 → sources.yaml `status: scripts_pending`(구매를 시작하면 사람에게).
- 개시 순서: DRY_RUN 1건 → DRY_RUN_DIGITS → 사람 승인 실결제 1~3건 → active·자동승인.

## 흐름
1. `gsshop_product_snapshot` — 원문링크의 `prdid` 로 상품을 연다(sources.yaml product_id). '로그아웃' 링크로 로그인 판정.
   **바로접속 ON 필수**(바로ON 5% 혜택): 헤더 '바로접속 ON' 이 아니면 baroOn.gs 스위치(btn_off)로 1회 전환 후 재진입,
   그래도 OFF 면 `error: baro_off` → 사람에게. 옵션은 `#prditmidSel` 목록 글자와 주문 옵션을 **공백 제외 정확일치**
   (strict_option) — 못 맞추면 바로구매를 누르지 않는다. 선택 확인은 `#selectedOpt` DT. '바로구매' → 같은 탭 주문서
   (`/ord/ordsht/ordSht.gs`) → 옵션·수량·상품번호 되읽기. 딜(`deal.gs`)·방송·사은품 선택 상품은 1차 범위 밖.
2. 결제수단 2종 견적 `gsshop_payment_quotes`(pay_providers [site, naver], 최저 선택, 동률이면 네이버페이):
   - **GS Pay 간편결제**(site): `#method-gspay` 카드 중 'N% 즉시할인' 최대(허용 카드사만, 없으면 첫 장). 비밀번호 6자리는
     KB 결제창(stdpay.kbstar.com) 키패드 — 결제 에이전트가 키마스터 site 항목으로 넣는다.
   - **네이버페이**(naver): '다른 결제 수단' → 네이버페이. 창 안 카드는 넥슨 현대카드(naverpay_cards).
   - 금액은 오른쪽 '최종결제금액'(`#right_total_ord_amt`). 카드 즉시할인은 날짜별로 바뀌고 1인 1일 20만원 한도 — 매번 다시 읽는다.
   - 쿠폰은 자동 최대 적용 그대로, GS ALL 포인트·GS&POINT·상품권은 쓰지 않는다(order_prep 없음).
3. 배송지 — 전부 고객 직배, 매번 '새로운주소'로 입력(reuse_saved_shipping false; '최근사용주소'는 과거 고객이라 금지).
   `gsshop_set_shipping`: 받는분 → '기본 배송지로 등록' 해제 → 우편번호 찾기 팝업에서 도로명+건물번호 정확일치 줄만
   (부분일치가 섞인다, 시도명은 대조 제외) → 나머지주소 → '배송지로 등록'. 전화는 앞자리 010 + 두 칸을 비워 두고
   하네스가 업무폰을 넣는다. `gsshop_confirm_shipping` 은 되읽기만. 고객 메모는 `gsshop_set_memo`(수령장소 20자, 넘치면 사람).
4. `checkout_enter_gsshop` — card 글자로 GS Pay/네이버페이 분기, 동의(전체 → 1·2, 3은 보일 때만), 누르기 직전 옵션·상품번호·
   받는분·최종결제금액(≤ amount) 재판독. dryRun 은 결제하기 직전에서 멈춘다. 23:50~00:10 엔 누르지 않는다.
5. 완료: `/ord/ordsht/ordFsh.gs?ordNo=<10자리>` · 원가 = 최종 결제금액(paid_is_cost). 실패: `/ord/ordsht/ordCfmError.gs`
   = 결제 실패 확정(돈 안 나감) → 사유 남기고 사람에게. 주문상세 `gsshop_order_detail`(ordDtl.gs?ordNo=…&ecOrdTypCd=S)은
   타마켓주문링크(ext_order_number)로도 쓴다.

## 품절
- 옵션 글자에 '품절'이 붙은 선택지는 고르지 않는다. 바로구매 버튼이 없고 판매종료·품절 표시면 전체 품절.

## 로그인
- 로그인은 사람(캡차·휴대폰 인증). buy-1 프로필 세션 유지 전제. 로그인·인증 화면이면 `login_required` → 사람에게.

## 3곳 교차 견적(2026-11-16, 코드가 판정 — sources.yaml cross_with·cross_mode)
- 같은 품번을 더현대(`thehyundai_find_product`)·롯데온 롯데백화점(`lotteon_find_product`, cpCode=le)에서 찾아 각 주문서 최종 결제액으로 견적.
- 같은 상품 = 수집상품 품번(판매처 꼬리 '_JS'·'-JSGS' 뗀 것) 상품명 토큰 정확일치 + 브랜드. 품번 없으면 교차 안 함.
- 교차 옵션 = 색 묶음·사이즈 정확일치만. 애매하면 그 사이트를 뺀다. 견적·찾기 실패 사이트도 빼고 진행.
- GS샵 대비 500원 이상 그리고 1% 이상 싸야 넘어간다(동률·근소 차는 GS샵). compare_only 면 근거에 3곳 가격만 남기고 GS샵.
- 1순위가 배송지·주문서에서 막히면 다음 순위, 다 막히면 GS샵. GS샵이 막히면 남은 견적 싼 순서로 대체.
- 기록: source_site 는 GSShop 그대로, 주문계정 = 실제 구매처 계정, 타마켓주문링크 = 실제 구매처 주문상세 주소.
