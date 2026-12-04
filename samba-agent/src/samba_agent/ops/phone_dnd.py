"""결제 폰 방해금지 켜기·되돌리기 — 무신사머니 채우는 동안 전화가 결제 화면을 가리지 않게(사장님 2026-12-04).

- 채우기 직전에 지금 방해금지 값(zen_mode)을 표식 파일에 적고 '알람만 허용'(zen_mode=3)으로 켠다.
  전화는 울리지 않고 화면도 덮지 않는다. 문자는 방해금지와 상관없이 폰에 그대로 들어온다(알림 소리만 안 남).
- 끝나면(성공·실패·오류 모두) 표식에 적어 둔 원래 값으로 되돌리고 표식을 지운다.
- 프로세스가 죽어 되돌리지 못했으면 다음 감시 실행이 heal() 로 되돌린다(표식이 남아 있고 채우기가 안 도는 때).
- 실패해도 예외를 던지지 않는다 — 방해금지를 못 켜면 호출부가 결제를 시작하지 않을지 정한다(on() 의 반환값).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)

ZEN_OFF = '0'
ZEN_ALARMS = '3'  # 알람만 허용 — 전화·알림 모두 조용
_VALID = {'0', '1', '2', '3'}

# adb 셸 실행기: 인자 목록 → (종료코드, 출력). 시험에서 바꿔 끼운다
Shell = Callable[[list[str]], tuple[int, str]]


def default_marker_path() -> Path:
    from samba_agent.ops import money_voucher_buy as buy

    return buy.ROOT / 'output' / 'money_dnd_marker.json'


def adb_shell_for(serial_want: str | None = None) -> Shell | None:
    """결제 폰에 adb shell 을 보내는 함수. 폰을 못 찾으면 None."""
    from samba_agent.ops.ssg_gift_accept import (
        DEFAULT_ADB,
        adb_server_args,
        find_phone_serial,
        pay_phone,
    )

    adb_path = os.environ.get('SAMBA_ADB') or DEFAULT_ADB
    serial = find_phone_serial(adb_path, serial_want or pay_phone())
    if serial is None:
        return None

    def run(args: list[str]) -> tuple[int, str]:
        try:
            done = subprocess.run(
                [adb_path, *adb_server_args(), '-s', serial, 'shell', *args],
                capture_output=True,
                timeout=20,
                check=False,
                text=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, type(e).__name__
        return done.returncode, (done.stdout or '').strip()

    return run


def read_zen(shell: Shell) -> str | None:
    rc, out = shell(['settings', 'get', 'global', 'zen_mode'])
    val = out.strip().splitlines()[-1].strip() if out.strip() else ''
    return val if rc == 0 and val in _VALID else None


def write_zen(shell: Shell, value: str) -> bool:
    """zen_mode 를 바꾸고 다시 읽어 맞는지 본다. cmd notification 이 안 되는 기종은 settings 로 쓴다."""
    word = {'0': 'off', '1': 'priority', '2': 'none', '3': 'alarms'}[value]
    shell(['cmd', 'notification', 'set_dnd', word])
    if read_zen(shell) == value:
        return True
    shell(['settings', 'put', 'global', 'zen_mode', value])
    return read_zen(shell) == value


def call_active(shell: Shell) -> bool | None:
    """지금 통화 중·벨 울림이면 True. 못 읽으면 None. (mCallState 0=대기 1=울림 2=통화)"""
    rc, out = shell(['dumpsys', 'telephony.registry'])
    if rc != 0:
        return None
    states = [line.split('=', 1)[1].strip() for line in out.splitlines() if 'mCallState=' in line]
    if not states:
        return None
    return any(s not in ('0', '') for s in states)


def on(shell: Shell, marker: Path) -> str | None:
    """방해금지를 켠다. 실패 사유(없으면 None). 이미 표식이 있으면 원래 값은 덮어쓰지 않는다."""
    if not marker.exists():
        before = read_zen(shell)
        if before is None:
            return '방해금지 상태를 못 읽음'
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({'before': before}), encoding='utf-8')
    if not write_zen(shell, ZEN_ALARMS):
        return '방해금지 켜기 실패'
    return None


def restore(shell: Shell, marker: Path) -> str | None:
    """표식의 원래 값으로 되돌리고 표식을 지운다. 실패 사유(없으면 None). 표식이 없으면 할 일 없음."""
    if not marker.exists():
        return None
    try:
        before = str(json.loads(marker.read_text(encoding='utf-8')).get('before', ZEN_OFF))
    except (OSError, ValueError):
        before = ZEN_OFF
    if before not in _VALID:
        before = ZEN_OFF
    if not write_zen(shell, before):
        return '방해금지 해제 실패'
    marker.unlink(missing_ok=True)
    return None


@contextmanager
def during(shell: Shell, marker: Path, report: Callable[[str], None]) -> Iterator[str | None]:
    """with 안에서만 방해금지. 켜기 실패 사유를 넘긴다(None 이면 켜짐). 끝나면 반드시 되돌린다."""
    err = on(shell, marker)
    try:
        yield err
    finally:
        back = restore(shell, marker)
        if back:
            report(back)
