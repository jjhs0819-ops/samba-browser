# 소싱처 자동취소 실행기 — 판정 순수함수 · 재확인(check→cancel) · 텔레그램 1통 규칙
from __future__ import annotations

import pytest

from samba_agent.failures import FailReason
from samba_agent.ops.source_cancel import (
    SourceCanceller,
    decide,
    inquiry_tracking,
    order_no_token_match,
    resolve_profile,
)
from samba_agent.sources import Source, Sources, default_sources
from samba_agent.wave.client import RobotCancelItem, WaveError


def _item(**kw: object) -> RobotCancelItem:
    base = {
        'id': 'rc_1',
        'order_id': 'ord_1',
        'order_number': '20261028001',
        'source_site': 'MUSINSA',
        'sourcing_order_number': 'M20261028777',
        'account_username': 'buy-1',
        'mode': 'cancel',
        'bundle_count': 1,
    }
    return RobotCancelItem.model_validate({**base, **kw})


def _screen(**kw: object) -> dict[str, object]:
    base = {
        'source_order_no': 'M20261028777',
        'login': True,
        'found': True,
        'items': 1,
        'state': 'cancellable',
        'buttons': 1,
        'clicked': False,
        'after_state': '',
        'note': None,
    }
    return {**base, **kw}


def _sources() -> Sources:
    return Sources(
        [
            Source(id='MUSINSA', key='musinsa', label='무신사', buy_accounts=['buy-1']),
            # 검증 사이트(SITE_VERIFIED)인데 구매 계정이 2개 — 계정 결정 규칙 테스트용
            Source(id='LOTTEON', key='lotteon', label='롯데온', buy_accounts=['b1', 'b2']),
            # 실제 sources.yaml 처럼 buy_accounts 가 없다(DB source_site 는 THEHYUNDAI 로 온다)
            Source(id='TheHyundai', key='thehyundai', label='더현대닷컴'),
            Source(id='GrandStage', key='abc', label='그랜드', buy_accounts=['b1', 'b2']),
            Source(id='GSShop', key='gsshop', label='GS샵', buy_accounts=['g1']),
            Source(id='FashionPlus', key='fashionplus', label='패션플러스', buy_accounts=['f1']),
        ]
    )


# ---- decide: 규칙 7가지 ----


def test_decide_묶음은_화면을_보기_전에_bundle이다():
    assert decide(_item(bundle_count=2), None)[0] == 'bundle'
    assert decide(_item(bundle_count=3), _screen())[0] == 'bundle'


def test_decide_삼바_송장이나_배송상태가_발송이면_화면을_보기_전에_shipped다():
    # 통제자 판정(최종 리뷰): 삼바 데이터로 이미 발송이 확인되면 소싱처 화면을 열지 않는다
    reason = '삼바 송장/배송상태로 발송 확인'
    assert decide(_item(tracking_number='1234567890'), None) == ('shipped', reason)
    assert decide(_item(shipping_status='국내배송중'), None) == ('shipped', reason)
    assert decide(_item(shipping_status='송장전송완료'), _screen()) == ('shipped', reason)
    assert decide(_item(shipping_status='구매확정'), _screen()) == ('shipped', reason)
    # 부분 문자열 — 백엔드 SHIPPED_SHIPPING_STATUS_KEYWORDS 와 같은 규칙
    assert decide(_item(shipping_status='해외배송중(통관)'), _screen())[0] == 'shipped'
    # 공백뿐인 송장·발송 아닌 배송상태는 그대로 화면 판정으로 간다
    assert decide(_item(tracking_number='  '), _screen())[0] == 'failed'
    assert decide(_item(shipping_status='배송준비중'), _screen())[0] == 'failed'
    # 묶음이 발송보다 먼저다
    assert decide(_item(bundle_count=2, tracking_number='1234567890'), None)[0] == 'bundle'


def test_decide_화면없음_로그인실패_못찾음은_failed다():
    assert decide(_item(), None)[0] == 'failed'
    assert decide(_item(), _screen(login=False))[0] == 'failed'
    assert decide(_item(), _screen(found=False))[0] == 'failed'
    # 사유는 비어 있지 않다(메모에 실린다)
    assert decide(_item(), None)[1]


def test_decide_상품행_2개는_bundle이다():
    assert decide(_item(), _screen(items=2)) == ('bundle', '화면 상품행 2개')


def test_decide_발송_기취소_접수상태를_그대로_옮긴다():
    assert decide(_item(), _screen(state='shipped'))[0] == 'shipped'
    assert decide(_item(), _screen(state='already_cancelled'))[0] == 'already_cancelled'
    assert decide(_item(), _screen(state='cancel_pending'))[0] == 'accepted'


def test_decide_check모드에서_취소가능이면_누르지_않고_failed다():
    # 통제자 판정: check 화면은 절대 클릭으로 이어지지 않는다 — 삼바가 cancel 로 다시 내주거나 사람에게
    assert decide(_item(mode='check'), _screen()) == (
        'failed',
        '다시 취소 가능 상태 — 판매자가 취소 요청을 거절했거나 접수가 안 됨, 사람 확인',
    )


def test_decide_확인_실패_사유에_거친_단계를_남기고_화면_글자는_뺀다():
    note = '클릭 > 동의 체크 안 됨 > 안 누름(버튼 1) · 화면 /p/order 홍길동 | 후: 상품'
    screen = _screen(clicked=True, after_state='cancellable', note=note)
    assert decide(_item(), screen) == (
        'failed',
        '클릭 후 확인 안 됨(클릭 > 동의 체크 안 됨 > 안 누름(버튼 1))',
    )


def test_decide_cancel모드_클릭후_확인으로만_성공을_친다():
    assert decide(_item(), _screen(clicked=True, after_state='already_cancelled'))[0] == 'cancelled'
    assert decide(_item(), _screen(clicked=True, after_state='cancel_pending'))[0] == 'accepted'
    assert decide(_item(), _screen(clicked=True, after_state='cancellable')) == (
        'failed',
        '클릭 후 확인 안 됨',
    )
    assert decide(_item(), _screen(clicked=True, after_state='')) == (
        'failed',
        '클릭 후 확인 안 됨',
    )


def test_decide_unknown이거나_버튼이_1개가_아니면_failed다():
    assert decide(_item(), _screen(state='unknown'))[0] == 'failed'
    assert decide(_item(), _screen(buttons=0))[0] == 'failed'
    assert decide(_item(), _screen(buttons=2))[0] == 'failed'
    assert decide(_item(mode='check'), _screen(state='unknown'))[0] == 'failed'


# ---- 주문번호 토큰 일치 ----


def test_order_no_token_match():
    text = '주문번호 2026102812345'
    assert order_no_token_match(text, '02810') is False
    assert order_no_token_match(text, '2026102812345') is True
    assert order_no_token_match('M20261028777 결제완료', 'M20261028777') is True
    assert order_no_token_match('', '1') is False


# ---- 구매 계정 결정 ----


def test_resolve_profile():
    one = Source(id='MUSINSA', key='musinsa', label='무신사', buy_accounts=['buy-1'])
    many = Source(id='GrandStage', key='abc', label='그랜드', buy_accounts=['b1', 'b2'])
    none = Source(id='TheHyundai', key='thehyundai', label='더현대닷컴')
    # a) 장부에 적힌 발주 계정(키마스터 라벨)이 먼저다
    assert resolve_profile(many, 'b2', ['b1', 'b2'], ledger_account='b1') == 'b1'
    assert resolve_profile(none, None, [], ledger_account='hy-1') == 'hy-1'
    assert resolve_profile(none, None, [], ledger_account='  ') is None
    # b) 아이디가 라벨과 정확히 같으면 그 라벨
    assert resolve_profile(many, 'b2', ['b1', 'b2']) == 'b2'
    # c) 아니면 buy_accounts 가 1개일 때 그 계정
    assert resolve_profile(one, 'someone', ['x']) == 'buy-1'
    assert resolve_profile(one, None, []) == 'buy-1'
    # 셋 다 아니면 None
    assert resolve_profile(many, 'nobody', ['b1', 'b2']) is None
    assert resolve_profile(many, None, []) is None
    assert resolve_profile(none, 'someone', []) is None


# ---- 실행기 ----


class _Wave:
    def __init__(self, items: list[RobotCancelItem], states: dict[str, str] | None = None) -> None:
        self.items = items
        self.states = states or {}
        self.listed: list[set[str] | None] = []
        self.results: list[tuple[str, str, str]] = []
        self.trackings: list[tuple[str, str | None, str | None]] = []
        self.fail_post = False

    def robot_cancels(self, limit: int = 20, sites: set[str] | None = None):
        self.listed.append(sites)
        out, self.items = self.items, []
        return out

    def post_robot_cancel_result(
        self,
        cancel_id: str,
        outcome: str,
        reason: str = '',
        *,
        courier: str | None = None,
        tracking_number: str | None = None,
    ) -> str:
        if self.fail_post:
            raise WaveError(FailReason.UNKNOWN, '삼바 응답 500', 500)
        self.results.append((cancel_id, outcome, reason))
        if courier or tracking_number:
            self.trackings.append((cancel_id, courier, tracking_number))
        return self.states.get(cancel_id, 'done')


class _Notify:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.cards: list[tuple[str, str, str, str]] = []

    def card(self, level: str, title: str, conclusion: str, todo: str) -> bool:
        self.cards.append((level, title, conclusion, todo))
        return self.ok


class _Script:
    """run_script 가짜 — mode 별로 돌려줄 화면을 정한다. 호출 args 를 전부 남긴다."""

    def __init__(self, by_mode: dict[str, dict[str, object] | None]) -> None:
        self.by_mode = by_mode
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, name: str, args: dict[str, object]) -> dict[str, object] | None:
        self.calls.append((name, dict(args)))
        return self.by_mode.get(str(args['mode']))


def _runner(
    wave: _Wave,
    script: _Script,
    notify: _Notify | None = None,
    *,
    enabled=lambda site: True,
    idle=lambda: True,
    profiles=lambda site: ['buy-1'],
    ledger_account=lambda source_order_no: None,
    ensure_login=lambda src, label: (True, ''),
    sites: set[str] | None = None,
) -> tuple[SourceCanceller, _Notify]:
    notify = notify or _Notify()
    runner = SourceCanceller(
        wave,  # type: ignore[arg-type]
        script,
        notify,  # type: ignore[arg-type]
        enabled=enabled,
        idle=idle,
        profiles=profiles,
        ensure_login=ensure_login,
        ledger_account=ledger_account,
        sites=sites,
        sources=_sources(),
    )
    return runner, notify


def test_reclaimed_row_checks_first():
    # 재선점(claimed 방치) 행은 mode=check 로 온다 — 상태만 읽고 절대 누르지 않는다(cancel 호출 0회).
    # 다시 취소 가능이면 failed 로 회신 → 삼바가 retry(30분 뒤 cancel 모드)로 내주거나 사람에게 넘긴다
    wave = _Wave([_item(mode='check')], states={'rc_1': 'retry'})
    script = _Script(
        {
            'check': _screen(),
            'cancel': _screen(clicked=True, after_state='already_cancelled'),
        }
    )
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['failed']
    assert [a['mode'] for _, a in script.calls] == ['check']
    name, args = script.calls[0]
    assert name == 'musinsa_order_cancel'
    assert args == {
        'source_order_no': 'M20261028777',
        'profile': 'buy-1',
        'mode': 'check',
        'reason_text': '단순 변심',
    }
    assert wave.results == [('rc_1', 'failed', '다시 취소 가능 상태 — 판매자가 취소 요청을 거절했거나 접수가 안 됨, 사람 확인')]
    assert notify.cards == []


def test_cancel모드는_스크립트_1회로_누르고_되읽는다():
    wave = _Wave([_item()])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['cancelled']
    assert [a['mode'] for _, a in script.calls] == ['cancel']
    assert wave.results == [('rc_1', 'cancelled', '')]
    assert notify.cards == [
        ('ok', '20261028001 · 무신사', '소싱처 취소 완료', '마켓 취소승인 눌러주세요')
    ]


def test_장부_계정이_있으면_그_라벨로_스크립트를_부른다():
    wave = _Wave([_item(source_site='LOTTEON', account_username='nobody')])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, _ = _runner(
        wave,
        script,
        profiles=lambda site: ['b1', 'b2'],
        ledger_account=lambda no: 'b2' if no == 'M20261028777' else None,
    )
    assert runner.run_once() == ['cancelled']
    assert script.calls[0][0] == 'lotteon_order_cancel'
    assert script.calls[0][1]['profile'] == 'b2'


def test_check모드에서_이미_발송이면_cancel을_부르지_않는다():
    wave = _Wave([_item(mode='check')])
    script = _Script({'check': _screen(state='shipped'), 'cancel': _screen()})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['shipped']
    assert [a['mode'] for _, a in script.calls] == ['check']
    assert notify.cards[0][0] == 'warn'


def test_disabled_site_not_reported():
    wave = _Wave([_item(source_site='THEHYUNDAI'), _item(id='rc_2')])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(
        wave, script, enabled=lambda site: site.lower() == 'musinsa', sites={'MUSINSA'}
    )
    assert runner.run_once() == ['cancelled']
    # 목록 호출에 켜진 사이트를 넘긴다
    assert wave.listed == [{'MUSINSA'}]
    # 꺼진 사이트는 회신도 스크립트 호출도 없다 — 15분 뒤 삼바가 다시 내준다
    assert wave.results == [('rc_2', 'cancelled', '')]
    assert len(script.calls) == 1
    assert len(notify.cards) == 1


def test_idle_false_stops_loop():
    # 통제자 판정(최종 리뷰): 목록 호출이 곧 선점이라 idle 이 아니면 목록도 부르지 않는다
    wave = _Wave([_item(id='rc_1'), _item(id='rc_2')])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, _ = _runner(wave, script, idle=lambda: False)
    assert runner.run_once() == []
    assert wave.listed == []
    assert script.calls == []
    assert wave.results == []
    # 목록 뒤 건 사이에 바빠지면 남은 건은 손대지 않는다(건마다 idle 재확인)
    wave = _Wave([_item(id='rc_1'), _item(id='rc_2')])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    flags = iter([True, True, False])
    runner, _ = _runner(wave, script, idle=lambda: next(flags))
    assert runner.run_once() == ['cancelled']
    assert wave.listed == [None]
    assert [c for c, _, _ in wave.results] == ['rc_1']


def test_telegram_failure_does_not_block_result():
    wave = _Wave([_item()])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script, _Notify(ok=False))
    assert runner.run_once() == ['cancelled']
    assert wave.results == [('rc_1', 'cancelled', '')]
    assert len(notify.cards) == 1
    # 다음 사이클 — 삼바가 더 내주지 않으면(done) 같은 건을 다시 보내지 않는다
    assert runner.run_once() == []
    assert len(notify.cards) == 1


def test_retry_state_no_telegram():
    wave = _Wave([_item()], states={'rc_1': 'retry'})
    script = _Script({'cancel': None})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['failed']
    assert wave.results[0][1] == 'failed'
    assert notify.cards == []


def test_accepted_recheck_no_telegram():
    # 처음(cancel) 접수는 1통, 재확인(check)에서 다시 접수면 0통
    first = _Wave([_item()], states={'rc_1': 'wait_confirm'})
    runner, notify = _runner(
        first, _Script({'cancel': _screen(clicked=True, after_state='cancel_pending')})
    )
    assert runner.run_once() == ['accepted']
    assert len(notify.cards) == 1 and notify.cards[0][0] == 'warn'

    again = _Wave([_item(mode='check')], states={'rc_1': 'wait_confirm'})
    runner, notify = _runner(again, _Script({'check': _screen(state='cancel_pending')}))
    assert runner.run_once() == ['accepted']
    assert again.results == [('rc_1', 'accepted', '')]
    assert notify.cards == []


def test_접수가_done으로_닫히면_72시간_만료_실패_카드다():
    # check 재확인에서 접수인데 삼바가 done 을 돌려줌 = 72시간 만료 → 실패 카드 정확히 1통
    recheck = _Wave([_item(mode='check')], states={'rc_1': 'done'})
    runner, notify = _runner(recheck, _Script({'check': _screen(state='cancel_pending')}))
    assert runner.run_once() == ['accepted']
    assert recheck.results == [('rc_1', 'accepted', '')]
    assert notify.cards == [
        (
            'bad',
            '20261028001 · 무신사',
            '자동취소 실패: 취소 접수 후 72시간 확정 안 됨',
            '직접 취소',
        )
    ]
    # cancel 모드에서 접수했는데 done 이어도 접수 카드가 아니라 실패 카드다
    first = _Wave([_item()], states={'rc_1': 'done'})
    runner, notify = _runner(
        first, _Script({'cancel': _screen(clicked=True, after_state='cancel_pending')})
    )
    assert runner.run_once() == ['accepted']
    assert len(notify.cards) == 1
    assert notify.cards[0][0] == 'bad'
    assert '72시간' in notify.cards[0][2]


def test_반영_안_된_회신은_텔레그램을_보내지_않는다():
    wave = _Wave([_item()], states={'rc_1': 'skipped'})
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['cancelled']
    assert notify.cards == []


def test_소싱처_설정이_없으면_failed로_회신한다():
    wave = _Wave([_item(source_site='NOWHERE')])
    script = _Script({'cancel': _screen()})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '소싱처 설정 없음')]
    assert script.calls == []
    assert notify.cards[0][0] == 'bad'
    assert notify.cards[0][1] == '20261028001 · NOWHERE'


def test_소싱처_id는_대소문자를_가리지_않는다():
    wave = _Wave([_item(source_site='musinsa')])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, _ = _runner(wave, script)
    assert runner.run_once() == ['cancelled']
    assert script.calls[0][0] == 'musinsa_order_cancel'


def test_실제_sources_yaml_더현대는_thehyundai_키이고_검증_사이트다():
    # 회귀: 가짜 표가 THEHYUNDAI→hmall 로 돼 있던 실수. 실제 표를 읽어 고정한다
    real = default_sources()
    src = real.by_id('THEHYUNDAI')
    assert src is not None and src.key == 'thehyundai' and src.id == 'TheHyundai'
    # [2026-12-07] 사장님 시범 실측으로 검증 사이트 — 삼바가 내준 모드 그대로 부른다. 이미 취소면 그대로 회신
    wave = _Wave([_item(source_site='THEHYUNDAI')])
    script = _Script({'check': _screen(state='already_cancelled'), 'cancel': _screen(state='already_cancelled')})
    runner = SourceCanceller(
        wave,  # type: ignore[arg-type]
        script,
        _Notify(),  # type: ignore[arg-type]
        enabled=lambda site: True,
        idle=lambda: True,
        profiles=lambda site: [],
        ensure_login=lambda src, label: (True, ''),
        ledger_account=lambda no: 'hy-1',
        sources=real,
    )
    assert runner.run_once() == ['already_cancelled']
    assert [c[0] for c in script.calls] == ['thehyundai_order_cancel']
    assert all(c[1]['mode'] == 'cancel' for c in script.calls)


def test_구매_계정을_못_정하면_failed다():
    wave = _Wave([_item(source_site='LOTTEON', account_username='nobody')])
    script = _Script({'cancel': _screen()})
    runner, _ = _runner(wave, script, profiles=lambda site: ['b1', 'b2'])
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '구매 계정을 정하지 못함')]
    assert script.calls == []


def test_묶음은_스크립트를_부르지_않는다():
    wave = _Wave([_item(bundle_count=2)])
    script = _Script({'cancel': _screen()})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == ['bundle']
    assert script.calls == []
    assert notify.cards[0][2] == '묶음 주문이라 손대지 않음'


def test_삼바_발송_사전판정은_계정_결정과_스크립트_없이_shipped로_회신한다():
    # 계정을 못 정하는 소싱처라도 삼바 송장/배송상태가 발송이면 스크립트·계정 판단 전에 shipped
    wave = _Wave(
        [
            _item(
                id='rc_1', source_site='LOTTEON', account_username='nobody', tracking_number='T1'
            ),
            _item(id='rc_2', shipping_status='배송완료'),
        ]
    )
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script, profiles=lambda site: ['b1', 'b2'])
    assert runner.run_once() == ['shipped', 'shipped']
    assert script.calls == []
    assert wave.results == [
        ('rc_1', 'shipped', '삼바 송장/배송상태로 발송 확인'),
        ('rc_2', 'shipped', '삼바 송장/배송상태로 발송 확인'),
    ]
    assert [c[2] for c in notify.cards] == ['이미 발송돼 취소 못 함'] * 2
    # 묶음이면 발송보다 묶음이 먼저다
    wave = _Wave([_item(bundle_count=2, tracking_number='T1')])
    script = _Script({'cancel': _screen()})
    runner, _ = _runner(wave, script)
    assert runner.run_once() == ['bundle']
    assert script.calls == []


@pytest.mark.parametrize('site', ['GSShop'])  # 패플·더현대는 12-07 실측 후 검증 사이트
def test_미검증_사이트는_누르지_않고_화면만_읽어_사람에게_넘긴다(site: str):
    # [2026-12-06] 미검증 사이트(SITE_VERIFIED False)는 cancel 행이어도 스크립트를 check 로만 부른다.
    # 취소 가능 화면이면 '직접 취소'(화면 요약 첨부)로 회신 — 첫 실패는 retry 라 카드 없음
    wave = _Wave([_item(source_site=site)], states={'rc_1': 'retry'})
    script = _Script({'check': _screen(), 'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script, ledger_account=lambda no: 'any-1')
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '미검증 사이트 — 직접 취소 (화면: 취소 가능 · 버튼 1개)')]
    assert [c[1]['mode'] for c in script.calls] == ['check']
    assert notify.cards == []

    # 소싱처가 이미 발송했으면 그대로 shipped(반품 필요)
    wave = _Wave([_item(source_site=site)])
    script = _Script({'check': _screen(state='shipped')})
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'any-1')
    assert runner.run_once() == ['shipped']
    assert [c[1]['mode'] for c in script.calls] == ['check']

    # 로그인 실패면 화면을 열지 않고 '직접 취소'
    wave = _Wave([_item(source_site=site)])
    script = _Script({'check': _screen()})
    runner, _ = _runner(
        wave, script, ledger_account=lambda no: 'any-1', ensure_login=lambda src, label: (False, 'x')
    )
    assert runner.run_once() == ['failed']
    assert wave.results[0][2].startswith('미검증 사이트 — 직접 취소')
    assert script.calls == []


def test_회신_실패는_다음_건으로_넘어가고_텔레그램은_없다():
    wave = _Wave([_item(id='rc_1'), _item(id='rc_2')])
    wave.fail_post = True
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, notify = _runner(wave, script)
    assert runner.run_once() == []
    assert len(script.calls) == 2
    assert notify.cards == []


@pytest.mark.parametrize(
    ('outcome', 'level', 'conclusion', 'todo'),
    [
        ('cancelled', 'ok', '소싱처 취소 완료', '마켓 취소승인 눌러주세요'),
        ('already_cancelled', 'ok', '소싱처 취소 완료', '마켓 취소승인 눌러주세요'),
        ('accepted', 'warn', '소싱처 취소 접수(판매자 확인 대기)', '확정되면 다시 알림'),
        ('shipped', 'warn', '이미 발송돼 취소 못 함', '삼바가 취소불가 문자·송장 출고(취소 거부) 자동 진행'),
        ('bundle', 'warn', '묶음 주문이라 손대지 않음', '직접 확인'),
        ('failed', 'bad', '자동취소 실패: 로그인 안 됨', '직접 취소'),
    ],
)
def test_텔레그램_문구표(outcome: str, level: str, conclusion: str, todo: str):
    from samba_agent.ops.source_cancel import card_for

    assert card_for(outcome, '로그인 안 됨') == (level, conclusion, todo)


# ---- 소싱처 로그인(스크립트 전) ----


class _Login:
    """ensure_login 가짜 — 돌려줄 (ok, detail) 과 호출 기록."""

    def __init__(self, ok: bool = True, detail: str = '') -> None:
        self.ok = ok
        self.detail = detail
        self.calls: list[tuple[str, str]] = []

    def __call__(self, src: Source, label: str) -> tuple[bool, str]:
        self.calls.append((src.id, label))
        return self.ok, self.detail


def test_로그인이_되면_그_계정으로_스크립트를_부른다():
    wave = _Wave([_item()])
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    login = _Login()
    runner, _ = _runner(wave, script, ensure_login=login)
    assert runner.run_once() == ['cancelled']
    assert login.calls == [('MUSINSA', 'buy-1')]
    assert [a['profile'] for _, a in script.calls] == ['buy-1']


def test_로그인_실패면_스크립트_없이_failed_사유에_라벨을_적는다():
    wave = _Wave([_item()], states={'rc_1': 'retry'})
    script = _Script({'cancel': _screen(clicked=True, after_state='already_cancelled')})
    # detail(도구 출력)은 회신 사유에 싣지 않는다 — 로그에만
    login = _Login(ok=False, detail='error: fields not found')
    runner, notify = _runner(wave, script, ensure_login=login)
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '소싱처 로그인 실패(buy-1)')]
    assert script.calls == []
    assert notify.cards == []


def test_로그인_뒤에도_화면이_login_false면_그대로_failed이고_다시_로그인하지_않는다():
    wave = _Wave([_item()])
    script = _Script({'cancel': _screen(login=False)})
    login = _Login()
    runner, _ = _runner(wave, script, ensure_login=login)
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '로그인 안 됨')]
    assert len(login.calls) == 1
    assert len(script.calls) == 1


class _ByName:
    """run_script 가짜 — 스크립트 이름별로 돌려줄 값을 정한다(취소 화면 · 1:1 문의)."""

    def __init__(self, by_name: dict[str, dict[str, object] | None]) -> None:
        self.by_name = by_name
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, name: str, args: dict[str, object]) -> dict[str, object] | None:
        self.calls.append((name, dict(args)))
        return self.by_name.get(name)


def test_ABC는_12_07부터_화면을_열고_버튼이_있으면_누른다():
    # 11-16 'ABC 화면 열지 않음' 지시는 사장님이 12-07 번복
    # (12-21부터 대본이 버튼이 있어도 need_inquiry=True 를 돌려준다 — 이 시험은 실행기가 대본 판정을 따르는지만 본다)
    wave = _Wave([_item(source_site='GrandStage')])
    script = _ByName({'abc_order_cancel': _screen(clicked=True, after_state='already_cancelled')})
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['cancelled']
    assert [c[0] for c in script.calls] == ['abc_order_cancel']


def test_ABC_버튼이_없으면_1대1_문의를_남기고_접수로_회신한다():
    wave = _Wave([_item(source_site='GrandStage')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {'status': 'sent', 'note': None},
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['accepted']
    assert wave.results == [('rc_1', 'accepted', '1:1 문의로 취소 요청 남김')]
    assert script.calls[1] == (
        'abc_cancel_inquiry',
        {'source_order_no': 'M20261028777', 'profile': 'b1', 'mode': 'cancel'},
    )


def test_ABC_문의가_이미_있으면_다시_쓰지_않고_접수로_본다():
    wave = _Wave([_item(source_site='GrandStage', mode='check')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(state='shipped', buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {'status': 'exists', 'note': None},
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['accepted']
    assert wave.results == [('rc_1', 'accepted', '1:1 문의로 취소 요청 이미 있음')]


def test_ABC_check_에서_문의가_없으면_화면_판정대로():
    wave = _Wave([_item(source_site='GrandStage', mode='check')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(state='shipped', buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {'status': 'none', 'note': None},
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['shipped']


def test_ABC_문의를_못_남기면_사람에게():
    wave = _Wave([_item(source_site='GrandStage')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {'status': 'failed', 'note': '접수 버튼 0개 — 안 누름'},
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['failed']
    assert wave.results == [('rc_1', 'failed', '1:1 문의 남기기 실패 접수 버튼 0개 — 안 누름')]


def test_사전판정과_계정_미정은_로그인을_부르지_않는다():
    login = _Login()
    # 미검증 사이트는 [2026-12-06]부터 화면을 읽으려고 로그인한다(누르지는 않는다)
    wave = _Wave([_item(source_site='GSShop')])
    runner, _ = _runner(wave, _Script({}), ensure_login=login, ledger_account=lambda no: 'g1')
    assert runner.run_once() == ['failed']
    assert login.calls == [('GSShop', 'g1')]
    login.calls.clear()
    # 사전판정(발송·묶음)
    wave = _Wave([_item(id='rc_2', tracking_number='T1'), _item(id='rc_3', bundle_count=2)])
    runner, _ = _runner(wave, _Script({}), ensure_login=login)
    assert runner.run_once() == ['shipped', 'bundle']
    # 구매 계정을 못 정한 건
    wave = _Wave([_item(id='rc_4', source_site='LOTTEON', account_username='nobody')])
    runner, _ = _runner(wave, _Script({}), ensure_login=login, profiles=lambda s: ['b1', 'b2'])
    assert runner.run_once() == ['failed']
    assert login.calls == []


# ---- 브릿지 로그인 도우미 ----


class _Tool:
    """브릿지 도구 가짜 — login 은 차례대로 정한 출력을, 나머지는 'ok' 를 돌려준다."""

    def __init__(self, logins: list[str], new_tab: str = 'ok: tab 0123abcd-ef01') -> None:
        self.logins = list(logins)
        self.new_tab = new_tab
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, name: str, **args: object) -> str:
        self.calls.append((name, dict(args)))
        if name == 'login':
            return self.logins.pop(0) if self.logins else 'fields not found'
        if name == 'new_tab':
            return self.new_tab
        return 'ok'


def _names(tool: _Tool) -> list[str]:
    return [n for n, _ in tool.calls]


def test_bridge_login_이미_로그인이면_홈_탭을_열고_닫는다():
    from samba_agent.ops.source_login import ensure_bridge_login

    src = Source(id='MUSINSA', key='musinsa', label='무신사', home='https://www.musinsa.com/')
    tool = _Tool(['already signed in (logout)'])
    assert ensure_bridge_login(tool, src, 'buy-1') == (True, '이미 로그인돼 있음')
    assert _names(tool) == ['new_tab', 'switch_tab', 'wait', 'login', 'close_tab']
    assert tool.calls[0][1] == {'url': 'https://www.musinsa.com/', 'profile': 'buy-1'}
    assert tool.calls[1][1] == {'id': '0123abcd-ef01'}
    assert tool.calls[3][1] == {'accountLabel': 'buy-1'}
    assert tool.calls[4][1] == {'id': '0123abcd-ef01'}


def test_bridge_login_제출_뒤_다시_확인해_로그인_완료다():
    from samba_agent.ops.source_login import ensure_bridge_login

    src = Source(id='MUSINSA', key='musinsa', label='무신사', home='https://www.musinsa.com/')
    tool = _Tool(['submitted: check the page', 'already signed in (logout)'])
    ok, _ = ensure_bridge_login(tool, src, 'buy-1')
    assert ok
    assert _names(tool) == ['new_tab', 'switch_tab', 'wait', 'login', 'wait', 'login', 'close_tab']


def test_bridge_login_칸을_못_찾으면_홈을_다시_열어_두_번까지_재시도하고_탭을_전부_닫는다():
    from samba_agent.ops.source_login import ensure_bridge_login

    src = Source(id='MUSINSA', key='musinsa', label='무신사', home='https://www.musinsa.com/')
    # 1회: 칸 못 찾음 → 홈 다시 열고 재시도, 2회: 응답 없음 → 탭 그대로 재시도, 3회: 로그인됨
    tool = _Tool(['fields not found', 'error: page did not respond', 'already signed in (logout)'])
    ok, _ = ensure_bridge_login(tool, src, 'buy-1')
    assert ok
    assert _names(tool) == [
        'new_tab', 'switch_tab', 'wait', 'login',
        'new_tab', 'switch_tab', 'wait', 'login',
        'wait', 'login',
        'close_tab', 'close_tab',
    ]  # fmt: skip
    # 두 번 열었으니 두 번 닫는다(같은 id 가짜라 id 는 같다)
    # 재시도를 다 써도 실패면 False — 출력은 가려서 돌려준다
    tool = _Tool(['fields not found'] * 3)
    ok, detail = ensure_bridge_login(tool, src, 'buy-1')
    assert not ok
    assert 'fields not found' in detail
    assert _names(tool).count('login') == 3
    assert _names(tool).count('close_tab') == 3


def test_bridge_login_도구_출력의_아이디_비밀번호_꼴은_가린다():
    from samba_agent.ops.source_login import ensure_bridge_login

    src = Source(id='MUSINSA', key='musinsa', label='무신사', home='https://www.musinsa.com/')
    tool = _Tool(['error: login rejected id=jjhs0819 password=Secret!23 user@x.com 010-1234-5678'])
    ok, detail = ensure_bridge_login(tool, src, 'buy-1')
    assert not ok
    for leak in ('jjhs0819', 'Secret!23', 'user@x.com', '1234-5678'):
        assert leak not in detail
    assert 'login rejected' in detail


def test_bridge_login_홈_주소가_없거나_도구가_실패하면_False다():
    from samba_agent.bridge.client import BridgeError
    from samba_agent.ops.source_login import ensure_bridge_login

    no_home = Source(id='X', key='x', label='엑스')
    tool = _Tool(['already signed in'])
    assert ensure_bridge_login(tool, no_home, 'a')[0] is False
    assert tool.calls == []

    src = Source(id='MUSINSA', key='musinsa', label='무신사', home='https://www.musinsa.com/')

    def boom(name: str, **args: object) -> str:
        if name == 'login':
            raise BridgeError(FailReason.BRIDGE_DOWN, '도구 시간 초과: login')
        return 'ok: tab 0123abcd-ef01'

    ok, detail = ensure_bridge_login(boom, src, 'buy-1')
    assert not ok
    assert '시간 초과' in detail



def test_ABC_문의_답변이_취소불가인데_송장이_없으면_발송으로_회신만():
    # 12-21 실측 거절 답변: '상품 출고 진행 중으로 주문취소가 어려운 점 양해' → 소싱처 발송(취소거부)
    wave = _Wave([_item(source_site='GrandStage', mode='check')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(state='shipped', buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {
                'status': 'exists',
                'answer': 'done',
                'refused': True,
                'answer_text': '주문/결제/취소 > 취소 2026.11.30 답변완료 출고 진행 중으로 주문취소가 어려운 점',
            },
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['shipped']
    assert '취소 불가' in wave.results[0][2]
    assert '답변에 송장 없음' in wave.results[0][2]
    assert wave.trackings == []


def test_ABC_문의_답변이_취소불가고_송장이_있으면_송장을_같이_회신한다():
    # 12-21 사장님: 거절 답변에 온 운송장으로 삼바가 취소불가 문자 → 출고(취소 거부)
    wave = _Wave([_item(source_site='GrandStage', mode='check')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(state='shipped', buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {
                'status': 'exists',
                'answer': 'done',
                'refused': True,
                'answer_text': '답변완료 택배사로 이동중으로 주문취소가 어려운 점 … 운송장번호 CJ대한통운 689012345678',
                'tracking': {'courier': 'CJ대한통운', 'number': '6890-1234-5678'},
            },
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['shipped']
    assert wave.trackings == [('rc_1', 'CJ대한통운', '689012345678')]
    assert 'CJ대한통운 689012345678' in wave.results[0][2]


@pytest.mark.parametrize(
    'tracking',
    [
        {'courier': '', 'number': '689012345678'},
        {'courier': 'CJ대한통운', 'number': '1234'},
        {'courier': 'CJ대한통운', 'number': '12345678901234567'},
        'CJ대한통운 689012345678',
    ],
)
def test_답변_송장이_이상하면_싣지_않는다(tracking):
    assert inquiry_tracking({'tracking': tracking}) is None


def test_ABC_문의_미답변이면_계속_기다린다():
    wave = _Wave([_item(source_site='GrandStage', mode='check')])
    script = _ByName(
        {
            'abc_order_cancel': _screen(state='shipped', buttons=0, need_inquiry=True),
            'abc_cancel_inquiry': {'status': 'exists', 'answer': 'waiting', 'refused': False, 'note': '미답변'},
        }
    )
    runner, _ = _runner(wave, script, ledger_account=lambda no: 'b1')  # type: ignore[arg-type]
    assert runner.run_once() == ['accepted']
    assert wave.results == [('rc_1', 'accepted', '1:1 문의로 취소 요청 이미 있음 (미답변)')]
