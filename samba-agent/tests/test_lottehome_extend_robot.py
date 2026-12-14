"""롯데홈 연장 로봇 판정 시험 [2026-12-14]."""

import datetime as dt

from samba_agent.ops import lottehome_extend_robot as r

T = {
    'key': '20261214H68115:1145068420',
    'ord_dtl_sn': '1145068420',
    'promise_date': '2026-12-16',
    'new_date': '2026-12-23',
}


def _at(h: int, m: int) -> dt.datetime:
    return dt.datetime(2026, 12, 15, h, m, tzinfo=r.KST)


def test_window() -> None:
    assert not r.in_window(_at(7, 59))
    assert r.in_window(_at(8, 0))
    assert r.in_window(_at(15, 44))
    assert not r.in_window(_at(15, 45))
    assert not r.in_window(_at(16, 30))


def test_batches() -> None:
    assert [len(b) for b in r.batches([{}] * 23)] == [10, 10, 3]


def test_ready_only_when_dates_agree() -> None:
    assert r.ready_to_submit({'result': 'DRY', 'reqDate': '2026-12-23'}, T) == (True, '')
    ok, why = r.ready_to_submit({'result': 'DRY', 'reqDate': '2026-12-22'}, T)
    assert not ok and '불일치' in why
    ok, why = r.ready_to_submit({'result': 'BLOCKED', 'why': '발송약정 신청 불가(시간경과)'}, T)
    assert not ok and '시간경과' in why


def test_to_result_ok_needs_recheck() -> None:
    b = r.to_result({'result': 'OK', 'after': '신청 2026-12-23'}, T)
    assert (
        b
        and b['result'] == 'ok'
        and b['new_date'] == '2026-12-23'
        and b['ord_dtl_sn'] == '1145068420'
    )
    b = r.to_result({'result': 'OK', 'after': '조회 안 됨'}, T)
    assert b and b['result'] == 'unknown'


def test_to_result_mapping() -> None:
    assert r.to_result({'result': 'LOGIN'}, T) is None
    assert r.to_result({'result': 'ERROR', 'why': 'x'}, T) is None
    assert r.to_result({'result': 'DRY'}, T) is None
    assert r.to_result({'result': 'FAIL', 'why': '거절'}, T)['result'] == 'fail'
    assert r.to_result({'result': 'BLOCKED', 'why': 'w'}, T)['result'] == 'blocked'
    assert (
        r.to_result({'result': 'ALREADY', 'why': '이미 신청 중(요청번호 1)'}, T)['result'] == 'ok'
    )


def test_parse_tool() -> None:
    assert r.parse_tool({'result': '[{"sn":"1","result":"DRY"}]'}) == [{'sn': '1', 'result': 'DRY'}]
    assert r.parse_tool({'result': 'refused: x'}) == []
