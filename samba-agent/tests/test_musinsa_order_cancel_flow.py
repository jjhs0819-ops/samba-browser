"""무신사 주문취소 스크립트(site-scripts/musinsa_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실기 2026-11-26(사장님 승인 2건 202611252127200001·202611242304440020 제출):
상품 준비 중 주문 상세에는 '취소 요청' 버튼이 있다. 누르면 /order/claim/order-cancel/… 로 넘어가
사유 라디오('단순 변심 (상품이 필요 없어짐)') · '취소 요청하기 (1개)' → 확인창 '주문을 취소하시겠습니까?'의
'주문 취소 요청하기' → 완료 화면. 상세는 '취소 요청 판매자 확인 후 처리 예정' + '취소 상세' 버튼으로 바뀐다.
예전 스크립트는 상품 준비 중을 발송으로 보고 포기했고(39건), 결제 완료도 확인 버튼 글자가 달라 7번 다 멈췄다.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'musinsa_order_cancel.js'
FIX = Path(__file__).parent / 'fixtures' / 'order_cancel'
NODE = shutil.which('node')
NO = '202611252204370014'

CLAIM_ELEMS = [
    '[20] checkbox "전체 선택"',
    '[22] label "전체 선택"',
    '[23] checkbox',
    '[29] radiogroup "단순 변심 (상품이 필요 없어짐) 주문 실수 (상품 또는 수량 잘못 선택, 추가 재주문) 다른 결제 수단으로 변경 기타"',
    '[30] radio "단순 변심 (상품이 필요 없어짐)"',
    '[31] label "단순 변심 (상품이 필요 없어짐)"',
    '[32] clickable "단순 변심 (상품이 필요 없어짐)"',
    '[33] radio "주문 실수 (상품 또는 수량 잘못 선택, 추가 재주문)"',
    '[34] label "주문 실수 (상품 또는 수량 잘못 선택, 추가 재주문)"',
    '[39] radio "기타"',
    '[42] button "취소 요청하기 (1개)"',
    '[43] clickable "취소 요청하기 (1개)"',
]
CLAIM_TEXT = (
    '무신사 주문 취소 전체 선택 룰루레몬 올웨이즈 인 모션 박서 브리프 Black · L / 1개 75,740원 취소 사유 '
    '단순 변심 (상품이 필요 없어짐) 주문 실수 (상품 또는 수량 잘못 선택, 추가 재주문) 다른 결제 수단으로 변경 기타 '
    '환불 정보 결제 금액 75,740원 환불 예정 금액 75,740원 환불 수단 무신사머니 배송 준비가 진행중으로 이미 상품이 '
    '발송 된 경우, 취소요청이 거절되어 주문하신 상품을 받으실 수 있습니다. 취소 요청하기 (1개)'
)
MODAL_ELEMS = [
    '[45] checkbox "장바구니에 다시 담기"',
    '[47] label "장바구니에 다시 담기"',
    '[48] button "취소"',
    '[49] button "주문 취소 요청하기"',
]
MODAL_TEXT = (
    ' 주문을 취소하시겠습니까? 상품이 발송된 경우 취소 요청이 거절될 수 있습니다. '
    '장바구니에 다시 담기 취소 주문 취소 요청하기'
)
DONE_TEXT = (
    '무신사 주문 취소 주문 취소 요청이 완료되었습니다. 이미 상품이 발송된 경우 취소 요청이 거절될 수 있으며 '
    '주문하신 상품을 받으실 수 있습니다. 취소 상품 1개 취소 상세 재구매 이미 상품이 발송 된 경우에는 상품을 '
    '받으신 후 반품 요청으로 환불 받으실 수 있습니다.'
)

# 화면 상태 기계: 상세(상품 준비 중) → [25] 취소 요청 → 사유 화면 → [30] 라디오 → [42] 제출 → 확인창 → [49] → 완료
# stale: 다시 연 상세의 첫 읽기가 직전 화면(누르기 전 상세)으로 나오는 앱 동작(실기 2026-11-26 탭 번호 재사용)
RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'detail', submitted: false, clicks: [], reason: false, staleLeft: cfg.stale ? 1 : 0, opens: 0 }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const claimUrl = 'https://www.musinsa.com/order/claim/order-cancel/' + cfg.no + '/1?orderCancelType=IS_SHIPPING_PROCESSING'
const cur = () => {
  if (S.screen === 'detail') {
    if (S.submitted && S.staleLeft > 0) { S.staleLeft--; return cfg.before }
    return S.submitted ? cfg.after : cfg.before
  }
  if (S.screen === 'claim') return tree(claimUrl, cfg.claimElems, cfg.claimText)
  if (S.screen === 'modal') return tree(claimUrl, cfg.claimElems.concat(cfg.modalElems), cfg.claimText + cfg.modalText)
  return tree('https://www.musinsa.com/order/claim/order-cancel/complete/' + cfg.no, ['[23] button "취소 상세"'], cfg.doneText)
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
  select: async () => { throw new Error('no select') },
  click: async (id) => {
    S.clicks.push(id)
    if (S.screen === 'detail' && id === cfg.firstId) S.screen = 'claim'
    else if (S.screen === 'claim' && id === 30) S.reason = true
    else if (S.screen === 'claim' && id === 42) S.screen = cfg.modal ? 'modal' : 'done'
    else if (S.screen === 'modal' && id === 49) { S.screen = 'done'; S.submitted = S.reason }
    else if (S.screen === 'modal' && id === 48) S.screen = 'claim'
    if (S.screen === 'done' && !cfg.modal) S.submitted = S.reason
    return 'ok'
  },
}
const tabs = {
  open: async () => { S.opens++; S.screen = 'detail'; return 'opened tab t' + S.opens + ' ok' },
  switch: async () => {}, close: async () => {},
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, submitted: S.submitted })))
"""


def _fixture(name: str) -> str:
    return (FIX / f'{name}.txt').read_text(encoding='utf-8')


def _run(mode: str, *, stale: bool = False, modal: bool = True) -> dict:
    assert NODE
    before = _fixture('musinsa_preparing')
    # 취소 요청 뒤 상세(실기 202611252127200001)를 같은 주문번호로 맞춘다
    after = _fixture('musinsa_cancel_requested').replace('202611252127200001', NO)
    cfg = {
        'no': NO,
        'before': before,
        'after': after,
        'firstId': 25,
        'claimElems': CLAIM_ELEMS,
        'claimText': CLAIM_TEXT,
        'modalElems': MODAL_ELEMS,
        'modalText': MODAL_TEXT,
        'doneText': DONE_TEXT,
        'stale': stale,
        'modal': modal,
        'args': {'source_order_no': NO, 'profile': 'buy-1', 'mode': mode, 'reason_text': '단순 변심'},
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


def test_상품_준비_중은_취소_가능_화면이고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert r['clicked'] is False
    assert out['clicks'] == []


def test_취소_요청을_끝까지_넣고_판매자_확인_대기로_읽는다() -> None:
    out = _run('cancel')
    r = out['r']
    # 상세 '취소 요청'(25) → 사유 '단순 변심 (…)' 라디오(30) → '취소 요청하기 (1개)'(42) → 확인창 '주문 취소 요청하기'(49)
    assert out['clicks'] == [25, 30, 42, 49]
    assert out['submitted'] is True
    assert r['clicked'] is True
    assert r['after_state'] == 'cancel_pending'
    assert '사유 단순 변심 (상품이 필요 없어짐)' in r['note']
    assert '확인 취소 요청하기 (1개)' in r['note']


def test_다시_연_상세가_직전_화면이면_바뀔_때까지_다시_읽는다() -> None:
    out = _run('cancel', stale=True)
    assert out['submitted'] is True
    assert out['r']['after_state'] == 'cancel_pending'


def test_확인창의_취소_버튼은_누르지_않는다() -> None:
    out = _run('cancel')
    assert 48 not in out['clicks']
