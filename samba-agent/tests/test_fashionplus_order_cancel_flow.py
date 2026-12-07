"""패션플러스 주문취소 스크립트(site-scripts/fashionplus_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 주문 1건 실제 취소): 상세 '주문 취소' → select-order-item('전체취소' → '다음')
→ write-info('단순변심' · '차감금액 - 0' → '취소 신청') → 화면 안 창 '취소할게요' → cancel/complete → 상세 '취소완료'.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'fashionplus_order_cancel.js'
NODE = shutil.which('node')
NO = '144100001'
BASE = 'https://www.fashionplus.co.kr/mypage/order/'

DETAIL = (
    f'마이쇼핑 주문 상세 {NO} (신청일: 2026-12-07) 복사 주문자 정보 배송지 정보 상품 정보 (주)판매사 판매자 정보 '
    '남여 경량 구스다운 점퍼 옵션 남여 BRICK/100 {st} 1개 86,360 169,000 {btn} 최종 결제금액 총 상품금액118,300 '
    '결제수단 정보 결제수단 네이버 페이'
)
SELECT = (
    '주문 취소 1 취소 상품 선택 2 취소 사유 및 금액 확인 3 취소 완료 전체취소 (주)판매사 상품 선택 '
    '남여 경량 구스다운 점퍼 옵션 남여 BRICK 100 결제완료 1개 86,360 다음 주문 취소 유의사항'
)
WRITE = (
    '주문 취소 1 취소 상품 선택 2 취소 사유 및 금액 확인 3 취소 완료 상품 정보 남여 경량 구스다운 점퍼 1개 86,360 '
    '취소 사유 동일상품 재주문(주문/결제정보수정) 단순변심 타사이트 상품주문 이중주문 배송지연 기타 '
    '환불 정보 환불 요청금액 86,360 상품비 86,360 배송비 0 차감금액 - {ded} 장바구니 쿠폰 - 0 환불 예상금액 86,360 이전 취소 신청'
)

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'detail', all: false, reason: false, modal: false, submitted: false, clicks: [] }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const cur = () => {
  const B = cfg.base, n = cfg.no
  if (S.screen === 'detail') return S.submitted
    ? tree(B + 'detail/' + n, ['[30] link "취소 상세정보"'], cfg.detail.replace('{st}', '취소완료').replace('{btn}', '취소 상세정보'))
    : tree(B + 'detail/' + n, ['[30] link "주문 취소"'], cfg.detail.replace('{st}', '결제완료').replace('{btn}', '주문 취소'))
  if (S.screen === 'select') return tree(B + 'cancel/' + n + '/select-order-item?goodsId=1', ['[5] checkbox "전체취소"', '[6] label "전체취소"', '[7] button "다음"'], cfg.select)
  if (S.screen === 'write') {
    const el = ['[5] radio "단순변심"', '[6] label "단순변심"', '[8] button "이전"', '[9] button "취소 신청"']
    if (S.modal) el.push('[20] button "닫기"', '[21] button "취소할게요"')
    return tree(B + 'cancel/' + n + '/write-info?orderItemIdConcat=1', el, cfg.write)
  }
  return tree(B + 'cancel/complete', [], '주문 취소가 완료되었습니다 마이쇼핑으로 이동')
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
    if (S.screen === 'detail' && id === 30 && !S.submitted) S.screen = 'select'
    else if (S.screen === 'select' && id === 5) S.all = !S.all
    else if (S.screen === 'select' && id === 7 && S.all) S.screen = 'write'
    else if (S.screen === 'write' && id === 5) S.reason = true
    else if (S.screen === 'write' && id === 9 && S.reason) S.modal = true
    else if (S.screen === 'write' && id === 21 && S.modal) { S.submitted = true; S.screen = 'complete' }
    return 'ok'
  },
}
const tabs = { open: async () => { S.screen = 'detail'; return 'opened tab t1 ok' }, switch: async () => {}, close: async () => {}, list: async () => [] }
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, submitted: S.submitted })))
"""


def _run(mode: str, *, ded: str = '0') -> dict:
    assert NODE
    cfg = {
        'base': BASE, 'no': NO, 'detail': DETAIL, 'select': SELECT, 'write': WRITE.replace('{ded}', ded),
        'args': {'source_order_no': NO, 'profile': 'f1', 'mode': mode, 'reason_text': '단순 변심'},
    }
    out = subprocess.run(
        [NODE, '-e', RUNNER, str(SCRIPT), json.dumps(cfg, ensure_ascii=False)],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')


def test_결제완료는_취소_가능이고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == []


def test_전체취소_다음_단순변심_취소신청_취소할게요_순서로_넣고_취소완료로_읽는다() -> None:
    out = _run('cancel')
    assert out['clicks'] == ['detail:30', 'select:5', 'select:7', 'write:5', 'write:9', 'write:21']
    assert out['submitted'] is True
    assert out['r']['after_state'] == 'already_cancelled'


def test_차감금액이_있으면_누르지_않는다() -> None:
    out = _run('cancel', ded='3,000')
    assert out['submitted'] is False
    assert 'write:9' not in out['clicks']
    assert '차감금액 있음' in out['r']['note']


def test_확인창_닫기는_누르지_않는다() -> None:
    assert 'write:20' not in _run('cancel')['clicks']
