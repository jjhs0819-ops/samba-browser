# 우리 포크 설정 — 원작자 무신사머니 충전 코드를 우리 삼바브라우저에 맞춘 부분(2026-12-01)
# - 전용 창(X-Samba-Window) 기능이 없는 우리 앱: 기본은 창 없이(기본 창 + 전용 레인)
# - 슬랙 알림은 SAMBA_MONEY_SLACK=1 일 때만
# - 공용 폰 잠금 모듈은 저장소 사본
from types import SimpleNamespace

from samba_agent.ops import money_voucher_buy as buy


def _bridge():
    return buy._WindowBridge('http://127.0.0.1:1', 'tok', allowed=buy.TOOLS, lane=buy.LANE)


def test_창_없이_돌면_창_헤더를_보내지_않고_레인_탭은_늘_닫는다(monkeypatch):
    monkeypatch.setattr(buy, 'WINDOW', '')
    b = _bridge()
    try:
        assert 'X-Samba-Window' not in b._headers()
    finally:
        b.close()
    g = buy.make_guard('http://127.0.0.1:1', 'tok')
    assert isinstance(g, buy.NoWindowGuard)
    g.open()
    assert g.names() == []
    assert buy.lane_tabs_to_close(g) is True
    assert '전용 창 기능 없음' in buy.close_stale_window(g, 'money-topup-old', lambda _n: _bridge())


def test_창_이름을_주면_원작자_방식(monkeypatch):
    monkeypatch.setattr(buy, 'WINDOW', 'money-topup')
    b = _bridge()
    try:
        assert b._headers().get('X-Samba-Window') == 'money-topup'
    finally:
        b.close()
    assert isinstance(buy.make_guard('http://127.0.0.1:1', 'tok'), buy.WindowGuard)


def test_슬랙은_명시적으로_켤_때만(monkeypatch):
    class _Tok:
        def get_secret_value(self):
            return 'xoxb-test'

    s = SimpleNamespace(slack_bot_token=_Tok())
    monkeypatch.delenv('SAMBA_MONEY_SLACK', raising=False)
    n = buy.Notifier(True, s)
    assert n.poster is None
    assert n.post('시작') is False


def test_공용_폰_잠금_모듈은_저장소_사본이다(monkeypatch):
    assert buy.SHARED_LOCK_PATH.exists()
    assert buy.SHARED_LOCK_PATH.parts[-3:] == ('tools', 'phone_arbiter', 'phone_lock.py')
    mod = buy._load_shared_lock()
    assert hasattr(mod, 'acquire') and hasattr(mod, 'release')
