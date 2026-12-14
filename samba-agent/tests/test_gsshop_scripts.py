"""GS샵 사이트 스크립트(site-scripts/gsshop_*·checkout_enter_gsshop)를 가짜 화면으로 돌려 안전장치를 본다.

- 결제 진입: dryRun 은 결제하기를 누르지 않는다 · expect/amount/tab 없거나 총액 초과면 누르지 않는다
- 스냅샷: 옵션이 정확히 안 맞으면 바로구매를 누르지 않는다 · 바로접속 OFF 면 바로구매를 누르지 않는다
- 공통 제약: 8000자 이하 · 7자리 이상 숫자 리터럴 없음
node 가 없으면 실행 시험은 건너뛴다.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'site-scripts'
NODE = shutil.which('node')
GS_SCRIPTS = (
    'gsshop_product_snapshot',
    'gsshop_payment_quotes',
    'gsshop_set_shipping',
    'gsshop_confirm_shipping',
    'gsshop_set_memo',
    'gsshop_order_detail',
    'checkout_enter_gsshop',
)

# 가짜 앱 — selector 별 화면 조각을 돌려준다. 라디오는 state.radios, GS Pay 카드는 state.slides
RUNNER = r"""
const fs = require('fs')
const [file, stJson, argsJson] = process.argv.slice(2)
const st = JSON.parse(stJson), args = JSON.parse(argsJson)
st.clicks = []
const ids = {}
let next = 500
const rid = k => (ids[k] = ids[k] || next++)
const mk = (lines, text) => ({ tree: 'URL: x\nINTERACTIVE ELEMENTS:\n' + lines.join('\n') + '\n\nPAGE TEXT:\n' + (text || '') })
const radioLine = id => `[${rid(id)}] ${st.checks && st.checks.includes(id) ? 'checkbox' : 'radio'} "${id}" value="${st.radios[id] ? 'on' : 'off'}"`
const get = sel => {
  if (!sel) return mk(st.full_lines || [], st.full_text || '')
  const r = sel.match(/^#([\w-]+)(?:, label\[for="[\w-]+"\])?$/)
  if (r && st.radios && r[1] in st.radios) return mk([radioLine(r[1])], '')
  const n = sel.match(/nth-of-type\((\d+)\)/)
  if (n) { const s = (st.slides || [])[+n[1] - 1]; return s ? mk([`[${rid('slide' + n[1])}] link "${s.t}"`], s.t) : mk([], '') }
  if (/swiper-slide\.on/.test(sel)) { const s = (st.slides || []).find(x => x.on); return mk([], s ? s.t : '') }
  const m = (st.map || {})[sel]
  return m ? mk(m.lines || [], m.text || '') : mk([], '')
}
const page = {
  get: async o => get(o && o.selector),
  find: async q => (st.find || {})[q] || `no element matches "${q}"`,
  click: async id => {
    st.clicks.push(id)
    for (const [k, v] of Object.entries(ids)) if (v === id) {
      if (st.radios && k in st.radios) st.radios[k] = true
      if (k === 'orderAgreeAll') { st.radios.orderAgree1 = true; st.radios.orderAgree2 = true }
      if (k.startsWith('slide')) st.slides.forEach((s, i) => (s.on = 'slide' + (i + 1) === k))
    }
    for (const [sid, eff] of Object.entries(st.on_click || {})) if (+sid === id) Object.assign(st, eff)
    return 'ok'
  },
  clickNative: async id => page.click(id),
  type: async () => 'ok',
  url: async () => st.url || 'https://www.gsshop.com/ord/ordsht/ordSht.gs?ec_ord_no=1',
  title: async () => 'x - GS SHOP',
  waitFor: async p => { const t = get().tree; return p instanceof RegExp ? p.test(t) : t.includes(p) },
}
const tabs = {
  list: async () => st.tabs || [{ id: 't1', url: 'https://www.gsshop.com/ord/ordsht/ordSht.gs?ec_ord_no=1', kind: 'tab' }],
  switch: async () => 'ok', close: async () => 'ok', open: async () => 'ok: tab t9',
}
const sleep = async () => {}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
new AsyncFunction('page', 'tabs', 'args', 'sleep', fs.readFileSync(file, 'utf8'))(page, tabs, args, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: st.clicks, pay: ids.pay })))
"""

PAY_ID = 900


def _order_state(total: str = '결제금액 상품금액 153,300원 할인금액 -21,852원 최종 결제금액 약 14% 131,448 원 결제하기') -> dict[str, object]:
    # 11-26 개편 주문서(/mobile/ordsht/) — 결제수단 #payment-gspay·#payment-method02, 동의 #order_ok_chk_all,
    # 금액 #ord-floating, 결제 #btn_order_sheet_payment2, 받는분 #rcvrNm0(글자)
    npay_off = {'lines': ['[400] clickable "네이버페이"'], 'text': '네이버페이'}
    base_map = {
        '#ord-floating': {'text': total},
        '#btn_order_sheet_payment2': {'lines': [f'[{PAY_ID}] link "131,448 원 결제하기"']},
        '#rcvrNm0': {'text': '홍길동'},
        '#payMeanPrsnlOther li.npay': npay_off,
        '#payMeanPrsnlGsPay': {'lines': ['[100] button "Previous slide"', '[101] button "Next slide"']},
    }
    on_map = {**base_map, '#payMeanPrsnlOther li.npay.on': {'lines': ['[400] clickable "네이버페이"'], 'text': '네이버페이'}}
    return {
        'radios': {'payment-gspay': True, 'payment-method02': False, 'order_ok_chk_all': False},
        'checks': ['order_ok_chk_all'],
        'slides': [
            {'t': '5% 즉시할인 132P 적립 롯데카드 (5236) 신용 일시불', 'on': True},
            {'t': '신한카드 (5428) 신용 일시불', 'on': False},
        ],
        'full_lines': [f'[{PAY_ID}] link "131,448 원 결제하기"'],
        'full_text': '주문서 작성/결제 블랙(BLK)/100 1개 결제하기',
        'map': base_map,
        'on_click': {'400': {'map': on_map}},
    }


def _run(tmp_path: Path, script: str, state: dict[str, object], args: dict[str, object]) -> dict[str, object]:
    runner = tmp_path / 'runner.js'
    runner.write_text(RUNNER, encoding='utf-8')
    out = subprocess.run(
        [str(NODE), str(runner), str(SCRIPTS / f'{script}.js'), json.dumps(state), json.dumps(args)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=30,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize('name', GS_SCRIPTS)
def test_스크립트_길이와_숫자_리터럴_제약(name: str) -> None:
    code = (SCRIPTS / f'{name}.js').read_text(encoding='utf-8')
    assert len(code) <= 8000
    assert not re.search(r'\d{7,}', code)


def test_index_에_GS_스크립트가_모두_있다() -> None:
    index = json.loads((SCRIPTS / 'index.json').read_text(encoding='utf-8'))
    rows = {e['name']: e for e in index}
    for name in GS_SCRIPTS:
        assert name in rows
        assert len(rows[name]['description']) <= 240
        assert len(rows[name]['params']) <= 10


needs_node = pytest.mark.skipif(NODE is None, reason='node 없음')
REAL = {
    'card': 'GS Pay 간편결제',
    'expect': {'option': '블랙(BLK) / 100', 'selected': '블랙(BLK)/100'},
    'amount': 131448,
    'tab': 't1',
}


@needs_node
def test_결제진입_dryRun_은_결제하기를_누르지_않는다(tmp_path: Path) -> None:
    got = _run(tmp_path, 'checkout_enter_gsshop', _order_state(), {'card': 'GS Pay 간편결제', 'dryRun': True})
    assert got['r']['ok'] is True and got['r']['dry'] is True
    assert got['r']['card'] == '롯데카드(5236)' and got['r']['total'] == 131448
    assert PAY_ID not in got['clicks']


@needs_node
@pytest.mark.parametrize('drop', ['expect', 'amount', 'tab'])
def test_결제진입_실결제는_expect_amount_tab_없으면_안_누른다(tmp_path: Path, drop: str) -> None:
    args = {k: v for k, v in REAL.items() if k != drop}
    got = _run(tmp_path, 'checkout_enter_gsshop', _order_state(), args)
    assert got['r']['ok'] is False
    assert PAY_ID not in got['clicks']


@needs_node
def test_결제진입_총액이_승인액보다_크면_안_누른다(tmp_path: Path) -> None:
    got = _run(tmp_path, 'checkout_enter_gsshop', _order_state(), {**REAL, 'amount': 130000, 'dryRun': True})
    assert got['r']['ok'] is False and 'total 131448 > expected 130000' in got['r']['note']
    assert PAY_ID not in got['clicks']


@needs_node
def test_결제진입_옵션이_주문서에_없으면_안_누른다(tmp_path: Path) -> None:
    args = {**REAL, 'dryRun': True, 'expect': {'option': '네이비(NVY) / 100'}}
    got = _run(tmp_path, 'checkout_enter_gsshop', _order_state(), args)
    assert got['r']['ok'] is False and got['r']['note'] == 'order form mismatch'


@needs_node
def test_결제진입_네이버페이는_다른결제수단과_npay_를_켠다(tmp_path: Path) -> None:
    st = _order_state('상품금액 153,300원 최종 결제금액 약 10% 138,358 원 결제하기')
    got = _run(tmp_path, 'checkout_enter_gsshop', st, {'card': '네이버페이', 'dryRun': True})
    assert got['r']['ok'] is True and got['r']['method'] == '네이버페이' and got['r']['total'] == 138358


@needs_node
def test_견적은_GS_Pay_와_네이버페이_두_줄(tmp_path: Path) -> None:
    st = _order_state()
    got = _run(tmp_path, 'gsshop_payment_quotes', st, {'tab': 't1'})
    q = got['r']['quotes']
    # 가짜 화면은 수단을 바꿔도 같은 금액 → 동률이면 GS Pay 가 앞(검증된 경로)
    assert [x['method'] for x in q] == ['GS Pay 간편결제', '네이버페이']
    assert q[0]['card'] == '롯데카드(5236)' and q[0]['discount_pct'] == 5
    assert got['r']['base_cost'] == 153300


def _product_state(baro: bool = True) -> dict[str, object]:
    # 11-26 개편 상품화면 — #easy-ord 라디오(name=opt), 품절 옵션은 '재입고알림', 구매하기 버튼
    radios = ['[31] radio "블랙(BLK)/95 재입고알림" name=opt value="off"', '[32] radio "블랙(BLK)/100" name=opt value="off"']
    buy = '[20] button "구매하기"'
    easy = {'lines': radios + [buy], 'text': '블랙(BLK)/95 재입고알림 블랙(BLK)/100 구매하기'}
    picked = {'lines': radios + ['[40] textbox value="1"', '[41] button "올림"', buy], 'text': '블랙(BLK)/95 재입고알림 블랙(BLK)/100 블랙(BLK)/100 내림 올림 구매하기'}
    m = {'a.sky-direct-access': {'text': '바로접속 ON' if baro else '바로접속 OFF'}, '#easy-ord': easy}
    return {
        'url': 'https://www.gsshop.com/prd/prd.gs?prdid=1',
        'tabs': [],
        'full_lines': [buy],
        'full_text': '[백화점] 스파이더 플리스 구매하기',
        'map': m,
        'on_click': {
            '32': {'map': {**m, '#easy-ord': picked}},
            '20': {'url': 'https://www.gsshop.com/mobile/ordsht/ordSht.gs?ec_ord_no=1', 'full_text': 'x 블랙(BLK)/1001개 상품금액 100,000원 최종 결제금액 95,000 원 결제하기'},
        },
    }


@needs_node
def test_스냅샷_옵션이_정확히_안_맞으면_구매하기_안_누른다(tmp_path: Path) -> None:
    got = _run(tmp_path, 'gsshop_product_snapshot', _product_state(), {'sku': '113295', 'size': '블랙(BLK) / 105'})
    assert got['r']['note'].startswith('option not matched')
    assert got['r']['options'] == ['블랙(BLK)/95(품절)', '블랙(BLK)/100']
    assert 20 not in got['clicks'] and 32 not in got['clicks']


@needs_node
def test_스냅샷_재입고알림_옵션은_품절이라_구매하기_안_누른다(tmp_path: Path) -> None:
    got = _run(tmp_path, 'gsshop_product_snapshot', _product_state(), {'sku': '113295', 'size': '블랙(BLK) / 95'})
    assert got['r']['note'].startswith('size not available') and '품절' in got['r']['note']
    assert 20 not in got['clicks']


@needs_node
def test_스냅샷_바로접속_OFF_가_안_풀리면_구매하기_안_누른다(tmp_path: Path) -> None:
    got = _run(tmp_path, 'gsshop_product_snapshot', _product_state(baro=False), {'sku': '113295', 'size': '블랙(BLK) / 100'})
    assert got['r']['error'] == 'baro_off'
    assert 20 not in got['clicks']


@needs_node
def test_스냅샷_옵션_정확일치면_고르고_구매하기(tmp_path: Path) -> None:
    got = _run(tmp_path, 'gsshop_product_snapshot', _product_state(), {'sku': '113295', 'size': '블랙(BLK) / 100'})
    assert 32 in got['clicks'] and 20 in got['clicks']
    assert got['r']['cost'] == 95000 and got['r']['selected'] == '블랙(BLK)/100'


@needs_node
def test_스냅샷_품절표시_없이_구매하기도_없으면_품절로_단정하지_않는다(tmp_path: Path) -> None:
    # 11-25 거짓품절 재발방지 — 화면을 못 읽은 것은 품절이 아니다
    st = _product_state()
    st['full_lines'] = ['[1] link "x"']
    st['full_text'] = '재입고알림'
    st['map']['#easy-ord'] = {'lines': [], 'text': ''}  # type: ignore[index]
    got = _run(tmp_path, 'gsshop_product_snapshot', st, {'sku': '113295', 'size': '블랙(BLK) / 100'})
    assert got['r'].get('sold_out') is not True


@needs_node
def test_배송지확정은_수정모드면_저장하지_않는다(tmp_path: Path) -> None:
    st = {
        'full_lines': ['[600071] button "저장 하기"', '[600061] button "주소 변경"', '[600058] textbox "이름" value="홍길동"'],
        'full_text': '',
    }
    got = _run(tmp_path, 'gsshop_confirm_shipping', st, {'name': '홍길동', 'address': '서울 용산구 청파로 292', 'tab': 't1'})
    assert got['r']['ok'] is False and '수정 모드' in got['r']['note']
    assert 600071 not in got['clicks']


def test_GS결제진입은_결제창_없이_주문완료면_결제된_것으로_돌려준다():
    # 실기 2026-11-17 80628B: GS Pay 가 결제창 없이 ordFsh.gs?ordNo= 로 바로 가 '결제창 못 엶'으로 멈췄지만 결제됨
    from pathlib import Path

    code = (Path(__file__).resolve().parents[1] / 'site-scripts' / 'checkout_enter_gsshop.js').read_text(encoding='utf-8')
    assert 'paid_direct: true' in code
    assert 't.id === tab && /ordFsh' in code  # 같은 주문서 탭이 완료로 바뀐 것만 — 남은 옛 완료 탭은 아니다
    assert len(code) <= 8000
