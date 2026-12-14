"""롯데홈 파트너스 자동 로그인 — 화면 글 판정(2026-12-09 실측 화면, 번호는 가짜)."""

import datetime as dt

from samba_agent.ops.lottehome_partners import (
    KST,
    clickable_id,
    code_box,
    fail_notice,
    fresh_code,
    login_fields,
    mail_codes,
    next_try_text,
    recover_notice,
)

# 지메일 '인증번호 안내' 대화 화면 글(실측 모양, 번호 바꿈)
THREAD = (
    '인증번호 안내 받은편지함 롯데홈쇼핑 오전 10:37 (7분 전) [롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 '
    '111111 입니다. 본 인증번호는 2분간 유효합니다. 롯데홈쇼핑 오전 10:39 (5분 전) [롯데홈쇼핑] 요청하신 Partners '
    '로그인 2차 인증번호는 222222 입니다. 본 인증번호는 2분간 유효합니다. 롯데홈쇼핑 <master@lotteimall.com> '
    '오전 10:41 (3분 전) 반응 추가 답장 더보기 나에게 이 메일은 영어로 작성된 것 같습니다 한국어로 번역 '
    '[롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 333333 입니다. 본 인증번호는 2분간 유효합니다.'
)

LOGIN_PAGE = """INTERACTIVE ELEMENTS:
[1] clickable "로그인"
[2] clickable "비밀번호 재발급"
[6] textbox value="0300LT"
[7] textbox value="비밀번호"
[8] textbox value="휴대폰번호 또는 이메일주소"
[9] clickable "공동인증서 로그인"
"""

CODE_PAGE = """INTERACTIVE ELEMENTS:
[1] clickable "로그인"
[6] textbox value="0300LT"
[7] textbox (SECRET)
[8] textbox value="someone@gmail.com"
[14] textbox value=""
[15] textbox value="입력한 이메일(someone@gmail.com)로 인증번호 6자리가 발송되었습니다."
[16] clickable "확인"
"""


def test_mail_codes_in_order_with_time():
    assert mail_codes(THREAD) == [
        (dt.time(10, 37), '111111'),
        (dt.time(10, 39), '222222'),
        (dt.time(10, 41), '333333'),
    ]


def test_afternoon_hours():
    t = '롯데홈쇼핑 오후 4:31 (3분 전) [롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 444444 입니다.'
    assert mail_codes(t) == [(dt.time(16, 31), '444444')]
    t12 = '오후 12:05 [롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 555555 입니다.'
    assert mail_codes(t12) == [(dt.time(12, 5), '555555')]


def test_fresh_code_takes_last_after_request():
    assert fresh_code(THREAD, dt.time(10, 41, 30)) == '333333'
    assert fresh_code(THREAD, dt.time(10, 38)) == '333333'


def test_fresh_code_ignores_old_mail():
    assert fresh_code(THREAD, dt.time(10, 42)) is None


def test_old_days_mail_is_ignored():
    # 지난 날 메일은 '12월 7일 (월) 오후 4:28' 꼴 — 시각만 보면 오늘로 착각한다
    t = '12월 7일 (월) 오후 4:28 (2일 전) [롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 666666 입니다.'
    assert mail_codes(t) == []
    assert fresh_code(t + ' ' + THREAD, dt.time(10, 40)) == '333333'


def test_login_fields_on_first_screen():
    assert login_fields(LOGIN_PAGE) == (7, 8, 1)


def test_login_fields_after_fill():
    assert login_fields(CODE_PAGE) == (7, 8, 1)


def test_code_box_is_new_empty_box_after_email():
    assert code_box(CODE_PAGE, 8) == 14
    assert code_box(LOGIN_PAGE, 8) is None


def test_clickable_id_takes_last():
    page = '[16] clickable "확인"\n[21] clickable "확인"\n'
    assert clickable_id(page, '확인') == 21
    assert clickable_id(page, '취소') is None


# ---------- 실패·복구 알림(12-09 시험 중 빨간 줄만 남아 '계속 고장'처럼 보였던 일) ----------


def _at(h: int, m: int) -> dt.datetime:
    return dt.datetime(2026, 12, 9, h, m, tzinfo=KST)


def test_next_try_text() -> None:
    assert next_try_text(_at(10, 47), 1) == '다음 시도 11:07(20분 뒤)'
    assert next_try_text(_at(16, 50), 2) == '오늘 유지 시간 끝 — 내일 08:00 다시'
    assert next_try_text(_at(10, 0), 5) == '오늘 시도 5번 다 씀 — 내일 08:00 다시'


def test_fail_then_recover() -> None:
    st: dict[str, object] = {'date': '2026-12-09', 'attempts': 1}
    msg = fail_notice(st, '인증번호 발송 안내가 안 뜸', 1, _at(10, 47))
    assert msg is not None and '오늘 1번째 시도' in msg and '다음 시도 11:07' in msg
    # 같은 이유가 또 나면 알림 생략
    assert fail_notice(st, '인증번호 발송 안내가 안 뜸 — 화면글', 2, _at(11, 7)) is None
    # 다른 이유면 다시 알림
    assert fail_notice(st, '저장된 비밀번호를 못 넣음(키마스터 잠김·계정 없음)', 3, _at(11, 27)) is not None
    assert recover_notice(st) == '자동 로그인 복구됨(실패 3번 뒤 성공)'
    assert st == {'date': '2026-12-09', 'attempts': 1}
    # 실패 없이 성공하면 복구 알림 없음
    assert recover_notice(st) is None


# ---------- 삼바브라우저 '바쁨'(409) 처리 — 12-10 자동결제 중 거짓 로그아웃 판정 ----------

import httpx  # noqa: E402
import pytest  # noqa: E402

from samba_agent.ops.lottehome_partners import BridgeBusy, call_until_free  # noqa: E402


def test_busy_then_free_returns_result():
    replies = iter([httpx.Response(409, json={'error': 'busy'}), httpx.Response(200, json={'ok': True, 'result': 'x'})])
    assert call_until_free(lambda: next(replies), wait_s=5, step_s=0) == {'ok': True, 'result': 'x'}


def test_busy_too_long_raises_instead_of_empty_page():
    with pytest.raises(BridgeBusy):
        call_until_free(lambda: httpx.Response(409, json={'error': 'busy'}), wait_s=0, step_s=0)


# ---------- 12-10 거짓 ok·이메일 재입력 ----------

_EXPIRED_PAGE = '''INTERACTIVE ELEMENTS:
[21] clickable "비밀번호 변경 (만료 83일 남음)"
[24] clickable "조회"
[200] textbox value="세션이 만료되었습니다. 다시 로그인 하십시오."
[201] clickable "확인"
'''
_ALIVE_PAGE = '''INTERACTIVE ELEMENTS:
[16] textbox value=""
[8] textbox value="휴대폰번호 또는 이메일주소"
[21] clickable "비밀번호 변경 (만료 83일 남음)"
[30] textbox value="-"
'''
_EMAIL_MISSING_PAGE = '''INTERACTIVE ELEMENTS:
[8] textbox value="a@b.com"
[90] textbox value="로그인을 진행 할 수 없습니다. 휴대폰번호 또는 이메일주소는 필수 입니다."
[91] clickable "확인"
'''


def test_expired_alert_is_not_logged_in() -> None:
    from samba_agent.ops.lottehome_partners import expired_alert, logged_in_page

    assert expired_alert(_EXPIRED_PAGE)
    assert not logged_in_page(_EXPIRED_PAGE)
    # 로그인 표시의 '(만료 83일 남음)' 이나 숨은 로그인칸 안내는 만료가 아니다
    assert not expired_alert(_ALIVE_PAGE)
    assert logged_in_page(_ALIVE_PAGE)


def test_email_missing_notice() -> None:
    from samba_agent.ops.lottehome_partners import email_missing, expired_alert

    assert email_missing(_EMAIL_MISSING_PAGE)
    assert not email_missing(_ALIVE_PAGE)
    # 로그인 실패 안내('로그인을 진행 할 수 없습니다')를 세션 만료로 보지 않는다
    assert not expired_alert(_EMAIL_MISSING_PAGE)


def test_touch_reports_expired_after_lookup(monkeypatch) -> None:
    from samba_agent.ops import lottehome_partners as m

    monkeypatch.setattr(m.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(m, 'session_left', lambda _lh: None)
    pages = {'find_elements': '[116] clickable "배송조회"\n[24] clickable "조회"', 'get_page': _EXPIRED_PAGE}

    def lh(name: str, **_kw: object) -> dict[str, object]:
        if name == 'click':
            return {'ok': True, 'result': 'ok'}
        return {'ok': True, 'result': pages.get(name, '')}

    text, expired = m.touch(lh, 0)
    assert expired and '배송조회' in text and '세션 끝남' in text


def test_touch_alive_when_session_refilled(monkeypatch) -> None:
    from samba_agent.ops import lottehome_partners as m

    monkeypatch.setattr(m.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(m, 'session_left', lambda _lh: 179 * 60)
    pages = {'find_elements': '[71] clickable "주문배송조회"\n[24] clickable "조회"', 'get_page': _ALIVE_PAGE}

    def lh(name: str, **_kw: object) -> dict[str, object]:
        return {'ok': True, 'result': 'ok' if name == 'click' else pages.get(name, '')}

    text, expired = m.touch(lh, 0)
    assert not expired and '열기 ok' in text


def test_touch_expired_when_back_on_login_screen(monkeypatch) -> None:
    from samba_agent.ops import lottehome_partners as m

    monkeypatch.setattr(m.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(m, 'session_left', lambda _lh: None)
    login_screen = '[1] clickable "로그인"\n[8] textbox value="휴대폰번호 또는 이메일주소"\n'
    pages = {'find_elements': '[116] clickable "배송조회"\n[24] clickable "조회"', 'get_page': login_screen}

    def lh(name: str, **_kw: object) -> dict[str, object]:
        return {'ok': True, 'result': 'ok' if name == 'click' else pages.get(name, '')}

    text, expired = m.touch(lh, 0)
    assert expired and '알림' not in text


def test_error_popup_at_page_text_end() -> None:
    from samba_agent.ops.lottehome_partners import error_popup

    assert error_popup('INTERACTIVE ELEMENTS:\n\nPAGE TEXT:\n… SCM주문상세내역조회 확인 오류 확인 경고')
    assert error_popup('PAGE TEXT:\n… 판매현황분석 > SCM주문상세내역조회 확인 오류')
    assert not error_popup('PAGE TEXT:\n… 공지사항 오류신고 안내 조회')


def test_extend_notice_today_to_plus7() -> None:
    import datetime as dt

    from samba_agent.ops.lottehome_partners import extend_notice

    assert extend_notice(dt.date(2026, 12, 11)).startswith('예상 배송 일정은 12월 11일~12월 18일 입니다. 불편을 드려')
    assert '1월 2일' in extend_notice(dt.date(2026, 12, 26))  # 해 넘김
    assert extend_notice(dt.date(2026, 12, 11)).endswith('조금만 더 기다려주시면 감사하겠습니다.')


def test_died_notice_only_when_today_run_vanished() -> None:
    from samba_agent.ops.lottehome_partners import died_notice

    today = '2026-12-14'
    # 앞 회차가 '유지 끝' 없이 사라짐 → 알림
    msg = died_notice({'keep_date': today, 'keep_running': True, 'keep_last': '12:56'}, today)
    assert msg and '12:56' in msg
    # 정상으로 끝났거나, 어제 기록이거나, 오늘 첫 시작 → 알림 없음
    assert died_notice({'keep_date': today, 'keep_running': False}, today) is None
    assert died_notice({'keep_date': '2026-12-13', 'keep_running': True}, today) is None
    assert died_notice({}, today) is None
