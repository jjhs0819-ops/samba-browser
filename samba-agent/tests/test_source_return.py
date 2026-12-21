"""무신사 반품 신청 실행기 — 판정·한 바퀴 시험."""

from __future__ import annotations

from samba_agent.ops import source_return as sr
from samba_agent.wave.client import RobotReturnItem


def _item(**kw) -> RobotReturnItem:
    base = {
        'id': 'ret_1',
        'order_number': 'O1',
        'source_site': 'MUSINSA',
        'sourcing_order_number': 'S1',
    }
    base.update(kw)
    return RobotReturnItem(**base)


def _screen(**kw):
    base = {
        'login': True,
        'found': True,
        'items': 1,
        'state': 'returnable',
        'buttons': 1,
        'clicked': False,
        'after_state': '',
        'fee': '',
        'note': '',
    }
    base.update(kw)
    return base


def test_requested_after_reread():
    out, reason = sr.decide_return(
        _item(), _screen(clicked=True, after_state='already', fee='6,000')
    )
    assert out == sr.OUT_REQUESTED and '6,000' in reason


def test_clicked_but_not_confirmed_is_failure():
    out, _ = sr.decide_return(_item(), _screen(clicked=True, after_state='returnable'))
    assert out == sr.OUT_FAILED


def test_states_without_click():
    assert sr.decide_return(_item(), _screen(state='confirmed'))[0] == sr.OUT_CONFIRMED
    assert sr.decide_return(_item(), _screen(state='already'))[0] == sr.OUT_ALREADY
    assert sr.decide_return(_item(), _screen(state='not_delivered'))[0] == sr.OUT_NOT_READY
    assert sr.decide_return(_item(), _screen(note='조건 미충족'))[0] == sr.OUT_BLOCKED


def test_guards():
    assert sr.decide_return(_item(), None)[0] == sr.OUT_FAILED
    assert sr.decide_return(_item(), _screen(login=False))[0] == sr.OUT_FAILED
    assert sr.decide_return(_item(), _screen(found=False))[0] == sr.OUT_FAILED
    assert sr.decide_return(_item(), _screen(items=2))[0] == sr.OUT_BLOCKED


class _Wave:
    def __init__(self, items):
        self.items, self.posted = items, []

    def robot_returns(self, limit=1):
        return self.items

    def post_robot_return_result(self, rid, outcome, reason=''):
        self.posted.append((rid, outcome, reason))
        return 'done'


class _Notify:
    def __init__(self):
        self.cards = []

    def card(self, *a):
        self.cards.append(a)
        return True


def _runner(wave, script, login_ok=True):
    return sr.SourceReturner(
        wave,
        script,
        _Notify(),
        idle=lambda: True,
        profiles=lambda s: ['buy-1'],
        ensure_login=lambda src, label: (login_ok, ''),
    )


def test_bundle_never_runs_script():
    calls = []
    w = _Wave([_item(bundle_count=2)])
    _runner(w, lambda n, a: calls.append(a)).run_once()
    assert calls == [] and w.posted[0][1] == sr.OUT_BLOCKED


def test_run_once_passes_return_mode():
    seen = {}

    def script(name, args):
        seen.update(args, name=name)
        return _screen(clicked=True, after_state='already')

    w = _Wave([_item()])
    _runner(w, script).run_once()
    assert (
        seen['name'] == 'musinsa_order_return'
        and seen['mode'] == 'return'
        and seen['profile'] == 'buy-1'
    )
    assert w.posted[0][1] == sr.OUT_REQUESTED


def test_login_failure_skips_script():
    calls = []
    w = _Wave([_item()])
    _runner(w, lambda n, a: calls.append(a), login_ok=False).run_once()
    assert calls == [] and w.posted[0][1] == sr.OUT_FAILED


def test_server_script_and_name_win():
    """[12-21] 삼바가 준 화면 스크립트·소싱처 이름을 따른다(새 소싱처 확장)."""
    seen = {}

    def script(name, args):
        seen['name'] = name
        return _screen(clicked=True, after_state='already')

    w = _Wave([_item(script='musinsa_order_return_v2', site_name='무신사')])
    _runner(w, script).run_once()
    assert seen['name'] == 'musinsa_order_return_v2' and w.posted[0][1] == sr.OUT_REQUESTED


def test_unknown_site_is_blocked_without_script():
    calls = []
    w = _Wave([_item(source_site='THEHYUNDAI')])
    _runner(w, lambda n, a: calls.append(a)).run_once()
    assert calls == [] and w.posted[0][1] == sr.OUT_BLOCKED
