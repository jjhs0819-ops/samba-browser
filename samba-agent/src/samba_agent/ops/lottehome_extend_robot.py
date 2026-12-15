"""롯데홈 발송약정연장(+7) 자동 로봇 [2026-12-14].

흐름(1시간마다, 08~15시) — [12-15] 새 시스템 화면 방식(옛 서버 호출은 롯데가 막음):
  1) 삼바 GET /internal/harness/lottehome-extend/targets — 롯데 '발송약정' 줄 중 소싱처 주문번호 있고 송장 없고
     연장 안 한(신청 중도 아닌) 것
  2) 파트너스 탭에서 [발송약정연장 신청] 창을 열고 주문내역일련번호로 조회 → 행 체크 → [발송약정/발송불가복구 신청]
     → 두 번째 창(popup01)에 발송약정일·사유 재고확보지연·고정 고객 안내문·고객 유선안내 확인(사장님 10-29 확정)
     → [신청] (도구가 확인창 '예', 알림 '처리되었습니다' 를 모은다)
  3) 같은 창을 '전체'로 재조회해 요청 상태 '신청'·요청 약정일이 맞는지 확인(성공 응답만 믿지 않는다)
  4) 결과를 삼바 POST /result 로 보낸다 — 접수 확인 = 'requested'(신청). 롯데 승인(약정일 변경)은 삼바 지킴이가
     확인해 '완료'로 바꾼다

지켜야 할 것
- 16시 이후 롯데가 받지 않는다 — CUTOFF 이후에는 아무것도 보내지 않는다.
- 로그인 안 됨·도구 오류는 결과를 보내지 않는다(삼바가 '오늘 시도함'으로 막지 않게, 다음 회차에 다시).
- 두 번째 연장은 삼바가 대상에 넣지 않는다(사장님 판단).
- 고객 이름·연락처는 다루지 않는다. 요청자 이름·연락처는 .env(LH_RQSR_NM·LH_RQSR_CELL)에서만 읽고,
  비어 있으면 칸을 비운 채 신청한다([12-15] 697240 이 요청자 없이 승인됨 · 사장님 "적지마").

실행: python -m samba_agent.ops.lottehome_extend_robot run [--dry]
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from typing import Any

import httpx

from samba_agent.ops import lottehome_partners as lp

KST = dt.timezone(dt.timedelta(hours=9))
START = dt.time(8, 0)
# 롯데는 16시 이후 신청을 막는다 — 여유를 두고 15:45 에 멈춘다
CUTOFF = dt.time(15, 45)
BATCH = 10

# 도구 결과 → 삼바 결과. None = 보내지 않고 다음 회차에 다시
_RESULT_MAP: dict[str, str | None] = {
    'OK': 'requested',
    'ALREADY': 'requested',
    'FAIL': 'fail',
    'BLOCKED': 'blocked',
    'SKIP': 'blocked',
    'LOGIN': None,
    'ERROR': None,
    'DRY': None,
}


# ---------- 순수 판정(시험 대상) ----------


def in_window(now: dt.datetime) -> bool:
    t = now.astimezone(KST).time()
    return START <= t < CUTOFF


def batches(items: list[dict[str, Any]], size: int = BATCH) -> list[list[dict[str, Any]]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def ready_to_submit(dry: dict[str, Any], target: dict[str, Any]) -> tuple[bool, str]:
    """확인만 결과가 신청해도 되는 상태인가. (된다, 아니면 이유)."""
    r = str(dry.get('result', ''))
    if r != 'DRY':
        return False, f'{r} {dry.get("why", "")}'.strip()
    want = str(target.get('new_date', ''))
    got = str(dry.get('reqDate', ''))
    if want and got != want:
        return False, f'연장일 불일치(롯데 계산 {got} · 삼바 {want})'
    return True, ''


def to_result(out: dict[str, Any], target: dict[str, Any]) -> dict[str, Any] | None:
    """도구 결과 한 줄 → 삼바 /result 몸통. 보내지 않을 것은 None."""
    r = str(out.get('result', ''))
    mapped = _RESULT_MAP.get(r, 'unknown')
    if mapped is None:
        return None
    detail = str(out.get('why') or '')
    if r == 'OK':
        after = str(out.get('after') or '')
        detail = f'롯데 신청 접수 {after}'.strip()
        # 신청 뒤 재조회에서 신청 상태가 안 보이면 '미확인'으로 남긴다(성공 응답만 믿지 않는다)
        if not after or after == '조회 안 됨':
            mapped = 'unknown'
            detail = '신청 응답은 성공, 재조회 확인 안 됨'
    elif r == 'ALREADY':
        detail = detail or '이미 신청 중'
    return {
        'key': target['key'],
        'ord_dtl_sn': str(target.get('ord_dtl_sn', '')),
        'result': mapped,
        'new_date': str(target.get('new_date', '')),
        'detail': detail[:300],
    }


APPLY_BTN = '발송약정/발송불가복구 신청'
SECOND_BTN = 'bt_btn_dlv_wthd_aply=신청'


def popup_ids(apply_id: int) -> tuple[int, int]:
    """연장 창 [신청] 버튼 번호 → (주문내역일련번호 칸, 조회 버튼). 실측: 칸=버튼-6, 조회=버튼-2 (12-15 세 번 같음)."""
    return apply_id - 6, apply_id - 2


def second_popup_path(all_forms: list[dict[str, Any]]) -> str:
    """창 목록에서 두 번째 창(발송약정/발송불가복구 신청 입력창) 경로. 없으면 ''."""
    for f in all_forms:
        if SECOND_BTN in (f.get('btns') or []):
            return str(f.get('path') or '')
    return ''


def second_comps(new_date: str, nm: str, cell: str) -> dict[str, str]:
    """두 번째 창 입력칸 값. 상세사유 '{NOTICE}' 는 도구가 사장님 지정 고정 안내문으로 바꾼다."""
    comps = {
        'dv_sndContrTr01.co_contr_dd_incr_caus_cd': '01',
        'dv_sndContrTr01.cl_snd_contr_dt': new_date.replace('-', ''),
        'dv00.ta_req_dtl': '{NOTICE}',
        'dv_sndContrTr02.chk_cust_gd_yn': 'true',
    }
    # 요청자 칸은 값이 있을 때만 넣는다(비워도 롯데가 받음)
    if nm:
        comps['dv01.ed_sc_rqsr_nm'] = nm
    if cell:
        comps['dv01.ed_sc_rqsr_cell_no'] = cell
    return comps


def check_row(row: dict[str, Any] | None, new_date: str) -> tuple[bool, str]:
    """첫 창 조회 행이 신청 가능한가 — 롯데 대상 여부·최대 약정일(WORK_DAY)."""
    if not row:
        return False, '롯데 연장 대상 목록에 없음'
    if str(row.get('REQ_CHK', '')) != 'OK':
        return False, f'롯데가 신청 불가로 표시({row.get("REQ_MSG") or row.get("REQ_CHK")})'
    work = str(row.get('WORK_DAY', ''))
    if work and new_date.replace('-', '') > work:
        return False, f'연장일 {new_date} 이 롯데 최대 약정일 {work} 초과'
    return True, ''


def verify_row(row: dict[str, Any] | None, new_date: str) -> dict[str, str]:
    """재조회 행 → 도구식 결과 {'result','after'|'why'}. '신청' 상태·요청 약정일이 맞아야 OK."""
    if not row:
        return {'result': 'OK', 'after': '조회 안 됨'}
    stat = str(row.get('REQ_STAT_NM', ''))
    got = str(row.get('REQ_SND_CONTR_DT', ''))[:10]
    if stat and got == new_date:
        return {'result': 'OK', 'after': f'{stat} 요청번호 {row.get("REQ_NO", "")} {got}'}
    return {'result': 'OK', 'after': '조회 안 됨'}


def _decode(raw: Any) -> Any:
    """도구 결과 글 → 값. [12-15 실측] JSON 글을 한 번 더 감싼 글로 오므로 글인 동안 계속 푼다."""
    v = raw
    for _ in range(3):
        if not isinstance(v, str):
            break
        v = json.loads(v)
    return v


def approval_result(rows: list[dict[str, Any]], p: dict[str, Any]) -> dict[str, Any] | None:
    """[12-15] 신청 중 줄의 연장 창 '전체' 조회 행들 → 삼바 /result 몸통. 아직 결정 전이면 None.

    롯데 API 약정일(DlvFcstDtime)은 승인 뒤에도 안 바뀌어(697240 실측) 화면의 요청 상태로만 승인을 안다.
    """
    want = str(p.get('new_date', ''))
    mine = [r for r in rows if str(r.get('REQ_SND_CONTR_DT', ''))[:10] == want] or rows
    for r in mine:
        stat = str(r.get('REQ_STAT_NM', ''))
        no = str(r.get('REQ_NO', ''))
        base = {'key': p['key'], 'ord_dtl_sn': str(p.get('ord_dtl_sn', '')), 'new_date': want}
        if stat == '승인' and str(r.get('REQ_SND_CONTR_DT', ''))[:10] == want:
            return {**base, 'result': 'ok', 'detail': f'롯데 승인 요청번호 {no}'.strip()}
        if '반려' in stat:
            why = str(r.get('PROC_CONT') or '').strip()
            return {
                **base,
                'result': 'fail',
                'detail': f'롯데 반려 요청번호 {no} {why}'.strip()[:300],
            }
    return None


def parse_tool(r: dict[str, Any]) -> list[dict[str, Any]]:
    """lottehome_extend 도구 응답(result 는 JSON 글) → 줄 목록. 못 읽으면 빈 목록."""
    raw = r.get('result', '')
    try:
        v = _decode(raw)
    except ValueError:
        return []
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


# ---------- 삼바·브라우저 ----------


def _wave() -> tuple[str, dict[str, str]]:
    from samba_agent.settings import Settings

    s = Settings()
    if not s.wave_internal_token or not s.wave_tenant_id:
        raise RuntimeError('SAMBA_WAVE_INTERNAL_TOKEN·SAMBA_WAVE_TENANT_ID 가 비어 있음(.env)')
    headers = {
        'X-Internal-Token': s.wave_internal_token.get_secret_value(),
        'X-Tenant-Id': s.wave_tenant_id,
        'content-type': 'application/json',
    }
    return s.wave_url.rstrip('/') + '/api/v1/internal/harness/lottehome-extend', headers


def fetch_plan() -> dict[str, Any]:
    """삼바 대상 목록 — targets(새로 신청할 줄)·pending(신청 중, 승인 확인할 줄)."""
    base, headers = _wave()
    r = httpx.get(f'{base}/targets', headers=headers, timeout=120)
    r.raise_for_status()
    return dict(r.json())


def fetch_targets() -> list[dict[str, Any]]:
    return list(fetch_plan().get('targets') or [])


def post_result(body: dict[str, Any]) -> None:
    base, headers = _wave()
    r = httpx.post(f'{base}/result', headers=headers, json=body, timeout=60)
    r.raise_for_status()


def _tool_json(r: dict[str, Any]) -> dict[str, Any]:
    raw = r.get('result', '')
    try:
        v = _decode(raw)
    except ValueError:
        return {'result': 'ERROR', 'why': str(raw)[:200]}
    return v if isinstance(v, dict) else {'result': 'ERROR', 'why': str(v)[:200]}


def _form(lh: lp.Tool, sn: str, nm: str, cell: str, **kw: Any) -> dict[str, Any]:
    """lottehome_extend 도구 form/inspect 호출. 요청자 값은 도구 스키마 필수라 비었으면 자리값을 넘긴다
    (form·inspect 방식은 이 값을 쓰지 않는다 — 화면 칸은 second_comps 가 정한다)."""
    return _tool_json(
        lh(
            'lottehome_extend',
            sns=[sn],
            rqsr_nm=nm or '-',
            rqsr_cell=cell or '000-0000-0000',
            **kw,
        )
    )


def _find_id(lh: lp.Tool, query: str, label: str) -> int | None:
    m = re.findall(
        r'\[(\d+)\] clickable "' + re.escape(label) + '"', lp._res(lh('find_elements', query=query))
    )
    return int(m[-1]) if m else None


def _open_and_query(lh: lp.Tool, sn: str) -> bool:
    """[발송약정연장 신청] 창을 열고(이미 열려 있으면 그대로) 일련번호로 조회."""
    lp.close_notice(lh)
    apply_id = _find_id(lh, '발송약정/발송불가복구', APPLY_BTN)
    if apply_id is None:
        pid = _find_id(lh, '발송약정연장', '발송약정연장 신청')
        if pid is None:
            for _ in range(2):
                if _find_id(lh, '출고확정처리', '출고확정처리') is None:
                    if _find_id(lh, 'EC', 'EC') is None:
                        lh('click', id=_find_id(lh, '메뉴', '메뉴'), label='메뉴')
                        time.sleep(3)
                    lh('click', id=_find_id(lh, 'EC', 'EC'), label='EC')
                    time.sleep(3)
            lh('click', id=_find_id(lh, '출고확정처리', '출고확정처리'), label='출고확정처리')
            time.sleep(7)
            pid = _find_id(lh, '발송약정연장', '발송약정연장 신청')
        if pid is None:
            return False
        lh('click', id=pid, label='발송약정연장 신청')
        time.sleep(7)
        apply_id = _find_id(lh, '발송약정/발송불가복구', APPLY_BTN)
        if apply_id is None:
            return False
    box, search = popup_ids(apply_id)
    lh('click', id=box, label='주문내역일련번호 칸')
    time.sleep(1)
    lh('type', id=box, text=sn, human=True)
    time.sleep(2)
    lh('click', id=search, label='조회')
    time.sleep(6)
    return True


def _grid_rows(lh: lp.Tool, sn: str, nm: str, cell: str) -> list[dict[str, Any]]:
    res = _form(lh, sn, nm, cell, mode='inspect')
    out: list[dict[str, Any]] = []
    for d in res.get('datasets') or []:
        if d.get('id') == 'ds_grid_dlv_wthd':
            out += [row for row in d.get('sample') or [] if str(row.get('ORD_DTL_SN', '')) == sn]
    return out


def _grid_row(lh: lp.Tool, sn: str, nm: str, cell: str) -> dict[str, Any] | None:
    rows = _grid_rows(lh, sn, nm, cell)
    return rows[0] if rows else None


def _requery_all(lh: lp.Tool, sn: str, nm: str, cell: str) -> None:
    """연장 창 조회 조건을 '전체'(신청·승인 이력 포함)로 바꿔 다시 조회."""
    _form(
        lh,
        sn,
        nm,
        cell,
        mode='form',
        form='popup:popup',
        comps={'dv_srch.co_search_target': '0'},
        dry_run=True,
    )
    apply_id = _find_id(lh, '발송약정/발송불가복구', APPLY_BTN)
    if apply_id is not None:
        lh('click', id=popup_ids(apply_id)[1], label='조회')
        time.sleep(6)


def _check_pending(lh: lp.Tool, p: dict[str, Any], nm: str, cell: str) -> dict[str, Any] | None:
    """신청 중 한 줄 — 연장 창 '전체' 조회로 롯데 승인·반려를 본다(조회만, 아무것도 누르지 않음)."""
    sn = str(p['ord_dtl_sn'])
    if not _open_and_query(lh, sn):
        return None
    _requery_all(lh, sn, nm, cell)
    return approval_result(_grid_rows(lh, sn, nm, cell), p)


def _extend_one(lh: lp.Tool, t: dict[str, Any], dry: bool, nm: str, cell: str) -> dict[str, Any]:
    """한 줄 연장 신청 → 도구식 결과(OK·BLOCKED·SKIP·ERROR·DRY). 두 번째 창은 끝나면 닫힌다(롯데 동작)."""
    sn, new_date = str(t['ord_dtl_sn']), str(t['new_date'])
    if not _open_and_query(lh, sn):
        return {'result': 'ERROR', 'why': '연장 창을 못 엶'}
    ok, why = check_row(_grid_row(lh, sn, nm, cell), new_date)
    if not ok:
        return {'result': 'BLOCKED' if '대상 목록에 없음' not in why else 'SKIP', 'why': why}
    if dry:
        return {'result': 'DRY', 'reqDate': new_date}
    r1 = _form(
        lh,
        sn,
        nm,
        cell,
        mode='form',
        sn_col='ORD_DTL_SN',
        set={'CHK': '1'},
        button=APPLY_BTN,
        dry_run=False,
    )
    if r1.get('result') != 'CLICKED':
        return {
            'result': 'ERROR',
            'why': f'첫 창 신청 버튼: {r1.get("result")} {r1.get("why", "")}',
        }
    path = second_popup_path(_form(lh, sn, nm, cell, mode='inspect', form='*').get('all') or [])
    if not path:
        return {
            'result': 'ERROR',
            'why': '두 번째 창 안 열림 ' + ' '.join(r1.get('msgs') or [])[:150],
        }
    if not in_window(dt.datetime.now(KST)):
        return {'result': 'ERROR', 'why': '신청 직전 시간 넘김'}
    r2 = _form(
        lh,
        sn,
        nm,
        cell,
        mode='form',
        form=path,
        comps=second_comps(new_date, nm, cell),
        button='신청',
        dry_run=False,
    )
    msgs = ' '.join(r2.get('msgs') or [])
    if r2.get('result') != 'CLICKED' or '처리되었습니다' not in msgs:
        return {
            'result': 'FAIL',
            'why': f'{r2.get("result")} {r2.get("why", "")} {msgs}'.strip()[:200],
        }
    # 재조회 — '전체'로 바꿔 신청 상태 확인(성공 알림만 믿지 않는다)
    _requery_all(lh, sn, nm, cell)
    return verify_row(_grid_row(lh, sn, nm, cell), new_date)


def _close_popup(lh: lp.Tool) -> None:
    """연장 창을 닫아 다음 줄은 새로 연다(남은 체크·두 번째 창 상태를 끌고 가지 않는다)."""
    close_id = _find_id(lh, '닫기', '닫기')
    if close_id is not None:
        lh('click', id=close_id, label='닫기')
        time.sleep(2)


def run(dry_only: bool = False, only: set[str] | None = None) -> int:
    now = dt.datetime.now(KST)
    if not in_window(now):
        lp.log(f'연장 로봇: 신청 시간 밖({now:%H:%M}) — 건너뜀')
        return 0
    nm, cell = lp._env_value('LH_RQSR_NM') or '', lp._env_value('LH_RQSR_CELL') or ''
    plan = fetch_plan()
    targets = [t for t in plan.get('targets') or [] if t.get('ord_dtl_sn') and t.get('new_date')]
    pending = [p for p in plan.get('pending') or [] if p.get('ord_dtl_sn') and p.get('new_date')]
    if only:
        targets = [t for t in targets if str(t['ord_dtl_sn']) in only]
        pending = [p for p in pending if str(p['ord_dtl_sn']) in only]
    if not targets and not pending:
        lp.log('연장 로봇: 대상 0건 · 승인 확인 0건')
        return 0
    lh = lp.bridge(lp.PARTNERS_LANE)
    lp.ensure_tab(lh, 'partners.lotteimall.com', lp.PARTNERS_URL, lp.PARTNERS_PROFILE)
    if not lp.is_logged_in(lh):
        email = lp._env_value('LH_PARTNERS_EMAIL')
        if lp.run_login(email) not in ('ok', 'already'):
            lp.log('연장 로봇: 파트너스 로그인 안 됨 — 다음 회차에 다시')
            return 1
    sent = 0
    # [12-15] 신청 중 줄의 롯데 승인·반려 확인 → 삼바 메모 '완료'(주문탭 +7 표시)
    for p in pending:
        body = _check_pending(lh, p, nm, cell)
        lp.log(
            f'연장 승인 확인 {p["key"]}: {body["result"] + " " + body["detail"] if body else "아직 신청 상태"}'
        )
        if body and not dry_only:
            post_result(body)
            sent += 1
        _close_popup(lh)
    for t in targets:
        if not in_window(dt.datetime.now(KST)):
            lp.log('연장 로봇: 신청 시간 넘김 — 멈춤')
            break
        out = _extend_one(lh, t, dry_only, nm, cell)
        lp.log(
            f'연장 {"확인" if dry_only else "신청"} {t["key"]}: {out.get("result")} {out.get("why", "")} {out.get("after", "")}'.strip()
        )
        body = to_result(out, t)
        if body and not dry_only:
            post_result(body)
            sent += 1
        _close_popup(lh)
    lp.log(f'연장 로봇 끝: 대상 {len(targets)} · 승인 확인 {len(pending)} · 결과 보냄 {sent}')
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] != 'run':
        print(
            '사용법: python -m samba_agent.ops.lottehome_extend_robot run [--dry] [--only 일련번호,...]'
        )
        return 2
    only: set[str] | None = None
    if '--only' in argv:
        i = argv.index('--only')
        only = (
            {x.strip() for x in argv[i + 1].split(',') if x.strip()} if i + 1 < len(argv) else None
        )
    try:
        return run(dry_only='--dry' in argv, only=only)
    except lp.BridgeBusy:
        lp.log('연장 로봇: 삼바브라우저 바쁨 — 다음 회차에 다시')
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
