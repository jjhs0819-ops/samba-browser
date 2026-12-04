"""무신사머니 자동 채우기(밤 10시 / 50만원 밑 감시)와 결제 폰 방해금지 시험."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from samba_agent.ops import money_topup_auto as auto
from samba_agent.ops import phone_dnd


class FakePhone:
    """zen_mode·통화 상태를 흉내 내는 adb shell."""

    def __init__(self, zen: str = '0', call: str = '0', broken: bool = False) -> None:
        self.zen = zen
        self.call = call
        self.broken = broken
        self.cmds: list[list[str]] = []

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.cmds.append(args)
        if self.broken:
            return 1, 'error'
        if args[:3] == ['settings', 'get', 'global']:
            return 0, self.zen
        if args[:3] == ['settings', 'put', 'global']:
            self.zen = args[4]
            return 0, ''
        if args[:3] == ['cmd', 'notification', 'set_dnd']:
            self.zen = {'off': '0', 'priority': '1', 'none': '2', 'alarms': '3'}[args[3]]
            return 0, ''
        if args[0] == 'dumpsys':
            return 0, f'  mCallState={self.call}\n'
        return 0, ''


# ───────── 방해금지 ─────────


def test_dnd_on_then_restore_original(tmp_path: Path) -> None:
    ph = FakePhone(zen='1')
    marker = tmp_path / 'm.json'
    assert phone_dnd.on(ph, marker) is None
    assert ph.zen == '3'
    assert json.loads(marker.read_text())['before'] == '1'
    assert phone_dnd.restore(ph, marker) is None
    assert ph.zen == '1'
    assert not marker.exists()


def test_dnd_during_restores_even_on_error(tmp_path: Path) -> None:
    ph = FakePhone(zen='0')
    marker = tmp_path / 'm.json'
    try:
        with phone_dnd.during(ph, marker, lambda m: None) as err:
            assert err is None
            assert ph.zen == '3'
            raise RuntimeError('결제 중 오류')
    except RuntimeError:
        pass
    assert ph.zen == '0'
    assert not marker.exists()


def test_dnd_second_on_keeps_first_original(tmp_path: Path) -> None:
    ph = FakePhone(zen='0')
    marker = tmp_path / 'm.json'
    phone_dnd.on(ph, marker)
    phone_dnd.on(ph, marker)  # 이미 켜진 상태(3)를 원래 값으로 덮어쓰면 안 된다
    phone_dnd.restore(ph, marker)
    assert ph.zen == '0'


def test_dnd_broken_phone_reports(tmp_path: Path) -> None:
    assert phone_dnd.on(FakePhone(broken=True), tmp_path / 'm.json') == '방해금지 상태를 못 읽음'


def test_call_active() -> None:
    assert phone_dnd.call_active(FakePhone(call='0')) is False
    assert phone_dnd.call_active(FakePhone(call='1')) is True


# ───────── 판단 ─────────


def plan(**bal: int | None) -> dict[str, Any]:
    total = sum(max(0, (2_000_000 - v) // 70_000) for v in bal.values() if v is not None)
    return {'result': '계획', 'balance': bal, 'total': total}


def test_decide_nightly_fills_any_balance() -> None:
    assert auto.decide('nightly', plan(a=1_500_000))[0] is True


def test_decide_watch_only_below_threshold() -> None:
    assert auto.decide('watch', plan(a=600_000, b=1_900_000))[0] is False
    go, why = auto.decide('watch', plan(a=499_999, b=1_900_000))
    assert go is True and 'a' in why


def test_decide_skip_when_full_or_unreadable() -> None:
    assert auto.decide('nightly', plan(a=1_990_000))[0] is False
    assert (
        auto.decide('nightly', {'result': '계획', 'balance': {'a': None}, 'total': 5})[0] is False
    )


def test_last_pay_block() -> None:
    assert auto.last_pay_block({'runs': [{'stage': 'pay', 'result': '확인불가'}]})
    assert auto.last_pay_block({'runs': [{'stage': 'pay', 'result': None, 'step': 'approving'}]})
    # 같은 날 성공은 막지 않는다(하루 여러 번 채울 수 있어야)
    assert auto.last_pay_block({'runs': [{'stage': 'pay', 'result': '성공'}]}) is None


# ───────── 전체 흐름 ─────────


def make(
    tmp_path: Path,
    mode: str,
    p: dict[str, Any],
    fill_out: dict[str, Any] | None = None,
    pay_state: dict[str, Any] | None = None,
    phone: FakePhone | None = None,
    dry: bool = False,
):
    sent: list[tuple[str, str]] = []
    filled: list[int] = []
    ph = phone if phone is not None else FakePhone()

    def fill() -> dict[str, Any]:
        filled.append(1)
        assert ph.zen == '3', '결제는 방해금지가 켜진 상태에서만'
        return fill_out or {
            'result': '완료',
            'paid': 2,
            'start_balance': p['balance'],
            'end_balance': {k: 2_000_000 for k in p['balance']},
        }

    a = auto.Auto(
        mode=mode,
        notify=lambda lv, t, c, td: sent.append((lv, t)) or True,
        plan_fn=lambda: p,
        fill_fn=fill,
        pay_state_fn=lambda: pay_state or {},
        auto_state_path=tmp_path / 'st.json',
        dnd_shell_fn=lambda: ph,
        dnd_marker=tmp_path / 'dnd.json',
        dry=dry,
    )
    return a, sent, filled, ph


def test_watch_low_balance_notifies_then_fills_and_restores_dnd(tmp_path: Path) -> None:
    a, sent, filled, ph = make(tmp_path, 'watch', plan(acc=300_000))
    out = a.run()
    assert out['result'] == '완료'
    assert filled == [1]
    assert sent[0] == ('warn', '무신사머니 잔액 부족 — 지금 채웁니다')
    assert sent[-1][0] == 'ok'
    assert ph.zen == '0'


def test_watch_enough_balance_does_nothing(tmp_path: Path) -> None:
    a, sent, filled, ph = make(tmp_path, 'watch', plan(acc=900_000))
    assert a.run()['result'] == '건너뜀'
    assert filled == [] and sent == [] and ph.cmds[:1] == []  # 폰도 건드리지 않음


def test_nightly_fills(tmp_path: Path) -> None:
    a, _sent, filled, _ = make(tmp_path, 'nightly', plan(acc=1_200_000))
    assert a.run()['result'] == '완료' and filled == [1]


def test_failure_blocks_next_runs(tmp_path: Path) -> None:
    a, sent, _filled, ph = make(
        tmp_path,
        'nightly',
        plan(acc=0),
        fill_out={'result': '중단', 'reason': '등록 실패', 'paid': 1},
    )
    a.run()
    assert sent[-1][0] == 'bad' and ph.zen == '0'
    a2, _sent2, filled2, _ = make(tmp_path, 'watch', plan(acc=0))
    assert a2.run()['result'] == '막힘' and filled2 == []


def test_unknown_last_pay_blocks(tmp_path: Path) -> None:
    a, _sent, filled, _ = make(
        tmp_path, 'watch', plan(acc=0), pay_state={'runs': [{'stage': 'pay', 'result': '확인불가'}]}
    )
    assert a.run()['result'] == '막힘' and filled == []


def test_dnd_failure_stops_before_pay(tmp_path: Path) -> None:
    a, _sent, filled, _ = make(tmp_path, 'nightly', plan(acc=0), phone=FakePhone(broken=True))
    assert a.run()['result'] == '중단' and filled == []


def test_dry_does_not_pay(tmp_path: Path) -> None:
    a, _sent, filled, ph = make(tmp_path, 'watch', plan(acc=100_000), dry=True)
    assert a.run()['result'] == '시험(결제 안 함)' and filled == [] and ph.zen == '0'
    assert _sent == []


def test_leftover_dnd_marker_is_healed(tmp_path: Path) -> None:
    ph = FakePhone(zen='3')
    (tmp_path / 'dnd.json').write_text(json.dumps({'before': '0'}))
    a, _, _, _ = make(tmp_path, 'watch', plan(acc=1_900_000), phone=ph)
    a.run()
    assert ph.zen == '0' and not (tmp_path / 'dnd.json').exists()


def test_run_lock_exclusive(tmp_path: Path) -> None:
    p = tmp_path / 'x.lock'
    with auto.run_lock(p) as g1:
        assert g1
        with auto.run_lock(p) as g2:
            assert not g2
    assert not p.exists()


# ───────── 같은 날 두 번째 실행 · 손 실행 (12-04 2장 시험 첫 시도 막힘 재발방지) ─────────


def test_fill_args_always_force_first() -> None:
    assert auto.fill_args() == ['--force-first']
    assert auto.fill_args(2) == ['--force-first', '--max-count', '2']
    assert auto.plan_args(2) == ['--plan', '--no-slack', '--max-count', '2']


def test_main_passes_force_first_to_fill(tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_call(argv: list[str]) -> dict[str, Any]:
        calls.append(argv)
        return {'result': '완료'}

    monkeypatch.setattr(auto, 'call_fill', fake_call)
    monkeypatch.setattr(auto, '_root', lambda: tmp_path)
    monkeypatch.setattr(auto, 'make_notify', lambda: lambda *a: True)
    monkeypatch.setattr(auto.Auto, 'run', lambda self: self.fill_fn())
    for argv in (
        ['--mode', 'nightly'],
        ['--mode', 'watch'],
        ['--mode', 'manual', '--max-count', '2'],
    ):
        calls.clear()
        auto.main(argv)
        assert calls and '--force-first' in calls[-1], argv
    assert calls[-1][-2:] == ['--max-count', '2']


def test_manual_requires_max_count(tmp_path: Path, monkeypatch) -> None:
    import pytest

    monkeypatch.setattr(auto, '_root', lambda: tmp_path)
    with pytest.raises(SystemExit):
        auto.main(['--mode', 'manual'])


def test_same_day_second_run_is_not_blocked(tmp_path: Path) -> None:
    # 낮에 이미 결제 성공 기록이 있어도 밤 10시 실행은 막히지 않는다
    today_paid = {'runs': [{'stage': 'pay', 'result': '성공', 'started_kst': '2026-12-04 18:16'}]}
    a, _sent, filled, _ = make(tmp_path, 'nightly', plan(acc=1_000_000), pay_state=today_paid)
    assert a.run()['result'] == '완료' and filled == [1]


def test_manual_fills_even_above_threshold(tmp_path: Path) -> None:
    a, sent, filled, ph = make(tmp_path, 'manual', plan(acc=1_500_000))
    assert a.run()['result'] == '완료' and filled == [1]
    assert sent[0][0] == 'ok' and ph.zen == '0'  # 시작 경고 없이 결과만 알림


def test_same_day_block_reason_is_explained(tmp_path: Path) -> None:
    out = {
        'result': '중단',
        'reason': '오늘(2026-12-04) 이미 결제 성공(주문 1) — 다시 사려면 --force',
        'paid': 0,
    }
    a, sent, _f, _ = make(tmp_path, 'nightly', plan(acc=1_000_000), fill_out=out)
    a.run()
    st = json.loads((tmp_path / 'st.json').read_text(encoding='utf-8'))
    assert st['blocked'].startswith('같은 날 결제 막힘(결제 0원')
    assert sent[-1][0] == 'bad'
