"""무신사머니 자동 채우기 — 예약 실행용(사장님 2026-12-04 결정).

규칙
- nightly(매일 밤 10시): 잔액이 얼마든 계정마다 200만원까지 채우고 끝낸다.
- watch(30분마다): 어느 계정이든 잔액이 50만원 밑이면 텔레그램으로 알린 뒤 승인 없이 바로 200만원까지 채운다.
- 결제 전에 결제 폰 방해금지를 켜고, 끝나면(성공·실패 모두) 원래대로 되돌린다. 문자는 그대로 들어온다.

안전장치
- 한 번에 하나만 돈다(잠금 파일). 밤 10시 실행과 감시가 겹치면 뒤에 온 쪽은 그냥 끝낸다.
- 직전 결제가 '확인불가'거나 승인 단계에서 끝을 못 냈으면 결제하지 않고 텔레그램으로 사람 확인을 부른다.
- 직전 자동 채우기가 '중단'으로 끝났으면 사람이 --clear 로 풀 때까지 자동 결제를 하지 않는다(중복·연속 실패 방지).
- 폰을 못 찾거나 방해금지를 못 켜면 결제하지 않는다.
- 잔액을 못 읽으면 결제하지 않는다(watch 는 조용히 넘어가고, nightly 는 알린다).

실행: python -m samba_agent.ops.money_topup_auto --mode nightly|watch [--dry] [--clear]
     손 실행(시험·급할 때): --mode manual --max-count N  (임시 스크립트로 채우기를 직접 부르지 않는다)
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import os
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TARGET_KRW = 2_000_000
THRESHOLD_KRW = 500_000
LOCK_STALE_S = 4 * 3600  # 4시간 넘은 잠금은 죽은 실행으로 보고 치운다

M_NIGHTLY = 'nightly'
M_WATCH = 'watch'
M_MANUAL = 'manual'  # 사람이 장수를 정해 손으로 돌릴 때(시험·급할 때). 예약과 같은 길을 탄다(12-04 첫 시도 막힘 재발방지)
SAME_DAY_MARK = '이미 결제 성공'  # money_voucher_buy.preflight 의 '같은 날 막힘' 문구

Notify = Callable[[str, str, str, str], bool]  # (level, title, conclusion, todo)


def _root() -> Path:
    from samba_agent.ops import money_voucher_buy as buy

    return buy.ROOT


def won(v: int | None) -> str:
    return '못 읽음' if v is None else f'{v:,}원'


# ───────────────────────── 판단(순수 함수) ─────────────────────────


def last_pay_block(state: dict[str, Any]) -> str | None:
    """직전 결제 기록이 사람 확인이 필요한 상태면 그 사유. (같은 날 성공은 막지 않는다 — 자동 채우기는 하루 여러 번 돈다)"""
    pays = [r for r in state.get('runs', []) if r.get('stage') == 'pay']
    if not pays:
        return None
    last = pays[-1]
    if last.get('result') == '확인불가':
        return f'직전 결제({last.get("started_kst")})가 확인불가'
    if last.get('result') in (None, '') and last.get('step') in (
        'approving',
        'paying',
        'pin_done_retry',
    ):
        return f'직전 결제({last.get("started_kst")})가 승인 단계에서 끝나지 않음'
    return None


def decide(mode: str, plan: dict[str, Any], threshold: int = THRESHOLD_KRW) -> tuple[bool, str]:
    """잔액 계획을 보고 채울지 정한다. (채움 여부, 사유)"""
    bals: dict[str, int | None] = plan.get('balance') or {}
    total = int(plan.get('total') or 0)
    if not bals or any(v is None for v in bals.values()):
        return False, '잔액을 못 읽음'
    if total <= 0:
        return False, '이미 200만원 가까이 있음(1만원권도 넘침)'
    if mode == M_NIGHTLY:
        return True, '밤 10시 정기 채우기'
    if mode == M_MANUAL:
        return True, '손 실행(장수 지정)'
    low = {a: v for a, v in bals.items() if v is not None and v < threshold}
    if not low:
        return False, '50만원 밑인 계정 없음'
    return True, '잔액 50만원 밑: ' + ', '.join(f'{a} {won(v)}' for a, v in low.items())


# ───────────────────────── 잠금·상태 ─────────────────────────


@contextlib.contextmanager
def run_lock(path: Path, now: Callable[[], float] = time.time) -> Iterator[bool]:
    """잡았으면 True. 다른 실행이 쥐고 있으면 False(그대로 끝내면 된다)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            age = now() - path.stat().st_mtime
        except OSError:
            age = 0
        if age > LOCK_STALE_S:
            path.unlink(missing_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        yield False
        return
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield True
    finally:
        path.unlink(missing_ok=True)


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


# ───────────────────────── 실행 ─────────────────────────


def plan_args(max_count: int | None = None) -> list[str]:
    argv = ['--plan', '--no-slack']
    if max_count:
        argv += ['--max-count', str(max_count)]
    return argv


def fill_args(max_count: int | None = None) -> list[str]:
    """채우기 인자. 첫 장 --force-first 는 '같은 날 이미 결제' 막힘만 넘기는 용도로 **항상** 붙인다.
    확인불가·승인 미완은 Auto.run 의 last_pay_block 이 먼저 막고, 2장째부터는 채우기가 앞 장을 확인한 뒤에만 넘긴다.
    (12-04 손 실행 스크립트가 이걸 빠뜨려 2장 시험 첫 시도가 결제 0원으로 막혔다)"""
    argv = ['--force-first']
    if max_count:
        argv += ['--max-count', str(max_count)]
    return argv


def explain_reason(reason: str) -> str:
    """중단 사유를 사람이 바로 알아보게 다듬는다."""
    if SAME_DAY_MARK in reason:
        return f'같은 날 결제 막힘(결제 0원 — 자동 실행 설정 확인 필요): {reason}'
    return reason


def call_fill(argv: list[str]) -> dict[str, Any]:
    """money_topup_fill.main 을 같은 프로세스에서 부르고 마지막 줄 JSON 을 돌려준다."""
    from samba_agent.ops import money_topup_fill as fill

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fill.main(argv)
    out: dict[str, Any] = {}
    for line in reversed(buf.getvalue().strip().splitlines()):
        try:
            out = json.loads(line)
            break
        except ValueError:
            continue
    out['exit_code'] = rc
    return out


@dataclass
class Auto:
    mode: str
    notify: Notify
    plan_fn: Callable[[], dict[str, Any]]
    fill_fn: Callable[[], dict[str, Any]]
    pay_state_fn: Callable[[], dict[str, Any]]
    auto_state_path: Path
    dnd_shell_fn: Callable[[], Any]  # () -> Shell | None
    dnd_marker: Path
    dry: bool = False
    threshold: int = THRESHOLD_KRW

    def run(self) -> dict[str, Any]:
        from samba_agent.ops import phone_dnd

        state = load_json(self.auto_state_path)
        shell = self.dnd_shell_fn()

        # 지난 실행이 죽어 방해금지가 켜진 채 남았으면 먼저 되돌린다(잠금을 쥔 상태에서만 부르므로 채우기는 안 도는 중)
        if shell is not None and self.dnd_marker.exists():
            err = phone_dnd.restore(shell, self.dnd_marker)
            if err:
                self.notify(
                    'bad', '무신사머니: 방해금지 해제 실패', err, '폰 방해금지를 손으로 꺼 주세요'
                )

        if state.get('blocked'):
            # 막힘은 하루 한 번만 다시 알린다(30분마다 알림이 쏟아지지 않게)
            today = time.strftime('%Y-%m-%d')
            if self.mode == M_NIGHTLY and state.get('blocked_notified') != today:
                self.notify(
                    'bad',
                    '무신사머니 자동 채우기 멈춤 중',
                    f'지난 실행이 중단으로 끝나 자동 결제를 막아 둠: {state["blocked"]}',
                    '무신사 주문내역·카드 내역 확인 후 Claude 에게 "머니 막힘 풀어" 라고 말해 주세요',
                )
                state['blocked_notified'] = today
                save_json(self.auto_state_path, state)
            return {'result': '막힘', 'reason': state['blocked']}

        pay_block = last_pay_block(self.pay_state_fn())
        if pay_block:
            self._block(pay_block)
            return {'result': '막힘', 'reason': pay_block}

        plan = self.plan_fn()
        if plan.get('result') != '계획':
            reason = f'잔액 읽기 실패: {plan.get("reason") or plan.get("result")}'
            if self.mode == M_NIGHTLY:
                self.notify(
                    'warn',
                    '무신사머니 밤 10시 채우기 못 함',
                    reason,
                    '삼바브라우저가 켜져 있는지 확인해 주세요',
                )
            return {'result': '건너뜀', 'reason': reason}

        go, why = decide(self.mode, plan, self.threshold)
        if not go:
            if self.mode == M_NIGHTLY and why == '잔액을 못 읽음':
                self.notify(
                    'warn',
                    '무신사머니 밤 10시 채우기 못 함',
                    why,
                    '무신사 로그인 상태를 확인해 주세요',
                )
            return {'result': '건너뜀', 'reason': why, 'balance': plan.get('balance')}

        bal_line = ', '.join(f'{a} {won(v)}' for a, v in (plan.get('balance') or {}).items())
        count = int(plan.get('total') or 0)
        amount = int(plan.get('need') or 0)
        today = time.strftime('%Y-%m-%d')
        if self.mode == M_WATCH and state.get('exhausted_on') == today:
            # 오늘 이미 구매 계정 모두 구매수량 초과 — 30분마다 다시 누르지 않는다(밤 10시 정기 실행이 다시 본다)
            return {
                'result': '건너뜀',
                'reason': '오늘 구매 계정 모두 구매수량 초과',
                'balance': plan.get('balance'),
            }
        if self.dry:
            # 시험 실행은 텔레그램을 보내지 않는다(12-04 시험 때 '지금 채웁니다'가 실제로 나가 헷갈렸다)
            return {'result': '시험(결제 안 함)', 'reason': why, 'plan': plan}
        if self.mode == M_WATCH:
            self.notify(
                'warn',
                '무신사머니 잔액 부족 — 지금 채웁니다',
                f'{why}\n현재 {bal_line}\n200만원까지 {amount:,}원(예상 {count}장, 큰 금액권부터) 승인 없이 결제 시작',
                '할 일 없음 — 끝나면 결과를 다시 보냅니다',
            )

        if shell is None:
            self.notify(
                'bad',
                '무신사머니 채우기 못 함',
                '결제 폰을 찾지 못함',
                '갤럭시가 윈도우PC에 꽂혀 있는지 확인해 주세요',
            )
            return {'result': '중단', 'reason': '폰 없음'}

        def dnd_report(msg: str) -> None:
            self.notify(
                'bad', '무신사머니: 방해금지 해제 실패', msg, '폰 방해금지를 손으로 꺼 주세요'
            )

        with phone_dnd.during(shell, self.dnd_marker, dnd_report) as dnd_err:
            if dnd_err:
                self.notify(
                    'bad',
                    '무신사머니 채우기 못 함',
                    dnd_err,
                    '폰 화면이 켜지는지·USB 연결을 확인해 주세요',
                )
                return {'result': '중단', 'reason': dnd_err}
            out = self.fill_fn()

        start = out.get('start_balance') or plan.get('balance') or {}
        end = out.get('end_balance') or {}
        lines = '\n'.join(f'{a}: {won(start.get(a))} → {won(end.get(a))}' for a in start)
        paid = int(out.get('paid') or 0)
        paid_won = int(out.get('paid_won') or 0)
        if out.get('result') == '전부 막힘':
            # 사람 일은 없다 — 다음 정기 실행 때 다시. 자동 결제를 막지 않는다
            seen = out.get('limit_seen') or []
            failed = out.get('login_failed') or {}
            self.notify(
                'warn',
                '무신사머니: 구매 계정 모두 구매수량 초과',
                f'{lines}\n결제 {paid}장({paid_won:,}원) · 구매 계정 '
                + ', '.join(out.get('buyers') or [])
                + ' 모두 살 수 있는 종류 없음'
                + (
                    '\n로그인 못 한 계정: ' + ', '.join(f'{k}({v})' for k, v in failed.items())
                    if failed
                    else ''
                )
                + (f'\n무신사 창 문구: {str(seen[0])[:120]}' if seen else '')
                + ' · 방해금지 해제함',
                '할 일 없음 — 내일 밤 10시에 다시 시도합니다'
                if not failed
                else '로그인 못 한 계정을 키마스터에서 확인해 주세요',
            )
            state.update(
                exhausted_on=today,
                last={
                    'mode': self.mode,
                    'result': '전부 막힘',
                    'paid': paid,
                    'at': time.strftime('%Y-%m-%d %H:%M'),
                },
            )
            save_json(self.auto_state_path, state)
            return out
        if out.get('result') == '완료':
            self.notify(
                'ok',
                '무신사머니 채우기 끝',
                f'{lines}\n결제 {paid}장({paid_won:,}원) · 방해금지 해제함',
                '할 일 없음',
            )
            state.update(
                last={
                    'mode': self.mode,
                    'result': '완료',
                    'paid': paid,
                    'at': time.strftime('%Y-%m-%d %H:%M'),
                }
            )
            save_json(self.auto_state_path, state)
        else:
            reason = explain_reason(str(out.get('reason') or out.get('result') or '알 수 없음'))[
                :240
            ]
            self._block(reason, extra=f'{lines}\n결제 {paid}장 · 방해금지 해제함')
        return out

    def _block(self, reason: str, extra: str = '') -> None:
        state = load_json(self.auto_state_path)
        state['blocked'] = reason
        state['blocked_notified'] = time.strftime('%Y-%m-%d')
        save_json(self.auto_state_path, state)
        self.notify(
            'bad',
            '무신사머니 채우기 중단 — 자동 결제 멈춤',
            (extra + '\n' if extra else '') + f'사유: {reason}',
            '무신사 주문내역·카드 내역 확인 후 Claude 에게 "머니 막힘 풀어" 라고 말해 주세요',
        )


SLACK_EMOJI = {'ok': '✅', 'warn': '⚠️', 'bad': '⛔'}
ENV_SLACK_TOKEN = (
    'SAMBA_MONEY_SLACK_TOKEN'  # 무신사머니 전용 슬랙 봇 토큰(사장님이 만든 새 봇, 2026-12-11)
)
ENV_SLACK_CHANNEL = 'SAMBA_MONEY_SLACK_CHANNEL'  # 그 봇을 초대한 새 채널 이름 또는 id


def slack_card(token: str, channel: str, post: Callable[..., Any] | None = None) -> Notify:
    """무신사머니 전용 슬랙 채널 카드 알림. 실패해도 채우기는 멈추지 않는다(False)."""

    def send(level: str, title: str, conc: str, todo: str) -> bool:
        text = f'{SLACK_EMOJI.get(level, "•")} *{title}*\n{conc}\n👉 {todo}'
        try:
            if post is not None:
                r = post(token, channel, text)
            else:
                import httpx

                r = httpx.post(
                    'https://slack.com/api/chat.postMessage',
                    headers={'Authorization': f'Bearer {token}'},
                    json={'channel': channel, 'text': text},
                    timeout=15,
                ).json()
            ok = bool(isinstance(r, dict) and r.get('ok'))
            if not ok:
                log.warning(
                    '무신사머니 슬랙 알림 실패: %s', r.get('error') if isinstance(r, dict) else r
                )
            return ok
        except Exception as e:  # noqa: BLE001
            log.warning('무신사머니 슬랙 알림 오류: %s', type(e).__name__)
            return False

    return send


def make_notify() -> Notify:
    """무신사머니 전용 슬랙(설정돼 있으면) — 없으면 텔레그램 카드, 그것도 없으면 로그로만."""
    token = os.environ.get(ENV_SLACK_TOKEN, '').strip()
    channel = os.environ.get(ENV_SLACK_CHANNEL, '').strip()
    if token and channel:
        return slack_card(token, channel)
    try:
        from samba_agent.ops.telegram import TelegramNotifier
        from samba_agent.settings import load_settings

        s = load_settings()
        if s.telegram_bot_token and s.telegram_chat_id:
            tn = TelegramNotifier(s.telegram_bot_token.get_secret_value(), s.telegram_chat_id)
            return lambda level, title, conc, todo: tn.card(level, title, conc, todo)  # type: ignore[arg-type]
    except Exception:
        log.warning('텔레그램 설정을 못 읽음 — 로그로만 남김', exc_info=True)

    def to_log(level: str, title: str, conc: str, todo: str) -> bool:
        log.warning('[%s] %s | %s | %s', level, title, conc, todo)
        return False

    return to_log


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description='무신사머니 자동 채우기(밤 10시 정기 / 50만원 밑 감시)'
    )
    ap.add_argument('--mode', choices=(M_NIGHTLY, M_WATCH, M_MANUAL), required=False)
    ap.add_argument(
        '--max-count', type=int, default=None, help='이번에 살 최대 장수(manual 은 꼭 적는다)'
    )
    ap.add_argument('--threshold', type=int, default=THRESHOLD_KRW)
    ap.add_argument('--dry', action='store_true', help='잔액·판단만, 결제·방해금지 안 함')
    ap.add_argument(
        '--clear', action='store_true', help='중단으로 막힌 자동 결제를 푼다(사람이 확인한 뒤)'
    )
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)

    from samba_agent.ops import money_voucher_buy as buy
    from samba_agent.ops import phone_dnd

    root = _root()
    auto_state = root / 'output' / 'money_topup_auto_state.json'
    if a.clear:
        st = load_json(auto_state)
        was = st.pop('blocked', None)
        st.pop('blocked_notified', None)
        save_json(auto_state, st)
        print(json.dumps({'result': '풀림', 'was': was}, ensure_ascii=False))
        return 0
    if not a.mode:
        ap.error('--mode 가 필요합니다')
    if a.mode == M_MANUAL and not (a.max_count and a.max_count > 0):
        ap.error('manual 은 --max-count(장수)가 필요합니다')

    with run_lock(root / 'output' / 'money_topup_auto.lock') as got:
        if not got:
            print(
                json.dumps(
                    {'result': '건너뜀', 'reason': '다른 채우기가 도는 중'}, ensure_ascii=False
                )
            )
            return 0
        auto = Auto(
            mode=a.mode,
            notify=make_notify(),
            plan_fn=lambda: call_fill(plan_args(a.max_count)),
            fill_fn=lambda: call_fill(fill_args(a.max_count)),
            pay_state_fn=lambda: buy.load_state(buy.STATE_PATH),
            auto_state_path=auto_state,
            dnd_shell_fn=lambda: None if a.dry else phone_dnd.adb_shell_for(),
            dnd_marker=phone_dnd.default_marker_path(),
            dry=a.dry,
            threshold=a.threshold,
        )
        out = auto.run()
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0 if out.get('result') in ('완료', '건너뜀', '시험(결제 안 함)', '전부 막힘') else 4


if __name__ == '__main__':
    raise SystemExit(main())
