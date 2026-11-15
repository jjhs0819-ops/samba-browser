# GS샵 실화면 정찰 기록 (2026-11-15, 사장님 크롬 시연을 Claude가 단계별 판독)

## 1. 로그인 판정
- 로그인 후 홈(index.gs) 상단: 링크 '로그아웃' href="javascript:redirectURL('logout')" class=hoverline, '마이쇼핑' redirectURL('mygs').
- 로그아웃 상태에선 같은 자리에 '로그인'. → 판정: 링크 글자 '로그아웃' 존재.

## 2. 상품 화면 (prd.gs?prdid=1132956305, 스파이더 플리스 집업, 판매자 표기 '[백화점]')
- 상품명 앞 '[백화점]' 태그 + 우측 '스파이더(백화점) 브랜드샵' 링크 → 백화점 상품 판별 단서.
- 가격 블록: 정가 153,300 / 판매가 5% 145,640 / '카드 최대 5% 즉시할인가 138,360' / 'GS Pay 최대 7% 즉시할인가 135,450'. → GS Pay 즉시할인이 카드보다 큼(이 상품 기준).
- 옵션: 커스텀 드롭다운 1개(2단 아님, 색/사이즈가 한 줄). DIV#prditmidSel.prditmidSel.tmp-select2 > a.current('옵션을 선택하세요.') + li > a.prditmidSel{n}
  - a 글자: '블랙(BLK)/100' (삼바 옵션 '블랙(BLK) / 100' 과 공백만 다름 → 공백 제거 정확일치)
  - data-value='블랙(BLK)/100,<단품코드=prdid+3자리>,N' — 세 번째 값 N = 품절 아님 추정(품절 시 Y 예상, 미확인)
  - 오른쪽 따라다니는 패널에 같은 드롭다운 복제본 #prditmidSelR (중복 주의: 본문 것 사용)
- 버튼: BUTTON#ordButtn '바로구매', BUTTON#addCartButton '장바구니' (복제본 #ordButtnFR/#addCartButtonFR). 사은품 수량칸 #gftPmoSelQty 존재(사은품 선택 상품 판별 단서 후보).

## 3. ★바로접속 ON (사장님 필수 규칙)
- 사장님: 삼바 '원문링크'로 들어오면 보통 우측 상단 '바로접속'이 OFF → 그걸 눌러 ON 으로 바꾼 뒤 원문링크를 다시 열어 결제. **항상 ON 상태에서 결제해야 혜택 적용.**
- DOM: 헤더 DIV#members-link 안 LI.baroOn '바로접속 ON', 윙 A#wing-baro-on '바로접속 ON'. 페이지 내장 JSON 에 "baroOn":true.
- OFF 상태 DOM·ON 전환 방법은 아직 미확인(오늘은 이미 ON). 쿠키 후보: appmediatype, refererURL, ecid (외부 유입 referer 로 OFF 되는 것으로 추정).
- 로봇 규칙(안): 스냅샷 시작 시 바로접속 ON 확인 → OFF 면 ON 전환 후 상품 재진입 → 그래도 OFF 면 needs_human. 결제 직전(checkout_enter)에도 재확인.

## 4. 옵션 선택 후
- 드롭다운 a.current 글자는 '옵션을 선택하세요.' 그대로 남음(선택 표시 아님!).
- 선택 결과 = DL/DIV#selectedOpt.pro_list 아래 DT '블랙(BLK)/100' + 금액 '145,640원', 수량 input(값 1) + 증감 a 2개 + a.btn_del.
- 총 금액: #choiceArea2.total '총 금액 145,640원'.
- 선택 확인은 #selectedOpt 의 DT 글자로 해야 함.

## 5. 주문서 첫 화면 (/ord/ordsht/ordSht.gs?ec_ord_no=…)
- 바로구매 → 같은 탭에서 주문서 이동(새 창 아님). URL에 ec_ord_no(주문서 번호).
- 단계표: 장바구니 > 주문서 작성/결제 > 주문완료.
- 상품 줄: 상품명 / 옵션 '블랙(BLK)/100' / 수량 / 상품가 153,300(정가 기준) / 주문금액 / '무료배송'. '총 주문금액 153,300원'.
- 결제정보(할인 자동 적용 상태로 열림):
  - 쿠폰할인: '쿠폰 최대 할인 적용중', 일반쿠폰 7,660원, 버튼 '쿠폰 조회 및 변경(1)'
  - ★'5% 할인 … 적용 (5% 할인 : 94,833원 보유)' + '바로ON혜택 ON - 5% 할인 사용하실 수 있습니다.(한도금액 내 적용)(단, 제휴사 혜택 제외)' ← 이것이 바로접속 혜택. 잔여 한도(94,833원 보유)가 있음 → 한도 소진 시 혜택 없음.
  - GS ALL 포인트(139P)·GS&POINT(206P)·GS SHOP 상품권: '모두 사용하기' 버튼, 기본 미사용.
  - 결제하실 금액: EM#total_ord_amt_span '138,358' 원 ('약 ▼10% 절약'). ← 결제수단 즉시할인 전 금액으로 보임(확인 필요)
- 결제수단:
  - 'GS Pay 간편결제' 카드 캐러셀(이전/다음 button.ctrl-btn.prev/next). 등록 카드 6장: 현대카드(5165)[7% 즉시할인·129P 적립, 첫 장] · 국민(5259) · 토스삼성(5366) · 무신사삼성(5188) · 롯데(5236) · 신한(5428). 카드마다 할부 select(일시불 기본). 'GS Pay 간편결제 계좌 2% 적립' 문구.
  - LABEL '다른 결제 수단' (펼치면 신용카드 일반·간편결제 등 — 다음 단계에서 판독)
  - 결제 버튼: BUTTON#btn_order_sheet_payment.gui-btn.red.giant.round '결제하기'
- 동의 체크박스(기본 해제): #orderAgreeAll(전체) · #orderAgree1 상품/가격/할인/배송 · #orderAgree2 개인정보 수집 이용 · #orderAgree3 결제서비스 이용. (#chkSamsungSuperSave 는 건드리지 않음)
- 배송지 폼(기본 = 빈 새 주소 입력 상태):
  - 버튼 '배송지 등록' / '새로운주소' / '이전주소', '최근사용주소 :' 고객명 5개 a.preDlvInfo(과거 고객 → 로봇은 사용 금지, 이름 겹침 위험)
  - #rcvrNm0 받는분 · #zipCode1_0 / #baseAddr0 / #dtlAddr0 (모두 readonly → '우편번호 찾기' a[href="javascript:search_zip('0')"] 로만 입력)
  - 연락처: 앞자리(010, select 추정) + #genrlTxnoTelno0 + #genrlDtlTelno0 → phone_formats 3칸
  - ★#baseDlvpRegReqFlg0 '기본 배송지로 등록' 기본 체크됨 → 로봇은 반드시 해제(고객 주소가 기본배송지로 쌓임 방지)
  - #dlvRelsFshSmsSndYn0 받는분 배송알림(해제 유지) · #dlvPickMsgCntnt0 수령장소(한글 20자) = 메모칸

## 6. 우편번호 찾기 (별도 팝업 창)
- a href="javascript:search_zip('0')" → window.open('/cust/popup/jrzipcode/JrZipCodeStart.gs?mode=2&param=sub_addr0&param1=zipCode1_0…', 'win1') — 새 창(같은 탭 아님). 결과는 opener 주문서 칸(zipCode1_0, baseAddr0/sAddr1 0, dtlAddr0 등)에 채워짐.
- 화면 1: textbox placeholder '도로/건물명/아파트명' + 검색(submit) 버튼. Enter 로도 검색.
- 결과: 'N건' + 목록 link(href javascript:;) 줄 글자 '02559 서울특별시 동대문구 답십리로 27(전농동, …) [지번] …'. ★부분일치 결과가 섞여 나옴('답십리로 27' 검색에 '답십리로23나길 27' 등 29건) → 도로명+건물번호 정확 일치 줄만 선택(더현대·패플 주소 키 로직 재사용).
- 화면 2(줄 선택 후): 고른 주소 표시 + textbox placeholder '나머지주소(동/호수, 번지, 층수)' + 버튼 '다른 주소 검색' / '배송지로 등록'(파란 버튼) → 누르면 주문서로 값 전달·창 닫힘(추정).
- 로봇 앱은 팝업 창을 탭으로 다룸(tabs.list 에서 최근 탭으로 전환). 팝업 직접 URL 진입은 opener 가 없어 주문서에 반영 안 되므로 반드시 주문서에서 search_zip 클릭으로 열 것.

## 7. 배송지 입력 완료 상태 (사장님 시연)
- 연락처 = 업무폰(010-8282-3536) 사용 확인 → customer_phone:false 맞음.
- 연락처 칸: 앞자리 커스텀 드롭다운 a#current_genrlRegonTelno0 + ul#list_genrlRegonTelno0 (값은 hidden #genrlRegonTelno0, 기본 010) / text #genrlTxnoTelno0 / text #genrlDtlTelno0 → phone_field_ids [genrlTxnoTelno0, genrlDtlTelno0], phone_formats [phone-mid, phone-last] (앞자리 010 기본값 확인만).
  (휴대폰 별도칸 celphnTxnoTelno0/celphnDtlTelno0 도 존재 — '추가 연락처'로 보임, 비움)
- 팝업 '배송지로 등록' 후 채워지는 값: #zipCode1_0 '59252'(5자리) · #baseAddr0 / #dtlAddr0(표시용) · hidden #sAddr10 도로명 '…강진군 백용길 71' · #sAddr20 상세 · #sAddr30/#sAddr40 지번 · #hideRoadNmAddrUseFlg0 'Y' · #hideRegonCd0.
  → 되읽기는 hidden sAddr10(도로명+건물번호) + zipCode1_0 로 대조.
- ⚠️ 행정구역 명칭: '전남광주통합특별시'(통합 후 새 이름). 삼바 주문 주소가 '전라남도 …'일 수 있음 → 시도명은 대조에서 빼고 '시군구+도로명+건물번호'로 대조.
- 고객메모 있으면 #dlvPickMsgCntnt0 '수령장소'(한글 20자)에 넣음(사장님 방식). 넘치면 needs_human.
- '기본 배송지로 등록'(#baseDlvpRegReqFlg0)은 사장님 시연에선 체크된 채 진행 → 로봇은 해제(주소록 오염 방지, 결제 영향 없음).

## 8. 결제수단 — GS Pay 현대카드(5165) 선택 상태
- 라디오 input#chk-method-gspay[name=method-choice][value=method-gspay] checked.
- 카드 캐러셀: .swiper-slide (선택된 카드 = class 'on', 예 'swiper-slide swiper-slide-visible on' 현대카드(5165)). 슬라이드 글자 = '<즉시할인 문구> <카드명> (<끝4자리>) 신용 <할부>'.
- ★최종 금액은 오른쪽 요약 .purchase-price 의 #right_total_ord_amt 로 읽는다 (EM#total_ord_amt_span 138,358 은 카드 즉시할인 전).
  - 글자: '최종 결제금액 | 상품금액 153,300원 | 할인금액 14,942원 | 카드즉시할인(7%) 9,680원 | 즉시할인은 1인 일 최대20만원 한도… | 최종결제금액 약 16% 할인 128,678원'
  - ⚠️ 카드 즉시할인 1인 1일 최대 20만원 한도 → 같은 날 여러 건이면 뒤 건은 할인 줄어듦 → 매 건 결제 직전 재판독 필수.
- 할인 내역(삼바 원가 대비): 정가 153,300 − 쿠폰 7,660 − 바로ON 5%(7,282) = 138,358 − GS Pay 현대 7% 9,680 = 128,678.
- 현금영수증 라디오 #rdo_rcpt_n '미발행' 기본 선택(카드라 무관).

## 9. 결제수단 — 네이버페이 선택 상태
- '다른 결제 수단' = radio #chk-method-other[name=method-choice][value=method-other].
- 간편결제 라디오[name=choiceSettleExt]: #npayChoice(npay) 네이버페이 · #paycoChoice 페이코 · #daumKakaoPayChoice 카카오페이 · #tossPayChoice 토스.
- 네이버페이 선택 시 최종결제금액 138,358 (카드 즉시할인 줄 없음, 약 10% 할인). GS Pay 현대 128,678 대비 +9,680원.
  → 이 상품은 GS Pay 압승. 네이버페이 창 안의 카드 혜택(넥슨현대)은 GS샵 주문서에 표시되지 않음 — 네이버 창 금액은 미확인.
- 견적 스크립트: method-gspay(+카드 슬라이드 on) 일 때 #right_total_ord_amt, method-other+npay 일 때 #right_total_ord_amt 두 번 읽기.

## 10. 결제하기 직전 상태 (사장님 실제 선택)
- 결제수단: GS Pay(#chk-method-gspay) + 카드 현대카드(5165) — 카드 슬라이드는 반드시 #method-gspay(.method-selection) 범위 안 .swiper-slide.on 로 읽을 것(페이지에 다른 swiper 브랜드 캐러셀이 있어 .swiper-slide.on 전역 검색하면 오판).
- 동의: #orderAgreeAll 체크 → #orderAgree1·#orderAgree2 체크. #orderAgree3(결제서비스)는 GS Pay 선택 시 숨김(체크 불필요) — 네이버페이 선택 시 노출되는지는 미확인.
- 최종결제금액 128,678원(#right_total_ord_amt). 결제 버튼 #btn_order_sheet_payment enabled, onclick 속성 없음(이벤트 리스너).

## 11. ★자정 넘어 다시 연 주문서 (11-16 00시대) — 카드 즉시할인은 날짜별로 바뀐다
- 첫 '결제하기' 결과 결제 안 됨(원인 미상, 사장님이 결제창 다시 띄움) → 새 주문서(ec_ord_no 바뀜).
- 11-15 행사 'GS PAY 최대 7% 즉시할인'(현대카드) 종료 → 11-16 은 롯데카드(5236) '5% 즉시할인 132P 적립'.
- GS샵은 할인 카드를 캐러셀 맨 앞으로 옮기고 자동 선택(on)한다. 11-16 순서: 롯데(5%) · 신한 · 현대 · 토스삼성 · 무신사삼성 · 국민. 할인 없는 카드는 문구 없음.
- 최종 131,448 = 138,358 − 카드즉시할인(5%) 6,910.
- 로봇 규칙: 카드 고정 금지. #method-gspay .swiper-slide 중 'N% 즉시할인' N 최대 카드 선택(동률·없음이면 첫 장) → 선택 후 #right_total_ord_amt 재판독. 금고 비밀번호는 GS Pay 공통(카드별 아님, 추정).
- 같은 날 1인 20만원 즉시할인 한도.

## 12. 결제 실패 화면 (첫 시도, 자정 직후)
- URL /ord/ordsht/ordCfmError.gs?errMsg=<hex 인코딩 사유>, title '주문/결제실패 - GS SHOP'.
- 본문 '주문/결제가 실패하였습니다.' + '사유 :선택하신 신용카드의 즉시할인 적용 시간이 종료되었습니다.' 버튼 '장바구니로 이동' / '메인페이지로 이동'.
- 원인: 11-15 현대카드 7% 행사 주문서를 자정 넘겨 결제 → 결제 거절, 결제 안 됨.
- 로봇 규칙: ordCfmError.gs 감지 = 결제 실패 확정(돈 안 나감). 사유 글자를 기록하고 needs_human(또는 '즉시할인 적용 시간이 종료' 이면 주문서 새로 열어 1회 재견적). 23:50~00:10 사이엔 결제 진입 보류 권장.

## 13. GS Pay 결제창 (사장님 스크린샷)
- '결제하기' → 새 팝업 창 title 'KB Platform GS', URL https://stdpay.kbstar.com/std/gspay/cst/u/payreqauth/main (KB 국민은행 표준결제 — GS Pay 운영사).
- 화면: '결제비밀번호를 입력해주세요' + 점 6개(★6자리) + '비밀번호 재설정 >' + '계좌결제 시에는 비밀번호 입력이 필요합니다.' + 닫기 X.
- 키패드: 숫자 0~9 가 매번 섞인 배치(예: 9 1 4 / 5 3 7 / 6 0 2 / ⌫ 8), 글자가 그대로 보이는 버튼형(이미지 OCR 필요 여부 미확인 — DOM 판독 필요). 확인 버튼 없음 → 6자리 입력 시 자동 제출 추정 → keypad_submit 불필요.
- 주문서 하단 안내: '팝업창 차단이 설정되어 있으면 결제가 진행되지 않습니다.'
- 앱 작업: 호스트 stdpay.kbstar.com 의 키패드 DOM(버튼 글자 vs 이미지, 포커스 필요 여부) 실측 → 필요 시 VIRTUAL_KEYPAD_HOSTS / FOCUS_EMULATION_HOSTS 추가. 금고 provider=site, GS Pay 6자리.

## 14. 주문 완료 화면
- URL /ord/ordsht/ordFsh.gs?ordNo=<10자리 주문번호>&accmExpctAmt=… , title '주문완료 - GS SHOP'.
- 본문 '주문과 결제가 정상적으로 완료되었습니다.' / '주문번호 : 3483083498'(10자리) / 상품 줄 '[옵션:블랙(BLK)/100]' 1개 153,300 → 131,448.
- 배송정보 되읽기: 받으시는 분, '도로명 주소 > (59252) …백용길 71 용월리154-1', 연락처 010-8282-3536.
- 할인정보: 쿠폰할인 7,660 · 5%할인(바로ON) 7,282 · 카드즉시할인 6,910 · 최종 결제금액 131,448.
- 결제정보: 'GS Pay 131,448 원 2026.11.16 (롯데카드[5236-…] 일시불 승인번호:…' · 적립예정 GS ALL 포인트 132P.
- 완료 후 팝업 없음. 링크 '주문/배송내역', 배송지변경 /ord/mod/modDlvp.gs?ordNo=…
- payer 정규식: 완료 URL `/ord/ordsht/ordFsh\.gs\?ordNo=(\d+)`, 실패 URL `/ord/ordsht/ordCfmError\.gs`, 본문 '주문번호 : (\d+)'. 원가(paid_is_cost) = '최종 결제금액' 131,448.
- 타마켓주문링크(ext_order_number) 후보: https://www.gsshop.com/ord/dlvcursta/popup/ordDtl.gs?ordNo={}&ecOrdTypCd=S (주문상세 실주소 확인 필요)

## 15. 주문상세 (gsshop_order_detail / 타마켓주문링크)
- ✅ https://www.gsshop.com/ord/dlvcursta/popup/ordDtl.gs?ordNo={주문번호}&ecOrdTypCd=S 정상 열림, title '상세주문내역 - GS SHOP'.
- 판독: '주문번호 : N' · 상품 '[옵션:…]' · 'N원 / N개' · 진행상태 '결제완료' · 받으시는 분 '이름 / 전화' · 배송주소 · 할인정보 · 결제정보 '결제금액 N원' 'GS Pay N원' 카드명.
- → order_detail_url 틀로 사용(교차 아닌 GS 구매도 타마켓주문링크로 기입 가능).

## 16. 삼바 기록 (사장님 방식 = 운영 DB 실례)
- GS샵 구매: sourcing_order_number=GS 주문번호, cost=최종 결제금액, ext_order_number=ordDtl.gs 주소, sourcing_account_id=GS샵 계정(sa_01KVA1GAZ7…), status wait_ship.
- 롯데온 교차구매: source_site GSShop 유지 · sourcing_account_id=롯데온 계정 · ext_order_number=https://www.lotteon.com/p/order/claim/orderDetail?odNo={롯데온주문번호}.

## 17. 바로접속(바로방문) ON 구조 — 11-16 판독
- 헤더 '바로접속 ON' 클릭 → https://event.gsshop.com/event/pc/baroOn.gs (안내 페이지). '고객님의 지금 바로방문 상태입니다 [ON/OFF 스위치 img btn_on.png|btn_off.png, 부모 a href=javascript:;]'.
- 안내문: '바로방문 OFF상태는 버튼 터치시 바로방문 ON으로 전환됩니다.' / '바로방문ON 이후에는 제휴사 혜택을 받을 수 없습니다.'
  → OFF = 마지막 유입이 제휴사(가격비교·제휴링크 등)로 잡힌 상태로 추정. ON 상태에서 스위치를 눌러도 꺼지지 않음(사장님 확인).
- 페이지 스크립트: ON 처리 = 숨은 iframe#forProc.src = 'https://event.gsshop.com/event/pc/baroOnProc.gs'. 바로가기 주소 'https://www.gsshop.com/alia/aliaGate.gs?media=…&gourl=http://www.gsshop.com/index.gs'(직접방문 게이트).
- 삼바 vercel referer 로 상품을 열어도 ON 유지(재현 안 됨). OFF 조건 미확정.
- 로봇 규칙: 스냅샷이 baroOn 아님을 보면 → baroOn.gs 열기 → btn_off 이미지(부모 a) 클릭 → 2초 → 상품 재진입 → '바로접속 ON'/"baroOn":true 재확인, 아니면 needs_human. 로봇 프로필은 제휴 링크로 들어가지 않으므로 대부분 ON 예상.

## 18. 로그인 휴대폰 인증 (사장님 증언)
- 아이디/비번 로그인 후 가끔 휴대폰 번호 인증 요구 — 조건 미상(새 기기·장기 미접속 추정). 캡차도 있음.
- 로봇: 로그인은 사람(세션 유지). 스냅샷/로그인확인에서 로그인 화면·인증 화면이면 needs_human + 알림. 세션 유지 확인을 매시 정각 배치 전에 해 두면 결제 지연 줄어듦.

## 19. 로그인 휴대폰 인증 실화면 (11-16, 로봇 앱)
- 로그인 직후 URL /cust/login/login.gs?mode=dvCert&agk=… , 팝업 '휴대폰 인증' — '안전한 이용을 위해 휴대폰 인증이 필요합니다. 새로운 기기 또는 접속 환경 변경 시 추가 인증이 필요할 수 있습니다.' [다음]
- → 조건 = 새 기기/접속 환경 변경(GS 문구). 로봇 프로필은 한번 인증하면 유지 예상. 'mode=dvCert' 감지 시 login_required(사람).

## 20. 로봇 앱 실전 시험(결제 없음) 11-16 — 통과 (커밋 8b0d42e7)
- snapshot ✅ 옵션 블랙(BLK)/100 정확일치·주문서 이동·qty 1·base 138,358 / quotes ✅ GS Pay 롯데(5236) 5% 131,448 · 네이버페이 138,358 / set_shipping ✅ 답십리로 27 정확일치 1건·우편 02559·기본배송지 해제·전화칸 [54,55] / confirm ✅ / checkout dryRun ✅ 두 수단 모두 결제하기 직전 멈춤 / amount 130,000 < 131,448 → 거부 ✅ / order_detail ✅ 3483083498 결제완료 131,448.
- 로봇 앱 판독 특이점: 기본 결제수단이 '다른 결제 수단+네이버페이'로 열릴 수 있음(마지막 사용 수단 기억 추정) · 동의는 전체동의만 보임 · 주소 등록 직후 주문서 수 초 무응답 · 등록 뒤 주소칸은 roadNm*.
- 남은 실측: KB GS Pay 키패드(stdpay.kbstar.com) DOM — 결제하기 클릭이 필요해 사장님 승인 후 1자리만 누르고 창 닫기.

## 21. 실결제 3건 (11-16 01:3x~01:5x, 사장님 승인, 브릿지로 단계 실행) — 전부 성공
- 3483086687 (삼바 2026111477E670) 49,500 · 3483086747 (20261114796549) 59,500 · 3483086981 (202611157BD026) 76,500, 모두 GS Pay 현대카드(5165) 일시불.
- ★GS Pay 결제창(stdpay.kbstar.com …/payreqauth 또는 …/fds_main → callback)이 **비밀번호 없이 자동 승인**되고 닫힘 → 주문서 탭이 ordFsh.gs?ordNo= 로 이동 + 팝업 /ord/ordsht/popup/ordFsh.gs. 키패드 미노출(등록 기기 추정). 키패드가 뜨는 경우는 아직 미관측 → payer 는 키패드 없으면 완료 URL 대기로 끝내야 함.
- 발견·수정 결함: ①도로명 '선유로9나길' 을 '선유로 9' 로 오인(다른 우편번호) → 길번호 통째 정규식 ②상세주소가 지번과 같으면 GS가 상세를 비우고 결제 시 alert '배송지주소의 상세주소(번지)를 입력하십시오.'(결제창 안 뜸, 돈 안 나감) → 주문서 #roadNmdtlAddr0 에 직접 입력 ③메모 20자 초과는 앞 20자만(사장님 지시, 번호 메모는 예외).
- '(행사)' 상품은 바로ON 5%·카드 즉시할인 미적용 → GS Pay=네이버페이 동액.
- 앱 alert 기록: C:\Users\user\sb-spike\app-dev.log '페이지 대화상자 alert 확인: …' — 결제창 안 뜨면 여기부터.
