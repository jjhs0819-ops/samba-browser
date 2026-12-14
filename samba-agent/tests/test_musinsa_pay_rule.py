# 무신사 결제 규칙(2026-10-22) — 현대카드 청구할인 1순위 · 최대 즉시할인 타일(BC·페이코 제외, 결제앱이면 정지) · 머니(부족하면 사람) · 탭 소실 재구성
import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from samba_agent.agents.buyer import (
    billing_factor,
    candidate_tiles,
    clean_pay_card,
    excluded_tile,
    hyundai_choice,
    phone_pay_tile,
)
from samba_agent.agents.contracts import AgentResult, OrderRef
from samba_agent.agents.payer import order_tab_gone
from samba_agent.agents.recorder import wave_notes
from samba_agent.agents.registry import Registry
from samba_agent.failures import FailReason
from samba_agent.settings import DEFAULT_ROOT
from samba_agent.sources import default_sources
from samba_agent.supervisor.graph import build_supervisor

# 실기 2026-10-12 후드집업 주문서에서 읽은 값
INFO = {
    'ok': True,
    'base_cost': 76300,
    'money': {'cost': 76300, 'balance': 197625, 'reward': 0, 'points_used': 0},
    'pay': {
        'active_card': '무신사 현대카드 (3104)',
        'cost': 76300,
        'reward': 0,
        'points_used': 0,
        'hyundai': {'discount': 3815, 'remain': 23344, 'billed': 72485},
    },
    'tiles': [
        {'name': '무신사페이 × 농협카드', 'amount': 3000},
        {'name': '페이코', 'amount': 2000},
        {'name': '카카오페이 × BC카드', 'amount': 6000},
        {'name': '토스페이 × 삼성카드', 'amount': 5000},
        {'name': '무신사페이 × 하나카드', 'amount': 4000},
        {'name': 'KB Pay', 'amount': 4000},
    ],
}


def test_현대카드_한도가_남으면_청구예상으로_고른다():
    c = hyundai_choice(INFO)
    assert c is not None
    assert c['card'] == '무신사 현대카드'
    assert c['paid'] == 76300
    assert c['paid'] - c['billed_discount'] == 72485  # 사용자: 청구 예상 72,485 로 기록
    assert '23,344' in c['why']


def test_현대카드_한도가_끝나면_고르지_않는다():
    info = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    assert hyundai_choice(info) is None


def test_기본카드가_현대가_아니면_청구할인을_믿지_않는다():
    info = {**INFO, 'pay': {**INFO['pay'], 'active_card': 'NH카드 (275*)'}}
    assert hyundai_choice(info) is None


def test_화면_청구예상이_다르면_화면값을_쓴다():
    info = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 3815, 'remain': 1, 'billed': 73000}}}
    c = hyundai_choice(info)
    assert c is not None and c['paid'] - c['billed_discount'] == 73000


def test_BC_페이코_타일_판별():
    assert excluded_tile('무신사페이 × BC카드')
    assert excluded_tile('카카오페이 × 비씨카드')
    assert excluded_tile('페이코') and excluded_tile('PAYCO')
    assert not excluded_tile('무신사페이 × 농협카드')


def test_결제앱_타일_판별():
    assert phone_pay_tile('토스페이 × 삼성카드') and phone_pay_tile('카카오페이') and phone_pay_tile('KB Pay')
    assert phone_pay_tile('네이버페이') and phone_pay_tile('삼성페이') and phone_pay_tile('Apple Pay')
    assert not phone_pay_tile('무신사페이 × 하나카드')
    # 무신사페이 안의 카드사 이름(삼성·현대·KB국민)은 결제앱이 아니다 — 무신사페이로 결제한다
    assert not phone_pay_tile('무신사페이 × 삼성카드') and not phone_pay_tile('무신사페이 × KB국민카드')


def test_카드_글자_정리():
    assert clean_pay_card('NH카드 (275*) 할인 적용 중') == 'NH카드'
    assert clean_pay_card('무신사 현대카드 (3104)') == '무신사 현대카드'


def test_무신사_현대카드에는_일반_현대_계수를_곱하지_않는다():
    assert billing_factor('무신사 현대카드') == 1.0
    assert billing_factor('현대카드') == 0.973


def test_탭_없음_판별():
    assert order_tab_gone('not found: no tab or popup with id 6a7f')
    assert not order_tab_gone('ok: now working in tab 960553ed')


def test_무신사는_결제_규칙이_켜져_있다():
    assert default_sources().by_id('MUSINSA').pay_rule


def test_기록_메모에_카드와_청구할인이_보인다():
    from samba_agent.agents.contracts import Assignment

    a = Assignment.model_construct(
        handoff={'card': '무신사페이', 'pay_card_name': 'NH카드', 'paid': 73300},
        options={},
    )
    note = wave_notes(a, {'account': 'buy-1', 'real_price': 73300})
    assert '무신사페이/NH카드' in note
    b = Assignment.model_construct(
        handoff={'card': '무신사페이', 'pay_card_name': '무신사 현대카드', 'paid': 76300, 'billed_discount': 3815},
        options={},
    )
    assert '청구할인 3,815원' in wave_notes(b, {'account': 'buy-1', 'real_price': 72485})


# ── 탭 소실 → 구매 재구성 → 승인 원가 안이면 결제 ──

ORDER = OrderRef(order_no='A1', source='무신사', seller='신세계몰', sku='S1', qty=1)
CFG = {'configurable': {'thread_id': 'job:1'}}


@pytest.fixture()
def reg() -> Registry:
    return Registry.load(DEFAULT_ROOT)


def _agents(log: list[str], costs: list[float], pay_results: list[AgentResult]):
    def buyer(_a):
        cost = costs.pop(0)
        log.append(f'buy:{cost:.0f}')
        return AgentResult(status='ok', reason='ok', payload={'account': 'buy-1', 'card': '무신사페이', 'cost': cost, 'margin_pct': 9.0})

    def payer(_a):
        r = pay_results.pop(0)
        log.append(f'pay:{r.status}')
        return r

    def ok(name):
        def fn(_a):
            log.append(name)
            return AgentResult(status='ok', reason='ok', payload={})

        return fn

    return {'buyer.musinsa': buyer, 'payer': payer, 'recorder': ok('record'), 'verifier': ok('verify')}


GONE = AgentResult(status='needs_human', reason='탭 닫힘', fail_reason=FailReason.ORDER_FORM_GONE)
PAID = AgentResult(status='ok', reason='결제 완료', payload={'paid': True})


def _run(reg, log, costs, pays):
    g = build_supervisor(reg, _agents(log, costs, pays), checkpointer=MemorySaver(), gate=True)
    g.invoke({'order': ORDER, 'options': {}, 'job_id': 1, 'dry_run': True}, CFG)
    return g.invoke(Command(resume={'approved': True, 'by': 'U1'}), CFG)


def test_탭이_닫히면_다시_만들어_같은_원가면_결제한다(reg):
    log: list[str] = []
    out = _run(reg, log, [74240, 74240], [GONE, PAID])
    assert log == ['buy:74240', 'pay:needs_human', 'buy:74240', 'pay:ok', 'record', 'verify']
    assert out['outcome'] == 'done'


def test_다시_만든_원가가_더_싸도_결제한다(reg):
    log: list[str] = []
    out = _run(reg, log, [74240, 72485], [GONE, PAID])
    assert out['outcome'] == 'done'


def test_다시_만든_원가가_비싸면_결제하지_않는다(reg):
    log: list[str] = []
    out = _run(reg, log, [72485, 76300], [GONE])
    assert log == ['buy:72485', 'pay:needs_human', 'buy:76300']
    assert out['outcome'] == 'needs_human'
    assert out['fail_reason'] is FailReason.COST_CHANGED


def test_두_번째_탭_소실은_사람에게(reg):
    log: list[str] = []
    out = _run(reg, log, [74240, 74240], [GONE, GONE])
    assert log == ['buy:74240', 'pay:needs_human', 'buy:74240', 'pay:needs_human']
    assert out['outcome'] == 'needs_human'


# ── 구매 단계: 주문서 견적 → 규칙 선택(respx 로 브릿지 목) ──
import json as _json

import httpx
import respx

from samba_agent.agents.base import AgentFailure
from samba_agent.agents.buyer import BuyerAgent
from samba_agent.agents.contracts import Assignment
from samba_agent.bridge.client import BridgeClient

URL = 'http://127.0.0.1:47811'


def _page(text: str) -> httpx.Response:
    return httpx.Response(200, json={'ok': True, 'result': text, 'steps': []})


@pytest.fixture()
def musinsa(monkeypatch) -> BuyerAgent:
    spec = Registry.load(DEFAULT_ROOT)['buyer.musinsa']
    agent = BuyerAgent(spec, BridgeClient(URL, 'a' * 64, allowed=spec.tools, busy_wait_s=0.0), lambda p, m: None)  # type: ignore[arg-type,return-value]
    agent._dry_run = False
    agent.evidence = []
    agent._quote_errors = []
    monkeypatch.setattr(BuyerAgent, '_payable_providers', lambda self, acc: {'site', 'musinsapay'})
    monkeypatch.setattr(BuyerAgent, '_allowed_providers', lambda self, acc=None: {'site', 'musinsapay'})
    return agent


def _mock(
    read: dict[str, object], tiles: dict[str, dict[str, object]], calls: list, swipe: dict[str, object] | None = None
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = _json.loads(request.content)['args']
        name, args = body['name'], _json.loads(body.get('args') or '{}')
        calls.append((name, args))
        if name == 'musinsa_pay_rule' and args.get('mode') == 'read':
            return _page(_json.dumps(read, ensure_ascii=False))
        if name == 'musinsa_pay_rule' and args.get('mode') == 'tile':
            return _page(_json.dumps(tiles.get(args['tile'], {'ok': True, 'usable': False}), ensure_ascii=False))
        if name == 'musinsa_pay_rule' and args.get('mode') == 'swipe':
            # 기본: 넥슨 카드가 카드 줄에 없어 못 옮김
            return _page(_json.dumps(swipe or {'ok': False, 'note': 'card not reached'}, ensure_ascii=False))
        raise AssertionError(f'예상치 못한 run_script: {name} {args}')

    respx.post(f'{URL}/tool/run_script').mock(side_effect=handler)
    respx.post(f'{URL}/tool/progress').mock(return_value=_page('ok'))
    respx.post(f'{URL}/tool/switch_tab').mock(return_value=_page('ok'))


def _a() -> Assignment:
    order = OrderRef(order_no='O1', source='MUSINSA', seller='신세계몰', sku='후드 집업', option='S')
    return Assignment(order=order, allowed_tools=('run_script', 'progress', 'switch_tab'), rules='', dry_run=False)


def _snap() -> dict[str, object]:
    return {'cost': 76300, 'points_used': 0, 'order_tab': 'T1', 'methods': ['무신사머니', '무신사페이', '토스페이', '카카오페이', '페이코']}


@respx.mock
def test_현대_한도가_남으면_타일을_누르지_않는다(musinsa) -> None:
    calls: list = []
    _mock(INFO, {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_method'], snap['pay_card_name'], snap['cost'], snap['billed_discount']) == ('무신사페이', '무신사 현대카드', 72485, 3815)
    assert snap.get('pay_tile') is None
    assert [args['tile'] for _n, args in calls if args.get('mode') == 'tile'] == []


def _tile(usable: bool, method: str = '무신사페이', card: str = 'NH카드 (275*)', cost: int = 73300) -> dict:
    return {'ok': True, 'usable': usable, 'method': method, 'card': card, 'cost': cost, 'reward': 0, 'applied': usable}


@respx.mock
def test_현대_없으면_가장_큰_타일부터_눌러_적용된_첫_타일(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [
        {'name': '무신사페이 × 하나카드', 'amount': 4000},
        {'name': '무신사페이 × BC카드', 'amount': 4000},
        {'name': '무신사페이 × 농협카드', 'amount': 3000},
    ]}
    _mock(read, {'무신사페이 × 하나카드': _tile(False), '무신사페이 × 농협카드': _tile(True)}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_card_name'], snap['pay_tile'], snap['cost'], snap['pay_amount']) == ('NH카드', '무신사페이 × 농협카드', 73300, 73300)
    assert [args['tile'] for _n, args in calls if args.get('mode') == 'tile'] == ['무신사페이 × 하나카드', '무신사페이 × 농협카드']


@respx.mock
def test_BC_페이코_타일은_후보에서_뺀다(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [{'name': '무신사페이 × BC카드', 'amount': 5000}, {'name': '페이코', 'amount': 9000}]}
    _mock(read, {'무신사페이 × BC카드': _tile(True, card='BC카드'), '페이코': _tile(True, method='페이코')}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['pay_method'] == '무신사머니'
    assert [args['tile'] for _n, args in calls if args.get('mode') == 'tile'] == []


@respx.mock
def test_최대_타일이_결제앱이고_적용되면_pay_rule_stop(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    _mock(read, {'토스페이 × 삼성카드': _tile(True, method='토스페이', card='삼성카드', cost=71300)}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.PAY_RULE_STOP
    assert '토스페이 × 삼성카드' in e.value.reason and '5,000' in e.value.reason


@respx.mock
def test_결제앱_타일이_회색이면_다음_카드_타일(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [{'name': 'KB Pay', 'amount': 20000}, {'name': '무신사페이 × 농협카드', 'amount': 3000}]}
    _mock(read, {'KB Pay': _tile(False, method='KB Pay'), '무신사페이 × 농협카드': _tile(True)}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['pay_tile'] == '무신사페이 × 농협카드'


@respx.mock
def test_타일_전부_미적용이고_머니_충분이면_무신사머니(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    _mock(read, {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_method'], snap['pay_card'], snap['cost']) == ('무신사머니', None, 76300)
    assert not snap.get('pay_card_name') and not snap.get('pay_tile')


@respx.mock
def test_타일_전부_미적용이고_머니_부족이면_money_insufficient(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'money': {**INFO['money'], 'balance': 50000}}
    _mock(read, {}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.MONEY_INSUFFICIENT
    assert '50,000' in e.value.reason and '76,300' in e.value.reason


@respx.mock
def test_force_money_면_현대_타일_모두_건너뛰고_머니(musinsa) -> None:
    calls: list = []
    _mock(INFO, {'무신사페이 × 하나카드': _tile(True, card='하나카드')}, calls)
    snap = _snap()
    a = _a()
    a = a.model_copy(update={'options': {'force_money': '1'}})
    musinsa._apply_payment_quotes(a, 'buy-1', snap)
    assert snap['pay_method'] == '무신사머니'
    assert [args['tile'] for _n, args in calls if args.get('mode') == 'tile'] == []


@respx.mock
def test_오늘_종료_표시된_타일은_건너뛴다(musinsa, tmp_path, monkeypatch) -> None:
    from samba_agent.agents import payer as pm

    monkeypatch.setenv('SAMBA_STATE_DIR', str(tmp_path))
    pm.mark_promo_ended('무신사페이 × 하나카드')
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [{'name': '무신사페이 × 하나카드', 'amount': 4000}, {'name': '무신사페이 × 농협카드', 'amount': 3000}]}
    _mock(read, {'무신사페이 × 하나카드': _tile(True, card='하나카드'), '무신사페이 × 농협카드': _tile(True)}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['pay_tile'] == '무신사페이 × 농협카드'
    assert [args['tile'] for _n, args in calls if args.get('mode') == 'tile'] == ['무신사페이 × 농협카드']


def test_프로모션_표시는_타일별_당일만(tmp_path, monkeypatch):
    from samba_agent.agents import payer as pm

    monkeypatch.setenv('SAMBA_STATE_DIR', str(tmp_path))
    assert not pm.promo_ended_today('무신사페이 × 농협카드')
    pm.mark_promo_ended('무신사페이 × 농협카드')
    pm.mark_promo_ended('무신사페이 × 하나카드')
    assert pm.promo_ended_today('무신사페이 × 농협카드') and pm.promo_ended_today('무신사페이 × 하나카드')
    assert not pm.promo_ended_today('KB Pay')
    monkeypatch.setattr(pm, '_today_kst', lambda: '2099-01-01')
    assert not pm.promo_ended_today('무신사페이 × 농협카드')


def test_머니_잔액이_모자라면_머니로_고르지_않는다():
    from samba_agent.agents.buyer import money_choice

    assert money_choice({'money': {'cost': 76300, 'balance': 197625, 'reward': 0}})['method'] == '무신사머니'
    assert money_choice({'money': {'cost': 76300, 'balance': 50000, 'reward': 0}}) is None


def test_결제_전부터_있던_주문완료_탭은_이미_결제로_보지_않는다():
    import json as j

    from samba_agent.agents.payer import drop_tabs, looks_already_paid

    tabs = j.dumps([{'id': 'old', 'url': 'https://www.musinsa.com/order/order-complete/123'}, {'id': 'of', 'url': 'https://www.musinsa.com/order/order-form'}])
    assert looks_already_paid(tabs, '', 'musinsa.com')
    assert not looks_already_paid(drop_tabs(tabs, {'old'}), '', 'musinsa.com')


def test_검증도_청구할인_원가로_계산한다():
    from samba_agent.agents.source_detail import billed_cost

    detail = {'paid': 76300, 'reward': 0, 'points_used': 0, 'card': '현대카드'}
    assert billed_cost(detail, {'billed_discount': 3815}) == 72485
    assert billed_cost(detail, {}) == 74240  # 청구할인 없으면 예전 계산(현대 ×0.973)


@respx.mock
def test_구매_현대카드_원가는_적립_예정을_빼지_않은_청구예상(musinsa) -> None:
    # 실기 2026-10-12 반스 보트슈즈: 결제 63,200 · 청구할인 3,160 · 구매 적립 2,520 → 원가 60,040(적립 빼면 57,520 로 틀림)
    calls: list = []
    read = {**INFO, 'base_cost': 63200, 'pay': {**INFO['pay'], 'cost': 63200, 'reward': 2520, 'hyundai': {'discount': 3160, 'remain': 20184, 'billed': 60040}}}
    _mock(read, {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['cost'] == 60040


def test_지난_작업의_승인은_새_작업에_쓰지_않는다():
    from samba_agent.gateway.wave_approval import approval_older_than_job
    from samba_agent.queue.db import Job

    job = Job(id=1, order_no='O1', requester='intake', options={}, state='needs_human', assignee_agent=None, step='승인 대기: pay', thread_ts=None, harness_version=None, attempts=0, error=None, created_at='2026-10-12T14:10:00+00:00', updated_at='2026-10-12T14:11:00+00:00')
    assert approval_older_than_job({'state': 'approved', 'requested_at': '2026-10-12T13:50:00+00:00'}, job)
    assert not approval_older_than_job({'state': 'pending', 'requested_at': '2026-10-12T14:11:01+00:00'}, job)
    assert not approval_older_than_job({'state': 'approved'}, job)  # 시각 모르면 예전처럼


def test_원가가_오르면_새_원가로_다시_준비한다(reg):
    log: list[str] = []
    out = _run(reg, log, [72485, 76300], [GONE])
    assert out['fail_reason'] is FailReason.COST_CHANGED


def test_결제_전부터_떠_있던_완료화면_주소는_주문번호에서_뺀다():
    import json as j

    from samba_agent.agents.payer import _source_order_no, drop_urls

    old = 'https://www.musinsa.com/order/result/202610130012000002'
    tabs = j.dumps([{'id': 'a', 'url': old}])
    assert _source_order_no('', tabs) == '202610130012000002'
    assert _source_order_no('', drop_urls(tabs, {old})) is None


def test_결제창_즉시할인_종료_안내를_알아본다():
    from samba_agent.agents import payer as pm

    page = '즉시할인 프로모션이 종료됐어요. 프로모션 예산이 조기 소진되어 즉시할인이 적용되지 않습니다. 할인 없이 결제하시겠어요? 취소 결제하기'
    assert pm.promo_ended(page)
    assert not pm.promo_ended('무신사페이 결제 73,300원 결제하기')


@respx.mock
def test_무신사페이_삼성카드_타일은_카드로_결제한다(musinsa) -> None:
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [{'name': '무신사페이 × 삼성카드', 'amount': 5000}]}
    _mock(read, {'무신사페이 × 삼성카드': _tile(True, card='삼성카드 (1234)')}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_card_name'], snap['pay_tile']) == ('삼성카드', '무신사페이 × 삼성카드')


@respx.mock
def test_적용됐는데_무신사페이가_아닌_수단이면_사람에게(musinsa) -> None:
    # 이름으로 못 알아본 결제앱 — 눌렀더니 수단이 무신사페이가 아니면 로봇이 못 내는 결제다
    calls: list = []
    read = {**INFO, 'pay': {**INFO['pay'], 'hyundai': {'discount': 0, 'remain': 0, 'billed': None}}}
    read = {**read, 'tiles': [{'name': '신한SOL페이', 'amount': 7000}]}
    _mock(read, {'신한SOL페이': _tile(True, method='신한SOL페이', card='')}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.PAY_RULE_STOP


def test_후보_타일은_BC_페이코를_빼고_금액_큰_순():
    names = [t['name'] for t in candidate_tiles(INFO['tiles'])]
    assert names == ['토스페이 × 삼성카드', '무신사페이 × 하나카드', 'KB Pay', '무신사페이 × 농협카드']


# ---- 사람에게 넘기기 전 손익 확인(2026-11-27 반스 하프캡) ----
# 삼바 원가는 1인 1회 쿠폰을 넣은 57,140원, 주문서는 쿠폰 0원 89,000원 — 결제앱 할인 최대라 '사람 결제'로 넘어가
# 역마진을 아무도 몰랐다. 결제앱 할인을 다 받아도 손해면 MARGIN(가격X·취소중) 으로 멈춘다.

VANS_READ = {
    'ok': True,
    'base_cost': 89000,
    'money': {'cost': 89000, 'balance': 1645810, 'reward': 0, 'points_used': 0},
    'pay': {
        'active_card': 'NH카드 (275*)',
        'cost': 89000,
        'reward': 0,
        'points_used': 0,
        'hyundai': {'discount': 0, 'remain': 0, 'billed': None},
    },
    'tiles': [{'name': '토스페이 × 삼성카드', 'amount': 2000}],
}


def _vans(revenue: float = 65130) -> Assignment:
    order = OrderRef(
        order_no='202611279BCCCD', source='MUSINSA', seller='신세계몰', sku='하프캡', option='270',
        sale_price=83500, revenue=revenue,
    )
    return Assignment(order=order, allowed_tools=('run_script', 'progress', 'switch_tab'), rules='', dry_run=False)


@respx.mock
def test_결제앱_할인을_받아도_역마진이면_사람결제가_아니라_마진미달(musinsa) -> None:
    calls: list = []
    _mock(VANS_READ, {'토스페이 × 삼성카드': _tile(True, method='토스페이', card='삼성카드', cost=87000)}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_vans(), 'buy-1', {**_snap(), 'cost': 89000})
    assert e.value.fail_reason is FailReason.MARGIN
    assert e.value.status == 'fail'
    # 워커가 근거 메모(결제 예정 원가·마진)를 쓰려면 payload 에 원가·마진이 있어야 한다
    assert e.value.payload['cost'] == 87000
    assert e.value.payload['margin_pct'] < 0
    assert '65,130' in e.value.reason


@respx.mock
def test_결제앱_할인으로_마진이_남으면_그대로_사람결제(musinsa) -> None:
    calls: list = []
    _mock(VANS_READ, {'토스페이 × 삼성카드': _tile(True, method='토스페이', card='삼성카드', cost=87000)}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_vans(revenue=95000), 'buy-1', {**_snap(), 'cost': 89000})
    assert e.value.fail_reason is FailReason.PAY_RULE_STOP


@respx.mock
def test_정산금을_모르면_예전처럼_사람결제(musinsa) -> None:
    calls: list = []
    _mock(VANS_READ, {'토스페이 × 삼성카드': _tile(True, method='토스페이', card='삼성카드', cost=87000)}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_vans(revenue=0), 'buy-1', {**_snap(), 'cost': 89000})
    assert e.value.fail_reason is FailReason.PAY_RULE_STOP


@respx.mock
def test_머니_부족이어도_역마진이면_충전요청이_아니라_마진미달(musinsa) -> None:
    calls: list = []
    read = {**VANS_READ, 'tiles': [], 'money': {**VANS_READ['money'], 'balance': 1000}}
    _mock(read, {}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_vans(), 'buy-1', {**_snap(), 'cost': 89000})
    assert e.value.fail_reason is FailReason.MARGIN
    assert e.value.payload['cost'] == 89000


# ---- 규칙 ④ 무신사머니 부족 → 무신사페이 × 넥슨 현대카드(사용자 2026-12-11) ----
# 실기 2026-12-11 buy-1 주문서: 무신사페이 맨 앞 카드 '현대카드 (250*) 신용카드 일시불'


def _nexon_read(active: str = '현대카드 (250*)', balance: int = 50000) -> dict[str, object]:
    pay = {**INFO['pay'], 'active_card': active, 'hyundai': {'discount': 0, 'remain': None, 'billed': None}}
    return {**INFO, 'tiles': [], 'pay': pay, 'money': {**INFO['money'], 'balance': balance}}


def test_넥슨_카드_판별() -> None:
    from samba_agent.agents.buyer import is_fallback_card

    assert is_fallback_card('현대카드 (250*)', '2503')
    assert is_fallback_card('현대카드 (2503) 신용카드 일시불', '2503')
    assert is_fallback_card('현대카드 (250*) 할인 적용 중', '2503')
    assert not is_fallback_card('무신사 현대카드 (3104)', '2503')
    assert not is_fallback_card('무신사 현대카드 (250*)', '2503')
    assert not is_fallback_card('현대카드 (2501)', '2503')
    assert not is_fallback_card('현대카드 (251*)', '2503')
    assert not is_fallback_card('NH카드 (275*)', '2503')
    assert not is_fallback_card('현대카드 (250*)', '')


def test_넥슨_끝자리_설정(monkeypatch) -> None:
    from samba_agent.agents.buyer import FALLBACK_CARD_ENV, fallback_card_last4

    monkeypatch.delenv(FALLBACK_CARD_ENV, raising=False)
    assert fallback_card_last4() == '2503'
    monkeypatch.setenv(FALLBACK_CARD_ENV, '')
    assert fallback_card_last4() == ''
    monkeypatch.setenv(FALLBACK_CARD_ENV, '1234')
    assert fallback_card_last4() == '1234'
    monkeypatch.setenv(FALLBACK_CARD_ENV, '12')
    assert fallback_card_last4() == ''


@respx.mock
def test_머니_부족이면_넥슨_현대카드로(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    _mock(_nexon_read(), {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_method'], snap['pay_card'], snap['pay_card_name']) == ('무신사페이', '현대카드 (250', '현대카드 (250')
    # 원가 = 실제 결제 금액(청구할인 계수 안 곱함)
    assert (snap['cost'], snap['pay_amount'], snap['billed_discount']) == (76300, 76300, 0.0)
    assert not snap.get('pay_tile')
    # 기록·검증도 계수를 곱지 않게 넘긴다(사장님 2026-12-14)
    assert snap['paid_is_cost'] is True


def test_넥슨_결제_기록_원가는_실결제액() -> None:
    # 실기 2026-12-14 202612148501A1: 결제 38,130 인데 기록이 현대 2.7% 를 곱해 37,100 → 견적 오차로 확인필요
    from samba_agent.agents.source_detail import billed_cost

    detail = {'paid': 38130, 'reward': 1520, 'points_used': 0, 'card': '무신사페이 - 현대카드'}
    assert billed_cost(detail, {'paid_is_cost': True}) == 38130
    # 표시가 없으면(다른 현대카드 결제) 예전처럼 계수
    assert billed_cost(detail, {}) == round(38130 * 0.973)


@respx.mock
def test_머니_충분하면_넥슨이_아니라_머니(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    _mock(_nexon_read(balance=500000), {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['pay_method'] == '무신사머니'
    assert not snap.get('paid_is_cost')


@respx.mock
def test_맨_앞_카드가_넥슨이_아니면_사람에게(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    # 끌어 넘기기도 못 했으면(예: 카드 줄에 넥슨 카드가 없음) 사람에게
    _mock(_nexon_read(active='NH카드 (275*)'), {}, calls, swipe={'ok': False, 'active': 'NH카드 (275*)', 'note': 'card not reached'})
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.MONEY_INSUFFICIENT
    assert '넥슨 현대카드' in e.value.reason and 'NH카드' in e.value.reason and 'card not reached' in e.value.reason
    assert [args.get('card') for _n, args in calls if args.get('mode') == 'swipe'] == ['현대카드 (250*)']


@respx.mock
def test_맨_앞_카드가_농협이면_넥슨으로_끌어_넘겨_결제(musinsa, monkeypatch) -> None:
    # 실기 2026-12-14: 로봇이 농협 타일로 결제한 뒤 맨 앞 카드가 NH 가 되어 ④ 가 전부 확인필요로 쌓였다
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    moved = {'ok': True, 'active': '현대카드 (250*)', 'cost': 76300, 'reward': 600, 'points_used': 0, 'note': None}
    _mock(_nexon_read(active='NH카드 (275*)'), {}, calls, swipe=moved)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert (snap['pay_method'], snap['pay_card_name'], snap['cost']) == ('무신사페이', '현대카드 (250', 76300)
    assert snap['paid_is_cost'] is True


@respx.mock
def test_끌었는데_다른_카드가_앞이면_사람에게(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    _mock(_nexon_read(active='NH카드 (275*)'), {}, calls, swipe={'ok': True, 'active': '현대카드 (2501)', 'cost': 76300})
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.MONEY_INSUFFICIENT


@respx.mock
def test_넥슨_설정을_비우면_예전처럼_충전요청(musinsa, monkeypatch) -> None:
    monkeypatch.setenv('SAMBA_MUSINSA_FALLBACK_CARD', '')
    calls: list = []
    _mock(_nexon_read(), {}, calls)
    with pytest.raises(AgentFailure) as e:
        musinsa._apply_payment_quotes(_a(), 'buy-1', _snap())
    assert e.value.fail_reason is FailReason.MONEY_INSUFFICIENT


@respx.mock
def test_현대_한도가_남으면_넥슨이_아니라_무신사_현대(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    _mock({**INFO, 'money': {**INFO['money'], 'balance': 0}}, {}, calls)
    snap = _snap()
    musinsa._apply_payment_quotes(_a(), 'buy-1', snap)
    assert snap['pay_card'] == '무신사 현대카드'


@respx.mock
def test_프로모션_종료_머니강제도_머니가_모자라면_넥슨(musinsa, monkeypatch) -> None:
    monkeypatch.delenv('SAMBA_MUSINSA_FALLBACK_CARD', raising=False)
    calls: list = []
    _mock(_nexon_read(), {}, calls)
    snap = _snap()
    a = _a().model_copy(update={'options': {'force_money': '1'}})
    musinsa._apply_payment_quotes(a, 'buy-1', snap)
    assert snap['pay_card'] == '현대카드 (250'


def test_실패에도_근거값이_결과에_실린다() -> None:
    from samba_agent.agents.base import run_agent

    def boom() -> AgentResult:
        raise AgentFailure('fail', '마진 미달', FailReason.MARGIN, payload={'cost': 89000, 'margin_pct': -28.6})

    r = run_agent(boom)
    assert r.status == 'fail' and r.fail_reason is FailReason.MARGIN
    assert r.payload == {'cost': 89000, 'margin_pct': -28.6}


# ---- 무신사 주문서 쿠폰 → 삼바 원가 쿠폰 대조 ----


def _vans_url() -> Assignment:
    a = _vans()
    order = a.order.model_copy(update={'product_url': 'https://www.musinsa.com/products/6850278', 'qty': 2})
    return a.model_copy(update={'order': order})


def test_주문서_상품쿠폰을_삼바에_알린다(musinsa) -> None:
    sent: list = []

    def reporter(goods_no, sheet, qty, order_no, account):
        sent.append((goods_no, sheet, qty, order_no, account))
        return {'ok': True, 'expected': 22250, 'sheet': 0, 'exhausted': '376554', 'coupon_name': '반스 블프 25%'}

    musinsa.set_coupon_reporter(reporter)
    musinsa._report_coupon_to_wave(_vans_url(), 'buy-1', {'product_coupon': 0.0})
    assert sent == [('6850278', 0, 2, '202611279BCCCD', 'buy-1')]
    assert any('이미 쓴 쿠폰' in str(ev) for ev in musinsa.evidence)


def test_쿠폰_대조_실패는_구매를_막지_않는다(musinsa) -> None:
    def reporter(*_args):
        raise RuntimeError('삼바 연결 끊김')

    musinsa.set_coupon_reporter(reporter)
    musinsa._report_coupon_to_wave(_vans_url(), 'buy-1', {'product_coupon': 0.0})  # 예외 없음


def test_주문서를_못_읽었으면_알리지_않는다(musinsa) -> None:
    sent: list = []
    musinsa.set_coupon_reporter(lambda *a: sent.append(a) or {'ok': True})
    musinsa._report_coupon_to_wave(_vans_url(), 'buy-1', {})
    assert sent == []
