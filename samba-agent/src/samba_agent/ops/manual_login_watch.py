"""사람만 로그인하는 소싱처(sources.yaml `manual_login`, 지금은 롯데온) 로봇 프로필 로그인 지킴이(2026-12-21).

30분마다(윈도우 예약작업) 로봇 프로필로 회원 전용 페이지를 열어 로그인 여부만 본다 — 아이디·비번은 넣지 않는다.
- 풀렸으면: login_state 에 '풀림'을 적고(자동 수집이 그 소싱처 주문을 접수하지 않고 기다린다) 슬랙에 한 번 알린다
  (그 뒤 6시간마다 다시).
- 다시 로그인됐으면: '로그인됨'을 적고(다음 정각부터 밀린 주문을 다시 접수) 슬랙에 복구를 알린다.
- 한 번 '안 됨'으로 읽히면 20초 뒤 한 번 더 본다(페이지가 덜 뜬 헛경보 방지).
- 1시간 안팎마다 회원 페이지를 여는 것 자체가 로그인 유지 기간을 늘리는지는 미확인 — 기록(manual-login-watch.log)으로 본다.

실행: python -m samba_agent.ops.manual_login_watch
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from samba_agent.agents.base import split_page_dialogs
from samba_agent.ops import login_state
from samba_agent.ops.lottehome_partners import BridgeBusy, call_until_free
from samba_agent.sources import Source, default_sources

LANE = 'login-watch'
RECHECK_WAIT_S = 20
KST = dt.timezone(dt.timedelta(hours=9))
LOG_FILE = 'manual-login-watch.log'

Tool = Callable[..., dict[str, Any]]
Post = Callable[[str], bool]


def log(msg: str) -> None:
    line = f'{dt.datetime.now(KST):%m-%d %H:%M:%S} {msg}'
    print(line)
    try:
        with open(login_state._dir() / LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def bridge() -> Tool:
    from samba_agent.settings import Settings

    s = Settings()
    headers = {'X-Samba-Token': s.bridge_token.get_secret_value(), 'X-Samba-Lane': LANE}
    client = httpx.Client(timeout=100)

    def call(name: str, /, **args: Any) -> dict[str, Any]:
        return call_until_free(
            lambda: client.post(f'{s.bridge_url}/tool/{name}', headers=headers, json={'args': args})
        )

    return call


def _webhook() -> str:
    """운영 .env.vm 의 슬랙 웹훅 주소 — 삼바 로그인 알림과 같은 채널(값은 출력하지 않는다)."""
    path = Path(os.environ.get('LOGIN_WATCH_SLACK_ENV', r'C:\samba-local\config\.env.vm'))
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        return ''
    env: dict[str, str] = {}
    for ln in lines:
        if '=' in ln and not ln.lstrip().startswith('#'):
            k, v = ln.split('=', 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    url = env.get('SLACK_OPS_WEBHOOK') or env.get('SLACK_WEBHOOK_URL') or ''
    return url if url.startswith('https://hooks.slack.com/') else ''


def slack_poster() -> Post:
    """운영 슬랙 채널에 올린다. 보냈으면 True. 설정이 없거나 실패해도 멈추지 않는다."""
    url = _webhook()

    def post(text: str) -> bool:
        if not url:
            log('슬랙 설정 없음 — 알림 못 보냄')
            return False
        try:
            r = httpx.post(url, json={'text': text}, timeout=15)
        except httpx.HTTPError as e:
            log(f'슬랙 알림 실패: {type(e).__name__}')
            return False
        if r.status_code != 200:
            log(f'슬랙 알림 실패: {r.status_code}')
            return False
        return True

    return post


def check_once(tool: Tool, src: Source, account: str) -> tuple[bool | None, str]:
    """(로그인됨?, 메모). 스크립트를 못 돌렸으면 None — 이때는 상태를 바꾸지 않는다."""
    try:
        r = tool('run_script', name=src.signed_in_script, args=json.dumps({'profile': account}, ensure_ascii=False))
    except (BridgeBusy, httpx.HTTPError) as e:
        return None, f'브릿지 오류: {type(e).__name__}'
    text = str(r.get('result', ''))
    if not r.get('ok', True) or text.startswith('error'):
        return None, text[:120]
    body = split_page_dialogs(text)[0]
    try:
        out = json.loads(body)
    except ValueError:
        return None, f'결과를 못 읽음: {body[:80]}'
    if not isinstance(out, dict):
        return None, '결과 모양이 다름'
    return out.get('signed_in') is True, str(out.get('note') or '')


def watch_source(tool: Tool, post: Post, src: Source, sleep: Callable[[float], None] = time.sleep) -> str:
    account = src.buy_accounts[0] if src.buy_accounts else 'default'
    ok, note = check_once(tool, src, account)
    if ok is False:
        sleep(RECHECK_WAIT_S)
        ok, note = check_once(tool, src, account)
    if ok is None:
        log(f'{src.label}({account}) 확인 못 함 — 상태 그대로: {note}')
        return 'unknown'
    event = login_state.mark(src.id, ok, account=account, note=note or ('지킴이 확인' if ok else ''))
    state = '로그인됨' if ok else f'로그인 풀림({note})'
    log(f'{src.label}({account}) {state}' + (f' → 슬랙 {event}' if event else ''))
    if event == 'down':
        if post(login_state.down_text(src.label, account, login_state.get(src.id).get('since'))) is False:
            login_state.forget_alert(src.id)  # 못 보냈으면 다음 회차에 다시 알린다
    elif event == 'up':
        post(login_state.up_text(src.label, account))
    return 'ok' if ok else 'down'


def main() -> int:
    sources = [s for s in default_sources() if s.manual_login and s.status == 'active']
    if not sources:
        log('지킬 소싱처 없음(manual_login 행 없음)')
        return 0
    tool = bridge()
    post = slack_poster()
    for src in sources:
        watch_source(tool, post, src)
    return 0


if __name__ == '__main__':
    sys.exit(main())
