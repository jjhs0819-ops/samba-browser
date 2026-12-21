"""무신사 반품 신청 실행기 — 삼바가 내준 반품행을 무신사 주문 화면에서 '단순 변심·수거 요청'으로 신청한다(2026-12-17).

흐름(5분 주기 스레드): 삼바 `GET /robot-returns`(호출이 곧 선점, 한 번에 1건) → `musinsa_order_return` 스크립트
(mode=return: 조건이 다 맞을 때만 누르고 상세를 되읽기) → `decide_return()` 순수 판정 → `POST …/result`
→ 텔레그램 카드 1통(성공·사람 넘김만).

원칙("확신 없으면 누르지 않는다"): 묶음(같은 무신사 주문번호 행 2개 이상)·상품줄 2개 이상·버튼 글자 다름·추가 결제 표시면
누르지 않고 사람에게. 구매 확정된 주문은 반품 버튼이 없어 사람(판매자 문의)에게.
스위치: 로봇 .env `SAMBA_AUTO_RETURN=true` + 삼바 설정 `musinsa_robot_return.enabled` 둘 다 켜져야 돈다.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from samba_agent.ops.source_cancel import resolve_profile
from samba_agent.sources import Source, Sources, default_sources
from samba_agent.wave.client import RobotReturnItem, WaveError

if TYPE_CHECKING:
    from samba_agent.ops.telegram import Level, TelegramNotifier
    from samba_agent.wave.client import WaveClient

_log = logging.getLogger(__name__)

DEFAULT_INTERVAL_S = 60.0
SCRIPT = 'musinsa_order_return'
SITE_ID = 'MUSINSA'
# [12-21] 소싱처 → (화면 스크립트, 이름). 삼바가 item.script·site_name 을 주면 그걸 따른다.
# 새 소싱처 스크립트는 musinsa_order_return 과 같은 결과 모양(found·items·state·clicked·after_state·fee·login·note)을 돌려준다.
SITE_SCRIPTS: dict[str, tuple[str, str]] = {SITE_ID: (SCRIPT, '무신사')}

OUT_REQUESTED = 'requested'
OUT_ALREADY = 'already'
OUT_CONFIRMED = 'purchase_confirmed'
OUT_NOT_READY = 'not_delivered'
OUT_BLOCKED = 'blocked'
OUT_FAILED = 'failed'

_CARDS: dict[str, tuple[Level, str, str]] = {
    OUT_REQUESTED: ('ok', '{site} 반품 신청함(단순 변심·수거 요청)', '반품카드에서 수거 확인'),
    OUT_ALREADY: ('ok', '{site} 반품 이미 신청돼 있음', '할 일 없음'),
    OUT_CONFIRMED: ('warn', '{site} 구매확정이라 반품 버튼 없음', '판매자 문의로 직접 반품'),
    OUT_BLOCKED: ('warn', '반품 신청 안 누름', '직접 신청'),
    OUT_FAILED: ('bad', '반품 신청 실패', '직접 신청'),
}


def site_of(item: RobotReturnItem) -> tuple[str | None, str]:
    """반품행 → (화면 스크립트 이름, 소싱처 이름). 스크립트를 모르면 None."""
    site = (item.source_site or '').strip().upper()
    known = SITE_SCRIPTS.get(site)
    script = (item.script or '').strip() or (known[0] if known else None)
    name = (item.site_name or '').strip() or (known[1] if known else site or '소싱처')
    return script, name


def decide_return(item: RobotReturnItem, screen: dict[str, object] | None) -> tuple[str, str]:
    """스크립트 결과 → (outcome, 사유). 스크립트 판정 글자는 site-scripts/musinsa_order_return.js 와 같다."""
    if not isinstance(screen, dict):
        return OUT_FAILED, '화면 못 읽음(스크립트 결과 없음)'
    note = str(screen.get('note') or '')[:200]
    if screen.get('login') is False:
        return OUT_FAILED, f'{site_of(item)[1]} 로그인 풀림'
    if not screen.get('found'):
        return OUT_FAILED, '주문 화면에 주문번호 없음'
    items = int(screen.get('items') or 0)
    if items != 1:
        return OUT_BLOCKED, f'{site_of(item)[1]} 주문 상품줄 {items}개'
    state = str(screen.get('state') or '')
    if screen.get('clicked'):
        if str(screen.get('after_state') or '') == 'already':
            fee = str(screen.get('fee') or '')
            return OUT_REQUESTED, f'반품비 {fee}원 차감' if fee else ''
        return OUT_FAILED, f'제출 뒤 반품 상태 확인 안 됨: {note}'
    if state == 'already':
        return OUT_ALREADY, ''
    if state == 'confirmed':
        return OUT_CONFIRMED, ''
    if state == 'not_delivered':
        return OUT_NOT_READY, ''
    return OUT_BLOCKED, note or f'화면 상태 {state or "모름"}'


class SourceReturner:
    """무신사 반품 신청 행을 받아 누르고 회신·알림까지 한 바퀴 도는 실행기."""

    def __init__(
        self,
        wave: WaveClient,
        run_script: Callable[[str, dict[str, object]], dict[str, object] | None],
        notify: TelegramNotifier,
        idle: Callable[[], bool],
        profiles: Callable[[str], list[str]],
        *,
        ensure_login: Callable[[Source, str], tuple[bool, str]],
        ledger_account: Callable[[str], str | None] = lambda source_order_no: None,
        sources: Sources | None = None,
    ) -> None:
        self._wave = wave
        self._run_script = run_script
        self._notify = notify
        self._idle = idle
        self._profiles = profiles
        self._ensure_login = ensure_login
        self._ledger_account = ledger_account
        self._sources = sources or default_sources()

    def run_once(self) -> list[str]:
        if not self._idle():
            return []
        try:
            items = self._wave.robot_returns(limit=1)
        except WaveError as e:
            _log.warning('반품 신청 목록을 받지 못했다: %s', e)
            return []
        done: list[str] = []
        for item in items:
            outcome, reason = self._handle(item)
            try:
                state = self._wave.post_robot_return_result(item.id, outcome, reason)
            except WaveError as e:
                _log.warning('반품 신청 결과 회신 실패 %s %s: %s', item.id, outcome, e)
                continue
            done.append(outcome)
            _log.info(
                '반품 신청 회신 %s %s → %s (%s) state=%s',
                item.order_number, item.sourcing_order_number, outcome, reason, state,
            )  # fmt: skip
            if state in ('done', 'stop'):
                self._announce(item, outcome, reason)
        return done

    def _handle(self, item: RobotReturnItem) -> tuple[str, str]:
        script, name = site_of(item)
        site = (item.source_site or '').strip().upper()
        src = self._sources.by_id(site)
        if src is None or not script:
            return OUT_BLOCKED, f'로봇이 반품 신청 화면을 모르는 소싱처({site or "없음"})'
        if item.bundle_count > 1:
            return OUT_BLOCKED, f'같은 {name} 주문번호 삼바 주문 {item.bundle_count}건(묶음)'
        profile = resolve_profile(
            src,
            item.account_username,
            self._profiles(src.id),
            self._ledger_account(item.sourcing_order_number),
        )
        if profile is None:
            return OUT_BLOCKED, '구매 계정을 정하지 못함'
        ok, detail = self._ensure_login(src, profile)
        if not ok:
            _log.warning('%s 로그인 실패 %s profile=%s: %s', name, item.order_number, profile, detail)
            return OUT_FAILED, f'{name} 로그인 실패({profile})'
        args: dict[str, object] = {
            'source_order_no': item.sourcing_order_number,
            'profile': profile,
            'mode': 'return',
        }
        screen = self._run_script(script, args)
        _log.info(
            '반품 신청 화면 %s %s %s',
            item.order_number, item.sourcing_order_number,
            json.dumps(screen, ensure_ascii=False) if screen is not None else 'null',
        )  # fmt: skip
        return decide_return(item, screen)

    def _announce(self, item: RobotReturnItem, outcome: str, reason: str) -> None:
        level, conclusion, todo = _CARDS.get(outcome, _CARDS[OUT_FAILED])
        name = site_of(item)[1]
        conclusion = conclusion.format(site=name)
        if outcome in (OUT_BLOCKED, OUT_FAILED) and reason:
            conclusion = f'{conclusion}: {reason}'
        if not self._notify.card(level, f'{item.order_number} · {name} 반품', conclusion, todo):
            _log.warning('텔레그램 카드 전송 실패 %s %s', item.order_number, outcome)

    def run_forever(
        self, should_stop: Callable[[], bool], interval_s: float = DEFAULT_INTERVAL_S
    ) -> None:
        while not should_stop():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 — 반품 고리는 죽지 않는다
                _log.exception('무신사 반품 신청 주기 실패')
            waited = 0.0
            while waited < interval_s and not should_stop():
                time.sleep(2.0)
                waited += 2.0
