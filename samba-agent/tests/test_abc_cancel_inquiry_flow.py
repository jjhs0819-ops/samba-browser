"""ABC마트 취소 1:1 문의 스크립트(site-scripts/abc_cancel_inquiry)를 가짜 화면 흐름으로 돌린다.

사장님 12-07: 버튼으로 못 취소하면 1:1 문의 — 제목 '<주문번호> 주문취소요청', 내용 '주문취소요청' 만.
상담유형은 사장님 시범 문의와 같은 '주문/결제/취소' > '취소'(나의 상담내역 실측).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'abc_cancel_inquiry.js'
NODE = shutil.which('node')
NO = '2026120700000001'

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'list', menu: '', type: '상담유형 선택', dtl: '상세유형 선택', title: '', cont: '', prod: '', dialog: false, posted: cfg.exists, clicks: [], opens: 0 }
// 주문상품 조회 창: 상품마다 '주문번호…주문일' 한 덩어리 + '선택' 1개(12-07 실측). 같은 주문번호가 덩어리 여러 개일 수 있다
const BLOCKS = cfg.blocks
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const cur = () => {
  if (S.screen === 'list') return tree('https://abcmart.a-rt.com/mypage/member-counsel/read-inqry-list', ['[5] link "1:1 문의하기"'],
    '나의 상담내역 총 1건 ' + (S.posted ? cfg.no + ' 주문취소요청 주문/결제/취소 > 취소 2026.12.07 답변대기' : '2026112500000001 배송문의'))
  if (S.screen === 'result') return tree('https://abcmart.a-rt.com/board/member-counsel/read-create-inquiry-result', [], '1:1 문의 접수 완료')
  const el = ['[20] combobox "' + S.type + '"', '[21] combobox "' + S.dtl + '"']
  if (S.type === '주문/결제/취소') el.push('[25] textbox "상담할 주문상품" value="' + S.prod + '"', '[26] button "선택 취소"', '[27] link "주문상품 조회"')
  el.push('[30] textbox "제목" value="' + S.title + '"', '[31] textbox "내용"', '[40] button "취소"', '[41] button "접수"')
  if (S.menu === 'type') el.push('[50] option "상품Q&A"', '[51] option "주문/결제/취소"', '[52] option "교환/반품/환불"')
  if (S.menu === 'dtl') el.push('[60] option "주문"', '[61] option "결제"', '[62] option "취소"')
  let text = '1:1문의 상담유형 제목 내용'
  if (S.dialog) {
    BLOCKS.forEach((b, i) => el.push('[' + (100 + i) + '] button "선택"'))
    text += ' 상담할 주문상품 선택 Close 조회기간 1개월 ' + BLOCKS.map(b => '주문번호' + b + '주문일2026.12.07 14:35:08 테이블 설명 상품 140 / 1개 39,000원 결제완료 선택').join(' ')
  }
  return tree('https://abcmart.a-rt.com/board/member-counsel/read-inquiry-create-form', el, text)
}
const page = {
  get: async (o) => {
    const t = cur()
    if (o && o.query) return { tree: 'INTERACTIVE ELEMENTS:\n' + t.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l) && l.includes(o.query)).join('\n') + '\n' }
    return { tree: t }
  },
  url: async () => (cur().match(/^URL: (\S+)/) || [])[1] || '',
  waitFor: async () => true,
  type: async (id, text) => { if (id === 30) S.title = text; if (id === 31) S.cont = text; return 'ok' },
  click: async (id) => {
    S.clicks.push(id)
    if (id === 20) S.menu = 'type'
    else if (id === 21 && S.type === '주문/결제/취소') S.menu = 'dtl'
    else if (id === 51) { S.type = '주문/결제/취소'; S.menu = '' }
    else if (id === 62) { S.dtl = '취소'; S.menu = '' }
    else if (id === 27) S.dialog = true
    else if (id >= 100 && S.dialog) { S.prod = '[ ' + BLOCKS[id - 100] + ' ] 1010117014 상품 (140)'; S.dialog = false }
    else if (id === 41) { S.posted = !!S.prod; S.screen = 'result' }
    return 'ok'
  },
}
const tabs = {
  open: async ({ url }) => { S.opens++; S.screen = /create-form/.test(url) ? 'form' : 'list'; return 'opened tab t' + S.opens + ' ok' },
  switch: async () => {},
  close: async () => {},
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, title: S.title, cont: S.cont, type: S.type, dtl: S.dtl, prod: S.prod })))
"""


OTHER = ['2026120700000009', '2026120600000005']


def _run(mode: str, *, exists: bool = False, blocks: list[str] | None = None) -> dict:
    assert NODE
    cfg = {
        'no': NO,
        'exists': exists,
        'blocks': blocks if blocks is not None else [OTHER[0], NO, OTHER[1]],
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


def test_cancel_은_제목_내용만_넣고_접수한다() -> None:
    out = _run('cancel')
    assert out['r']['status'] == 'sent'
    assert out['title'] == NO + ' 주문취소요청'
    assert out['cont'] == '주문취소요청'
    assert (out['type'], out['dtl']) == ('주문/결제/취소', '취소')
    # 주문상품은 그 주문번호 덩어리(둘째)의 '선택'(101)으로 꼭 고른다(사장님 12-07)
    assert out['prod'].startswith('[ ' + NO + ' ]')
    # 상담유형(20→51) → 상세유형(21→62) → 주문상품 조회(27) → 선택(101) → 접수(41). 닫기 '취소'(40)는 안 누른다
    assert out['clicks'] == [20, 51, 21, 62, 27, 101, 41]


def test_주문상품_창에_주문번호가_없으면_접수하지_않는다() -> None:
    out = _run('cancel', blocks=OTHER)
    assert out['r']['status'] == 'failed'
    assert '주문번호 못 찾음' in out['r']['note']
    assert 41 not in out['clicks'] and out['prod'] == ''


def test_같은_주문번호_덩어리가_여럿이면_고르지_않는다() -> None:
    # 한 주문에 상품이 여러 개면 덩어리가 여러 개 — 어느 상품인지 모르므로 멈춘다
    out = _run('cancel', blocks=[NO, NO])
    assert out['r']['status'] == 'failed'
    assert 41 not in out['clicks'] and out['prod'] == ''


def test_같은_제목_문의가_있으면_다시_쓰지_않는다() -> None:
    out = _run('cancel', exists=True)
    assert out['r']['status'] == 'exists'
    assert out['clicks'] == []


def test_check_는_찾기만_하고_쓰지_않는다() -> None:
    out = _run('check')
    assert out['r']['status'] == 'none'
    assert out['clicks'] == [] and out['title'] == ''
