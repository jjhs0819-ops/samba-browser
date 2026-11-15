"""GS샵 자동결제 코어 보정(2026-11-16 실측): 상품번호·완료/실패 주소·주문번호·결제창 분류·소싱처 행."""

from samba_agent.agents.buyer import ENTRY_ERRORS, cheapest_quotes, product_no_of, quote_provider
from samba_agent.agents.payer import (
    ORDER_DONE_URL_RE,
    _pay_provider,
    _pay_provider_from_host,
    _source_order_no,
    looks_already_paid,
    pay_failed_reason,
    web_pay_provider,
)
from samba_agent.sources import default_sources

DONE = 'https://www.gsshop.com/ord/ordsht/ordFsh.gs?ordNo=3483083498&accmExpctAmt=132'
FAILED = 'https://www.gsshop.com/ord/ordsht/ordCfmError.gs?errMsg=ec84a0'


def test_상품번호는_prdid() -> None:
    assert product_no_of('https://www.gsshop.com/prd/prd.gs?prdid=1132956305&lseq=1') == '1132956305'


def test_완료_주소에서_주문번호를_읽는다() -> None:
    assert ORDER_DONE_URL_RE.search(DONE)
    assert _source_order_no(f'URL: {DONE}\n주문과 결제가 정상적으로 완료되었습니다.') == '3483083498'
    # 화면 글자 '주문번호 : N' 로도 읽는다
    assert _source_order_no('주문완료\n주문번호 : 3483083498 상품') == '3483083498'


def test_완료_탭이_있으면_이미_결제로_본다() -> None:
    assert looks_already_paid(f'[{{"url":"{DONE}"}}]', '', 'gsshop.com')
    assert not looks_already_paid('[{"url":"https://www.gsshop.com/ord/ordsht/ordSht.gs?ec_ord_no=1"}]', '', 'gsshop.com')


def test_결제실패_화면은_실패_확정이다() -> None:
    page = f'URL: {FAILED}\n주문/결제가 실패하였습니다. 사유 :선택하신 신용카드의 즉시할인 적용 시간이 종료되었습니다.'
    assert pay_failed_reason(page) == '선택하신 신용카드의 즉시할인 적용 시간이 종료되었습니다.'
    assert pay_failed_reason('주문서', f'[{{"url":"{FAILED}"}}]') == '사유 미상'
    assert pay_failed_reason('주문완료 주문번호 : 1') is None
    assert not ORDER_DONE_URL_RE.search(FAILED)


def test_GS_Pay_결제창은_사이트_웹결제다() -> None:
    assert web_pay_provider('GS Pay 간편결제') == 'site'
    assert _pay_provider('GS Pay 간편결제') is None  # 폰 결제 앱 아님
    assert _pay_provider_from_host('https://stdpay.kbstar.com/std/gspay/cst/u/payreqauth/main') is None
    assert web_pay_provider('네이버페이') == 'naver'


def test_견적_두_줄이_각_제공자로_분류된다() -> None:
    assert quote_provider('GS Pay 간편결제', '롯데카드(5236)') == 'site'
    assert quote_provider('네이버페이') == 'naver'
    rows = cheapest_quotes(
        [
            {'method': 'GS Pay 간편결제', 'card': '롯데카드(5236)', 'cost': 131448},
            {'method': '네이버페이', 'card': None, 'cost': 138358},
        ],
        None,
        {'site', 'naver'},
        paid_is_cost=True,
    )
    assert [r['method'] for r in rows] == ['GS Pay 간편결제', '네이버페이']


def test_바로접속_OFF_는_사람에게() -> None:
    assert 'baro_off' in ENTRY_ERRORS


def test_GS샵_행은_스크립트_대기_상태로_두_수단을_허용한다() -> None:
    row = default_sources().by_id('GSShop')
    assert row is not None
    assert row.status == 'scripts_pending'
    assert row.pay_providers == ['site', 'naver']
    assert row.naverpay_cards == ['넥슨 현대카드']
    assert row.buy_accounts == ['buy-1'] and row.compare_accounts is False
    assert row.order_type == 'direct' and row.customer_phone is False
    assert row.payment_quotes and row.shipping_confirm and row.paid_is_cost and row.strict_option
    assert row.reuse_saved_shipping is False and row.order_prep is False
    assert row.product_id_re is not None
    m = row.product_id_re.search('https://www.gsshop.com/prd/prd.gs?prdid=1132956305')
    assert m and m.group(1) == '1132956305'
