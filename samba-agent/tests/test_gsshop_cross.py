"""GS샵 3곳 교차 견적·구매(설계서 Task 11·12·14, 2026-11-16) — GS샵 주문을 더현대·롯데온(롯데백화점)에서도 견적해 가장 싼 곳에서 산다.

브라우저 없이: 찾기·견적(_find_cross_product·_pick_cheapest)은 레인 이름으로 갈라 가짜 값을 주고, 짝 구매는 가짜 에이전트가 받는다.
"""

import json

import httpx
import pytest
import respx

from samba_agent.agents import buyer as buyer_mod
from samba_agent.agents.base import AgentFailure
from samba_agent.agents.buyer import BuyerAgent
from samba_agent.agents.contracts import AgentResult, Assignment, OrderRef
from samba_agent.agents.cross import (
    alnum_key,
    color_groups,
    cross_beats,
    cross_option_ok,
    prefer_color,
    rank_quotes,
    size_tokens,
    style_base,
)
from samba_agent.agents.factory import build_agents
from samba_agent.agents.recorder import bought_order_url, wave_notes
from samba_agent.agents.registry import Registry
from samba_agent.bridge.client import BridgeClient
from samba_agent.failures import FailReason
from samba_agent.settings import DEFAULT_ROOT
from samba_agent.sources import Source, default_sources
from samba_agent.supervisor.approval import approval_request
from samba_agent.wave.client import WaveClient, WaveOrderDetail

URL = 'http://127.0.0.1:47811'
GS_URL = 'https://www.gsshop.com/prd/prd.gs?prdid=1132956305'
HD_URL = 'https://hi.thehyundai.com/product/40B1996397'
LO_URL = 'https://www.lotteon.com/p/product/LE1222441204'
SCRIPTS = DEFAULT_ROOT / 'site-scripts'


def page(text: str) -> httpx.Response:
    return httpx.Response(200, json={'ok': True, 'result': text, 'steps': []})


@pytest.fixture()
def reg() -> Registry:
    return Registry.load(DEFAULT_ROOT)


def gs_row(**kw: object) -> Source:
    row = default_sources().by_id('GSShop')
    assert row is not None
    return row.model_copy(update={'status': 'active', **kw})


def make(reg: Registry, name: str, cls: type[BuyerAgent] = BuyerAgent) -> BuyerAgent:
    spec = reg[name]
    ag = cls(
        spec, BridgeClient(URL, 'a' * 64, allowed=spec.tools, busy_wait_s=0.0), lambda p, m: None
    )  # type: ignore[arg-type,return-value]
    ag._dry_run = False
    ag.evidence = []
    ag._quote_errors = []
    return ag


class FakeSib(BuyerAgent):
    """짝 사이트 구매 — 받은 배정을 적고, 정해 둔 결과를 돌려준다."""

    bought: list[Assignment]
    outcome: str = 'ok'

    def __call__(self, assignment: Assignment) -> AgentResult:
        self.bought.append(assignment)
        src = assignment.order.source
        if self.outcome == 'ok':
            return AgentResult(status='ok', reason=f'{src} 구매', payload={'buy_source': src})
        return AgentResult(
            status='needs_human', reason=f'{src} 배송지 실패', fail_reason=FailReason.UNKNOWN
        )


def gs_order(**kw: object) -> Assignment:
    base: dict[str, object] = {
        'order_no': 'G1',
        'source': 'GSShop',
        'seller': '신세계몰',
        'sku': '남성 본딩 플리스 후드 집업 블랙 SPKWCNFT307MBLK',
        'option': '블랙(BLK) / 100',
        'product_url': GS_URL,
        'style_code': 'SPKWCNFT307MBLK_JS',
        'brand': '스파이더(백화점)',
    }
    base.update(kw)
    return Assignment(
        order=OrderRef(**base), allowed_tools=('run_script', 'progress'), rules='', dry_run=False
    )  # type: ignore[arg-type]


Setup = tuple[BuyerAgent, FakeSib, FakeSib, list[tuple[str, dict[str, object]]]]


def setup(
    reg: Registry,
    monkeypatch: pytest.MonkeyPatch,
    prices: dict[str, float | None],
    *,
    mode: str = 'buy',
    selected: dict[str, str] | None = None,
    find_fail: set[str] | None = None,
) -> Setup:
    """GS샵 구매 에이전트 + 더현대·롯데온 가짜 짝. prices: 레인 키(thehyundai/lotteon) → 견적 원가(None 이면 견적 실패)."""
    row = gs_row(cross_mode=mode)
    real = buyer_mod.source_of
    monkeypatch.setattr(
        buyer_mod, 'source_of', lambda name: row if name == 'buyer.gsshop' else real(name)
    )
    gs = make(reg, 'buyer.gsshop')
    hd = make(reg, 'buyer.thehyundai', FakeSib)
    lo = make(reg, 'buyer.lotteon', FakeSib)
    assert isinstance(hd, FakeSib) and isinstance(lo, FakeSib)
    hd.bought, lo.bought = [], []
    gs.sibling, gs.siblings = hd, [hd, lo]
    seen: list[tuple[str, dict[str, object]]] = []
    urls = {'thehyundai': HD_URL, 'lotteon': LO_URL}

    def lane_key(agent: BuyerAgent) -> str:
        return str(agent.bridge._lane or '').replace('-cross', '')

    def fake_find(self: BuyerAgent, a: Assignment, base: str) -> list[dict[str, object]] | str:
        k = lane_key(self)
        seen.append(('find', {'site': k, 'base': base, 'brand': a.order.brand}))
        if find_fail and k in find_fail:
            raise AgentFailure('fail', '검색 화면 안 열림', FailReason.UNKNOWN)
        return [{'product_url': urls[k], 'name': '같은 상품', 'model': alnum_key(base)}]

    def fake_pick(
        self: BuyerAgent, a: Assignment, accounts: list[str]
    ) -> tuple[str, dict[str, object]]:
        k = lane_key(self)
        seen.append(('pick', {'site': k, 'source': a.order.source, 'url': a.order.product_url}))
        cost = prices.get(k)
        if cost is None:
            raise AgentFailure('fail', '옵션 품절', FailReason.OUT_OF_STOCK)
        sel = (selected or {}).get(k, '블랙 / 100')
        return 'buy-1', {'cost': cost, 'selected': sel, 'product_name': '스파이더 플리스 집업'}

    monkeypatch.setattr(BuyerAgent, '_find_cross_product', fake_find)
    monkeypatch.setattr(BuyerAgent, '_pick_cheapest', fake_pick)
    monkeypatch.setattr(BuyerAgent, '_candidate_accounts', lambda self, a: ['buy-1'])
    monkeypatch.setattr(BuyerAgent, '_apply_payment_quotes', lambda self, a, acc, snap: None)
    respx.post(f'{URL}/tool/run_js').mock(return_value=page('ok'))
    respx.post(f'{URL}/tool/progress').mock(return_value=page('ok'))
    return gs, hd, lo, seen


def notes(agent: BuyerAgent) -> str:
    return '\n'.join(e.detail for e in agent.evidence)


# ---- 규칙(순수) -------------------------------------------------------------------------------


def test_수집_품번에서_판매처_꼬리를_떼고_한글_품번은_버린다() -> None:
    assert style_base('DUW26193_JL-AS-S') == 'DUW26193'
    assert style_base('IQ9431-007-BSE') == 'IQ9431-007'  # 숫자 마디(색 코드)는 남긴다
    assert style_base('YYYMW24146Z1-JSGS') == 'YYYMW24146Z1'
    assert style_base('KS0120_BS') == 'KS0120'
    assert style_base('넥리스라이트제로다운자켓-1JJ') == ''
    assert style_base('ABC12') == ''  # 6자 미만
    assert style_base('ABCDEFG') == ''  # 숫자 없음
    assert style_base(None) == ''
    assert alnum_key('IQ9431-007') == 'IQ9431007'


@pytest.mark.parametrize(
    ('want', 'got', 'name', 'ok'),
    [
        ('블랙(BLK) / 100', '블랙 / 100', None, True),
        ('블랙(BLK) / 100', 'BLACK/105', None, False),
        ('블랙(Z1) / 90(S)', '블랙/S', None, True),
        ('블랙(Z1) / 90(S)', '블랙/095(M)', None, False),
        ('[00006]블랙(105)/220cm', 'BLACK 220', None, True),
        (
            '[00006]블랙(105)/220cm',
            '블랙(105)/230',
            None,
            False,
        ),  # 색 코드 105 를 사이즈로 치지 않는다
        ('[00002]다크네이비(N9)/26CM', '네이비 / 260', None, False),  # 단위가 달라 애매 → 뺀다
        ('180(12C) / 007실버(SL)', '실버 180', None, True),
        ('블랙 / XL', '2XL', None, False),
        ('블랙(Z1) / 2XL', '블랙/XXL', None, True),
        ('블랙 / XL', 'XL', '패딩 블랙', True),  # 옵션에 색이 없으면 상품명 색
        ('블랙 / XL', 'XL', '패딩', False),  # 색을 못 읽으면 애매 → 뺀다
        ('네이비 / 100', '블랙 / 100', None, False),
        ('멀티 / 100', '100', None, False),  # 색·사이즈로 못 읽는 말
        ('XS', 'XS', None, True),
        ('블랙 / 100', '', None, False),
    ],
)
def test_교차_옵션_대조는_색_묶음과_사이즈_정확일치(
    want: str, got: str, name: str | None, ok: bool
) -> None:
    assert cross_option_ok(want, got, name)[0] is ok


def test_색_묶음과_사이즈_토큰() -> None:
    assert color_groups('다크네이비(N9)') == {'navy'}
    assert color_groups('BLK') == {'black'}
    assert size_tokens('095(M)') == ({'95'}, {'M'})


def test_주문_색과_같은_후보를_앞으로() -> None:
    cands: list[dict[str, object]] = [
        {'name': '다레플레어 백팩_Beige'},
        {'name': '다레플레어 백팩_Navy'},
        {'name': '다레플레어 백팩_Black'},
    ]
    assert prefer_color(cands, '블랙(Z1)')[0]['name'] == '다레플레어 백팩_Black'
    assert prefer_color(cands, 'FREE') == cands  # 주문에 색이 없으면 그대로
    assert [c['name'] for c in prefer_color(cands, '브라운(5E)')] == [c['name'] for c in cands]


def test_넘어가는_문턱은_500원_그리고_1퍼센트() -> None:
    assert cross_beats(100000, 99000, 500, 1.0)  # 1,000원·1%
    assert not cross_beats(100000, 99500, 500, 1.0)  # 500원이지만 0.5%
    assert cross_beats(30000, 29500, 500, 1.0)  # 500원·1.7%
    assert not cross_beats(30000, 29800, 500, 1.0)  # 200원
    assert not cross_beats(100000, 100000, 0, 0)  # 동률은 넘어가지 않는다
    assert cross_beats(float('inf'), 1, 500, 1.0)  # 이 사이트 견적 없음
    assert rank_quotes([('A', 95), ('B', 95), ('C', 90), ('D', 0)]) == [
        ('C', 90),
        ('A', 95),
        ('B', 95),
    ]


# ---- 소싱처 표·배선 ----------------------------------------------------------------------------


def test_GS샵_행은_더현대_롯데온_단방향_비교만_으로_시작한다() -> None:
    srcs = default_sources()
    gs = srcs.by_id('GSShop')
    assert gs is not None and gs.multi_cross
    assert gs.cross_partners == ['TheHyundai', 'LOTTEON', 'MUSINSA']  # 2026-11-19 무신사 추가
    assert gs.cross_mode == 'buy'  # 2026-11-16 사용자: 완전 자동
    assert (gs.cross_min_gap_won, gs.cross_min_gap_pct) == (500, 1.0)
    assert gs.order_detail_link('3483083498') == (
        'https://www.gsshop.com/ord/dlvcursta/popup/ordDtl.gs?ordNo=3483083498&ecOrdTypCd=S'
    )
    lo, hd = srcs.by_id('LOTTEON'), srcs.by_id('TheHyundai')
    assert lo is not None and lo.order_detail_link('2026111310703186') == (
        'https://www.lotteon.com/p/order/claim/orderDetail?odNo=2026111310703186'
    )
    assert (
        hd is not None
        and hd.order_detail_link('9') == 'https://hi.thehyundai.com/mypage/order/detail?ordNo=9'
    )
    # 단방향 — 더현대·롯데온 주문은 GS샵을 보지 않는다. 예전 한 곳 교차는 그대로(문자열)
    assert lo.cross_partners == [] and hd.cross_partners == []
    ssg = srcs.by_id('SSG')
    assert ssg is not None and ssg.cross_with == 'HMALL' and not ssg.multi_cross


def test_짝이_여럿이면_목록_순서로_잇고_sibling_은_첫_짝(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = reg.sources.by_id('GSShop')
    assert row is not None
    monkeypatch.setattr(row, 'status', 'active')
    agents = build_agents(
        reg, BridgeClient(URL, 'a' * 64, allowed=(), busy_wait_s=0.0), lambda p, m: None
    )  # type: ignore[arg-type,return-value]
    gs = agents['buyer.gsshop']
    assert isinstance(gs, BuyerAgent) and gs.siblings is not None
    assert [s.spec.name for s in gs.siblings] == [
        'buyer.thehyundai',
        'buyer.lotteon',
        'buyer.musinsa',
    ]
    assert gs.sibling is gs.siblings[0]
    # 무신사 ↔ 29CM · SSG ↔ H몰 회귀 없음
    assert agents['buyer.cm29'].sibling.spec.name == 'buyer.musinsa'  # type: ignore[attr-defined]
    assert agents['buyer.ssg'].sibling.spec.name == 'buyer.hmall'  # type: ignore[attr-defined]


def test_찾기_스크립트_2종은_계약과_제약을_지킨다() -> None:
    index = {x['name']: x for x in json.loads((SCRIPTS / 'index.json').read_text(encoding='utf-8'))}
    for name in ('thehyundai_find_product', 'lotteon_find_product', 'musinsa_find_product'):
        code = (SCRIPTS / f'{name}.js').read_text(encoding='utf-8')
        assert len(code) <= 8000
        assert not __import__('re').search(r'(?<![\w.])\d{7,}(?![\w])', code)
        assert '결제' not in ''.join(
            x for x in code.split('\n') if not x.startswith('//')
        )  # 결제 버튼을 안 건드린다
        meta = index[name]
        assert len(meta['description']) <= 240
        assert set(meta['params']) >= {'query', 'keys', 'brand'}
    mu = (SCRIPTS / 'musinsa_find_product.js').read_text(encoding='utf-8')
    # 무신사는 상품명에 품번이 없다 — goods-detail styleNo 로 대조, 품절·앱/오프라인 전용·래플은 뺀다
    assert 'styleNo' in mu and all(
        k in mu for k in ('isOutOfStock', 'isAppGoods', 'isOfflineGoods', 'isRaffle')
    )
    assert 'source_url' in mu  # 29CM → 무신사 예전 모드 유지
    assert 'cpCode=le' in (SCRIPTS / 'lotteon_find_product.js').read_text(
        encoding='utf-8'
    )  # 롯데백화점만


# ---- 교차 견적·구매 ----------------------------------------------------------------------------


@respx.mock
def test_3곳_중_가장_싼_롯데온에서_산다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, lo, seen = setup(reg, monkeypatch, {'thehyundai': 95000, 'lotteon': 93000})
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000, 'selected': '블랙(BLK)/100'})
    assert out is not None and out.status == 'ok' and out.payload['buy_source'] == 'LOTTEON'
    assert out.payload['cross_note'] == '실제 구매처: 롯데온 (GS샵 대비 −7,000원)'
    assert hd.bought == [] and lo.bought[0].order.source == 'LOTTEON'
    assert lo.bought[0].order.product_url == LO_URL and lo.bought[0].order.account == 'buy-1'
    assert lo.bought[0].options.get('no_cross')
    # 판매처 꼬리 뗀 품번·브랜드로 찾고, 찾기·견적은 각 사이트 레인에서
    finds = [d for k, d in seen if k == 'find']
    assert [d['site'] for d in finds] == ['thehyundai', 'lotteon']
    assert finds[0]['base'] == 'SPKWCNFT307MBLK' and finds[0]['brand'] == '스파이더(백화점)'
    text = notes(gs)
    assert (
        'GSShop 100,000원' in text and 'TheHyundai 95,000원' in text and 'LOTTEON 93,000원' in text
    )


@respx.mock
def test_문턱을_못_넘으면_GS샵에서_산다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 99500, 'lotteon': 99600})
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is None and hd.bought == [] and lo.bought == []
    assert '문턱' in notes(gs)
    # 진 견적은 싼 순서로 대체 구매 후보에 남는다
    assert [source for source in (q[1].order.source for q in gs._cross_alts)] == [
        'TheHyundai',
        'LOTTEON',
    ]


@respx.mock
def test_한_곳_찾기_실패면_그곳만_빼고_비교한다(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    gs, hd, _lo, _ = setup(
        reg, monkeypatch, {'thehyundai': 80000, 'lotteon': 90000}, find_fail={'thehyundai'}
    )
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is not None and out.payload['buy_source'] == 'LOTTEON'
    assert hd.bought == []
    assert 'TheHyundai 제외(찾기 실패' in notes(gs)


@respx.mock
def test_견적_실패도_그곳만_뺀다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, _hd, _lo, _ = setup(reg, monkeypatch, {'thehyundai': None, 'lotteon': 90000})
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is not None and out.payload['buy_source'] == 'LOTTEON'
    assert 'TheHyundai 제외(견적 실패' in notes(gs)


@respx.mock
def test_동률이면_짝_목록_앞인_더현대(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, _hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 95000, 'lotteon': 95000})
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is not None and out.payload['buy_source'] == 'TheHyundai' and lo.bought == []


@respx.mock
def test_GS샵과_동률이면_GS샵(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 100000, 'lotteon': 100000})
    assert gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000}) is None
    assert hd.bought == [] and lo.bought == []


@respx.mock
def test_비교만_모드는_3곳_가격만_남기고_GS샵으로_산다(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    gs, hd, lo, _ = setup(
        reg, monkeypatch, {'thehyundai': 90000, 'lotteon': 85000}, mode='compare_only'
    )
    assert gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000}) is None
    assert hd.bought == [] and lo.bought == [] and getattr(gs, '_cross_alts', []) == []
    text = notes(gs)
    assert (
        'GSShop 100,000원' in text and 'TheHyundai 90,000원' in text and 'LOTTEON 85,000원' in text
    )
    assert 'LOTTEON 최저 (−15,000원)' in text and 'compare_only' in text


@respx.mock
def test_1순위가_실패하면_다음_순위로_산다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 90000, 'lotteon': 92000})
    hd.outcome = 'fail'
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is not None and out.status == 'ok' and out.payload['buy_source'] == 'LOTTEON'
    assert len(hd.bought) == 1 and len(lo.bought) == 1
    assert '다음 순위' in notes(gs)


@respx.mock
def test_더_싼_곳이_다_실패하면_GS샵으로_돌아온다(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 90000, 'lotteon': 92000})
    hd.outcome = lo.outcome = 'fail'
    assert gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000}) is None
    assert gs._cross_alts == []


@respx.mock
def test_GS샵이_이겼는데_배송지에서_막히면_싼_순서로_대체_구매(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 99000, 'lotteon': 98000})
    lo.outcome = 'fail'
    monkeypatch.setattr(BuyerAgent, '_login_as', lambda self, account: None)
    monkeypatch.setattr(
        BuyerAgent,
        '_snapshot',
        lambda self, a, account: {'cost': 97000, 'selected': '블랙(BLK)/100'},
    )

    def buy_here(
        self: BuyerAgent, a: Assignment, accounts: list[str], account: str, snap: dict[str, object]
    ) -> AgentResult:
        raise AgentFailure('needs_human', '배송지 입력 검증에 실패했다', FailReason.UNKNOWN)

    monkeypatch.setattr(BuyerAgent, '_buy_here', buy_here)
    out = gs(gs_order())
    # 롯데온(98,000)이 먼저 — 실패 → 더현대(99,000)
    assert len(lo.bought) == 1 and len(hd.bought) == 1
    assert out.status == 'ok' and out.payload['buy_source'] == 'TheHyundai'
    assert 'GS샵 진행 실패로 대체' in str(out.payload['cross_note'])


@respx.mock
def test_GS샵_중복구매_흔적은_대체하지_않는다(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    gs, hd, lo, _ = setup(reg, monkeypatch, {'thehyundai': 99000, 'lotteon': 98000})
    monkeypatch.setattr(BuyerAgent, '_login_as', lambda self, account: None)
    monkeypatch.setattr(BuyerAgent, '_snapshot', lambda self, a, account: {'cost': 97000})

    def buy_here(
        self: BuyerAgent, a: Assignment, accounts: list[str], account: str, snap: dict[str, object]
    ) -> AgentResult:
        raise AgentFailure('fail', '이미 구매한 흔적이 있다', FailReason.DUPLICATE)

    monkeypatch.setattr(BuyerAgent, '_buy_here', buy_here)
    out = gs(gs_order())
    assert out.status == 'fail' and hd.bought == [] and lo.bought == []


@respx.mock
def test_품번이_없으면_교차하지_않는다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, lo, seen = setup(reg, monkeypatch, {'thehyundai': 1000, 'lotteon': 1000})
    for style in (None, '넥리스라이트제로다운자켓-1JJ'):
        assert gs._cross_compare(gs_order(style_code=style), 'buy-1', {'cost': 100000}) is None
    assert seen == [] and hd.bought == [] and lo.bought == []
    assert '품번 없음' in notes(gs)


@respx.mock
def test_옵션이_애매한_사이트는_뺀다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, hd, _lo, _ = setup(
        reg,
        monkeypatch,
        {'thehyundai': 80000, 'lotteon': 90000},
        selected={'thehyundai': '블랙 / 105'},  # 사이즈가 다르다
    )
    out = gs._cross_compare(gs_order(), 'buy-1', {'cost': 100000})
    assert out is not None and out.payload['buy_source'] == 'LOTTEON' and hd.bought == []
    assert 'TheHyundai 제외(옵션 애매' in notes(gs)


@respx.mock
def test_GS샵_견적이_없으면_짝_최저로_산다(reg: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    gs, _hd, _lo, _ = setup(reg, monkeypatch, {'thehyundai': 95000, 'lotteon': 96000})
    out = gs._cross_compare(gs_order(), None, None)
    assert out is not None and out.payload['buy_source'] == 'TheHyundai'
    assert out.payload['cross_note'] == '실제 구매처: 더현대닷컴'


# ---- 찾기 결과 재검사 ------------------------------------------------------------------------


@respx.mock
def test_찾기_결과의_품번이_다르거나_다른_사이트_주소면_버린다(
    reg: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    hd_row = default_sources().by_id('TheHyundai')
    hd = make(reg, 'buyer.thehyundai')
    calls: list[dict[str, object]] = []
    out_json = {
        'found': True,
        'product_url': HD_URL,
        'name': 'x',
        'model': 'IQ9431007',
        'candidates': [
            {'product_url': HD_URL, 'name': 'a', 'model': 'IQ9431007'},
            {
                'product_url': 'https://www.lotteon.com/p/product/X',
                'name': 'b',
                'model': 'IQ9431007',
            },
            {'product_url': HD_URL + '2', 'name': 'c', 'model': 'IQ9431100'},
        ],
    }

    def on_run(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content)['args'])
        return page(json.dumps(out_json))

    respx.post(f'{URL}/tool/run_script').mock(side_effect=on_run)
    respx.post(f'{URL}/tool/progress').mock(return_value=page('ok'))
    assert hd_row is not None
    got = hd._find_cross_product(gs_order(option='블랙 / 220', brand='나이키키즈'), 'IQ9431-007')
    assert isinstance(got, list) and [c['name'] for c in got] == ['a']
    sent = json.loads(str(calls[0]['args']))
    assert (
        sent['query'] == 'IQ9431-007'
        and sent['keys'] == ['IQ9431007']
        and sent['brand'] == '나이키키즈'
    )


# ---- 기록·승인 ------------------------------------------------------------------------------


def _a(handoff: dict[str, object], source: str = 'GSShop') -> Assignment:
    order = OrderRef(order_no='G1', source=source, seller='신세계몰', sku='x')
    return Assignment(order=order, allowed_tools=(), rules='', handoff=handoff)


def test_기록은_실제_구매처_주문상세_주소를_항상_만든다() -> None:
    assert bought_order_url(_a({'buy_source': 'LOTTEON'}), '2026111310703186') == (
        'https://www.lotteon.com/p/order/claim/orderDetail?odNo=2026111310703186'
    )
    assert bought_order_url(_a({}), '3483083498') == (
        'https://www.gsshop.com/ord/dlvcursta/popup/ordDtl.gs?ordNo=3483083498&ecOrdTypCd=S'
    )
    assert bought_order_url(_a({}, source='MUSINSA'), '1') is None  # 틀 없는 소싱처는 보내지 않는다


def test_삼바_메모에_실제_구매처_한_줄() -> None:
    a = _a({'buy_source': 'LOTTEON', 'cross_note': '실제 구매처: 롯데온 (GS샵 대비 −7,000원)'})
    line = wave_notes(a, {'account': 'buy-1', 'real_price': 93000})
    assert line.endswith(' · 실제 구매처: 롯데온 (GS샵 대비 −7,000원)')
    assert '실제 구매처' not in wave_notes(_a({}), {'account': 'buy-1'})


@respx.mock
def test_record_sourcing_은_주문상세_주소를_bought_order_url_로_보낸다() -> None:
    api = 'https://wave.test/api/v1/internal/harness'
    order = {'id': 'o1', 'order_number': 'G1', 'status': 'wait_ship'}
    route = respx.put(f'{api}/orders/G1/sourcing').mock(
        return_value=httpx.Response(200, json={'ok': True, 'order': order})
    )
    client = WaveClient('https://wave.test', 'test-token-not-a-real-secret', 't1')
    client.record_sourcing(
        'G1', sourcing_order_number='1', cost=1, bought_order_url='https://x.test/1'
    )
    assert json.loads(route.calls.last.request.content)['bought_order_url'] == 'https://x.test/1'
    client.record_sourcing('G1', sourcing_order_number='1', cost=1, bought_order_url='ord_no:1')
    assert 'bought_order_url' not in json.loads(route.calls.last.request.content)


def test_주문_상세의_품번_브랜드가_OrderRef_로_간다() -> None:
    detail = WaveOrderDetail.model_validate(
        {
            'order_number': 'G1',
            'source_site': 'GSShop',
            'style_code': ' DUW26193_JL ',
            'brand': '아이더',
        }
    )
    ref = detail.to_order_ref()
    assert ref.style_code == 'DUW26193_JL' and ref.brand == '아이더'


def test_교차_구매_승인카드는_실제_구매처를_보이고_자동승인_소싱처를_가른다() -> None:
    order = OrderRef(order_no='G1', source='GSShop', seller='신세계몰', sku='x')
    buyer = AgentResult(
        status='ok',
        reason='옵션 일치',
        payload={
            'buy_source': 'LOTTEON',
            'cost': 93000,
            'cross_note': '실제 구매처: 롯데온 (GS샵 대비 −7,000원)',
        },
    )
    req = approval_request(
        'pay', {'order': order, 'results': {'buyer.gsshop': buyer}, 'dry_run': False}
    )  # type: ignore[typeddict-item]
    assert '실제 구매처: 롯데온 (GS샵 대비 −7,000원)' in req.summary
    assert req.source == 'GSShop>LOTTEON'  # SAMBA_AUTO_APPROVE=GSShop 만으로는 자동 승인되지 않는다
    same = AgentResult(status='ok', reason='r', payload={'buy_source': 'GSShop', 'cost': 1})
    req2 = approval_request(
        'pay', {'order': order, 'results': {'buyer.gsshop': same}, 'dry_run': False}
    )  # type: ignore[typeddict-item]
    assert req2.source == 'GSShop'


def test_롯데온_교차견적은_폰승인_할인이_최대여도_로봇_수단_가격으로_비교한다() -> None:
    """실기 2026-11-17 202611167EC649: 롯데온 최저가가 카카오페이(폰 승인) 68,440원이라 '폰 결제 대기'로 견적 실패 →
    GS샵 86,400원에 샀다. 교차 견적·구매는 사장님 폰을 기다리지 않고 로봇 결제 가능 수단(네이버페이) 가격으로 비교한다.
    롯데온 직접 주문은 그대로 폰 결제 대기다."""
    from samba_agent.agents import buyer as buyer_mod
    from samba_agent.agents.base import AgentFailure
    from samba_agent.agents.contracts import FailReason

    agent = buyer_mod.BuyerAgent.__new__(buyer_mod.BuyerAgent)
    agent.evidence = []
    agent.spec = type('S', (), {'name': 'buyer.lotteon'})()
    agent.step = lambda *_: None
    agent.note = lambda *_: None
    agent._payable_providers = lambda _account: {'site', 'naver'}
    agent.json_tool = lambda *_, **__: {
        'quotes': [
            {'method': '카카오페이', 'card': '롯데카드', 'cost': 68440, 'paid': 68440},
            {'method': '네이버페이', 'card': None, 'cost': 76040, 'paid': 76040},
        ],
        'base_cost': 76040,
    }
    methods = ['카카오페이', '네이버페이']

    direct = type('A', (), {'options': {}})()
    with pytest.raises(AgentFailure) as e:
        agent._apply_payment_quotes(direct, 'buy-1', {'cost': 76040, 'methods': methods})
    assert e.value.fail_reason is FailReason.PAY_RULE_STOP

    cross = type('A', (), {'options': {'no_cross': True}})()
    snap: dict[str, object] = {'cost': 76040, 'methods': methods}
    agent._apply_payment_quotes(cross, 'buy-1', snap)
    assert snap['pay_method'] == '네이버페이' and snap['cost'] == 76040.0
