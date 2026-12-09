"""롯데홈 파트너스 자동 로그인 — 화면 글 판정(2026-12-09 실측 화면, 번호는 가짜)."""

import datetime as dt

from samba_agent.ops.lottehome_partners import (
    clickable_id,
    code_box,
    fresh_code,
    login_fields,
    mail_codes,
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
