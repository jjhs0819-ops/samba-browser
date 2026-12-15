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
        and b['result'] == 'requested'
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
        r.to_result({'result': 'ALREADY', 'why': '이미 신청 중(요청번호 1)'}, T)['result']
        == 'requested'
    )


def test_parse_tool() -> None:
    assert r.parse_tool({'result': '[{"sn":"1","result":"DRY"}]'}) == [{'sn': '1', 'result': 'DRY'}]
    assert r.parse_tool({'result': 'refused: x'}) == []


def test_popup_ids_and_second_popup() -> None:
    assert r.popup_ids(426) == (420, 424)
    assert r.popup_ids(1286) == (1280, 1284)
    forms = [
        {'path': 'popup:popup', 'btns': ['bt_close=닫기']},
        {'path': 'popup:popup01', 'btns': ['st_title=x', 'bt_btn_dlv_wthd_aply=신청']},
    ]
    assert r.second_popup_path(forms) == 'popup:popup01'
    assert r.second_popup_path(forms[:1]) == ''


def test_second_comps_fixed_values() -> None:
    c = r.second_comps('2026-12-23', '요청자', '010-0000-0000')
    assert c['dv_sndContrTr01.cl_snd_contr_dt'] == '20261223'
    assert c['dv_sndContrTr01.co_contr_dd_incr_caus_cd'] == '01'  # 재고확보지연
    assert c['dv00.ta_req_dtl'] == '{NOTICE}'  # 고정 안내문은 도구가 넣는다
    assert c['dv_sndContrTr02.chk_cust_gd_yn'] == 'true'


def test_check_row() -> None:
    row = {'REQ_CHK': 'OK', 'WORK_DAY': '20270118'}
    assert r.check_row(row, '2026-12-23') == (True, '')
    assert not r.check_row(None, '2026-12-23')[0]
    assert not r.check_row(
        {'REQ_CHK': 'NO', 'REQ_MSG': '발송약정 신청 불가(시간경과)'}, '2026-12-23'
    )[0]
    ok, why = r.check_row({'REQ_CHK': 'OK', 'WORK_DAY': '20261220'}, '2026-12-23')
    assert not ok and '초과' in why


def test_verify_row_requires_status_and_date() -> None:
    good = {'REQ_STAT_NM': '신청', 'REQ_NO': '697240', 'REQ_SND_CONTR_DT': '2026-12-23'}
    v = r.verify_row(good, '2026-12-23')
    assert v['result'] == 'OK' and '697240' in v['after']
    assert r.to_result(v, T)['result'] == 'requested'
    v = r.verify_row({'REQ_STAT_NM': '', 'REQ_SND_CONTR_DT': ''}, '2026-12-23')
    assert r.to_result(v, T)['result'] == 'unknown'


def test_tool_json_double_encoded() -> None:
    """[12-15 실측] 도구 결과가 JSON 글을 한 번 더 감싼 글로 온다 — 두 번 풀어야 읽힌다."""
    import json

    inner = {'result': 'CLICKED', 'msgs': ['처리되었습니다']}
    assert r._tool_json({'result': json.dumps(json.dumps(inner))}) == inner
    assert r._tool_json({'result': json.dumps(inner)}) == inner
    assert r._tool_json({'result': '깨진 글'})['result'] == 'ERROR'
    assert r.parse_tool({'result': json.dumps(json.dumps([{'a': 1}]))}) == [{'a': 1}]


def test_second_comps_without_requester() -> None:
    """[12-15] 요청자 칸은 비워도 롯데가 받는다(697240 승인, 사장님 '적지마') — 값이 없으면 칸을 건드리지 않는다."""
    c = r.second_comps('2026-12-23', '', '')
    assert 'dv01.ed_sc_rqsr_nm' not in c and 'dv01.ed_sc_rqsr_cell_no' not in c
    assert c['dv_sndContrTr01.cl_snd_contr_dt'] == '20261223'


def test_approval_result() -> None:
    """[12-15] 697240 실측 행 모양 — 승인이면 ok, 반려면 fail, 신청이면 아직(None)."""
    p = {'key': T['key'], 'ord_dtl_sn': T['ord_dtl_sn'], 'new_date': '2026-12-23'}
    row = {
        'REQ_NO': '697240',
        'REQ_STAT_NM': '승인',
        'REQ_SND_CONTR_DT': '2026-12-23',
        'PROC_CONT': '',
    }
    b = r.approval_result([row], p)
    assert b is not None and b['result'] == 'ok' and b['new_date'] == '2026-12-23'
    assert '697240' in b['detail']
    assert r.approval_result([{**row, 'REQ_STAT_NM': '신청'}], p) is None
    rej = r.approval_result([{**row, 'REQ_STAT_NM': '반려', 'PROC_CONT': '사유'}], p)
    assert rej is not None and rej['result'] == 'fail' and '반려' in rej['detail']
    # 다른 날짜로 승인된 옛 행만 있으면 완료로 치지 않는다
    assert r.approval_result([{**row, 'REQ_SND_CONTR_DT': '2026-12-20'}], p) is None
    assert r.approval_result([], p) is None
