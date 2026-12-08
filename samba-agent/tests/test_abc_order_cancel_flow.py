"""ABC마트 주문취소 스크립트(site-scripts/abc_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 주문 1건 실제 취소):
상세 '주문 취소'(옆 '주문 전체 취소') → /mypage/claim/create-cancel-claim-form('환불 예상 금액 39,000원' · '취소사유 선택')
→ '선택' → '변심' → '주문취소' → confirm '주문 취소를 하시겠습니까?' → alert → cancel-claim-detail '취소완료'.
결제 직후에만 '주문 취소' 버튼이 있고, 조금 지나면 1:1 문의로만 취소된다(사장님 설명).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'abc_order_cancel.js'
NODE = shutil.which('node')
NO = '2026120700000001'
DETAIL_URL = 'https://abcmart.a-rt.com/mypage/order/read-order-detail?orderNo=' + NO
FORM_URL = 'https://abcmart.a-rt.com/mypage/claim/create-cancel-claim-form'
DONE_URL = 'https://abcmart.a-rt.com/mypage/claim/cancel-claim-detail'

MENU = '마이페이지 쇼핑내역 주문/배송 현황 조회 취소/교환/반품 신청 취소/교환/반품 '
DETAIL = (
    MENU
    + f'주문/배송 상세 주문번호 {NO} 주문일시 2026-12-07 14:35:08 {{all}}주문정보 구매내역서 인쇄 A-RT.COM 상품 1개 '
    '무료배송 A-RT 상품 주문정보 다이노솔즈 티렉스 볼케이노 베이비 140 / 1개 75,000원 39,000원 매장 {state} '
    '주문자 정보 이름 [가림] 배송지 정보 결제 정보 총 결제금액 39,000원'
)
FORM = (
    MENU
    + f'취소 신청 주문번호 {NO} 주문일시 2026.12.07 14:35:08 주문취소 전체선택 A-RT 배송 1개 A-RT 주문취소 상품 '
    '다이노솔즈 티렉스 볼케이노 베이비 140 / 1개 75,000원 39,000원 취소금액 정보 상품금액 39,000원 배송비 0원 '
    '환불 예상 금액 {refund}원 포인트, 쿠폰, 프로모션 등의 영향으로 실제 환불금액과 상이할 수 있습니다. '
    '취소 사유 취소사유 {reason} 주문자 정보'
)

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'detail', open: false, reason: false, memo: '', cancelled: false, clicks: [] }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const cur = () => {
  if (S.screen === 'detail') {
    const st = S.cancelled ? '취소완료' : cfg.state
    const el = S.cancelled || !cfg.button ? [] : ['[24] button "주문 전체 취소"', '[25] button "주문 취소"']
    return tree(cfg.detailUrl, el, cfg.detail.replace('{state}', st).replace('{all}', el.length ? '주문 전체 취소 ' : ''))
  }
  if (S.screen === 'done') return tree(cfg.doneUrl, [], '취소 상세 취소완료')
  const el = ['[10] checkbox "주문취소 전체선택"', '[40] clickable "선택"', '[45] textbox "최대 100자까지 입력 가능합니다." value="' + S.memo + '"', '[60] button "취소"', '[61] button "주문취소"']
  if (S.open) el.push('[50] clickable "변심"', '[51] clickable "상품불량"')
  return tree(cfg.formUrl, el, cfg.form.replace('{refund}', cfg.refund).replace('{reason}', S.reason ? '변심' : '선택'))
}
const page = {
  get: async (o) => {
    const t = cur()
    if (o && o.query) {
      const head = t.split('PAGE TEXT')[0]
      return { tree: 'INTERACTIVE ELEMENTS:\n' + head.split('\n').filter(l => /^\[\d+\]/.test(l) && l.includes(o.query)).join('\n') + '\n' }
    }
    return { tree: t }
  },
  url: async () => (cur().match(/^URL: (\S+)/) || [])[1] || '',
  waitFor: async () => true,
  type: async (id, text) => { if (S.screen === 'form' && id === 45) S.memo = text; return 'ok' },
  click: async (id) => {
    S.clicks.push(id)
    if (S.screen === 'detail' && id === 25) S.screen = 'form'
    else if (S.screen === 'form' && id === 40) S.open = true
    else if (S.screen === 'form' && id === 50 && S.open) { S.reason = true; S.open = false }
    else if (S.screen === 'form' && id === 61 && S.reason && S.memo) { S.cancelled = true; S.screen = 'done' }
    return 'ok'
  },
}
const tabs = {
  open: async () => { S.screen = 'detail'; return 'opened tab t1 ok' },
  list: async () => [],
  switch: async () => {},
  close: async () => {},
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, cancelled: S.cancelled, memo: S.memo })))
"""


def _run(
    mode: str, *, state: str = '결제완료', button: bool = True, refund: str = '39,000'
) -> dict:
    assert NODE
    cfg = {
        'detailUrl': DETAIL_URL,
        'formUrl': FORM_URL,
        'doneUrl': DONE_URL,
        'detail': DETAIL,
        'form': FORM,
        'state': state,
        'button': button,
        'refund': refund,
        'args': {
            'source_order_no': NO,
            'profile': 'buy-1',
            'mode': mode,
            'reason_text': '단순 변심',
        },
    }
    out = subprocess.run(
        [NODE, '-e', RUNNER, str(SCRIPT), json.dumps(cfg, ensure_ascii=False)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')


def test_결제완료는_취소_가능이고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == []


def test_사유_변심_주문취소까지_넣고_취소완료로_읽는다() -> None:
    out = _run('cancel')
    r = out['r']
    # 상세 '주문 취소'(25) → '선택'(40) → '변심'(50) → '주문취소'(61). '주문 전체 취소'(24)·닫기 '취소'(60)는 안 누른다
    assert out['clicks'] == [25, 40, 50, 61]
    assert out['cancelled'] is True
    # 사유 아래 칸에 '단순변심'(사장님 12-07)
    assert out['memo'] == '단순변심'
    assert r['after_state'] == 'already_cancelled'
    assert r['need_inquiry'] is False
    assert '사유 변심 단순변심' in r['note'] and '확인 주문취소' in r['note']


def test_시간이_지나_버튼이_없으면_누르지_않고_1대1_문의로_넘긴다() -> None:
    # 결제 뒤 조금 지나면 '주문 취소' 버튼이 사라지고 1:1 문의로만 취소된다(사장님 12-07)
    out = _run('cancel', button=False)
    assert out['clicks'] == []
    assert out['r']['buttons'] == 0
    assert out['r']['need_inquiry'] is True


def test_상품준비중은_누르지_않고_1대1_문의로_넘긴다() -> None:
    out = _run('cancel', state='상품준비중', button=False)
    assert out['clicks'] == []
    assert out['r']['state'] == 'shipped'
    assert out['r']['need_inquiry'] is True


def test_배송중은_문의도_하지_않는다() -> None:
    out = _run('check', state='배송중', button=False)
    assert out['r']['state'] == 'shipped'
    assert out['r']['need_inquiry'] is False


def test_환불금액이_0원이면_주문취소를_누르지_않는다() -> None:
    out = _run('cancel', refund='0')
    assert out['clicks'] == [25]
    assert out['cancelled'] is False
    assert '환불금액 확인 안 됨' in out['r']['note']
