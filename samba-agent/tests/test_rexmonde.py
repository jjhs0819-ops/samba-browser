"""렉스몬드(2026-12-27 사용자: 무조건 사무실로 받아 직접 출고) — 받는 곳 대조·결제 진입 안전장치·롯데카드 승인 확인.

화면 글자는 2026-12-27 실화면 모양 그대로다(이름·주소·전화는 가짜). 스크립트 시험은 node 가 없으면 건너뛴다.
"""

import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import respx

from samba_agent import office_shipping
from samba_agent.agents import buyer as buyer_mod
from samba_agent.agents import payer as payer_mod
from samba_agent.agents.base import AgentFailure
from samba_agent.agents.buyer import BuyerAgent, strict_matching_options
from samba_agent.agents.contracts import Assignment, OrderRef
from samba_agent.agents.payer import DONE_TAB_URL_RE, _source_order_no
from samba_agent.bridge.client import BridgeClient
from samba_agent.sources import default_sources
from tests.test_payer import URL, page, reg  # noqa: F401 — reg 는 픽스처
from tests.test_payer import agent as payer

SCRIPTS = Path(__file__).resolve().parents[1] / 'site-scripts'
NODE = shutil.which('node')
OFFICE = {'name': '김사무', 'road': '가상로1번길 2', 'detail': '101호', 'zip': '12345', 'phone': '010-0000-1111'}
NAME = '[HUGO BOSS]Suede sneakers (50568486-005)'
DONE_URL = 'https://www.rexmonde.com/baskets/order_result/1346190000'

RUNNER = r"""
const fs = require('fs')
const [file, stJson, argsJson] = process.argv.slice(2)
const st = JSON.parse(stJson), args = JSON.parse(argsJson), clicks = []
const list = [...(st.tabs || [])]; let cur = (list[0] || {}).id, n = 0, chosen = '구매하려는 색상 및 사이즈를 선택하세요.'
const H = 'https://www.rexmonde.com'
const tab = () => list.find(t => t.id === cur) || { url: '' }
const wrap = (lines, text) => ({ tree: 'URL: ' + tab().url + '\nTITLE: ' + (st.title || '') + '\n\nINTERACTIVE ELEMENTS:\n' + lines.join('\n') + '\n\nPAGE TEXT:\n' + text })
const get = sel => {
  if (sel === '#CateOptionName') return wrap([], chosen)
  const c = sel && sel.match(/tr\[name=selectOption\]:nth-child\((\d+)\) td:nth-child\((\d)\)/)
  if (c) return wrap([], ((st.rows || [])[c[1] - 1] || [])[c[2] - 1] || '')
  if (/order_view/.test(tab().url)) return wrap(st.form_lines, st.form_text)
  if (/order_list/.test(tab().url)) return wrap([], st.orders)
  return wrap(['[1] link "LOGOUT"', '[73] button "즉시구매" name=BuyAway'], 'LOGOUT 최종 결제금액')
}
const page = {
  get: async o => get(o && o.selector), url: async () => tab().url, waitFor: async () => true,
  idOf: async () => 71, idOfExact: async (t, k) => k === 0 ? 900 : k === 1 ? 901 : -1,
  ancestorsOf: async i => i === 901 ? 'td# | div#viewOptionName' : 'li#',
  click: async id => {
    clicks.push(id)
    if (id === 901) chosen = st.choose
    if (id === 73) tab().url = H + '/baskets/order_view'
    if (id === 66) list.push({ id: 'pop', url: 'https://sps.lottecard.co.kr/app/pay' })
    return 'ok'
  },
}
const tabs = {
  list: async () => list.map(t => ({ ...t })), switch: async id => { cur = id; return 'ok' },
  close: async id => { list.splice(list.findIndex(t => t.id === id), 1); return 'ok' },
  open: async o => { const id = 'n' + ++n; list.push({ id, url: o.url }); cur = id; return 'ok: tab ' + id },
}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('page', 'tabs', 'args', 'sleep', fs.readFileSync(file, 'utf8'))(page, tabs, args, async () => {})
  .then(r => console.log(JSON.stringify({ r, clicks, tabs: list.map(t => t.id) })))
"""


def _form(*, option='Black / 44', qty=1, count=1, total='147,550', addr='가상시 가상구 가상로1번길 2 (가상동) 101호',
          name='김사무', phone='010-0000-1111', zip_='12-345', card='롯데카드', month='일시불') -> dict[str, object]:
    return {
        'form_lines': [
            f'[39] textbox name=recv_name value="{name}"',
            f'[43] textbox name=recv_phone value="{phone}"',
            f'[49] textbox name=recv_zip value="{zip_}"',
            f'[51] textbox name=recv_addr value="{addr}"',
            f'[63] combobox "롯데카드" name=card_type value="{card}"',
            f'[65] combobox "일시불 2개월" name=card_installment_month value="{month}"',
            f'[66] link "{total}원 결제하기" href=#',
        ],
        'form_text': (
            f'주문/결제({count}품목) 구매자 정보 주문 요약 상품 정찰가 할인가 회원 혜택 옵션별 비고 남성 {NAME} 옵션 : {option} '
            f'수량 : {qty}개 310,000 145,000 0 0 총액 145,000 결제수단 제휴카드 결제정보 배송비 4,000 최종 결제금액 {total} 주문 내용'
        ),
    }


def _run(script: str, state: dict[str, object], args: dict[str, object]) -> dict[str, object]:
    if not NODE:
        pytest.skip('node 없음')
    out = subprocess.run(
        [NODE, '-e', RUNNER, 'x', str(SCRIPTS / f'{script}.js'), json.dumps(state), json.dumps(args)],
        capture_output=True, text=True, encoding='utf-8', timeout=20, check=False,
    )
    assert out.returncode == 0, out.stderr[-600:]
    return json.loads(out.stdout)


def _enter(form: dict[str, object], **over: object) -> dict[str, object]:
    args = {'tab': 't1', 'expect': {'name': NAME, 'selected': '44', 'option': '44'}, 'amount': 147550, 'office': OFFICE, **over}
    return _run('checkout_enter_rexmonde', {'tabs': [{'id': 't1', 'url': 'https://www.rexmonde.com/baskets/order_view'}], **form}, args)


def test_결제_진입은_모두_맞을_때만_결제하기를_누른다():
    got = _enter(_form())
    assert got['r']['ok'] is True and 'lottecard' in got['r']['popup_url'] and got['clicks'] == [66]
    assert 't1' not in got['tabs']  # 옛 주문서가 아니라 새로 연 주문서로 결제한다


@pytest.mark.parametrize(
    'form,over,why',
    [
        ({'addr': '서울시 고객구 고객로 9 501호'}, {}, 'road'),
        ({'addr': '가상시 가상구 가상로1번길 2 (가상동) 1101호'}, {}, 'detail'),
        ({'addr': '가상시 가상구 가상로1번길 23 101호'}, {}, 'detail'),
        ({'name': '고객'}, {}, 'name'),
        ({'phone': '010-9999-9999'}, {}, 'phone'),
        ({'zip_': '99-999'}, {}, 'zip'),
        ({}, {'office': None}, 'office args'),
        ({'option': 'Black / 42'}, {}, '옵션'),
        ({'qty': 2}, {}, '수량 2'),
        ({'count': 2}, {}, '상품 2개'),
        ({'total': '150,000'}, {}, '금액'),
        ({}, {'amount': 0}, '금액'),
        ({'card': '우리카드'}, {}, '롯데카드가 아님'),
        ({'month': '3개월'}, {}, '일시불'),
    ],
)  # fmt: skip
def test_하나라도_다르면_결제하기를_누르지_않는다(form, over, why):
    got = _enter(_form(**form), **over)
    assert got['r']['ok'] is False and why in got['r']['why'] and got['clicks'] == []


def test_시험_실행은_결제하기_직전에_멈춘다():
    got = _enter(_form(), dryRun=True)
    assert got['r']['ok'] is True and got['clicks'] == []


def _snap(orders: str, size: str = '44', rows=None) -> dict[str, object]:
    state = {
        'title': f'{NAME} | 렉스몬드', 'rows': rows or [['Black', '42', '-'], ['Black', '44', '-']],
        'orders': orders, 'choose': 'Black-44', **_form(),
    }  # fmt: skip
    return _run('rexmonde_product_snapshot', state, {'sku': '846251', 'size': size, 'profile': 'buy-1'})


def _ordered(days: int, status: str = '발송준비 중') -> str:
    d = datetime.now(timezone(timedelta(hours=9))) - timedelta(days=days)
    return f'{d:%Y.%m.%d} 주문번호 1346190000 {status} HUGO BOSS Suede sneakers (50568486-005) Black-44 145,000원 1'


def test_스냅샷은_사이즈를_골라_주문서까지_간다():
    got = _snap('해당 기간에 주문하신 내역이 없습니다')
    assert (got['r']['selected'], got['r']['cost'], got['r']['already_ordered']) == ('44', 147550, False)
    assert got['clicks'] == [71, 901, 73]


@pytest.mark.parametrize(
    'orders,dup',
    [(_ordered(0), True), (_ordered(2), True), (_ordered(9), False), (_ordered(0, '취소완료'), False)],
)
def test_최근에_산_같은_상품이면_다시_사지_않는다(orders, dup):
    got = _snap(orders)
    assert got['r']['already_ordered'] is dup and (73 in got['clicks']) is not dup


def test_주문내역을_못_읽거나_옵션이_없으면_즉시구매를_누르지_않는다():
    assert 73 not in _snap('점검 중')['clicks']
    assert 73 not in _snap(_ordered(9), size='43')['clicks']
    # 색이 둘이면 사이즈만으로 색을 짐작하지 않는다
    two = _snap(_ordered(9), rows=[['Black', '44', '-'], ['White', '44', '-']])
    assert two['r']['options'] == ['Black-44', 'White-44'] and 73 not in two['clicks']
    assert strict_matching_options(two['r']['options'], '44') == []


def test_소싱처_표():
    src = default_sources().by_id('REXMONDE')
    assert src is not None and src.status == 'active' and src.label == '렉스몬드'
    assert (src.order_type, src.office_receive, src.customer_phone) == ('kkadaegi', True, False)
    assert (src.pay_provider, src.direct_card, src.phone_card) == ('card', '롯데카드', '렉스몬드')


def test_사무실_설정은_다섯_칸이_다_있어야_한다(tmp_path, monkeypatch):
    f = tmp_path / 'o.json'
    monkeypatch.setenv('SAMBA_OFFICE_SHIPPING', str(f))
    assert office_shipping.load_office() is None
    f.write_text(json.dumps({**OFFICE, 'detail': ''}), encoding='utf-8')
    assert office_shipping.load_office() is None
    f.write_text(json.dumps(OFFICE), encoding='utf-8')
    assert office_shipping.load_office() == OFFICE


ORDER = OrderRef(
    wave_key='ORD-R', order_no='R1', sku='휴고보스 스니커즈 50568486-005', option='44', sale_price=200000,
    source='REXMONDE', account='buy-1', seller='테스트', product_url='https://www.rexmonde.com/products/view?no=846251',
)  # fmt: skip


def _buyer(reg) -> BuyerAgent:
    spec = reg['buyer.rexmonde']
    b = BuyerAgent(spec, BridgeClient(URL, 'a' * 64, allowed=spec.tools, busy_wait_s=0.0), lambda _p, _m: None)
    b.evidence = []
    b._order_type_noted = None

    def never(*_a):
        raise AssertionError('고객 배송지를 읽으면 안 된다')

    b._shipping_fn = never
    return b


@respx.mock
@pytest.mark.parametrize('office,answer,ok', [(OFFICE, {'ok': True}, True), (OFFICE, {'ok': False, 'note': '다른 칸: road'}, False), (None, {'ok': True}, False)])
def test_받는_곳이_사무실이_아니면_사지_않는다(reg, monkeypatch, office, answer, ok):
    monkeypatch.setattr(buyer_mod, 'load_office', lambda: office)
    run = respx.post(f'{URL}/tool/run_script').mock(return_value=page(json.dumps(answer)))
    b, spec = _buyer(reg), reg['buyer.rexmonde']
    a = Assignment(order=ORDER, allowed_tools=spec.tools, rules='', dry_run=True)
    assert b.order_type_of(ORDER) == 'kkadaegi'
    if ok:
        b._set_shipping(a, {'order_tab': 't1'}, 'buy-1')
        assert b._ship_key == '가상로1번길2'
        assert json.loads(run.calls.last.request.content)['args']['name'] == 'rexmonde_office_check'
    else:
        with pytest.raises(AgentFailure) as e:
            b._set_shipping(a, {'order_tab': 't1'}, 'buy-1')
        assert e.value.status == 'needs_human'


def _pay(reg, monkeypatch, approved: str, *, done: bool, office=OFFICE):
    """롯데카드 결제창 → 폰 승인 응답(approved) → 주문 완료 화면(done)까지의 앱 흉내."""
    monkeypatch.setattr(payer_mod, 'load_office', lambda: office)
    seen = {'done': False}
    form = f'URL: https://www.rexmonde.com/baskets/order_view\n{NAME} Black / 44 1개 가상로1번길 2'
    enter = respx.post(f'{URL}/tool/run_script').mock(
        return_value=page('{"ok": true, "popup_url": "https://sps.lottecard.co.kr/app/pay", "pay_window": "lottecard"}')
    )

    def run_js(request):
        code = json.loads(request.content)['args']['code']
        if code == payer_mod._LOTTECARD_CODE_JS:
            return page('{"code":"1234567","left":"09:50","note":null}')
        if code == payer_mod._LOTTECARD_DONE_JS:
            seen['done'] = True
            return page('{"clicked":true}')
        return page('{}')

    respx.post(f'{URL}/tool/run_js').mock(side_effect=run_js)
    for t in ('progress', 'switch_tab', 'wait'):
        respx.post(f'{URL}/tool/{t}').mock(return_value=page('ok'))
    finished = lambda: seen['done'] and done
    respx.post(f'{URL}/tool/list_tabs').mock(
        side_effect=lambda r: page(json.dumps([{'id': 't2', 'kind': 'tab', 'url': DONE_URL if finished() else 'https://www.rexmonde.com/baskets/order_view'}]))
    )
    respx.post(f'{URL}/tool/get_page').mock(
        side_effect=lambda r: page(f'URL: {DONE_URL}\n주문이 완료되었습니다' if finished() else form)
    )
    phone = respx.post(f'{URL}/tool/phone_approve_payment').mock(return_value=page(approved))
    spec = reg['payer']
    a = Assignment(
        order=ORDER, allowed_tools=spec.tools, rules='', dry_run=False,
        handoff={'cost': 147550, 'paid': 147550, 'card': '카드', 'card_issuer': '롯데카드', 'account': 'buy-1', 'buy_source': 'REXMONDE',
                 'selected': '44', 'order_tab': 't1', 'product_no': '846251', 'product_name': NAME, 'ship_key': '가상로1번길2'},
    )  # fmt: skip
    return payer(reg)(a), phone, enter, seen


@respx.mock
def test_폰_승인은_렉스몬드_카드로_하고_완료_주소에서_주문번호를_읽는다(reg, monkeypatch):
    out, phone, enter, _ = _pay(reg, monkeypatch, 'approved', done=True)
    assert out.status == 'ok', out.reason
    assert out.payload['source_order_no'] == '1346190000' and phone.calls.call_count == 1
    sent = json.loads(phone.calls.last.request.content)['args']
    assert (sent['card'], sent['merchant'], sent['amountKrw']) == ('렉스몬드', '렉스몬드', 147550)
    assert json.loads(json.loads(enter.calls.last.request.content)['args']['args'])['office'] == OFFICE


@respx.mock
def test_비밀번호_뒤_결과를_못_읽으면_재승인_없이_완료_화면으로_판단한다(reg, monkeypatch):
    out, phone, _, seen = _pay(reg, monkeypatch, 'refused: verify-failed', done=True)
    assert out.status == 'ok' and out.payload['paid'] is True
    assert seen['done'] and phone.calls.call_count == 1


@respx.mock
def test_완료_화면이_없으면_결제됐다고_하지_않는다(reg, monkeypatch):
    out, phone, _, _ = _pay(reg, monkeypatch, 'refused: verify-failed', done=False)
    assert out.status == 'needs_human' and '재결제 금지' in out.reason and phone.calls.call_count == 1


@respx.mock
def test_다른_거절은_결제_완료를_누르지_않는다(reg, monkeypatch):
    out, _, _, seen = _pay(reg, monkeypatch, 'refused: stuck', done=True)
    assert out.status == 'needs_human' and not seen['done']


@respx.mock
def test_사무실_설정이_없으면_결제창도_열지_않는다(reg, monkeypatch):
    out, phone, enter, _ = _pay(reg, monkeypatch, 'approved', done=True, office=None)
    assert out.status == 'needs_human' and not enter.called and not phone.called


def test_완료_주소():
    assert DONE_TAB_URL_RE.search(DONE_URL)
    assert _source_order_no(f'URL: {DONE_URL}\n주문이 완료되었습니다') == '1346190000'
