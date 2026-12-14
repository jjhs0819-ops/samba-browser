"""롯데홈 발송약정연장(+7) 자동 로봇 [2026-12-14].

흐름(1시간마다, 08~15시):
  1) 삼바 GET /internal/harness/lottehome-extend/targets — 롯데 '발송약정' 줄 중 송장 없고 연장 안 한 것
  2) 삼바브라우저 파트너스 탭(로그인 유지 로봇이 지키는 탭)에서 lottehome_extend 도구로 먼저 '확인만'(dry_run)
     → 롯데 연장 대상에 있고, 계산한 연장일이 삼바 계산(약정일+7)과 같은 것만
  3) 같은 도구로 신청(dry_run:false) — 사유 재고확보지연, 상세사유는 사장님 지정 고객 안내문(도구가 고정으로 넣음)
  4) 결과를 삼바 POST /result 로 보내 메모·슬랙 #삼바-롯데홈주문에 남긴다

지켜야 할 것
- 16시 이후 롯데가 받지 않는다 — CUTOFF 이후에는 아무것도 보내지 않는다.
- 로그인 안 됨·도구 오류는 결과를 보내지 않는다(삼바가 '오늘 시도함'으로 막지 않게, 다음 회차에 다시).
- 두 번째 연장은 삼바가 대상에 넣지 않는다(사장님 판단).
- 고객 이름·연락처는 다루지 않는다. 요청자 이름·연락처는 .env(LH_RQSR_NM·LH_RQSR_CELL)에서만 읽는다.

실행: python -m samba_agent.ops.lottehome_extend_robot run [--dry]
"""

from __future__ import annotations

import datetime as dt
import json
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
    'OK': 'ok',
    'ALREADY': 'ok',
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


def parse_tool(r: dict[str, Any]) -> list[dict[str, Any]]:
    """lottehome_extend 도구 응답(result 는 JSON 글) → 줄 목록. 못 읽으면 빈 목록."""
    raw = r.get('result', '')
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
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


def fetch_targets() -> list[dict[str, Any]]:
    base, headers = _wave()
    r = httpx.get(f'{base}/targets', headers=headers, timeout=120)
    r.raise_for_status()
    return list(r.json().get('targets') or [])


def post_result(body: dict[str, Any]) -> None:
    base, headers = _wave()
    r = httpx.post(f'{base}/result', headers=headers, json=body, timeout=60)
    r.raise_for_status()


def _extend(
    lh: lp.Tool, group: list[dict[str, Any]], dry: bool, nm: str, cell: str
) -> list[dict[str, Any]]:
    args: dict[str, Any] = {
        'sns': [str(t['ord_dtl_sn']) for t in group],
        'base': {
            str(t['ord_dtl_sn']): str(t['promise_date']) for t in group if t.get('promise_date')
        },
        'days': 7,
        'caus': '01',
        'dry_run': dry,
        'rqsr_nm': nm,
        'rqsr_cell': cell,
    }
    return parse_tool(lh('lottehome_extend', **args))


def run(dry_only: bool = False, only: set[str] | None = None) -> int:
    now = dt.datetime.now(KST)
    if not in_window(now):
        lp.log(f'연장 로봇: 신청 시간 밖({now:%H:%M}) — 건너뜀')
        return 0
    nm, cell = lp._env_value('LH_RQSR_NM'), lp._env_value('LH_RQSR_CELL')
    if not nm or not cell:
        lp.log('연장 로봇: LH_RQSR_NM·LH_RQSR_CELL 이 비어 있음(.env)')
        return 2
    targets = [t for t in fetch_targets() if t.get('ord_dtl_sn') and t.get('new_date')]
    if only:
        targets = [t for t in targets if str(t['ord_dtl_sn']) in only]
    if not targets:
        lp.log('연장 로봇: 대상 0건')
        return 0
    lh = lp.bridge(lp.PARTNERS_LANE)
    lp.ensure_tab(lh, 'partners.lotteimall.com', lp.PARTNERS_URL, lp.PARTNERS_PROFILE)
    if not lp.is_logged_in(lh):
        email = lp._env_value('LH_PARTNERS_EMAIL')
        if lp.run_login(email) not in ('ok', 'already'):
            lp.log('연장 로봇: 파트너스 로그인 안 됨 — 다음 회차에 다시')
            return 1
    by_sn = {str(t['ord_dtl_sn']): t for t in targets}
    sent = 0
    for group in batches(targets):
        go: list[dict[str, Any]] = []
        for out in _extend(lh, group, True, nm, cell):
            t = by_sn.get(str(out.get('sn', '')))
            if t is None:
                continue
            ok, why = ready_to_submit(out, t)
            if ok:
                go.append(t)
                continue
            body = to_result(out, t)
            lp.log(f'연장 확인 {t["key"]}: {why}')
            if body and not dry_only:
                post_result(body)
        if dry_only or not go:
            for t in go:
                lp.log(f'연장 확인 {t["key"]}: 신청 가능 → {t["new_date"]} (확인만)')
            continue
        if not in_window(dt.datetime.now(KST)):
            lp.log('연장 로봇: 신청 직전 시간 넘김 — 멈춤')
            break
        for out in _extend(lh, go, False, nm, cell):
            t = by_sn.get(str(out.get('sn', '')))
            if t is None:
                continue
            body = to_result(out, t)
            lp.log(
                f'연장 신청 {t["key"]}: {out.get("result")} {out.get("why", "")} {out.get("after", "")}'.strip()
            )
            if body:
                post_result(body)
                sent += 1
        time.sleep(2)
    lp.log(f'연장 로봇 끝: 대상 {len(targets)} · 결과 보냄 {sent}')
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
