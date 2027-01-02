"""주문 탭 '확인 필요' 재발 방지(2027-01-03) — 저장 스크립트를 가짜 화면에서 끝까지 돌리고 큐·구매 단계를 본다.

- 무신사: 주문서가 늦게 떠 '바로구매하기'를 또 누르면 주문서 탭이 둘이 됐다(91C4FB).
- ABC: 포인트 1만P 적용이 가끔 안 먹는다 — 한 번 더, 그래도 안 되면 포인트 없이(91D9A1).
- 패션플러스: 선택지가 하나면 목록에 이름 없이 가격만 나온다(91CF2D).
- 삼바 서버가 잠깐 끊긴 조회 실패는 사람에게 넘기지 않고 다음 정각에 다시 집는다(923F4B 등 3건).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
needs_node = pytest.mark.skipif(NODE is None, reason='node 없음')

HEAD = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
let now = Date.now()
Date.now = () => now
const S = { clicks: [], typed: [], closed: [] }
let onSleep = () => {}
const sleep = async (ms) => { now += ms; onSleep(ms) }
const tree = (els, text, title) => (title ? 'TITLE: ' + title + '\n' : '') + 'INTERACTIVE ELEMENTS:\n' + els.join('\n') + '\n\nPAGE TEXT:\n' + text
let page, tabs, args = cfg.args || {}
"""
TAIL = r"""
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, ...S })))
"""

ABC = r"""
let used = 0, box = '', tries = 0
const won = n => n.toLocaleString('en-US')
page = {
  get: async (o) => {
    const s = (o && o.selector) || ''
    if (/buyerEmail/.test(s)) return { tree: tree(['[1] textbox value="me@x.com"'], '') }
    if (/100 단위/.test(s)) return { tree: tree(['[20] textbox value="' + box + '"'], '') }
    if (s) return { tree: tree([], '') }
    return { tree: tree([], '배송 상품 에어 포스 240 / 1개 사용가능 포인트 ' + won(cfg.balance - used) + ' P 포인트 사용 ' + won(used) +
      ' P 기프트카드 총 결제예정금액 ' + won(cfg.price - used) + '원 1,000 P 적립 예정') }
  },
  idOf: async (t) => (t === '포인트 적용' ? 21 : -1),
  find: async () => '',
  dismissOverlay: async () => {},
  type: async (id, v) => { box = v; S.typed.push(v) },
  click: async (id) => { S.clicks.push(id); if (id === 21 && ++tries > cfg.failFirst) used = +box },
  clickNative: async () => {},
}
tabs = { list: async () => [{ id: 'o1', url: 'https://abcmart.a-rt.com/order' }], switch: async () => {} }
"""

MUSINSA = r"""
let open = [{ id: 'old', url: 'https://www.musinsa.com/order/order-form?old' }], cur = '', pending = []
const form = 'https://www.musinsa.com/order/order-form?cart='
onSleep = () => { for (const p of pending.filter(p => p.at <= now)) open.push({ id: p.id, url: form + p.id }); pending = pending.filter(p => p.at > now) }
let clicksN = 0
page = {
  get: async (o) => {
    const s = (o && o.selector) || ''
    if (s) return { tree: tree([], '') }
    if (cur === 'p1') return { tree: 'TITLE: 리(LEE) 우먼 릿지 다운 블랙 - 사이즈 & 후기 | 무신사\n[1] link "로그아웃"\n[5] button "구매하기"\n[6] button "바로 구매하기"\n\nPAGE TEXT:\n나의 할인가' }
    return { tree: tree([], '주문 상품 1개 ' + (cfg.item || '리 우먼 릿지 다운 블랙 M') + ' / 1개 총 결제 금액 135,590원 결제 수단 무신사머니') }
  },
  waitFor: async () => { await sleep(300); return true },
  click: async (id) => { if (id === 5 || id === 6) { S.clicks.push(id); const k = ++clicksN; pending.push({ id: 'f' + k, at: now + (k === 1 ? cfg.delay : cfg.delay2) }) } },
  clickNative: async () => {},
}
tabs = {
  list: async () => open.slice(),
  open: async () => { open.push({ id: 'p1', url: 'https://www.musinsa.com/products/7419748' }); return 'ok: tab p1' },
  switch: async (id) => { cur = id },
  close: async (id) => { S.closed.push(id); open = open.filter(t => t.id !== id) },
}
"""

FASHIONPLUS = r"""
let at = 'goods', reads = 0
const NAME = cfg.name
page = {
  get: async (o) => {
    const s = (o && o.selector) || ''
    if (at === 'order') return { tree: tree(['[1] link "크록스 지비츠 옵션 ' + (cfg.orderName || NAME) + ' 수량 1개" href=/goods/detail/410221374'],
      '총 결제 예상금액 (1건) 10,000 보유 적립금 0') }
    if (/radio_payment/.test(s)) return { tree: tree([], '') }
    if (s === '.m__option-list li button') return { tree: tree(cfg.buttons, '') }
    // 실제 화면: 첫 그림보다 늦게 채워지고, 같은 칸이 두 벌(아래 고정 막대) 있어 글자가 두 번 나온다
    if (/option-selected/.test(s)) return { tree: tree([], ++reads > 2 && cfg.selectedText ? cfg.selectedText + ' ' + cfg.selectedText : '') }
    if (/option-list/.test(s)) return { tree: tree([], /button|soldout/.test(s) ? '' : cfg.listText || '') }
    return { tree: tree(['[9] button "바로 구매"'], '로그아웃 상품') }
  },
  waitFor: async () => false,
  idOf: async (t) => (t === '수량 더하기' ? 7 : -1),
  title: async () => '핑크 리본 지비츠 - 패션플러스',
  url: async () => (at === 'order' ? 'https://www.fashionplus.co.kr/order/12345' : 'https://www.fashionplus.co.kr/goods/detail/410221374'),
  click: async (id) => { S.clicks.push(id); if (id === 9) at = 'order' },
}
tabs = { list: async () => [], open: async () => 'ok: tab t1', switch: async () => {}, close: async () => {} }
"""


def _run(script: str, screen: str, cfg: dict) -> dict:
    assert NODE
    out = subprocess.run(
        [NODE, '-e', HEAD + screen + TAIL, str(ROOT / 'site-scripts' / f'{script}.js'), json.dumps(cfg)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize(
    'name', ['abc_order_prep', 'musinsa_product_snapshot', 'fashionplus_product_snapshot']
)
def test_앱_글자_한도를_넘지_않는다(name: str) -> None:
    import re

    code = (ROOT / 'site-scripts' / f'{name}.js').read_text(encoding='utf-8')
    assert len(code) <= 8000
    assert not re.search(r'\d{7,}', code)


# ── ABC 포인트 ─────────────────────────────────────────────
@needs_node
@pytest.mark.parametrize(
    ('fail_first', 'price', 'points', 'ok'),
    [(0, 133100, 10000, True), (1, 133100, 10000, True), (99, 133100, 0, True), (0, 90000, 0, True)],
)
def test_ABC_포인트는_한번_더_해보고_안되면_없이_간다(fail_first, price, points, ok) -> None:
    out = _run(
        'abc_order_prep',
        ABC,
        {'args': {'profile': 'me', 'tab': 'o1'}, 'balance': 30000, 'price': price, 'failFirst': fail_first},
    )
    r = out['r']
    assert r['ok'] is ok
    assert (r['points_used'], r['total']) == (points, price - points)
    assert len(out['typed']) <= 2
    if fail_first == 99:
        assert '적용 안 됨' in r['note']


# ── 무신사 주문서 2개 ─────────────────────────────────────
@needs_node
def test_무신사_잘못_열린_여분_주문서만_닫는다() -> None:
    out = _run(
        'musinsa_product_snapshot',
        MUSINSA,
        {'args': {'sku': '7419748', 'size': 'M', 'profile': 'buy-1'}, 'delay': 2000, 'delay2': 300},
    )
    r = out['r']
    assert out['clicks'] == [5, 6]
    assert r['order_tab'] in ('f1', 'f2')
    other = 'f1' if r['order_tab'] == 'f2' else 'f2'
    assert other in out['closed']
    assert r['order_tab'] not in out['closed']
    assert 'old' not in out['closed']  # 승인 대기 중인 앞 주문의 주문서는 지킨다(10-12)


@needs_node
def test_무신사_한번에_열리면_아무_주문서도_닫지_않는다() -> None:
    out = _run(
        'musinsa_product_snapshot',
        MUSINSA,
        {'args': {'sku': '7419748', 'size': 'M', 'profile': 'buy-1'}, 'delay': 300, 'delay2': 300},
    )
    assert out['r']['order_tab'] == 'f1'
    assert out['closed'] == ['p1']


@needs_node
@pytest.mark.parametrize(('item', 'selected'), [(None, 'M'), ('나이키 반팔 티셔츠 M', None)])
def test_무신사_브랜드_표기만_다른_같은_상품은_알아본다(item, selected) -> None:
    cfg = {'args': {'sku': '7419748', 'size': 'M', 'profile': 'buy-1'}, 'delay': 300, 'delay2': 300}
    r = _run('musinsa_product_snapshot', MUSINSA, {**cfg, 'item': item})['r']
    assert r['selected'] == selected


# ── 패션플러스 단일 옵션 ──────────────────────────────────
JIBBITZ = '[크록스 정품] 핑크 리본 지비츠 5개 세트 10013139'


def _fp(**cfg) -> dict:
    base = {
        'args': {'sku': '410221374', 'size': JIBBITZ, 'qty': 1},
        'name': JIBBITZ,
        'buttons': [],  # 이미 골라진 하나뿐인 옵션은 누를 수 있는 칸으로 안 잡힌다
        'listText': '7,000 7,000',
        'selectedText': '/' + JIBBITZ,
    }
    return _run('fashionplus_product_snapshot', FASHIONPLUS, {**base, **cfg})


@needs_node
def test_패플_이름_없는_단일옵션은_선택된_옵션_이름을_읽는다() -> None:
    out = _fp()
    r = out['r']
    assert r['options'] == [JIBBITZ]
    assert r['selected'] == JIBBITZ
    assert r['cost'] == 10000 and r['order_tab'] == 't1'
    assert out['clicks'] == [9]  # 이미 골라져 있다 — 바로 구매만 누른다


@needs_node
def test_패플_선택된_이름이_주문과_다르면_사지_않는다() -> None:
    out = _fp(selectedText='/[크록스 정품] 블루 리본 지비츠 5개 세트 10013140')
    assert out['r']['options'] == ['[크록스 정품] 블루 리본 지비츠 5개 세트 10013140']
    assert out['r'].get('order_tab') is None
    assert 9 not in out['clicks']


@needs_node
def test_패플_이름을_못_읽으면_사지_않는다() -> None:
    out = _fp(selectedText='')
    assert out['r'].get('order_tab') is None
    assert 9 not in out['clicks']


@needs_node
def test_패플_보통_옵션은_그대로_눌러_고른다() -> None:
    out = _fp(
        args={'sku': '410221374', 'size': '블랙 230', 'qty': 1},
        name='블랙 230',
        buttons=['[5] button "블랙 230 7,000"', '[6] button "블랙 240 7,000"'],
        selectedText='/다른 글자',
    )
    assert out['r']['options'] == ['블랙 230', '블랙 240']
    assert out['r']['selected'] == '블랙 230'


# ── 삼바 연결 끊김 → 다음 정각에 다시 ─────────────────────
def _wave_down():
    from samba_agent.failures import FailReason
    from samba_agent.wave.client import WaveError

    return WaveError(FailReason.BRIDGE_DOWN, '삼바웨이브 연결 실패: ConnectError')


def test_조회때_삼바가_끊기면_앱_조회_오류로_덮지_않는다(monkeypatch) -> None:
    from samba_agent.queue import orders
    from samba_agent.wave.client import WaveError

    def down(*_a):
        raise _wave_down()

    def script_empty(*_a):
        raise ValueError('order lookup incomplete: seller, sku, qty')

    monkeypatch.setattr(orders, 'lookup_order_api', down)
    monkeypatch.setattr(orders, 'lookup_order', script_empty)
    with pytest.raises(WaveError, match='연결 실패'):
        orders.parse_order_fn(object(), object())('A1', {})  # type: ignore[arg-type]


def test_삼바가_멀쩡한데_주문이_없으면_앱_조회_오류_그대로다(monkeypatch) -> None:
    from samba_agent.failures import FailReason
    from samba_agent.queue import orders
    from samba_agent.wave.client import WaveError

    def missing(*_a):
        raise WaveError(FailReason.UNKNOWN, '삼바웨이브 404: ', 404)

    def script_empty(*_a):
        raise ValueError('order lookup incomplete: seller')

    monkeypatch.setattr(orders, 'lookup_order_api', missing)
    monkeypatch.setattr(orders, 'lookup_order', script_empty)
    with pytest.raises(ValueError, match='incomplete'):
        orders.parse_order_fn(object(), object())('A1', {})  # type: ignore[arg-type]


# ── 구매 단계 ─────────────────────────────────────────────
def _buyer(name: str):
    from samba_agent.agents.buyer import BuyerAgent
    from samba_agent.agents.registry import Registry
    from samba_agent.bridge.client import BridgeClient
    from samba_agent.settings import DEFAULT_ROOT

    spec = Registry.load(DEFAULT_ROOT)[name]
    a = BuyerAgent(
        spec,
        BridgeClient('http://127.0.0.1:47811', 'a' * 64, allowed=spec.tools, busy_wait_s=0.0),
        lambda p, m: None,  # type: ignore[arg-type,return-value]
    )
    a.evidence = []
    a.step = lambda *_a, **_k: None  # type: ignore[method-assign]
    a.note = lambda *_a, **_k: None  # type: ignore[method-assign]
    return a


@pytest.mark.parametrize('name', ['buyer.musinsa', 'buyer.abc', 'buyer.fashionplus'])
def test_정돈_단계에_처음_잡은_주문서를_넘긴다(name: str) -> None:
    a = _buyer(name)
    seen: list[dict] = []

    class Stop(Exception):
        pass

    def script_json(_name, args, **_k):
        seen.append(args)
        raise Stop

    a.script_json = script_json  # type: ignore[method-assign]
    with pytest.raises(Stop):
        a._order_prep('buy-1', {'order_tab': 'f1'})
    with pytest.raises(Stop):
        a._order_prep('buy-1', {})
    assert seen[0]['tab'] == 'f1'
    assert 'tab' not in seen[1]


@pytest.mark.parametrize(
    ('answer', 'text', 'reason'),
    [
        ('error: page did not respond', '소싱처 사이트 접속 불가', 'unknown'),
        ('fields not found', '로그인 실패', 'permission_denied'),
    ],
)
def test_사이트가_안_열린_것과_로그인_실패를_나눠_적는다(answer, text, reason) -> None:
    from samba_agent.agents.base import AgentFailure

    a = _buyer('buyer.shoemaker')
    a.tool = lambda name, **_k: answer if name == 'login' else 'ok'  # type: ignore[method-assign]
    a._open_home = lambda *_a: None  # type: ignore[method-assign]
    a._site_signed_in = lambda _acc: False  # type: ignore[method-assign]
    with pytest.raises(AgentFailure) as e:
        a._login_check('me', [])
    assert text in e.value.reason
    assert str(e.value.fail_reason) == reason
