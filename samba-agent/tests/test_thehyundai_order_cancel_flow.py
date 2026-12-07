"""더현대 주문취소 스크립트(site-scripts/thehyundai_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 1건 실제 취소): 상세 '취소하기' → /mypage/claims/cancel/apply
('전체선택' → 환불금액 · '차감금액 0원' · '취소 위약금 0원' → '단순변심' → '취소 확인')
→ 화면 안 창 '이 내용으로 주문을 취소 하시겠어요?' '확인' → '주문 취소가 완료되었습니다' → 상세 '주문취소'.
사장님 설명: 이미 발송된 주문은 '전체선택' 때 '취소 불가' 창이 뜬다 · 취소가 되면 환불은 확정.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'thehyundai_order_cancel.js'
NODE = shutil.which('node')
NO = '261207000000001'
DETAIL = (
    f'주문 상세 정보 2026.12.07 주문번호 {NO} 주문상품 택배배송 현대백화점 판교점 무료배송 {{st}} 12.07 14:18:14 '
    '나이키 나이키 오프코트 슬라이드 280 31,500원24,260원 1개 {btn} 배송지 장*훈 결제정보 상품금액 31,500원'
)
APPLY = (
    f'주문 취소 신청 2026.12.07 주문번호 {NO} 주문상품 취소할 상품을 선택해주세요 전체선택 나이키 오프코트 슬라이드 '
    '280 31,500원24,260원 1개 예상 환불 정보 환불 상품금액 {amt} 배송비 0원 포장비 0원 차감금액 0원 - 추가 배송비 0원 '
    '- 취소 위약금 0원 총 예상 환불금액 {amt} 취소 사유를 알려주세요 단순변심 유사상품 구입 가격 불만 기타 이전으로 취소 확인'
)

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'detail', all: false, reason: false, modal: false, popup: false, submitted: false, clicks: [] }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const D = 'https://hi.thehyundai.com/mypage/order/detail?ordNo=' + cfg.no
const A = 'https://hi.thehyundai.com/mypage/claims/cancel/apply?ordNo=' + cfg.no
const cur = () => {
  if (S.screen === 'detail') return S.submitted
    ? tree(D, ['[40] button "취소상세"'], cfg.detail.replace('{st}', '주문취소').replace('{btn}', '재구매 취소상세'))
    : tree(D, ['[40] button "취소하기"'], cfg.detail.replace('{st}', '결제완료').replace('{btn}', '취소하기'))
  const el = ['[5] checkbox "전체선택"', '[6] label "전체선택"', '[8] radio "단순변심"', '[9] label "단순변심"', '[12] button "이전으로"', '[13] button "취소 확인"']
  let txt = cfg.apply.split('{amt}').join(S.all ? '24,260원' : '0원')
  if (S.popup) { el.push('[30] button "확인"'); txt += ' 이미 배송이 시작되어 취소 불가 상품입니다. 확인' }
  if (S.modal) { el.push('[20] button "취소"', '[21] button "확인"'); txt += ' 이 내용으로 주문을 취소 하시겠어요? 취소 확인' }
  if (S.submitted) txt += ' 주문 취소 완료 주문 취소가 완료되었습니다 취소주문 상세보기'
  return tree(A, el, txt)
}
const page = {
  get: async (o) => {
    const t = cur()
    if (o && o.query) { const head = t.split('PAGE TEXT')[0]; return { tree: 'INTERACTIVE ELEMENTS:\n' + head.split('\n').filter(l => /^\[\d+\]/.test(l) && l.includes(o.query)).join('\n') + '\n' } }
    return { tree: t }
  },
  url: async () => (cur().match(/^URL: (\S+)/) || [])[1] || '',
  waitFor: async () => true,
  click: async (id) => {
    S.clicks.push(S.screen + ':' + id)
    if (S.screen === 'detail' && id === 40 && !S.submitted) S.screen = 'apply'
    else if (S.screen === 'apply' && id === 5) { if (cfg.shipped) S.popup = true; else S.all = true }
    else if (S.screen === 'apply' && id === 8) S.reason = true
    else if (S.screen === 'apply' && id === 13 && S.all && S.reason) S.modal = true
    else if (S.screen === 'apply' && id === 21 && S.modal) { S.modal = false; S.submitted = true }
    return 'ok'
  },
}
const tabs = { open: async () => { S.screen = 'detail'; return 'opened tab t1 ok' }, switch: async () => {}, close: async () => {}, list: async () => [] }
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, submitted: S.submitted })))
"""


def _run(mode: str, *, shipped: bool = False) -> dict:
    assert NODE
    cfg = {'no': NO, 'detail': DETAIL, 'apply': APPLY, 'shipped': shipped,
           'args': {'source_order_no': NO, 'profile': 'buy-1', 'mode': mode, 'reason_text': '단순 변심'}}
    out = subprocess.run([NODE, '-e', RUNNER, str(SCRIPT), json.dumps(cfg, ensure_ascii=False)],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')


def test_결제완료는_취소_가능이고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == []


def test_전체선택_단순변심_취소확인_확인_순서로_넣고_주문취소로_읽는다() -> None:
    out = _run('cancel')
    assert out['clicks'] == ['detail:40', 'apply:5', 'apply:8', 'apply:13', 'apply:21']
    assert out['submitted'] is True
    assert out['r']['after_state'] == 'already_cancelled'


def test_취소_불가_창이면_더_누르지_않는다() -> None:
    out = _run('cancel', shipped=True)
    assert out['clicks'] == ['detail:40', 'apply:5']
    assert out['submitted'] is False
    assert '취소 불가' in out['r']['note']


def test_확인창의_취소는_누르지_않는다() -> None:
    assert 'apply:20' not in _run('cancel')['clicks']
