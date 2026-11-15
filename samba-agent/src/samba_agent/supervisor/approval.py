"""사람 검토 게이트 — 외부를 바꾸기 직전에 그래프를 멈추고 사람에게 묻는다(스펙 §10-1).

멈추는 자리는 두 곳뿐이다: 결제(pay)와 SAMBA-WAVE 기록(record).
요약 문장은 슬랙 메시지에 그대로 붙는다 — 사람이 이것만 보고 승인·거부를 고른다.
"""

from dataclasses import dataclass
from typing import Literal

from langgraph.types import Command

from samba_agent.agents.contracts import Evidence
from samba_agent.supervisor.state import RunState, sanitize_payload
from samba_agent.wave.client import flag_text

APPROVAL_INTERRUPT_KEY = 'samba.approval'

_STAGE_TITLE = {'pay': '결제', 'record': 'SAMBA-WAVE 기록'}


@dataclass(frozen=True)
class ApprovalRequest:
    """슬랙에 띄울 승인 요청."""

    stage: Literal['pay', 'record']
    order_no: str
    summary: str
    evidence: tuple[Evidence, ...]
    # 소싱처 id(MUSINSA 등) — 워커가 자동 승인 소싱처인지 가를 때 쓴다(2026-10-22)
    source: str = ''

    def as_dict(self) -> dict[str, object]:
        return {
            'kind': APPROVAL_INTERRUPT_KEY,
            'stage': self.stage,
            'order_no': self.order_no,
            'source': self.source,
            'summary': self.summary,
            'evidence': [e.model_dump() for e in self.evidence],
        }


def approval_request(stage: str, state: RunState) -> ApprovalRequest:
    """지금까지의 결과로 승인 요약을 만든다. 금액은 천 단위 쉼표로 읽기 쉽게."""
    order = state['order']
    buyer = next(
        (r for name, r in state.get('results', {}).items() if name.startswith('buyer.')), None
    )
    payload = sanitize_payload(buyer.payload) if buyer else {}
    cost = payload.get('cost')
    cost_text = f'{int(cost):,}원' if isinstance(cost, (int, float)) else '미정'
    # 무신사페이 안에서 고른 카드(결제 규칙 2026-10-12) — 승인카드에 '무신사페이/NH카드' 로 보인다
    pay_card = str(payload.get('pay_card_name') or '').strip()
    if pay_card and pay_card not in str(payload.get('card') or ''):
        payload = {**payload, 'card': f'{payload.get("card", "")}/{pay_card}'}
    lines: list[str] = []
    if order.flags:
        # 수집 제외 플래그는 오류일 수 있어 제외하지 않았다 — 결제 단계에서 사람이 보고 고른다
        lines.append(f'⚠ 플래그: {flag_text(order.flags)}')
    lines += [
        f'*{_STAGE_TITLE[stage]} 승인 요청* — 주문 {order.order_no} ({order.source})',
        f'계정: {payload.get("account", "미정")} · 카드: {payload.get("card", "없음")}',
        f'원가: {cost_text} · 마진: {payload.get("margin_pct", "미정")}%',
        f'모드: {"dry-run(외부 변경 없음)" if state.get("dry_run", True) else "실제 반영"}',
    ]
    cross = str(payload.get('cross_note') or '').strip()
    if cross:
        lines.insert(1 if order.flags else 0, f'🔀 {cross}')
    if buyer is not None:
        lines.append(f'구매 에이전트 근거: {buyer.reason}')
    return ApprovalRequest(
        stage=stage,  # type: ignore[arg-type]
        order_no=order.order_no,
        source=_approval_source(str(order.source or ''), payload.get('buy_source')),
        summary='\n'.join(lines),
        evidence=tuple(state.get('evidence', [])),
    )


def _approval_source(order_source: str, buy_source: object) -> str:
    """승인 요청의 소싱처 — 교차 구매로 다른 곳에서 사면 'GSShop>TheHyundai' 처럼 둘을 잇는다.

    자동 승인(SAMBA_AUTO_APPROVE)이 주문 소싱처(GSShop)만 보고 교차 구매까지 승인하지 않게 한다(설계서 §10) —
    교차 구매를 자동 승인하려면 목록에 'GSShop>TheHyundai' 를 따로 적는다.
    """
    bought = str(buy_source or '').strip()
    if not bought or not order_source:
        return order_source
    from samba_agent.sources import default_sources

    srcs = default_sources()
    if srcs.normalize(bought) == srcs.normalize(order_source):
        return order_source
    return f'{srcs.normalize(order_source)}>{srcs.normalize(bought)}'


def resume_command(approved: bool, by: str) -> Command:
    """슬랙 버튼 → 그래프 재개.

    `by` 가 이 단계를 승인할 권한이 있는 사람인지는 이 계층이 검사하지 않는다 —
    승인자 권한 검사(허용 목록)는 호출자(슬랙 봇, Task 11) 책임이다.
    """
    return Command(resume={'approved': approved, 'by': by})
