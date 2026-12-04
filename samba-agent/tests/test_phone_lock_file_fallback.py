"""공용 폰 잠금(tools/phone_arbiter/phone_lock.py)의 파일 방식 — 관제탑이 꺼진 운영 PC 에서 쓰는 길(2026-12-04).

상품권 채우기가 쥔 열쇠(money-topup-fill:pid:0)를 같은 프로세스의 결제 잠금(harness-phone:pid:tid)이
10분씩 기다리다 포기하던 일을 막는다. 다른 프로세스는 지금처럼 기다려야 한다(중복 사용 방지).
"""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path
from types import ModuleType

import pytest

LOCK_PY = Path(__file__).resolve().parents[1] / 'tools' / 'phone_arbiter' / 'phone_lock.py'
SERIAL = 'R59W40114VN'


@pytest.fixture()
def pl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location('phone_lock_under_test', str(LOCK_PY))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, 'DIR', str(tmp_path))
    monkeypatch.setattr(mod, '_call', lambda *a, **k: None)  # 관제탑 꺼짐
    monkeypatch.setattr(mod, '_pid_alive', lambda pid: True)
    monkeypatch.setattr(mod.time, 'sleep', lambda s: None)
    return mod


def holder_file(mod: ModuleType) -> dict:
    return json.loads(Path(mod._path(SERIAL)).read_text(encoding='utf-8'))


def test_same_process_inner_passes_immediately(pl: ModuleType) -> None:
    assert pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=30, wait=0, priority='pay')
    t0 = time.monotonic()
    assert pl.acquire(SERIAL, 'harness-phone:4242:777', minutes=15, wait=600, priority='pay')
    assert time.monotonic() - t0 < 1
    # 바깥 주인의 기록은 그대로
    assert holder_file(pl)['owner'] == 'money-topup-fill:4242:0'


def test_inner_release_keeps_outer(pl: ModuleType) -> None:
    pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=30, wait=0)
    pl.acquire(SERIAL, 'harness-phone:4242:777', minutes=15, wait=0)
    pl.release(SERIAL, 'harness-phone:4242:777')
    assert holder_file(pl)['owner'] == 'money-topup-fill:4242:0'
    pl.release(SERIAL, 'money-topup-fill:4242:0')
    assert not Path(pl._path(SERIAL)).exists()


def test_other_process_still_waits(pl: ModuleType) -> None:
    pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=30, wait=0)
    assert pl.acquire(SERIAL, 'harness-phone:9999:1', minutes=15, wait=0) is False
    assert holder_file(pl)['owner'] == 'money-topup-fill:4242:0'


def test_names_without_pid_are_not_merged(pl: ModuleType) -> None:
    pl.acquire(SERIAL, 'daangn', minutes=30, wait=0)
    assert pl.acquire(SERIAL, 'other-job', minutes=30, wait=0) is False


def test_heartbeat_extends_file_lease(pl: ModuleType) -> None:
    pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=1, wait=0)
    before = holder_file(pl)['until']
    r = pl.heartbeat(SERIAL, 'money-topup-fill:4242:0', minutes=30)
    assert r['ok'] is True
    assert holder_file(pl)['until'] > before + 25 * 60


def test_heartbeat_by_other_owner_does_not_extend(pl: ModuleType) -> None:
    pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=1, wait=0)
    before = holder_file(pl)['until']
    pl.heartbeat(SERIAL, 'harness-phone:9999:1', minutes=30)
    assert holder_file(pl)['until'] == before


def test_dead_process_lock_is_cleared(pl: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    pl.acquire(SERIAL, 'money-topup-fill:4242:0', minutes=30, wait=0)
    monkeypatch.setattr(pl, '_pid_alive', lambda pid: pid != 4242)
    assert pl.acquire(SERIAL, 'harness-phone:9999:1', minutes=15, wait=0)
    assert holder_file(pl)['owner'] == 'harness-phone:9999:1'


def test_same_holder_matches_arbiter() -> None:
    spec = importlib.util.spec_from_file_location('arb', str(LOCK_PY.parent / 'arbiter.py'))
    assert spec and spec.loader
    arb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(arb)
    spec2 = importlib.util.spec_from_file_location('pl2', str(LOCK_PY))
    assert spec2 and spec2.loader
    pl2 = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(pl2)
    cases = [
        ('a:1:2', 'b:1:3'), ('a:1:2', 'b:2:3'), ('daangn', 'daangn'), ('daangn', 'x'),
        ('money-topup-fill:10:0', 'harness-phone:10:99'), ('samba-browser@pc#10/pay', 'harness-phone:10:1'),
    ]
    for a, b in cases:
        assert pl2._same_holder(a, b) == arb.same_holder(a, b), (a, b)
