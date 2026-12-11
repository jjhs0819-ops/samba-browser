"""무신사머니 9종류 × 구매 계정 돌려 사기(사장님 2026-12-11) — 가짜 결제·등록으로 순서·멈춤 조건을 본다."""

from pathlib import Path
from typing import Any

from samba_agent.ops import money_topup_auto as auto
from samba_agent.ops import money_topup_fill as f
from samba_agent.ops import money_voucher_buy as buy
from samba_agent.ops import money_voucher_redeem as r

TARGET = 'buy-1'


# ─── 순수 함수 ───


def test_vouchers_nine_kinds_big_first():
    amounts = [v.amount for v in buy.VOUCHERS]
    assert len(amounts) == 9
    assert amounts == sorted(amounts, reverse=True)
    assert buy.voucher_for(70_000).goods_no == '4762611'
    assert buy.voucher_for(500_000).name == '무신사머니 50만원 상품권'
    assert buy.voucher_for(10_000).url.endswith('/4756090')


def test_greedy_plan_never_exceeds():
    assert f.greedy_plan(150_000, buy.VOUCHERS) == [100_000, 50_000]
    # 로봇 기본은 7만원권 이하만(10만원 이상은 롯데카드 ARS)
    assert f.greedy_plan(150_000) == [70_000, 70_000, 10_000]
    assert [v.amount for v in buy.ROBOT_VOUCHERS] == [70_000, 50_000, 30_000, 20_000, 10_000]
    assert f.greedy_plan(9_999) == []
    for need in (0, 10_000, 273_610, 1_999_999):
        assert sum(f.greedy_plan(need)) <= need


def test_limit_message():
    assert buy.is_limit_message('최대 구매수량을 초과하여 구매할 수 없습니다.')
    assert buy.is_limit_message('구매 가능 수량을 초과했습니다')
    assert buy.is_limit_message('더 이상 구매하실 수 없는 상품입니다')
    # 상품 화면 안내 문구(늘 보임)는 창으로 보지 않는다
    assert not buy.is_limit_message('구매일로부터 30일간 1인당 최대 10개 구매 가능')
    assert not buy.is_limit_message('선물하기 (회원 전용)')


def test_order_form_checks_voucher_amount():
    v = buy.voucher_for(100_000)
    tree = 'button "100,000원 결제하기"\n[1] radio "카드 결제"\n[2] radio value="on"'
    text = '주문 상품 무신사머니 10만원 상품권 100,000원'
    form = buy.parse_order_form('https://www.musinsa.com/order/order-form', tree, text, v)
    assert form.amount == 100_000 and form.qty == 1
    assert buy.check_order_form(form, need_card=False, voucher=v) == []
    # 7만원권으로 검사하면 걸린다
    assert buy.check_order_form(form, need_card=False)


# ─── 드라이버(가짜) ───


class Note:
    def __init__(self) -> None:
        self.posts: list[str] = []

    def post(self, text: str) -> bool:
        self.posts.append(text)
        return True


class Reg:
    def __init__(self, bal: int | None, login_ok: dict[str, bool] | None = None) -> None:
        self.bal = bal
        self.login_ok = login_ok or {}
        self.logins: list[str] = []

    def balance(self, acc: str) -> int | None:
        return self.bal

    def ensure_login(self, profile: str) -> tuple[bool, str]:
        self.logins.append(profile)
        ok = self.login_ok.get(profile, True)
        return ok, '로그인돼 있음' if ok else '키마스터에 계정 없음'


class Shop:
    """구매 계정별 종류별 남은 장수(무신사 한도 흉내) — 0 이면 구매수량 초과 창."""

    def __init__(self, left: dict[str, dict[int, int]]) -> None:
        self.left = left
        self.calls: list[tuple[bool, str, int]] = []
        self.n = 0

    def pay(self, force: bool, buyer: str, amount: int) -> dict[str, Any]:
        self.calls.append((force, buyer, amount))
        if self.left.get(buyer, {}).get(amount, 0) <= 0:
            return {
                'result': buy.R_LIMIT,
                'reason': '구매수량 초과 창',
                'after_gift_click': '최대 구매수량 초과',
            }
        self.left[buyer][amount] -= 1
        self.n += 1
        return {'result': buy.R_SUCCESS, 'order_no': f'2026121122{self.n:010d}'}


def _redeem_ok(reg: Reg):
    seen: list[tuple[str, str, int]] = []

    def fn(
        reg_: Any, account: str, order_no: str, *, buyer: str, amount: int, **kw: Any
    ) -> r.RedeemResult:
        seen.append((buyer, order_no, amount))
        before = reg.bal
        reg.bal = (reg.bal or 0) + amount
        return r.RedeemResult(
            True, r.R_REDEEMED, 'ok', before=before, after=reg.bal, submitted=True
        )

    return fn, seen


def _filler(tmp_path: Path, reg: Reg, shop: Shop, buyers=('buy-1', 'buy-2', 'buy-3'), **kw: Any):
    fn, seen = _redeem_ok(reg)
    note = Note()
    fl = f.RotatingFiller(
        reg=reg,
        notify=note,
        target=TARGET,
        buyers=list(buyers),
        pay=shop.pay,
        redeem_link_fn=fn,
        state_path=tmp_path / 's.json',
        progress_path=tmp_path / 'p.jsonl',
        sleep=lambda s: None,
        **{'vouchers': buy.VOUCHERS, **kw},
    )
    return fl, seen, note


ALL = {a: 0 for a in (v.amount for v in buy.VOUCHERS)}


def test_big_first_then_next_kind_on_limit(tmp_path: Path):
    # 50만 1장 남음, 30만 0장(창) → 20만 …
    reg = Reg(1_000_000)
    shop = Shop({'buy-1': {**ALL, 500_000: 1, 200_000: 5, 100_000: 1}})
    fl, _seen, _ = _filler(tmp_path, reg, shop, buyers=('buy-1',))
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert reg.bal == 2_000_000
    # 50만 1장 → 50만 창 → 30만 창 → 20만 2장(남은 10만이라 20만은 더 안 누름) → 10만 1장
    assert [a for _, _, a in shop.calls] == [500_000, 500_000, 300_000, 200_000, 200_000, 100_000]
    assert out['blocked']['buy-1'] == [500_000, 300_000]
    assert out['paid'] == 4 and out['paid_won'] == 1_000_000


def test_never_exceeds_target(tmp_path: Path):
    reg = Reg(1_850_000)  # 15만 남음 → 10만 + 5만
    shop = Shop({'buy-1': {a: 10 for a in ALL}})
    fl, _, _ = _filler(tmp_path, reg, shop, buyers=('buy-1',))
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert [a for _, _, a in shop.calls] == [100_000, 50_000]
    assert reg.bal == 2_000_000


def test_moves_to_next_buyer_when_all_kinds_blocked(tmp_path: Path):
    reg = Reg(1_700_000)  # 30만 남음
    shop = Shop({'buy-1': dict(ALL), 'buy-2': {**ALL, 200_000: 1, 100_000: 1}})
    fl, seen, _ = _filler(tmp_path, reg, shop)
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert reg.logins == ['buy-1', 'buy-2']  # buy-3 은 갈 필요 없음
    assert [b for b, _, _ in seen] == ['buy-2', 'buy-2']
    assert reg.bal == 2_000_000
    # buy-1 은 남은 금액(30만) 이하 종류만 눌러 봄 — 50만은 누르지 않는다
    assert all(a <= 300_000 for b, a in [(b, a) for _, b, a in shop.calls])


def test_all_buyers_exhausted(tmp_path: Path):
    reg = Reg(1_000_000)
    shop = Shop({'buy-1': dict(ALL), 'buy-2': {**ALL, 10_000: 2}, 'buy-3': dict(ALL)})
    fl, _, note = _filler(tmp_path, reg, shop)
    out = fl.run()
    assert out['result'] == f.R_EXHAUSTED
    assert reg.bal == 1_020_000
    assert reg.logins == ['buy-1', 'buy-2', 'buy-3']
    assert out['limit_seen'] == ['최대 구매수량 초과']
    assert any('모두 살 수 있는 종류 없음' in p for p in note.posts)


def test_login_failure_skips_buyer(tmp_path: Path):
    reg = Reg(1_990_000, login_ok={'buy-2': False})
    shop = Shop({'buy-1': dict(ALL), 'buy-3': {**ALL, 10_000: 1}})
    fl, seen, _ = _filler(tmp_path, reg, shop)
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert 'buy-2' in out['login_failed']
    assert not any(b == 'buy-2' for _, b, _ in shop.calls)
    assert seen[0][0] == 'buy-3'


def test_force_only_after_confirmed(tmp_path: Path):
    reg = Reg(1_800_000)
    shop = Shop({'buy-1': {**ALL, 100_000: 2}})
    fl, _, _ = _filler(tmp_path, reg, shop, buyers=('buy-1',))
    fl.run()
    # 20만 창(결제 전) → 10만 첫 장은 그냥, 앞 장 등록까지 확인된 다음 장만 --force
    assert [(c[0], c[2]) for c in shop.calls] == [
        (False, 200_000),
        (False, 100_000),
        (True, 100_000),
    ]


def test_not_signed_in_relogins_once(tmp_path: Path):
    reg = Reg(1_990_000)
    calls: list[str] = []

    def pay(force: bool, buyer: str, amount: int) -> dict[str, Any]:
        calls.append(buyer)
        if len(calls) == 1:
            return {'result': buy.R_ABORT, 'signed_in': False, 'last_step': 'checkout'}
        return {'result': buy.R_SUCCESS, 'order_no': '202612112200000001'}

    fn, _ = _redeem_ok(reg)
    fl = f.RotatingFiller(
        reg=reg,
        notify=Note(),
        target=TARGET,
        buyers=['buy-1'],
        pay=pay,
        redeem_link_fn=fn,
        state_path=tmp_path / 's.json',
        progress_path=None,
        sleep=lambda s: None,
        vouchers=buy.VOUCHERS,
    )
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert reg.logins == ['buy-1', 'buy-1']


def test_redeem_failure_stops(tmp_path: Path):
    reg = Reg(1_900_000)
    shop = Shop({'buy-1': {**ALL, 100_000: 1}})

    def bad(*a: Any, **kw: Any) -> r.RedeemResult:
        return r.RedeemResult(False, r.R_MISMATCH, '잔액 그대로', before=1_900_000, after=1_900_000)

    fl = f.RotatingFiller(
        reg=reg,
        notify=Note(),
        target=TARGET,
        buyers=['buy-1'],
        pay=shop.pay,
        redeem_link_fn=bad,
        state_path=tmp_path / 's.json',
        progress_path=None,
        sleep=lambda s: None,
        vouchers=buy.VOUCHERS,
    )
    out = fl.run()
    assert out['result'] == f.R_STOPPED and out['paid'] == 1


def test_max_count_stops(tmp_path: Path):
    reg = Reg(0)
    shop = Shop({'buy-1': {a: 99 for a in ALL}})
    fl, _, _ = _filler(tmp_path, reg, shop, buyers=('buy-1',), max_count=2)
    out = fl.run()
    assert out['result'] == f.R_STOPPED and out['paid'] == 2


def test_already_full_does_nothing(tmp_path: Path):
    reg = Reg(1_995_000)
    shop = Shop({})
    fl, _, _ = _filler(tmp_path, reg, shop)
    out = fl.run()
    assert out['result'] == f.R_DONE and shop.calls == [] and reg.logins == []


# ─── 자동 실행기: 전부 막힘은 자동 결제를 막지 않고, 감시는 그날 다시 누르지 않는다 ───


def _auto(tmp_path: Path, mode: str, fill_out: dict[str, Any], posts: list):
    class Shell:
        pass

    def notify(level: str, title: str, conc: str, todo: str) -> bool:
        posts.append((level, title, conc, todo))
        return True

    import contextlib

    from samba_agent.ops import phone_dnd

    @contextlib.contextmanager
    def during(shell, marker, report):
        yield None

    phone_dnd_during = phone_dnd.during
    phone_dnd.during = during  # type: ignore[assignment]
    a = auto.Auto(
        mode=mode,
        notify=notify,
        plan_fn=lambda: {
            'result': '계획',
            'balance': {TARGET: 300_000},
            'total': 5,
            'need': 1_700_000,
        },
        fill_fn=lambda: fill_out,
        pay_state_fn=lambda: {'runs': []},
        auto_state_path=tmp_path / 'auto.json',
        dnd_shell_fn=lambda: Shell(),
        dnd_marker=tmp_path / 'dnd',
    )
    return a, lambda: setattr(phone_dnd, 'during', phone_dnd_during)


def test_auto_exhausted_not_blocking(tmp_path: Path):
    posts: list = []
    out = {
        'result': f.R_EXHAUSTED,
        'paid': 2,
        'paid_won': 20_000,
        'buyers': ['buy-1', 'buy-2'],
        'start_balance': {TARGET: 300_000},
        'end_balance': {TARGET: 320_000},
        'limit_seen': ['최대 구매수량'],
    }
    a, undo = _auto(tmp_path, auto.M_NIGHTLY, out, posts)
    try:
        a.run()
        st = auto.load_json(tmp_path / 'auto.json')
        assert 'blocked' not in st and st.get('exhausted_on')
        assert posts[-1][0] == 'warn' and '구매수량 초과' in posts[-1][1]
        # 같은 날 감시는 다시 누르지 않는다
        a.mode = auto.M_WATCH
        res = a.run()
        assert res['result'] == '건너뜀'
    finally:
        undo()


def test_slack_card_format():
    sent: list = []

    def post(token: str, channel: str, text: str) -> dict:
        sent.append((channel, text))
        return {'ok': True}

    n = auto.slack_card('xoxb-test', '#무신사머니', post)
    assert n('warn', '제목', '결론', '할 일')
    assert sent[0][0] == '#무신사머니' and '*제목*' in sent[0][1] and '👉 할 일' in sent[0][1]


def test_gift_click_alert_becomes_limit(tmp_path: Path):
    """선물하기 뒤 무신사 경고창(앱이 `page dialog:` 줄로 알려 줌)이 구매수량 문구면 구매수량 초과(결제 전)."""
    import pytest

    class _Res:
        def __init__(self, text: str) -> None:
            self.result = text

    class Bridge:
        def call(self, name: str, **kw: Any) -> _Res:
            return _Res(
                'page dialog: "최대 구매수량을 초과하여 구매하실 수 없습니다."\n'
                '{"ok": false, "tab": "t1", "why": "선물하기 뒤 주문서로 안 넘어감", "fresh": []}'
            )

    run = buy._new_run('checkout')
    rn = buy.Runner(
        Bridge(),
        'checkout',
        'link',
        1,
        Note(),
        tmp_path / 's.json',
        run,  # type: ignore[arg-type]
        voucher=buy.voucher_for(70_000),
        profile='buy-2',
    )
    with pytest.raises(buy.LimitReached):
        rn.open_checkout()
    assert rn.summary['gift_dialogs'] == ['최대 구매수량을 초과하여 구매하실 수 없습니다.']


def test_app_log_dialog_parse(tmp_path: Path):
    log = tmp_path / 'app.log'
    log.write_text('앞줄\n', encoding='utf-8')
    at = buy.app_log_size(log)
    with log.open('a', encoding='utf-8') as fp:
        fp.write(
            '권한 조회 거부: geolocation\n'
            '페이지 대화상자 alert 확인: 다음 상품의 최대 구매수량을 이미 구매하셨으므로 더 이상 구매하실 수 없습니다.\n'
            '30일 동안 최대 10개까지 @ www.musinsa.com/products/4762611\n'
            '페이지 대화상자 alert 확인: 다른 상품 @ www.musinsa.com/products/4762773\n'
        )
    got = buy.app_dialogs_since(at, '4762611', log)
    assert got == [
        '다음 상품의 최대 구매수량을 이미 구매하셨으므로 더 이상 구매하실 수 없습니다. 30일 동안 최대 10개까지'
    ]
    assert buy.is_limit_message(got[0])
    assert buy.app_dialogs_since(None, '4762611', log) == []


def test_lane_alert_from_app_log_becomes_limit(tmp_path: Path):
    import pytest

    class _Res:
        def __init__(self, text: str) -> None:
            self.result = text

    class Bridge:
        def call(self, name: str, **kw: Any) -> _Res:
            return _Res(
                '{"ok": false, "tab": "t1", "why": "선물하기 뒤 주문서로 안 넘어감", "fresh": []}'
            )

    rn = buy.Runner(
        Bridge(),
        'checkout',
        'link',
        1,
        Note(),
        tmp_path / 's.json',
        buy._new_run('checkout'),  # type: ignore[arg-type]
        voucher=buy.voucher_for(70_000),
        profile='buy-1',
        app_log_size=lambda: 10,
        app_dialogs=lambda at, goods: (
            ['다음 상품의 최대 구매수량을 이미 구매하셨으므로 더 이상 구매하실 수 없습니다.']
            if at == 10 and goods == '4762611'
            else []
        ),
    )
    with pytest.raises(buy.LimitReached):
        rn.open_checkout()


def test_robot_default_skips_100k_and_up(tmp_path: Path):
    reg = Reg(1_800_000)
    shop = Shop({'buy-1': {a: 10 for a in ALL}})
    fl, _, _ = _filler(tmp_path, reg, shop, buyers=('buy-1',), vouchers=buy.ROBOT_VOUCHERS)
    out = fl.run()
    assert out['result'] == f.R_DONE
    assert [a for _, _, a in shop.calls] == [70_000, 70_000, 50_000, 10_000]
    assert reg.bal == 2_000_000
