# 사람만 로그인하는 소싱처(롯데온, sources.yaml manual_login) — 아이디·비번을 넣지 않고, 풀리면 대기·알림(2026-12-21)
import json

import pytest
from langgraph.checkpoint.memory import MemorySaver

from samba_agent.agents.base import AgentFailure
from samba_agent.agents.contracts import AgentResult, OrderRef
from samba_agent.agents.registry import Registry
from samba_agent.failures import FailReason
from samba_agent.ops import login_state
from samba_agent.queue.db import JobQueue
from samba_agent.queue.worker import Worker, WorkerDeps
from samba_agent.settings import DEFAULT_ROOT
from samba_agent.sources import default_sources
from samba_agent.supervisor.graph import build_supervisor


@pytest.fixture(autouse=True)
def _state_dir(tmp_path, monkeypatch):
    monkeypatch.setenv('LOGIN_STATE_DIR', str(tmp_path / 'state'))


def test_롯데온은_사람만_로그인하는_소싱처다():
    src = default_sources().by_id('LOTTEON')
    assert src is not None and src.manual_login is True
    assert src.signed_in_script == 'lotteon_signed_in'
    # 다른 소싱처는 그대로 자동 로그인
    assert default_sources().by_id('MUSINSA').manual_login is False


def test_로그인_상태_전환과_알림_한번():
    assert login_state.mark('LOTTEON', True, account='buy-1', now=0) is None
    assert login_state.mark('LOTTEON', False, account='buy-1', now=100) == 'down'
    # 같은 풀림이 이어지면 6시간 안에는 다시 알리지 않는다
    assert login_state.mark('LOTTEON', False, account='buy-1', now=200) is None
    assert login_state.mark('LOTTEON', False, now=100 + login_state.REMIND_S) == 'down'
    assert login_state.get('LOTTEON')['since'] == 100
    assert login_state.mark('LOTTEON', True, now=100 + login_state.REMIND_S + 1) == 'up'
    assert login_state.mark('LOTTEON', True, now=100 + login_state.REMIND_S + 2) is None


def test_풀림이_최근일_때만_수집을_막는다():
    assert login_state.blocked('LOTTEON', now=0) is False  # 기록 없음
    login_state.mark('LOTTEON', False, now=1000)
    assert login_state.blocked('LOTTEON', now=1000 + 60) is True
    # 지킴이가 멈춰 기록이 낡으면 막지 않는다(다시 한 번 시도해 확인)
    assert login_state.blocked('LOTTEON', now=1000 + login_state.STALE_S + 1) is False
    login_state.mark('LOTTEON', True, now=2000)
    assert login_state.blocked('LOTTEON', now=2001) is False


def _buyer(signed_answers):
    from samba_agent.agents import buyer as buyer_mod

    agent = buyer_mod.BuyerAgent.__new__(buyer_mod.BuyerAgent)
    agent.spec = type('S', (), {'name': 'buyer.lotteon'})()
    agent.note = lambda *_: None
    agent.step = lambda *_: None
    agent._last_login = None
    calls: list[tuple[str, dict[str, object]]] = []
    answers = iter(signed_answers)

    def tool(name: str, /, **args: object) -> str:
        calls.append((name, args))
        if name == 'new_tab':
            return 'ok: tab 0aba7b25-ae69-4d40-ab06-c0aa4d0cfa47'
        if name == 'run_script':
            return json.dumps({'signed_in': next(answers), 'note': None})
        return 'ok'

    agent.tool = tool
    return agent, calls


def test_롯데온_로그인돼_있으면_그대로_산다_아이디_비번은_안_넣는다():
    agent, calls = _buyer([True])
    agent._login_check('buy-1', [])
    names = [c[0] for c in calls]
    assert 'login' not in names and 'fill_secret' not in names
    assert ('run_script', {'name': 'lotteon_signed_in', 'args': json.dumps({'profile': 'buy-1'})}) in calls


def test_롯데온_로그인이_풀렸으면_한번_더_보고_로그인필요로_멈춘다():
    agent, calls = _buyer([False, False])
    with pytest.raises(AgentFailure) as e:
        agent._login_check('buy-1', [])
    assert e.value.fail_reason is FailReason.LOGIN_REQUIRED
    assert '로그인 필요(buy-1)' in e.value.reason
    names = [c[0] for c in calls]
    assert names.count('run_script') == 2 and 'login' not in names


def test_한번_헛읽기면_두번째에_통과한다():
    agent, _calls = _buyer([False, True])
    agent._login_check('buy-1', [])


def test_롯데온은_상품_도메인_로그인도_하지_않는다():
    agent, calls = _buyer([])
    assert agent._login_product_host('buy-1', 'https://pbf.lotteon.com/product/x') is False
    assert calls == []


def test_취소_반품_로그인도_확인만_한다():
    from samba_agent.ops.source_login import ensure_bridge_login

    calls: list[str] = []

    def tool(name: str, /, **_a: object) -> str:
        calls.append(name)
        return json.dumps({'signed_in': False, 'note': 'login page'})

    ok, why = ensure_bridge_login(tool, default_sources().by_id('LOTTEON'), 'buy-1')
    assert ok is False and '로그인 필요' in why and calls == ['run_script']


def test_수집은_로그인_풀린_소싱처를_건너뛴다():
    from samba_agent.queue.intake import Intake

    assert Intake._login_blocked('LOTTEON') is False
    login_state.mark('LOTTEON', False)
    assert Intake._login_blocked('LOTTEON') is True
    assert Intake._login_blocked('롯데온') is True  # 한글 이름으로 와도 같은 행
    assert Intake._login_blocked('MUSINSA') is False


def _worker(tmp_path, alerts):
    reg = Registry.load(DEFAULT_ROOT)
    q = JobQueue(tmp_path / 'jobs.sqlite')
    def ok(name):
        return lambda _a: AgentResult(status='ok', reason=f'{name} 정상', payload={})

    def order_of(job):
        return OrderRef(order_no=job.order_no, source='무신사', seller='포이즌', sku='S1', qty=1)

    acts = {'payer': ok('pay'), 'recorder': ok('record'), 'verifier': ok('verify')}
    acts['buyer.lotteon'] = lambda _a: AgentResult(
        status='needs_human',
        reason='로그인 필요(buy-1): 로봇은 롯데온에 아이디·비번을 넣지 않는다',
        fail_reason=FailReason.LOGIN_REQUIRED,
    )
    graph = build_supervisor(reg, acts, checkpointer=MemorySaver(), gate=False)
    reports: list[str] = []
    w = Worker(
        WorkerDeps(
            queue=q, graph=graph, version='vtest', report=lambda j, l: reports.append(l),
            parse_order=order_of, dry_run=False, alert=alerts.append,
        )
    )
    return q, w, reports


def test_로그인필요면_대기로_돌리고_처음_한번만_알린다(tmp_path):
    alerts: list[str] = []
    q, w, reports = _worker(tmp_path, alerts)
    q.enqueue('A1', 'U1', {'source': 'LOTTEON'}, 'ts1')
    job = w.tick()
    # needs_human(살아 있음)이 아니라 failed — 자동 수집이 다시 집는다
    assert job.state == 'failed' and job.error == 'login_required'
    assert len(alerts) == 1 and '롯데온 로봇 로그인 풀림(buy-1)' in alerts[0]
    assert login_state.blocked('LOTTEON') is True
    assert any('대기' in r for r in reports)
    # 두 번째 주문은 알림을 다시 보내지 않는다
    q.enqueue('A2', 'U1', {'source': 'LOTTEON'}, 'ts2')
    w.tick()
    assert len(alerts) == 1
    # 같은 주문을 다시 접수할 수 있다(살아 있는 작업이 아니다)
    _job, created = q.enqueue('A1', 'intake', {'source': 'LOTTEON'}, 'ts3')
    assert created is True


def test_지킴이가_풀림과_복구를_알린다():
    from samba_agent.ops import manual_login_watch as w

    src = default_sources().by_id('LOTTEON')
    seq = iter([False, False, True])
    posts: list[str] = []

    def tool(name: str, /, **_a: object) -> dict:
        return {'ok': True, 'result': json.dumps({'signed_in': next(seq), 'note': 'login page'})}

    assert w.watch_source(tool, posts.append, src, sleep=lambda _s: None) == 'down'
    assert len(posts) == 1 and '로그인 풀림' in posts[0]
    assert w.watch_source(tool, posts.append, src, sleep=lambda _s: None) == 'ok'
    assert len(posts) == 2 and '로그인 확인' in posts[1]
    assert login_state.blocked('LOTTEON') is False


def test_지킴이가_스크립트를_못_돌리면_상태를_바꾸지_않는다():
    from samba_agent.ops import manual_login_watch as w

    def tool(name: str, /, **_a: object) -> dict:
        return {'ok': False, 'result': 'error: no saved script named lotteon_signed_in'}

    assert w.watch_source(tool, lambda _t: None, default_sources().by_id('LOTTEON')) == 'unknown'
    assert login_state.get('LOTTEON') == {}


def test_지킴이_실제_연결_함수로_확인_스크립트를_부른다(monkeypatch):
    """bridge() 의 진짜 함수로 돈다 — 가짜 도구만 써서 인자 이름 충돌(name)을 놓쳤다(2026-12-27)."""
    from types import SimpleNamespace

    import httpx
    from pydantic import SecretStr

    import samba_agent.settings as settings_mod
    from samba_agent.ops import manual_login_watch as w

    sent: list[tuple[str, dict]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, json={'ok': True, 'result': json.dumps({'signed_in': True, 'note': None})})

    real = httpx.Client
    monkeypatch.setattr(w.httpx, 'Client', lambda **_k: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(
        settings_mod, 'Settings', lambda: SimpleNamespace(bridge_token=SecretStr('t'), bridge_url='http://bridge')
    )
    ok, _note = w.check_once(w.bridge(), default_sources().by_id('LOTTEON'), 'buy-1')
    assert ok is True
    assert sent == [
        ('/tool/run_script', {'args': {'name': 'lotteon_signed_in', 'args': json.dumps({'profile': 'buy-1'})}})
    ]


def test_지킴이는_운영_설정의_슬랙_주소로_보낸다(tmp_path, monkeypatch):
    import httpx

    from samba_agent.ops import manual_login_watch as w

    env = tmp_path / 'env.vm'
    env.write_text('A=1\nSLACK_WEBHOOK_URL=https://hooks.slack.com/x\n', encoding='utf-8')
    monkeypatch.setenv('LOGIN_WATCH_SLACK_ENV', str(env))
    hits: list[tuple[str, dict]] = []
    monkeypatch.setattr(w.httpx, 'post', lambda url, json, timeout: hits.append((url, json)) or httpx.Response(200))
    assert w.slack_poster()('안녕') is True
    assert hits == [('https://hooks.slack.com/x', {'text': '안녕'})]
    monkeypatch.setenv('LOGIN_WATCH_SLACK_ENV', str(tmp_path / 'none'))
    assert w.slack_poster()('안녕') is False


def test_알림을_못_보냈으면_다음_회차에_다시_보낸다():
    from samba_agent.ops import manual_login_watch as w

    src = default_sources().by_id('LOTTEON')

    def tool(name: str, /, **_a: object) -> dict:
        return {'ok': True, 'result': json.dumps({'signed_in': False, 'note': 'login page'})}

    posts: list[str] = []

    def post(text: str) -> bool:
        posts.append(text)
        return len(posts) > 1  # 첫 번째는 실패

    for _ in range(3):
        w.watch_source(tool, post, src, sleep=lambda _s: None)
    assert len(posts) == 2  # 실패 1 + 성공 1, 그 뒤 6시간은 조용
