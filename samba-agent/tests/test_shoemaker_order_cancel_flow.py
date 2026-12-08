"""슈마커 주문취소 스크립트(site-scripts/shoemaker_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 1건 실제 취소):
주문/배송조회 목록 '주문일 : … (C…)' 링크 → 같은 화면 안 상세 '주문취소' → 안 창(취소사유 선택 · 환불예상금액)
→ 사유 '단순변심' → 창 '주문취소' → confirm '주문을 취소 하시겠습니까?' → alert '주문이 취소 되었습니다.'
→ 목록에서 빠지고 취소/교환/반품 목록에 '취소완료'.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'shoemaker_order_cancel.js'
NODE = shutil.which('node')
NO = 'C0003216734'
LIST_URL = 'https://www.shoemarker.co.kr/ASP/Mypage/OrderList.asp'
CRX_URL = 'https://www.shoemarker.co.kr/ASP/Mypage/OrderCRXList.asp'
ROW = f'주문일 : 2026-12-07 ({NO})'
GOODS = 'BABYSOLE 브라운 다이노 LED 슬립온 | 브라운 사이즈 : 140 | 수량 : 1 43,800원'

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { url: '', detail: false, modal: false, reason: '', cancelled: false, clicks: [], selects: [] }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const steps = '주문접수 결제완료 상품준비중 출고완료 배송완료'
const cur = () => {
  if (S.url === cfg.crx) return S.cancelled
    ? tree(cfg.crx, ['[5] button "조회"', '[6] link "' + cfg.row + '"', '[7] link "상세내역"'], '취소/교환/반품 처리 내역 ' + cfg.row + ' ' + cfg.goods + ' 취소완료 상세내역 이전 1다음')
    : tree(cfg.crx, ['[5] button "조회"'], '취소/교환/반품 처리 내역 해당기간에 내역이 존재하지 않습니다.')
  if (S.cancelled) return tree(cfg.list, ['[5] button "조회"'], '주문내역 총 0건 해당기간에 내역이 존재하지 않습니다.')
  if (!S.detail) return tree(cfg.list, ['[5] button "조회"', '[6] link "' + cfg.row + '"', '[8] link "주문취소"'],
    '주문내역 총 1건 주문하신 상품의 진행상태 입니다. ' + steps + ' ' + cfg.row + ' ' + cfg.goods + ' ' + cfg.state + ' 주문취소 이전 1다음 01교환/반품 택배비를 박스에 동봉')
  const el = ['[5] button "조회"', '[20] button "주문취소"', '[21] link "목록으로"']
  let text = '주문 상세 내역 주문취소 ' + cfg.row + ' ' + cfg.goods + ' 고객님이 주문하신 상품은 현재 ' + cfg.state + ' 단계입니다. ' + steps +
    ' 결제정보 상품금액 43,800원 차감금액 0원 총 결제금액 43,800원 목록으로'
  if (S.modal) {
    el.push('[30] button "닫기"', '[31] combobox "" value="' + S.reason + '"', '[32] button "취소"', '[33] button "주문취소"', '[34] button "닫기"')
    text += ' 닫기 주문취소 주문번호 : ' + cfg.no + ' ' + cfg.goods + ' 취소사유 선택 단순변심 취소 후 재주문 품절 기타 환불 예상 금액 결제한 금액 43,800원 ' +
      '상품금액 43,800원 배송비 0원 차감/할인 0원 환불예상금액 ' + cfg.refund + '원 환불수단 네이버페이 취소 주문취소 닫기'
  }
  return tree(cfg.list, el, text)
}
const page = {
  get: async () => ({ tree: cur() }),
  url: async () => S.url,
  waitFor: async () => true,
  idOf: async () => -1,
  select: async (id, v) => { S.selects.push([id, v]); if (id === 31) S.reason = v; else throw new Error('no select') },
  click: async (id) => {
    S.clicks.push(id)
    if (S.url !== cfg.list) return 'ok'
    if (id === 6 && !S.detail) S.detail = true
    else if (id === 20 && S.detail) S.modal = cfg.modal
    else if (id === 33 && S.modal && S.reason === '단순변심') { S.cancelled = true; S.modal = false }
    return 'ok'
  },
}
let n = 0
const tabs = {
  open: async (o) => { n++; S.url = o.url; S.detail = false; S.modal = false; return 'opened tab t' + n + ' ok' },
  switch: async () => {},
  close: async () => {},
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, selects: S.selects, cancelled: S.cancelled })))
"""


def _run(
    mode: str,
    *,
    state: str = '결제완료',
    refund: str = '43,800',
    modal: bool = True,
    cancelled: bool = False,
) -> dict:
    assert NODE
    cfg = {
        'list': LIST_URL,
        'crx': CRX_URL,
        'row': ROW,
        'goods': GOODS,
        'no': NO,
        'state': state,
        'refund': refund,
        'modal': modal,
        'args': {'source_order_no': NO, 'profile': 'buy-1', 'mode': mode},
    }
    runner = RUNNER
    if cancelled:
        runner = runner.replace('cancelled: false, clicks', 'cancelled: true, clicks')
    out = subprocess.run(
        [NODE, '-e', runner, str(SCRIPT), json.dumps(cfg, ensure_ascii=False)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')


def test_결제완료는_취소_가능이고_check_는_상세만_연다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == [6]  # 목록 링크만(상세 열기)


def test_단계표의_배송완료_글자에_속지_않는다() -> None:
    # 단계표 '주문접수 결제완료 상품준비중 출고완료 배송완료'는 '단계입니다' 뒤 — 구간 밖
    assert _run('check')['r']['state'] == 'cancellable'


def test_사유_단순변심_고르고_창_주문취소를_눌러_취소완료로_읽는다() -> None:
    out = _run('cancel')
    r = out['r']
    # 목록 링크(6) → 상세 '주문취소'(20) → 창 '주문취소'(33, 클릭 전에 없던 버튼)
    assert out['clicks'] == [6, 20, 33]
    assert out['selects'] == [[31, '단순변심']]
    assert out['cancelled'] is True
    assert r['after_state'] == 'already_cancelled'
    assert '사유 단순변심' in r['note'] and '확인 주문취소' in r['note']


def test_결제_금액과_환불_금액이_다르면_창에서_누르지_않는다() -> None:
    out = _run('cancel', refund='40,000')
    assert out['clicks'] == [6, 20]
    assert out['cancelled'] is False
    assert '금액 다름' in out['r']['note']
    assert out['r']['after_state'] == 'cancellable'


def test_창이_안_뜨면_더_누르지_않는다() -> None:
    out = _run('cancel', modal=False)
    assert out['clicks'] == [6, 20]
    assert '취소 창 안 뜸' in out['r']['note']


def test_상품준비중은_누르지_않는다() -> None:
    out = _run('cancel', state='상품준비중')
    assert out['clicks'] == [6]
    assert out['r']['state'] == 'unknown'


def test_이미_취소된_주문은_취소반품_목록에서_취소완료로_읽는다() -> None:
    out = _run('check', cancelled=True)
    r = out['r']
    assert (r['found'], r['state']) == (True, 'already_cancelled')
    assert out['clicks'] == []
