"""29CM 주문취소 스크립트(site-scripts/cm29_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 주문 1건 실제 취소):
목록 → 상세(주문번호 ORD…) '취소접수' → my-order/cancel/<상세번호> 상품 체크 → '선택완료'
→ 사유 단계(첫 사유 '상품이 마음에 들지 않아요.' 기본) '저장' → '결제 금액 = 환불예정금액' → '취소 접수 하기'
→ '주문 취소가 완료 되었습니다' → 상세 '취소완료'.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'cm29_order_cancel.js'
NODE = shutil.which('node')
NO = 'ORD20261207-0000001'
DID = '71100001'

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'list', did: '', step: 'select', checked: false, cancelled: false, clicks: [] }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const STEP = ['입금대기', '결제완료', '상품준비중', '배송시작', '배송중', '배송완료'].join(' ')
const cur = () => {
  if (S.screen === 'list') return tree('https://www.29cm.co.kr/order/my-order/list',
    ['[3] button "로그아웃"', '[10] link "주문상세" href=https://www.29cm.co.kr/order/my-order/detail/71100009', '[11] link "주문상세" href=https://www.29cm.co.kr/order/my-order/detail/' + cfg.did],
    '주문/예매내역 2026. 12. 7 주문상세 결제완료 다른 상품 2026. 12. 7 주문상세 결제완료 반스 어센틱 뮬')
  if (S.screen === 'detail') {
    const other = S.did !== cfg.did
    const st = S.cancelled ? '취소완료' : cfg.state
    const el = ['[3] button "로그아웃"'].concat(!other && !S.cancelled && cfg.button ? ['[30] button "취소접수"'] : [])
    return tree('https://www.29cm.co.kr/order/my-order/detail/' + S.did, el,
      '주문상세내역 주문일자2026. 12. 7 주문번호 ' + (other ? 'ORD20261207-0000009' : cfg.no) + ' ' + STEP + ' 주문 상품 1개 모든 상품 장바구니 담기 ' + st +
      ' 12월 8일 (화) 도착 보장 반스 어센틱 뮬 [SIZE]280 34,500원 / 수량 1개 ' + (S.cancelled ? '취소상세 재구매' : '취소접수') + ' 판매 가격은 이벤트 사항에 따라 변경될 수 있습니다. 결제정보 결제금액 34,500원')
  }
  const u = 'https://www.29cm.co.kr/order/my-order/cancel/' + S.did + '?orderItemBrandId=19585'
  if (S.step === 'select') return tree(u, ['[40] checkbox "VANS (매입) 어센틱 뮬"', '[41] button "선택완료"'], '취소상품 선택 취소사유 작성 취소정보 확인 취소 상품 선택 결제완료 선택완료')
  if (S.step === 'reason') return tree(u + '&funnel-step=reason', ['[50] button "저장"'], '취소 사유 작성 상품이 마음에 들지 않아요. 다른 상품 추가 후 재주문 예정이에요. 0 /100 저장')
  if (S.step === 'confirm') return tree(u + '&funnel-step=confirm', ['[60] button "취소 접수 하기"'], '환불 정보 결제 금액 34,500원 환불예정금액 ' + cfg.refund + '원 - 결제 금액은 원상품 가격과 배송비에서 할인 금액을 차감한 금액입니다.')
  return tree(u + '&funnel-step=done', ['[70] button "취소 내역 확인"'], '주문 취소가 완료 되었습니다. 환불은 최대 3일 정도 소요 될 수 있습니다.')
}
const page = {
  get: async (o) => {
    const t = cur()
    if (o && o.query) return { tree: 'INTERACTIVE ELEMENTS:\n' + t.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l) && l.includes(o.query)).join('\n') + '\n' }
    return { tree: t }
  },
  url: async () => (cur().match(/^URL: (\S+)/) || [])[1] || '',
  waitFor: async () => true,
  click: async (id) => {
    S.clicks.push(id)
    if (S.screen === 'detail' && id === 30) { S.screen = 'cancel'; S.step = 'select' }
    else if (id === 40) S.checked = !S.checked
    else if (id === 41 && S.checked) S.step = 'reason'
    else if (id === 50) S.step = 'confirm'
    else if (id === 60) { S.step = 'done'; S.cancelled = true }
    return 'ok'
  },
}
const tabs = {
  open: async ({ url }) => { const m = url.match(/detail\/(\d+)/); if (m) { S.screen = 'detail'; S.did = m[1] } else S.screen = 'list'; return 'opened tab t1 ok' },
  switch: async () => {},
  close: async () => {},
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, cancelled: S.cancelled })))
"""


def _run(
    mode: str, *, state: str = '결제완료', button: bool = True, refund: str = '34,500'
) -> dict:
    assert NODE
    cfg = {
        'no': NO,
        'did': DID,
        'state': state,
        'button': button,
        'refund': refund,
        'args': {'source_order_no': NO, 'profile': 'buy-1', 'mode': mode},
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


def test_목록에서_주문번호로_상세를_찾고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    # 위쪽 단계표(배송중·배송완료 글자)는 구간 밖이라 결제완료로 읽는다
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == []


def test_상품체크_선택완료_저장_취소접수하기까지_넣고_취소완료로_읽는다() -> None:
    out = _run('cancel')
    r = out['r']
    assert out['clicks'] == [30, 40, 41, 50, 60]
    assert out['cancelled'] is True
    assert r['after_state'] == 'already_cancelled'
    assert '확인 취소 접수 하기' in r['note']


def test_환불예정금액이_결제금액과_다르면_누르지_않는다() -> None:
    out = _run('cancel', refund='31,500')
    assert 60 not in out['clicks']
    assert out['cancelled'] is False
    assert '금액 다름' in out['r']['note']


def test_상품준비중은_화면_미확인이라_누르지_않는다() -> None:
    out = _run('cancel', state='상품준비중')
    assert out['clicks'] == []
    assert out['r']['state'] == 'unknown'


def test_배송중은_발송으로_읽는다() -> None:
    out = _run('check', state='배송중', button=False)
    assert out['r']['state'] == 'shipped'
