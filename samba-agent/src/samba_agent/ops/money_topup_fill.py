"""무신사머니 계정을 200만원까지 채운다.

★2026-12-11 사장님 지시로 바뀜: 상품권 9종류를 큰 금액부터, 선물하기 뒤 '구매수량 초과' 창이 뜰 때까지 사고
다음 종류로. 9종류가 다 막히면 다음 구매 계정(SAMBA_MONEY_BUYERS)으로. 산 것은 전부 대상 계정에 링크로 넣는다(RotatingFiller).
아래는 예전(7만원권 1종류·Filler) 설명 — Filler 는 시험용으로만 남아 있다.

예전: 무신사머니 두 계정(edelvise06 → cannonfort)을 200만원까지 7만원권으로 채운다.

사장님 지시(2026-12-01). 실행: `bash tmp/mvb/py.sh -m samba_agent.ops.money_topup_fill [--plan] [--max-count N]`

- 계정마다 잔액을 읽어 장수 = (2,000,000 − 잔액) // 70,000 (200만원을 넘기지 않는다).
- 한 장마다: money_voucher_buy pay(구매는 항상 edelvise06, 받는 분 이름은 환경변수) → 결제됨이면 대상 계정에 등록 → 잔액 +70,000 확인.
- 보내는 방식 기본은 '링크로 보내기'(--send-via link): 결제한 주문의 선물 링크를 주문 상세 API 에서 얻어 대상 계정
  프로필로 열고 [등록하기](money_voucher_redeem.redeem_link_once). 폰 카카오톡은 열지 않는다.
  '연락처로 보내기'(--send-via contact)는 예전대로 알림톡 번호를 폰에서 읽는다(대기 기본 900초 — 알림톡이 9분 늦은 적 있음).
- 한 장이 '미결제로 확인'(안됨·헥토만·승인 단계 전 중단)이면 멈추지 않고 30초 쉬고 같은 계정의 다음 장으로 넘어간다.
  연속 3번이면 멈춘다. '확인불가'(결제 여부 모름)는 2분 뒤 상품권 주문내역으로 한 번 더 판정해 새 주문이 없으면
  미결제로 보고 이어가고(새 주문이 있으면 결제됨으로 등록까지), 그래도 모르면 멈춘다.
  결제는 됐는데 등록 실패·잔액 불일치면 즉시 멈춘다.
- 실패한 장의 사유(pay 요약의 reason·phone_detail·phone_steps 마지막 3줄 — 이미 가려진 값)를 슬랙 한 줄과 최종 JSON 에 남긴다.
- 한 장이 끝날 때마다 output/money_topup_fill_progress.jsonl 에 한 줄(시각·계정·주문번호·결과·잔액)을 덧붙인다.
- pay 의 '같은 날 성공 기록' 막힘은 이 드라이버가 직전 결제 장의 결제·등록을 확인했을 때만 --force 로 넘긴다
  (첫 장은 --force-first 를 사람이 준 경우만).
- 시작·장마다·끝에 #samba-wave 로 한 줄씩 알린다. 상품권 번호는 끝 4자리만, 링크는 호스트·경로 앞부분만.

하네스 주문처리를 멈추는 일은 하지 않는다(보고만): samba-agent/PAUSE 파일은 ensure-order-harness.ps1 의 재기동만 막고,
슬랙 '수집 중지'는 새 주문 수집만 멈춘다. 결제 승인은 폰 잠금(공용 → phone.lock)으로 하네스 폰 작업과 순서를 맞춘다.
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
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from samba_agent.ops import money_voucher_buy as buy
from samba_agent.ops import money_voucher_redeem as redeem

log = logging.getLogger(__name__)

TARGET_KRW = 2_000_000
AMOUNT_KRW = buy.AMOUNT_KRW
# 채울 계정(순서대로) — 우리 계정이 정해지면 SAMBA_MONEY_ACCOUNTS(쉼표)로 준다. 없으면 원작자 값
DEFAULT_ACCOUNTS = redeem.ACCOUNTS
DEFAULT_MAX_COUNT = 30
DEFAULT_SEND_VIA = 'link'
CONTACT_WAIT_S = 900.0  # 연락처로 보내기 — 알림톡 번호를 기다릴 초(9분 늦게 온 적 있음)
PAID_RESULTS = (buy.R_SUCCESS, buy.R_PAID)
NOT_PAID_REST_S = 30.0  # 미결제 확인 뒤 다음 장까지 쉬는 초
UNKNOWN_RECHECK_S = 120.0  # 확인불가 뒤 주문내역을 다시 읽기까지 기다리는 초
MAX_FAIL_STREAK = 3  # 미결제가 연속 이만큼이면 멈춘다
PROGRESS_PATH = buy.ROOT / 'output' / 'money_topup_fill_progress.jsonl'

# pay 결과 분류
P_PAID = 'paid'  # 결제됨(주문번호 있음)
P_NOT_PAID = 'not_paid'  # 결제 안 됨이 확인됨 — 다음 장으로
P_UNKNOWN = 'unknown'  # 결제 여부 모름 — 주문내역 재판정
P_BLOCKED = 'blocked'  # 결제를 시작도 못 하게 막힘(같은 날 기록 등) — 다시 해도 같으니 멈춘다


# ───────────────────────── 순수 함수 ─────────────────────────


def count_for(balance: int | None, target: int = TARGET_KRW, amount: int = AMOUNT_KRW) -> int:
    """채울 장수 — 목표를 넘기지 않는다. 잔액을 못 읽으면 0."""
    if balance is None or balance < 0:
        return 0
    return max(0, (target - balance) // amount)


def plan_counts(
    balances: dict[str, int | None], accounts: list[str], max_count: int
) -> dict[str, int]:
    """계정 순서대로 장수를 나누되 합이 max_count 를 넘지 않게."""
    left = max(0, max_count)
    out: dict[str, int] = {}
    for acc in accounts:
        n = min(count_for(balances.get(acc)), left)
        out[acc] = n
        left -= n
    return out


def parse_pay_summary(stdout: str) -> dict[str, Any]:
    """money_voucher_buy.main 이 마지막 줄에 찍는 요약 JSON. 못 읽으면 빈 dict."""
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith('{'):
            try:
                v = json.loads(line)
                return v if isinstance(v, dict) else {}
            except ValueError:
                continue
    return {}


def pay_stop_reason(summary: dict[str, Any]) -> str | None:
    """pay 결과가 '결제됨'으로 확인되지 않았으면 그 사유(한 줄)."""
    res = summary.get('result')
    if res in PAID_RESULTS:
        if not summary.get('order_no'):
            return f'결제 {res} 인데 주문번호 없음'
        return None
    return f'결제 {res or "결과 없음"}' + (
        f' — {summary.get("reason")}' if summary.get('reason') else ''
    )


def classify_pay(summary: dict[str, Any]) -> str:
    """pay 요약 → P_PAID / P_NOT_PAID / P_UNKNOWN / P_BLOCKED.

    '중단'은 결제 승인 단계에 들어가기 전에 멈춘 것만 미결제로 본다(승인 단계에서 멈췄으면 모름).
    '헥토만 나옴'은 결제창을 닫고 끝난 것이라 미결제.
    """
    res = summary.get('result')
    if res in PAID_RESULTS:
        return P_PAID if summary.get('order_no') else P_UNKNOWN
    if res == buy.R_NOT_PAID or res == buy.R_HECTO_ONLY:
        return P_NOT_PAID
    if res == buy.R_ABORT:
        step = summary.get('last_step')
        if step == 'preflight':
            return P_BLOCKED
        if step in buy.APPROVAL_STEPS:
            return P_UNKNOWN
        return P_NOT_PAID
    return P_UNKNOWN  # 확인불가·결과 없음·모르는 값


def failure_detail(summary: dict[str, Any]) -> dict[str, Any]:
    """실패한 장의 사유 — pay 요약의 reason·phone_detail·phone_steps 마지막 3줄(이미 가려진 값, 한 번 더 가린다)."""
    steps = summary.get('phone_steps') or []
    last3: list[str] = []
    for s in steps[-3:]:
        if isinstance(s, (list, tuple)) and len(s) >= 2:
            last3.append(f'{redeem.scrub(str(s[0]))[:80]} {"✓" if s[1] else "✗"}')
        else:
            last3.append(redeem.scrub(str(s))[:80])
    return {
        'result': summary.get('result'),
        'reason': redeem.scrub(str(summary.get('reason') or ''))[:200],
        'phone_detail': redeem.scrub(str(summary.get('phone_detail') or ''))[:200],
        'phone_steps': last3,
        'last_step': summary.get('last_step'),
    }


def failure_line(d: dict[str, Any]) -> str:
    """failure_detail → 슬랙 한 줄."""
    parts = [f'결제 {d.get("result") or "결과 없음"}']
    if d.get('reason'):
        parts.append(str(d['reason'])[:120])
    if d.get('phone_detail'):
        parts.append('폰: ' + str(d['phone_detail'])[:80])
    if d.get('phone_steps'):
        parts.append('단계: ' + ' / '.join(d['phone_steps']))
    return ' · '.join(parts)


def rejudge_by_history(
    pay_summary: dict[str, Any],
    read_orders: Callable[[], list[str] | None],
    state_path: Path = buy.STATE_PATH,
) -> tuple[str, str | None]:
    """'확인불가' 장을 상품권 주문내역으로 다시 판정 → (결제됨|안됨|확인불가, 주문번호).

    pay 상태 파일의 그 실행(run_id)에서 결제 전 기준 목록(baseline)·결제하기 시각을 읽어 buy.judge_paid 로 본다.
    판정이 나면(결제됨·안됨) 그 실행 기록의 결과를 고쳐 다음 pay 의 '직전 실행 확인불가' 막힘을 푼다.
    """
    run_id = pay_summary.get('run_id')
    runs = [r for r in buy.load_state(state_path).get('runs', []) if r.get('run_id') == run_id]
    if not run_id or not runs:
        return buy.R_UNKNOWN, None
    run = runs[-1]
    since_raw = run.get('pay_click_kst') or run.get('started_kst')
    try:
        since = datetime.fromisoformat(str(since_raw))
    except ValueError:
        return buy.R_UNKNOWN, None
    baseline = run.get('baseline')
    verdict, no = buy.judge_paid(
        read_orders(), baseline if isinstance(baseline, list) else None, since
    )
    if verdict in (buy.R_PAID, buy.R_NOT_PAID):
        fixed = dict(run)
        fixed.update(
            result=verdict,
            order_no=no,
            reason=f'{run.get("reason") or "확인불가"} → 채우기 재판정(주문내역): {verdict}',
            step='done',
        )
        buy.save_run(state_path, fixed)
    return verdict, no


def append_progress(path: Path | None, entry: dict[str, Any]) -> None:
    """진행 한 줄(JSON)을 덧붙인다. 실패해도 채우기는 멈추지 않는다."""
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + '\n')
    except OSError as e:
        log.warning('진행 기록 실패: %s', e)


# ───────────────────────── 실행 ─────────────────────────


def run_pay(force: bool, send_via: str) -> dict[str, Any]:
    """money_voucher_buy pay 1장(같은 프로세스). 요약 JSON 을 돌려준다."""
    argv = ['--stage', 'pay', '--send-via', send_via]
    if force:
        argv.append('--force')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = buy.main(argv)
    out = parse_pay_summary(buf.getvalue())
    out.setdefault('result', None)
    out['exit_code'] = rc
    return out


@dataclass
class Filler:
    """장수 계산 → (결제 → 등록 → 잔액 확인) 반복. 미결제로 확인된 장은 건너뛰고, 결제된 장이 어긋나면 그 자리에서 멈춘다."""

    reg: (
        Any  # redeem.Registrar 같은 것: balance(account) / voucher_link / submit_link / close_all …
    )
    phone: Any  # contact 일 때만: redeem.PhoneSide 같은 것(read_all / wait_new). link 면 None
    notify: Any  # buy.Notifier 같은 것: post(text)
    accounts: list[str]
    max_count: int
    pay: Callable[[bool], dict[str, Any]]
    send_via: str = DEFAULT_SEND_VIA
    redeem_fn: Callable[..., redeem.RedeemResult] = redeem.redeem_once
    redeem_link_fn: Callable[..., redeem.RedeemResult] = redeem.redeem_link_once
    # 확인불가 재판정: pay 요약 → (판정, 주문번호). None 이면 재판정 없이 멈춘다
    rejudge: Callable[[dict[str, Any]], tuple[str, str | None]] | None = None
    force_first: bool = False
    wait_s: float = CONTACT_WAIT_S
    state_path: Path = redeem.STATE_PATH
    progress_path: Path | None = PROGRESS_PATH
    sleep: Callable[[float], None] = time.sleep
    not_paid_rest_s: float = NOT_PAID_REST_S
    unknown_recheck_s: float = UNKNOWN_RECHECK_S
    max_fail_streak: int = MAX_FAIL_STREAK
    used: set[str] = field(default_factory=set)
    start_bal: dict[str, int | None] = field(default_factory=dict)
    end_bal: dict[str, int | None] = field(default_factory=dict)
    orders: list[str] = field(default_factory=list)
    failures: list[dict[str, Any]] = field(default_factory=list)
    paid: int = 0
    stopped: str | None = None

    def stop(self, why: str) -> None:
        self.stopped = why
        self.notify.post(f'⛔ 채우기 중단 — {why}')

    def progress(
        self, account: str, order_no: str | None, result: str, balance: int | None, **kw: Any
    ) -> None:
        append_progress(
            self.progress_path,
            {
                'at': buy.now_kst().isoformat(timespec='seconds'),
                'account': account,
                'order_no': order_no,
                'result': result,
                'balance': balance,
                **kw,
            },
        )

    def _redeem(self, acc: str, order_no: str) -> redeem.RedeemResult:
        if self.send_via == 'link':
            return self.redeem_link_fn(
                self.reg, acc, order_no, state_path=self.state_path, notify=None
            )
        return self.redeem_fn(
            self.reg,
            self.phone,
            acc,
            set(self.used),
            state_path=self.state_path,
            wait_s=self.wait_s,
            notify=None,
        )

    def _settle_unknown(self, ps: dict[str, Any], n: int, acc: str) -> tuple[str, str | None]:
        """확인불가 장 — 2분 뒤 주문내역으로 다시 판정 → (P_PAID|P_NOT_PAID|P_UNKNOWN, 주문번호)."""
        if self.rejudge is None:
            return P_UNKNOWN, None
        self.notify.post(
            f'{n}장째({acc}) 결제 확인불가 — {int(self.unknown_recheck_s)}초 뒤 상품권 주문내역으로 다시 판정'
        )
        self.sleep(self.unknown_recheck_s)
        try:
            verdict, no = self.rejudge(ps)
        except Exception as e:  # noqa: BLE001 — 재판정 오류는 '모름'으로(멈춘다)
            log.warning('재판정 오류: %s', type(e).__name__)
            return P_UNKNOWN, None
        if verdict == buy.R_PAID and no:
            return P_PAID, str(no)
        if verdict == buy.R_NOT_PAID:
            return P_NOT_PAID, None
        return P_UNKNOWN, None

    def _fail(self, ps: dict[str, Any], acc: str, n: int, kind: str) -> dict[str, Any]:
        d = failure_detail(ps)
        d.update(card=n, account=acc, kind=kind, run_id=ps.get('run_id'))
        self.failures.append(d)
        self.progress(
            acc, ps.get('order_no'), kind, self.end_bal.get(acc), reason=failure_line(d)[:300]
        )
        return d

    def run(self) -> dict[str, Any]:
        for acc in self.accounts:
            self.start_bal[acc] = self.reg.balance(acc)
        missing = [a for a in self.accounts if self.start_bal[a] is None]
        counts = plan_counts(self.start_bal, self.accounts, self.max_count)
        self.end_bal = dict(self.start_bal)
        self.notify.post(
            '채우기 시작 — '
            + ', '.join(
                f'{a} {self._won(self.start_bal[a])} → {counts[a]}장' for a in self.accounts
            )
            + f' (최대 {self.max_count}장, {buy.SEND_VIA.get(self.send_via, self.send_via)})'
        )
        if missing:
            self.stop(f'잔액을 못 읽음: {", ".join(missing)}')
            return self.summary(counts)
        if sum(counts.values()) == 0:
            return self.summary(counts)
        if self.send_via != 'link':
            # 방에 이미 있는 번호는 이번 결제 것이 아니다 — 기준으로 빼 둔다(끝 4자리만)
            try:
                self.used |= {v.last4 for v in self.phone.read_all()}
            except redeem.RedeemError as e:
                self.stop(f'시작 전 알림톡 번호 기준 읽기 실패: {e}')
                return self.summary(counts)
        total = sum(counts.values())
        confirmed_prev = False  # 직전 결제 장의 결제·등록·잔액을 확인했는가(→ 다음 pay --force)
        streak = 0  # 연속 미결제 수
        for acc in self.accounts:
            bal = self.start_bal[acc]
            assert bal is not None
            done = 0
            while done < counts[acc]:
                if count_for(bal) < 1:
                    break
                n = self.paid + 1
                self.notify.post(f'{n}/{total}장 결제 시작 → {acc} (잔액 {bal:,}원)')
                ps = self.pay(confirmed_prev or self.force_first)
                kind = classify_pay(ps)
                order_no = str(ps['order_no']) if kind == P_PAID else None
                if kind == P_UNKNOWN:
                    kind, order_no = self._settle_unknown(ps, n, acc)
                    if kind == P_UNKNOWN:
                        d = self._fail(ps, acc, n, '확인불가')
                        self.stop(
                            f'{n}장째({acc}) 결제 여부 모름(재판정도 확인불가) — {failure_line(d)}'
                        )
                        return self.summary(counts)
                if kind == P_BLOCKED:
                    d = self._fail(ps, acc, n, '막힘')
                    self.stop(f'{n}장째({acc}) 결제 시작 전 막힘 — {failure_line(d)}')
                    return self.summary(counts)
                if kind == P_NOT_PAID:
                    streak += 1
                    d = self._fail(ps, acc, n, '미결제')
                    if streak >= self.max_fail_streak:
                        self.stop(f'미결제 연속 {streak}번 — 마지막: {failure_line(d)}')
                        return self.summary(counts)
                    self.notify.post(
                        f'{n}장째({acc}) 미결제 확인 — {failure_line(d)} · '
                        f'{int(self.not_paid_rest_s)}초 뒤 다음 장(연속 {streak}/{self.max_fail_streak})'
                    )
                    self.sleep(self.not_paid_rest_s)
                    continue
                # 결제됨
                assert order_no is not None
                streak = 0
                self.orders.append(order_no)
                self.paid += 1
                done += 1
                confirmed_prev = False  # 이 장 등록·잔액까지 확인돼야 다음 장 --force
                res = self._redeem(acc, order_no)
                if res.last4:
                    self.used.add(res.last4)
                if res.after is not None:
                    self.end_bal[acc] = res.after
                if not res.ok:
                    self.progress(
                        acc, order_no, f'등록 {res.result}', res.after, reason=res.reason[:200]
                    )
                    self.stop(
                        f'{n}장째 주문 {order_no} 결제됨, {acc} 등록 {res.result}: {res.reason}'
                    )
                    return self.summary(counts)
                if res.before is not None and res.before != bal:
                    # 등록 직전 잔액이 바뀌어 있었다(다른 결제·등록) — 판정은 등록 전·후 차이로 했으니 진행, 알림만
                    self.notify.post(f'참고: {acc} 등록 직전 잔액 {res.before:,} ≠ 예상 {bal:,}')
                bal = int(res.after)  # type: ignore[arg-type]
                self.end_bal[acc] = bal
                confirmed_prev = True
                self.progress(acc, order_no, '완료', bal)
                tail = f'상품권 ****-{res.last4}' if res.last4 else '링크 상품권'
                self.notify.post(
                    f'{n}/{total}장 완료 ✅ 주문 {order_no} · {tail} → {acc} · 잔액 {bal:,}원'
                )
        return self.summary(counts)

    @staticmethod
    def _won(v: int | None) -> str:
        return f'{v:,}원' if v is not None else '?'

    def summary(self, counts: dict[str, int]) -> dict[str, Any]:
        line = (
            ('중단' if self.stopped else '끝')
            + ' — '
            + ', '.join(
                f'{a} {self._won(self.start_bal.get(a))} → {self._won(self.end_bal.get(a))}'
                for a in self.accounts
            )
            + f' · 결제 {self.paid}장'
            + (f' · 주문 {", ".join(self.orders)}' if self.orders else '')
            + (f' · 실패 {len(self.failures)}장' if self.failures else '')
        )
        self.notify.post(line)
        return {
            'result': '중단' if self.stopped else '완료',
            'reason': self.stopped or '',
            'send_via': self.send_via,
            'planned': counts,
            'start_balance': self.start_bal,
            'end_balance': self.end_bal,
            'paid': self.paid,
            'orders': self.orders,
            'failures': self.failures,
        }


# ───────────────────────── 9종류 × 구매 계정 돌려 사기(사장님 2026-12-11) ─────────────────────────
# 큰 금액권부터 산다. 선물하기 뒤 '구매수량 초과' 창이 뜨면 그 종류는 이 계정으로 끝 → 다음(작은) 종류.
# 9종류가 다 막히면 다음 구매 계정으로 로그인해 똑같이. 산 상품권은 전부 대상 계정(buy-1)에 링크로 넣는다.
# 대상 계정 잔액이 200만원을 넘지 않게: 남은 금액보다 큰 권은 건너뛴다.
# 한도 판단은 오직 무신사 창으로 한다(30일 몇 장 같은 숫자를 세지 않는다 — 사장님 2026-12-11)

R_DONE = '완료'
R_STOPPED = '중단'
R_EXHAUSTED = (
    '전부 막힘'  # 구매 계정 모두 9종류가 구매수량 초과 — 사람 일은 없다, 다음 정기 실행 때 다시
)
DEFAULT_ROTATE_MAX = 60  # 한 번 실행 최대 결제 장수(1만원권만 남아도 200만원까지 채울 여유)
ENV_BUYERS = 'SAMBA_MONEY_BUYERS'  # 구매 계정(프로필 = 키마스터 라벨) 쉼표, 순서대로


def default_buyers() -> list[str]:
    raw = os.environ.get(ENV_BUYERS, '').strip()
    out = [x.strip() for x in raw.split(',') if x.strip()] if raw else [buy.PROFILE]
    return list(dict.fromkeys(out))


def greedy_plan(
    remaining: int, vouchers: tuple[buy.Voucher, ...] = buy.ROBOT_VOUCHERS
) -> list[int]:
    """한도를 모를 때의 예상 — 남은 금액을 큰 권부터 넘지 않게 채우는 액면가 목록(창이 뜨면 실제로는 달라진다)."""
    out: list[int] = []
    left = max(0, remaining)
    for v in sorted(vouchers, key=lambda x: -x.amount):
        while left >= v.amount:
            out.append(v.amount)
            left -= v.amount
    return out


def is_not_signed_in(ps: dict[str, Any]) -> bool:
    return ps.get('signed_in') is False


@dataclass
class RotatingFiller:
    """대상 계정 하나를 목표액까지 — 구매 계정 순서 × 상품권 큰 것부터, 구매수량 초과 창이 뜰 때까지."""

    reg: Any  # balance(account) / ensure_login(profile) / voucher_orders(buyer) …
    notify: Any
    target: str
    buyers: list[str]
    pay: Callable[[bool, str, int], dict[str, Any]]  # (force, 구매 계정, 액면가) → pay 요약
    max_count: int = DEFAULT_ROTATE_MAX
    target_krw: int = TARGET_KRW
    vouchers: tuple[buy.Voucher, ...] = buy.ROBOT_VOUCHERS
    redeem_link_fn: Callable[..., redeem.RedeemResult] = redeem.redeem_link_once
    # 확인불가 재판정: (pay 요약, 구매 계정) → (판정, 주문번호). None 이면 재판정 없이 멈춘다
    rejudge: Callable[[dict[str, Any], str], tuple[str, str | None]] | None = None
    force_first: bool = False
    state_path: Path = redeem.STATE_PATH
    progress_path: Path | None = PROGRESS_PATH
    sleep: Callable[[float], None] = time.sleep
    not_paid_rest_s: float = NOT_PAID_REST_S
    unknown_recheck_s: float = UNKNOWN_RECHECK_S
    max_fail_streak: int = MAX_FAIL_STREAK
    start_bal: int | None = None
    end_bal: int | None = None
    orders: list[str] = field(default_factory=list)
    bought: list[dict[str, Any]] = field(default_factory=list)
    blocked: dict[str, list[int]] = field(default_factory=dict)  # 구매 계정 → 구매수량 초과 액면가
    login_failed: dict[str, str] = field(default_factory=dict)
    failures: list[dict[str, Any]] = field(default_factory=list)
    limit_seen: list[str] = field(default_factory=list)  # 구매수량 초과 창 문구(첫 실기 확인용)
    paid: int = 0
    stopped: str | None = None
    exhausted: bool = False

    @property
    def min_amount(self) -> int:
        return min(v.amount for v in self.vouchers)

    def stop(self, why: str) -> None:
        self.stopped = why
        self.notify.post(f'⛔ 채우기 중단 — {why}')

    def _progress(
        self, buyer: str, amount: int, order_no: str | None, result: str, **kw: Any
    ) -> None:
        append_progress(
            self.progress_path,
            {
                'at': buy.now_kst().isoformat(timespec='seconds'),
                'buyer': buyer,
                'account': self.target,
                'amount': amount,
                'order_no': order_no,
                'result': result,
                'balance': self.end_bal,
                **kw,
            },
        )

    def _fail(self, ps: dict[str, Any], buyer: str, amount: int, kind: str) -> dict[str, Any]:
        d = failure_detail(ps)
        d.update(buyer=buyer, amount=amount, kind=kind, run_id=ps.get('run_id'))
        self.failures.append(d)
        self._progress(buyer, amount, ps.get('order_no'), kind, reason=failure_line(d)[:300])
        return d

    def _settle_unknown(
        self, ps: dict[str, Any], buyer: str, amount: int
    ) -> tuple[str, str | None]:
        if self.rejudge is None:
            return P_UNKNOWN, None
        self.notify.post(
            f'{buyer} {amount:,}원권 결제 확인불가 — {int(self.unknown_recheck_s)}초 뒤 상품권 주문내역으로 다시 판정'
        )
        self.sleep(self.unknown_recheck_s)
        try:
            verdict, no = self.rejudge(ps, buyer)
        except Exception as e:  # noqa: BLE001 — 재판정 오류는 '모름'으로(멈춘다)
            log.warning('재판정 오류: %s', type(e).__name__)
            return P_UNKNOWN, None
        if verdict == buy.R_PAID and no:
            return P_PAID, str(no)
        if verdict == buy.R_NOT_PAID:
            return P_NOT_PAID, None
        return P_UNKNOWN, None

    def run(self) -> dict[str, Any]:
        self.start_bal = self.reg.balance(self.target)
        self.end_bal = self.start_bal
        if self.start_bal is None:
            self.stop(f'{self.target} 잔액을 못 읽음')
            return self.summary()
        bal = self.start_bal
        need = self.target_krw - bal
        guess = greedy_plan(need, self.vouchers)
        self.notify.post(
            f'채우기 시작 — {self.target} {bal:,}원 → 목표 {self.target_krw:,}원(남은 {max(0, need):,}원) · '
            f'구매 계정 {", ".join(self.buyers)} · 큰 금액권부터, 구매수량 초과 창이 뜨면 다음 종류'
            + (f' · 예상 {len(guess)}장' if guess else '')
        )
        if need < self.min_amount:
            return self.summary()
        confirmed_prev = False
        streak = 0
        for buyer in self.buyers:
            if self.target_krw - bal < self.min_amount:
                break
            ok, why = self.reg.ensure_login(buyer)
            if not ok:
                self.login_failed[buyer] = why
                self.notify.post(f'{buyer} 로그인 못 함 — {why} · 다음 구매 계정으로')
                continue
            self.blocked.setdefault(buyer, [])
            relogged = False
            for v in sorted(self.vouchers, key=lambda x: -x.amount):
                while True:
                    remaining = self.target_krw - bal
                    if remaining < self.min_amount:
                        return self.summary()
                    if v.amount > remaining:
                        break  # 이 권을 사면 목표를 넘는다 → 더 작은 권
                    if self.paid >= self.max_count:
                        self.stop(f'이번 실행 최대 {self.max_count}장에 닿음')
                        return self.summary()
                    ps = self.pay(confirmed_prev or self.force_first, buyer, v.amount)
                    if ps.get('result') == buy.R_LIMIT:
                        self.blocked[buyer].append(v.amount)
                        seen = str(ps.get('after_gift_click') or ps.get('reason') or '')[:200]
                        if seen and seen not in self.limit_seen:
                            self.limit_seen.append(seen)
                        self._progress(buyer, v.amount, None, buy.R_LIMIT, reason=seen)
                        self.notify.post(f'{buyer} {v.amount:,}원권 구매수량 초과 → 다음 종류')
                        break
                    if is_not_signed_in(ps):
                        if relogged:
                            self.login_failed[buyer] = '결제 중 로그인 풀림(다시 로그인해도 안 됨)'
                            self.notify.post(f'{buyer} 로그인이 다시 풀림 — 다음 구매 계정으로')
                            break
                        relogged = True
                        ok, why = self.reg.ensure_login(buyer)
                        if ok:
                            continue
                        self.login_failed[buyer] = why
                        self.notify.post(f'{buyer} 다시 로그인 못 함 — {why} · 다음 구매 계정으로')
                        break
                    kind = classify_pay(ps)
                    order_no = str(ps['order_no']) if kind == P_PAID else None
                    if kind == P_UNKNOWN:
                        kind, order_no = self._settle_unknown(ps, buyer, v.amount)
                        if kind == P_UNKNOWN:
                            d = self._fail(ps, buyer, v.amount, '확인불가')
                            self.stop(
                                f'{buyer} {v.amount:,}원권 결제 여부 모름(재판정도 확인불가) — {failure_line(d)}'
                            )
                            return self.summary()
                    if kind == P_BLOCKED:
                        d = self._fail(ps, buyer, v.amount, '막힘')
                        self.stop(f'{buyer} {v.amount:,}원권 결제 시작 전 막힘 — {failure_line(d)}')
                        return self.summary()
                    if kind == P_NOT_PAID:
                        streak += 1
                        d = self._fail(ps, buyer, v.amount, '미결제')
                        if streak >= self.max_fail_streak:
                            self.stop(f'미결제 연속 {streak}번 — 마지막: {failure_line(d)}')
                            return self.summary()
                        self.notify.post(
                            f'{buyer} {v.amount:,}원권 미결제 확인 — {failure_line(d)} · '
                            f'{int(self.not_paid_rest_s)}초 뒤 다시(연속 {streak}/{self.max_fail_streak})'
                        )
                        self.sleep(self.not_paid_rest_s)
                        continue
                    # 결제됨 → 대상 계정에 링크로 등록, 잔액 +액면가 확인
                    assert order_no is not None
                    streak = 0
                    self.orders.append(order_no)
                    self.paid += 1
                    confirmed_prev = False
                    res = self.redeem_link_fn(
                        self.reg,
                        self.target,
                        order_no,
                        state_path=self.state_path,
                        notify=None,
                        buyer=buyer,
                        amount=v.amount,
                    )
                    if res.after is not None:
                        self.end_bal = res.after
                    if not res.ok:
                        self._progress(
                            buyer, v.amount, order_no, f'등록 {res.result}', reason=res.reason[:200]
                        )
                        self.stop(
                            f'주문 {order_no}({buyer} {v.amount:,}원권) 결제됨, {self.target} 등록 {res.result}: {res.reason}'
                        )
                        return self.summary()
                    if res.before is not None and res.before != bal:
                        self.notify.post(
                            f'참고: {self.target} 등록 직전 잔액 {res.before:,} ≠ 예상 {bal:,}'
                        )
                    bal = int(res.after)  # type: ignore[arg-type]
                    self.end_bal = bal
                    confirmed_prev = True
                    self.bought.append({'buyer': buyer, 'amount': v.amount, 'order_no': order_no})
                    self._progress(buyer, v.amount, order_no, '완료')
                    self.notify.post(
                        f'{self.paid}장째 완료 ✅ {buyer} {v.amount:,}원권 · 주문 {order_no} → {self.target} 잔액 {bal:,}원'
                    )
        if self.target_krw - bal >= self.min_amount:
            self.exhausted = True
        return self.summary()

    def summary(self) -> dict[str, Any]:
        total_won = sum(int(b['amount']) for b in self.bought)
        if self.stopped:
            result = R_STOPPED
        elif self.exhausted:
            result = R_EXHAUSTED
        else:
            result = R_DONE

        def w(v: int | None) -> str:
            return f'{v:,}원' if v is not None else '?'

        line = (
            f'{result} — {self.target} {w(self.start_bal)} → {w(self.end_bal)} · 결제 {self.paid}장({total_won:,}원)'
            + (f' · 주문 {", ".join(self.orders)}' if self.orders else '')
            + (f' · 실패 {len(self.failures)}장' if self.failures else '')
        )
        if self.exhausted:
            line += ' · 구매 계정 ' + ', '.join(self.buyers) + ' 모두 살 수 있는 종류 없음'
        self.notify.post(line)
        return {
            'result': result,
            'reason': self.stopped or ('구매 계정 모두 구매수량 초과' if self.exhausted else ''),
            'target': self.target,
            'buyers': self.buyers,
            'start_balance': {self.target: self.start_bal},
            'end_balance': {self.target: self.end_bal},
            'paid': self.paid,
            'paid_won': total_won,
            'orders': self.orders,
            'bought': self.bought,
            'blocked': self.blocked,
            'login_failed': self.login_failed,
            'limit_seen': self.limit_seen,
            'failures': self.failures,
        }


def run_pay_for(
    force: bool, buyer: str, amount: int, send_via: str = DEFAULT_SEND_VIA
) -> dict[str, Any]:
    """money_voucher_buy pay 1장(같은 프로세스) — 구매 계정·액면가 지정."""
    argv = ['--stage', 'pay', '--send-via', send_via, '--profile', buyer, '--amount', str(amount)]
    if force:
        argv.append('--force')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = buy.main(argv)
    out = parse_pay_summary(buf.getvalue())
    out.setdefault('result', None)
    out['exit_code'] = rc
    return out


CAMPAIGN_WAIT_S = 600
CAMPAIGN_MINUTES = 30
CAMPAIGN_HEARTBEAT_S = 60


@contextlib.contextmanager
def phone_campaign(notify: Any, *, lock_mod: Any = None, wake: Any = None, wake_kakao: bool = True):
    """채우기 전체 동안 폰 관제탑 열쇠(결제 급)를 쥐고 1분마다 연장한다. 연락처 방식이면 시작할 때 카톡을 깨운다.

    같은 프로세스의 결제·번호 읽기 잠금(money-voucher:pid, money-voucher-redeem:pid, harness-phone:pid)은
    관제탑이 같은 주인으로 보아 그대로 지나간다. 열쇠를 10분 안에 못 받으면 시작하지 않는다.
    """
    import threading

    from samba_agent.ops.ssg_gift_accept import pay_phone

    # 폰은 --phone(환경변수 SAMBA_PAY_PHONE)으로 고른 폰 — 관제탑 열쇠도 그 폰 것만 쥔다(다른 폰 작업은 안 멈춘다)
    serial = pay_phone()
    mod = lock_mod if lock_mod is not None else buy._load_shared_lock()
    owner = f'money-topup-fill:{os.getpid()}:0'
    if not mod.acquire(
        serial,
        owner,
        minutes=CAMPAIGN_MINUTES,
        wait=CAMPAIGN_WAIT_S,
        note='무신사머니 상품권 채우기(전체)',
        priority='pay',
    ):
        raise RuntimeError(f'폰 {serial} 관제탑 열쇠를 10분 안에 못 받아 채우기를 시작하지 않음')
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(CAMPAIGN_HEARTBEAT_S):
            try:
                mod.heartbeat(serial, owner, CAMPAIGN_MINUTES)
            except Exception:  # 연장 실패는 다음 회차에 다시
                log.warning('채우기 폰 열쇠 연장 실패(다음 회차에 다시)', exc_info=True)

    t = threading.Thread(target=beat, name='topup-phone-heartbeat', daemon=True)
    t.start()
    try:
        # 송장 읽기 등이 카톡을 강제 종료해 두면 상품권 번호 알림톡이 안 온다(09:10 멈춤) — 시작할 때 깨운다.
        # 링크 방식은 카톡을 쓰지 않으니 깨우지 않는다
        if wake_kakao:
            try:
                if wake is None:
                    from samba_agent.ops import kakao_wake

                    wake = kakao_wake.make_kakao_wake()
                line = wake()
                if line:
                    notify.post(f'카톡 깨우기: {line}')
            except Exception as e:  # noqa: BLE001 — 깨우기 실패는 채우기를 막지 않는다(번호 읽기가 카톡을 다시 연다)
                notify.post(f'참고: 카톡 깨우기 실패 {type(e).__name__}')
        yield
    finally:
        stop.set()
        try:
            mod.release(serial, owner)
        except Exception:  # 놓기 실패는 관제탑이 시간 만료로 정리한다
            log.warning('채우기 폰 열쇠 놓기 실패', exc_info=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description='무신사머니 대상 계정을 200만원까지 — 9종류 큰 금액부터 × 구매 계정 돌려 사기(구매수량 초과 창이 뜰 때까지)'
    )
    ap.add_argument(
        '--max-count', type=int, default=DEFAULT_ROTATE_MAX, help='이번 실행 최대 결제 장수'
    )
    ap.add_argument('--target', default=DEFAULT_ACCOUNTS[0], help='채울 계정(상품권을 넣을 프로필)')
    ap.add_argument(
        '--buyers',
        default=None,
        help=f'구매 계정 쉼표 순서대로(없으면 환경변수 {ENV_BUYERS}, 그것도 없으면 구매 프로필 1개)',
    )
    ap.add_argument('--plan', action='store_true', help='잔액만 읽어 계획 출력(결제 안 함)')
    ap.add_argument(
        '--amount',
        type=int,
        default=None,
        choices=tuple(v.amount for v in buy.VOUCHERS),
        help='시험: 이 액면가 한 종류만 산다(없으면 9종류 큰 금액부터)',
    )
    ap.add_argument(
        '--force-first',
        action='store_true',
        help='첫 장도 pay --force (오늘 결제 기록을 사람이 확인했을 때만)',
    )
    ap.add_argument(
        '--phone',
        default=None,
        help='결제 승인에 쓸 폰 시리얼(없으면 환경변수 SAMBA_PAY_PHONE)',
    )
    ap.add_argument(
        '--slack',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='기본: --plan 아니면 켜짐(SAMBA_MONEY_SLACK=1 일 때만 실제로 보냄)',
    )
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    if a.phone and a.phone.strip():
        os.environ['SAMBA_PAY_PHONE'] = a.phone.strip()
    target = a.target.strip()
    if target not in redeem.ACCOUNTS:
        print(json.dumps({'result': '중단', 'reason': f'모르는 계정 {target}'}, ensure_ascii=False))
        return 2
    buyers = (
        list(dict.fromkeys(x.strip() for x in a.buyers.split(',') if x.strip()))
        if a.buyers
        else default_buyers()
    )
    if not buyers:
        print(json.dumps({'result': '중단', 'reason': '구매 계정 없음'}, ensure_ascii=False))
        return 2
    slack = a.slack if a.slack is not None else not a.plan
    if not a.plan and not os.environ.get(buy.ENV_RECIPIENT_NAME, '').strip():
        print(
            json.dumps(
                {'result': '중단', 'reason': f'환경변수 없음: {buy.ENV_RECIPIENT_NAME}'},
                ensure_ascii=False,
            )
        )
        return 2
    try:
        with redeem.window_session(slack) as (reg, notify):
            if a.plan:
                bal = reg.balance(target)
                need = None if bal is None else max(0, TARGET_KRW - bal)
                guess = greedy_plan(need or 0)
                block = buy.preflight(
                    buy.load_state(buy.STATE_PATH), buy.now_kst().date().isoformat(), force=False
                )
                out: dict[str, Any] = {
                    'result': '계획',
                    'target': target,
                    'buyers': buyers,
                    'balance': {target: bal},
                    'need': need,
                    'guess': guess,
                    'total': len(guess),
                    'first_pay_block': block,
                }
                print(json.dumps(out, ensure_ascii=False))
                return 0
            filler = RotatingFiller(
                reg=reg,
                notify=notify,
                target=target,
                buyers=buyers,
                pay=lambda force, buyer, amount: run_pay_for(force, buyer, amount),
                max_count=max(0, a.max_count),
                vouchers=(buy.voucher_for(a.amount),) if a.amount else buy.ROBOT_VOUCHERS,
                rejudge=lambda ps, buyer: rejudge_by_history(ps, lambda: reg.voucher_orders(buyer)),
                force_first=a.force_first,
            )
            try:
                # 채우기 동안 하네스의 무신사·29CM 주문을 보류한다(사장님 2026-12-01). 이미 사는 중인 주문은 끝날 때까지 기다린다
                from samba_agent.ops import musinsa_hold
                from samba_agent.ops.ssg_gift_accept import pay_phone

                with musinsa_hold.hold('무신사머니 상품권 채우기', phone=pay_phone()):
                    busy = musinsa_hold.wait_harness_idle()
                    if busy:
                        notify.post(
                            f'참고: 하네스가 {busy} 를 사는 중이라 끝나기를 기다리지 못하고 시작합니다'
                        )
                    with phone_campaign(notify, wake_kakao=False):
                        out = filler.run()
            except Exception as e:  # 예상 못 한 오류도 슬랙에 남기고 멈춘다
                notify.post(
                    f'⛔ 채우기 중단 — 오류 {type(e).__name__} · 결제 {filler.paid}장 · 주문 {filler.orders}'
                )
                raise
    except Exception as e:  # noqa: BLE001 — 마지막 JSON 은 반드시 찍는다
        print(
            json.dumps(
                {'result': '중단', 'reason': f'{type(e).__name__}: {redeem.scrub(str(e))[:160]}'},
                ensure_ascii=False,
            )
        )
        return 5
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out['result'] in (R_DONE, R_EXHAUSTED) else 4


if __name__ == '__main__':
    raise SystemExit(main())
