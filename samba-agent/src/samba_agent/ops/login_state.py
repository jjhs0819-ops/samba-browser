"""사람만 로그인하는 소싱처(sources.yaml `manual_login`)의 로봇 프로필 로그인 상태 — 파일 하나로 프로세스끼리 나눠 본다.

쓰는 곳 셋(2026-12-21 롯데온):
- 구매 로봇: 로그인이 풀려 멈추면 `mark(..., False)` — 처음 풀린 순간이면 True 를 받아 슬랙에 한 번 알린다.
- 자동 수집: `blocked()` 가 True 인 소싱처 주문은 접수하지 않고 기다린다(풀린 동안 매시 같은 주문을 실패시키지 않게).
- 로그인 지킴이(ops/manual_login_watch): 30분마다 확인해 `mark` — 다시 로그인되면 막힘이 풀려 다음 정각부터 다시 산다.

지킴이가 죽어도 주문이 영영 막히지 않게, '풀림' 기록이 STALE_S 보다 오래되면 막지 않는다(다시 한 번 시도해 확인).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

# '풀림' 기록이 이보다 오래되면 수집을 막지 않는다 — 지킴이(30분 주기)가 멈춰도 2시간 뒤엔 다시 시도한다
STALE_S = 2 * 60 * 60
# 풀린 채로 이만큼 지나면 슬랙에 다시 알린다(처음 한 번 + 이 간격마다)
REMIND_S = 6 * 60 * 60
STATE_FILE = 'manual-login-state.json'


def _dir() -> Path:
    base = Path(os.environ.get('LOGIN_STATE_DIR', Path(__file__).resolve().parents[3] / 'logs'))
    base.mkdir(parents=True, exist_ok=True)
    return base


def _load() -> dict[str, Any]:
    try:
        data = json.loads((_dir() / STATE_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, Any]) -> None:
    path = _dir() / STATE_FILE
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def get(source_id: str) -> dict[str, Any]:
    """그 소싱처의 기록 {signed_in, checked_at, since, alerted_at, account, note}. 없으면 빈 dict."""
    row = _load().get(source_id.upper())
    return row if isinstance(row, dict) else {}


def mark(source_id: str, signed_in: bool, *, account: str = '', note: str = '', now: float | None = None) -> str | None:
    """확인 결과를 적는다. 슬랙에 알릴 일이면 'down'(처음 풀림·다시 알릴 때) / 'up'(다시 로그인됨), 아니면 None."""
    now = time.time() if now is None else now
    data = _load()
    key = source_id.upper()
    prev = data.get(key) if isinstance(data.get(key), dict) else {}
    was_in = prev.get('signed_in')
    row: dict[str, Any] = {
        'signed_in': signed_in,
        'checked_at': now,
        'account': account or prev.get('account', ''),
        'note': note,
        'since': prev.get('since', now) if was_in == signed_in else now,
        'alerted_at': prev.get('alerted_at'),
    }
    event: str | None = None
    if not signed_in:
        last = prev.get('alerted_at') if was_in is False else None
        if last is None or now - float(last) >= REMIND_S:
            event = 'down'
            row['alerted_at'] = now
    else:
        row['alerted_at'] = None
        if was_in is False:
            event = 'up'
    data[key] = row
    _save(data)
    return event


def forget_alert(source_id: str) -> None:
    """알림을 못 보냈다 — 알린 시각을 지워 다음 확인 때 다시 알리게 한다."""
    data = _load()
    row = data.get(source_id.upper())
    if isinstance(row, dict):
        row['alerted_at'] = None
        _save(data)


def blocked(source_id: str, now: float | None = None) -> bool:
    """수집을 멈춰 둘까 — 최근(STALE_S 안)에 '로그인 풀림'으로 확인된 소싱처만 True."""
    now = time.time() if now is None else now
    row = get(source_id)
    if row.get('signed_in') is not False:
        return False
    try:
        return now - float(row.get('checked_at') or 0) < STALE_S
    except (TypeError, ValueError):
        return False


def down_text(source_label: str, account: str, since: float | None = None) -> str:
    when = time.strftime('%m-%d %H:%M', time.localtime(since)) if since else ''
    return (
        f'🚨 {source_label} 로봇 로그인 풀림({account}){" · " + when + "부터" if when else ""} — '
        f'삼바브라우저 {account} 프로필에서 {source_label} 에 로그인해 주세요. '
        f'그동안 {source_label} 주문은 결제하지 않고 기다렸다가, 로그인되면 다음 정각에 자동으로 다시 삽니다'
    )


def up_text(source_label: str, account: str) -> str:
    return f'✅ {source_label} 로봇 로그인 확인({account}) — 다음 정각부터 밀린 {source_label} 주문을 다시 결제합니다'
