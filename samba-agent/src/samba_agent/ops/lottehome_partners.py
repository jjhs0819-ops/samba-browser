"""롯데홈 파트너스 자동 로그인·로그인 유지 — 브릿지 도구로 삼바브라우저 파트너스 탭을 다룬다.

로그인 순서(2026-12-09 실측, 화면은 Nexacro):
  아이디(아이디저장으로 이미 들어 있음) · 비밀번호(키마스터 `fill_secret`) · 이메일(진짜 키 입력 `type human`)
  → [로그인] → "입력한 이메일(...)로 인증번호 6자리가 발송되었습니다" 안내 [확인]
  → 지메일(같은 앱, 레인 lh-mail, 프로필 default)의 '인증번호 안내' 대화 맨 끝 메일에서 6자리를 읽는다
  → 인증번호 칸에 진짜 키 입력 → [로그인] → 화면 오른쪽 위 '비밀번호 변경 (만료…' 가 보이면 로그인됨.
  인증 뒤에는 같은 날 재접속 때 별도 인증이 없다고 롯데가 안내한다(1일 기준).

주의
- Nexacro 칸은 값만 넣으면 컴포넌트가 비어 있다 — 이메일·인증번호는 반드시 human=True, 비밀번호는 칸을 진짜로
  누른 뒤(click — 안 바뀌면 앱이 진짜 마우스로 다시 누른다) 채운다. run_js clickNative 는 '보낼 수 없음'으로
  거절될 때가 있어 쓰지 않는다.
- 인증번호·비밀번호는 기록·출력에 남기지 않는다(글자 수만).
- 요청 시각(분 단위) 이전에 온 메일 번호는 쓰지 않는다 — 지난 인증 메일이 같은 대화에 쌓여 있다.
- 하루 로그인 시도 상한을 넘기면 멈추고 경보만 한다(잦은 로그인으로 롯데가 막지 않게).

실행: python -m samba_agent.ops.lottehome_partners login | keep
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

PARTNERS_URL = 'https://partners.lotteimall.com/nxuigen/indexPartners.jsp'
PARTNERS_LANE = 'lottehome-partners'
PARTNERS_PROFILE = 'lottehome-partners'
MAIL_LANE = 'lh-mail'
MAIL_PROFILE = 'default'
MAIL_SEARCH_URL = 'https://mail.google.com/mail/u/0/?r={n}#search/from%3Amaster%40lotteimall.com'
ACCOUNT_LABEL = '롯데홈쇼핑'
KST = dt.timezone(dt.timedelta(hours=9))

LOGGED_IN_MARK = '비밀번호 변경 (만료'
LOGIN_SCREEN_MARK = '휴대폰번호 또는 이메일주소'
CODE_SENT_MARK = '인증번호 6자리가 발송'
DAILY_LOGIN_LIMIT = 5
CODE_WAIT_S = 100
# 유지 로봇: 20분마다 보기 전용 메뉴를 돌아가며 연다(12-07 실측 — 안 열린 화면 열기 또는 '조회'가 세션 3시간을 다시 채운다)
KEEP_MENUS = ('주문배송조회', '실시간주문현황조회', '주문접수상세조회', 'SCM주문상세내역조회')
# 왼쪽 메뉴가 'EC' 쪽으로 바뀌어 있으면 위 메뉴가 안 보인다(12-10 실측 — 출고확정처리를 연 뒤) — 그때 쓸 보기 전용 메뉴
KEEP_MENUS_EC = ('배송조회', '예약주문조회', '단품별 미출고내역조회')
# 세션이 끝나면 다음 통신에서 서버가 'Session is expired' 를 주고 화면은 알림창(확인)을 띄운다 — 확인을 눌러야
# 로그인 화면으로 돌아가고, 그 전까지는 오른쪽 위 로그인 표시가 그대로 남는다(12-10 거짓 ok 의 원인)
EXPIRED_RE = re.compile(r'세션|[Ss]ession|재로그인|다시 로그인')
# 조회를 누른 뒤에도 남은 세션이 이보다 적으면 세션이 끝난 것으로 본다(12-10 아침 00:00:02 에서 멈춰 있었다)
EXPIRED_LEFT_S = 5 * 60
# 이메일 키 입력이 안 먹었을 때 다시 치기 전 기다림 — 앱은 사람이 그 탭을 만진 뒤 60초 동안 자동 키 입력을 막는다
EMAIL_RETRY_WAIT_S = 65
KEEP_INTERVAL_S = 20 * 60
KEEP_START = dt.time(8, 0)
KEEP_END = dt.time(17, 0)

# 메일 한 통: '오전 10:41 … [롯데홈쇼핑] 요청하신 Partners 로그인 2차 인증번호는 123456 입니다'
# 지난 날 메일은 앞에 '12월 7일 (월)' 이 붙는다 — 날짜가 붙은 메일은 쓰지 않는다
_MAIL_CODE = re.compile(
    r'(\d{1,2}월\s*\d{1,2}일\s*\(.\)\s*)?(오전|오후)\s*(\d{1,2}):(\d{2})[^\[]{0,400}?\[롯데홈쇼핑\]\s*요청하신 Partners 로그인 2차 인증번호는\s*(\d{6})\s*입니다'
)
_TEXTBOX = re.compile(r'\[(\d+)\] textbox( value="([^"]*)"| \(SECRET\))?')
_TAB_ID = re.compile(r'tab ([0-9a-fA-F-]{8,})')

Tool = Callable[..., dict[str, Any]]


# ---------- 순수 판정(시험 대상) ----------


def mail_codes(text: str) -> list[tuple[dt.time, str]]:
    """지메일 대화 화면 글에서 (받은 시각, 번호) 를 나온 순서대로. 오늘 메일만 '오전/오후 H:MM' 꼴로 나온다."""
    out: list[tuple[dt.time, str]] = []
    for dated, ampm, h, m, code in _MAIL_CODE.findall(text):
        if dated:
            continue
        hour = int(h) % 12 + (12 if ampm == '오후' else 0)
        out.append((dt.time(hour, int(m)), code))
    return out


def fresh_code(text: str, since: dt.time) -> str | None:
    """요청 시각(분 단위로 내림) 이후에 온 가장 마지막 번호. 없으면 None."""
    floor = since.replace(second=0, microsecond=0)
    fresh = [c for t, c in mail_codes(text) if t >= floor]
    return fresh[-1] if fresh else None


def textboxes(page: str) -> list[tuple[int, str | None]]:
    """get_page 결과의 입력칸 (번호, 값). 비밀칸·값 없음은 None."""
    out: list[tuple[int, str | None]] = []
    for i, tail, val in _TEXTBOX.findall(page):
        out.append((int(i), val if tail.startswith(' value') else None))
    return out


def clickable_id(page: str, label: str) -> int | None:
    """정확히 그 글자인 clickable 중 가장 뒤 번호(대화상자 버튼은 뒤에 붙는다)."""
    ids = [int(x) for x in re.findall(r'\[(\d+)\] clickable "%s"' % re.escape(label), page)]
    return max(ids) if ids else None


def login_fields(page: str) -> tuple[int, int, int] | None:
    """로그인 화면의 (비밀번호칸, 이메일칸, 로그인버튼). 못 찾으면 None.

    입력칸 순서: 아이디 · 비밀번호(값 '비밀번호' 또는 SECRET) · 이메일(값 안내문 또는 이메일).
    """
    boxes = textboxes(page)
    pw = next((i for i, v in boxes if v is None or v == '비밀번호'), None)
    email = next((i for i, v in boxes if v is not None and (v == LOGIN_SCREEN_MARK or '@' in v)), None)
    btn = clickable_id(page, '로그인')
    if pw is None or email is None or btn is None:
        return None
    return pw, email, btn


def expired_alert(page: str) -> bool:
    """세션 만료 알림창이 떠 있는가 — 알림 글은 긴 입력칸 값으로 잡힌다(로그인 실패 안내와 같은 창)."""
    return any(v and len(v) > 8 and EXPIRED_RE.search(v) for _, v in textboxes(page))


def error_popup(page: str) -> bool:
    """오류 알림창이 떠 있는가 — 알림창 글(단계 표시 '오류')이 화면 글 맨 끝에 붙는다(12-11 실측 '… 확인 오류')."""
    i = page.find('PAGE TEXT')
    tail = page[i:].rstrip()[-40:] if i >= 0 else page.rstrip()[-40:]
    return bool(re.search(r'확인\s*오류(\s*확인\s*(오류|경고))*$', tail))


def alert_text(page: str) -> str:
    """떠 있는 알림창 글(긴 입력칸 값 중 문장인 것). 없으면 빈 글."""
    return next(
        (v for _, v in textboxes(page) if v and len(v) > 15 and '@' not in v and v != LOGIN_SCREEN_MARK), ''
    )


def email_missing(page: str) -> bool:
    """'휴대폰번호 또는 이메일주소는 필수' 안내 — 이메일이 칸에 안 들어간 채 로그인을 눌렀다."""
    return any(v and '필수' in v and '이메일' in v for _, v in textboxes(page))


def logged_in_page(page: str) -> bool:
    """로그인 표시가 있고 세션 만료 알림이 없을 때만 로그인된 것으로 본다."""
    return LOGGED_IN_MARK in page and not expired_alert(page)


def code_box(page: str, email_id: int) -> int | None:
    """인증번호 칸 — 이메일칸 뒤에 새로 생긴 빈 칸. 안내 대화상자 글 칸(값이 문장)은 뺀다."""
    for i, v in textboxes(page):
        if i > email_id and v == '':
            return i
    return None


def extend_notice(today: dt.date) -> str:
    """발송약정연장 창 '요청 상세사유'에 무조건 넣는 고객 안내문(사장님 지정 12-11) — 고객에게 알림톡으로 간다."""
    end = today + dt.timedelta(days=7)
    return (
        f'예상 배송 일정은 {today.month}월 {today.day}일~{end.month}월 {end.day}일 입니다. '
        '불편을 드려 죄송합니다. 최대한 빠르게 배송이 될 수 있도록 노력하겠습니다. '
        '조금만 더 기다려주시면 감사하겠습니다.'
    )


# ---------- 브릿지 ----------


class BridgeBusy(RuntimeError):
    """삼바브라우저가 다른 로봇(자동결제 등)에 붙잡혀 오래 '바쁨'(409)만 준다."""


# 자동결제 로봇은 레인 없이 브라우저를 통째로 쥐어서, 그동안 레인 요청은 모두 409 'busy' 를 받는다(12-10 실측).
# 예전에는 빈 응답을 '로그아웃'으로 오해해 로그인을 시도하고 '로그인 칸을 못 찾음'으로 실패했다.
BUSY_WAIT_S = 180
BUSY_STEP_S = 5


def call_until_free(
    post: Callable[[], httpx.Response], wait_s: float = BUSY_WAIT_S, step_s: float = BUSY_STEP_S
) -> dict[str, Any]:
    """409 busy 면 잠깐 기다렸다 다시. wait_s 를 넘기면 BridgeBusy."""
    deadline = time.monotonic() + wait_s
    while True:
        r = post()
        if r.status_code != 409:
            try:
                return dict(r.json())
            except ValueError:
                return {'ok': False, 'result': f'HTTP {r.status_code}'}
        if time.monotonic() >= deadline:
            raise BridgeBusy('삼바브라우저가 다른 작업 중(바쁨)')
        time.sleep(step_s)


def bridge(lane: str) -> Tool:
    from samba_agent.settings import Settings

    s = Settings()
    headers = {'X-Samba-Token': s.bridge_token.get_secret_value(), 'X-Samba-Lane': lane}
    client = httpx.Client(timeout=100)

    def call(name: str, **args: Any) -> dict[str, Any]:
        return call_until_free(
            lambda: client.post(f'{s.bridge_url}/tool/{name}', headers=headers, json={'args': args})
        )

    return call


def _res(r: dict[str, Any]) -> str:
    return str(r.get('result', ''))


def ensure_tab(tool: Tool, url_part: str, url: str, profile: str) -> None:
    """레인에 그 주소 탭이 있으면 그 탭으로, 없으면 새로 연다."""
    try:
        tabs = json.loads(_res(tool('list_tabs')) or '[]')
    except ValueError:
        tabs = []
    for t in tabs:
        if url_part in str(t.get('url', '')):
            if not t.get('active'):
                tool('switch_tab', id=t['id'])
            return
    tool('new_tab', url=url, profile=profile)
    time.sleep(8)


def read_mail_code(mail: Tool, since: dt.time, n: int) -> str | None:
    """'인증번호 안내' 대화를 새로 열어 요청 시각 이후 번호를 찾는다."""
    mail('navigate', url=MAIL_SEARCH_URL.format(n=n))
    time.sleep(5)
    opened = _res(
        mail(
            'run_js',
            code=(
                'const id = await page.idOf("인증번호 안내", 0); if (id < 0) return "no thread";'
                ' await page.click(id); await sleep(4000);'
                ' const g = await page.get({}); const i = g.tree.indexOf("PAGE TEXT");'
                ' return i < 0 ? "" : g.tree.slice(i, i + 20000)'
            ),
        )
    )
    return fresh_code(opened, since)


# ---------- 기록·경보 ----------


def _log_path() -> Path:
    base = Path(os.environ.get('LH_PARTNERS_LOG_DIR', Path(__file__).resolve().parents[3] / 'logs'))
    base.mkdir(parents=True, exist_ok=True)
    return base


def log(msg: str) -> None:
    line = f'{dt.datetime.now(KST):%m-%d %H:%M:%S} {msg}'
    print(line)
    with open(_log_path() / 'lh-partners-keepalive.log', 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def _state_path() -> Path:
    return _log_path() / 'lh-login-state.json'


def _load_state() -> dict[str, Any]:
    try:
        st = json.loads(_state_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return st if isinstance(st, dict) else {}


def _save_state(st: dict[str, Any]) -> None:
    _state_path().write_text(json.dumps(st, ensure_ascii=False), encoding='utf-8')


def _attempts_today(bump: bool) -> int:
    st = _load_state()
    today = dt.datetime.now(KST).strftime('%Y-%m-%d')
    n = int(st.get('attempts', 0)) if st.get('date') == today else 0
    if bump:
        n += 1
        st.update(date=today, attempts=n)
        _save_state(st)
    return n


def next_try_text(now: dt.datetime, attempts: int) -> str:
    """실패 알림 끝에 붙일 '다음 시도' 안내. 유지 로봇이 20분 뒤 다시 하는지, 오늘은 끝인지."""
    nxt = now + dt.timedelta(seconds=KEEP_INTERVAL_S)
    if attempts >= DAILY_LOGIN_LIMIT:
        return f'오늘 시도 {DAILY_LOGIN_LIMIT}번 다 씀 — 내일 {KEEP_START:%H:%M} 다시'
    if KEEP_START <= nxt.time() < KEEP_END:
        return f'다음 시도 {nxt:%H:%M}(20분 뒤)'
    return f'오늘 유지 시간 끝 — 내일 {KEEP_START:%H:%M} 다시'


def fail_notice(st: dict[str, Any], reason: str, attempts: int, now: dt.datetime) -> str | None:
    """실패 한 번을 상태에 쌓고, 보낼 알림 글(같은 이유가 연달아 나면 None)을 준다. st 를 고친다."""
    key = reason.split(' — ')[0].strip()  # 뒤에 붙는 화면 글은 빼고 이유만 비교
    first = st.get('last_reason') != key
    st['fails'] = int(st.get('fails', 0)) + 1
    st['last_reason'] = key
    if not first:
        return None
    return f'자동 로그인 실패 — {reason} (오늘 {attempts}번째 시도 · {next_try_text(now, attempts)}). 연장·약정 확인 필요'


def recover_notice(st: dict[str, Any]) -> str | None:
    """로그인 성공 때: 앞서 실패가 있었으면 '복구됨' 글을 주고 실패 기록을 지운다. st 를 고친다."""
    fails = int(st.pop('fails', 0))
    st.pop('last_reason', None)
    return f'자동 로그인 복구됨(실패 {fails}번 뒤 성공)' if fails else None


def died_notice(st: dict[str, Any], today: str) -> str | None:
    """유지 로봇이 켜질 때: 오늘 앞 회차가 '유지 끝' 없이 사라졌으면 알림 글. 없으면 None.

    윈도우 예약작업이 08~17시 30분마다 켜기를 시도하고(돌고 있으면 넘어감), 꺼졌던 로봇은 여기서 알린다(12-14).
    """
    if st.get('keep_date') == today and st.get('keep_running'):
        return f'유지 로봇이 꺼져 있어 다시 켰습니다(마지막 기록 {st.get("keep_last") or "없음"})'
    return None


def _mark_keep(**kw: Any) -> None:
    st = _load_state()
    st.update(kw)
    _save_state(st)


def _slack_env() -> tuple[str, str] | None:
    """운영 .env.vm 에서 롯데홈 슬랙 토큰·채널을 읽는다(값은 출력하지 않는다)."""
    path = Path(os.environ.get('LH_SLACK_ENV', r'C:\samba-local\config\.env.vm'))
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return None
    env = {}
    for ln in lines:
        if '=' in ln and not ln.lstrip().startswith('#'):
            k, v = ln.split('=', 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    token = env.get('SLACK_LOTTEHOME_BOT_TOKEN')
    channel = env.get('SLACK_LOTTEHOME_CHANNEL')
    return (token, channel) if token and channel else None


def alert(text: str, emoji: str = 'red_circle') -> None:
    """#삼바-롯데홈주문 에 빨간 줄(복구는 초록 줄). 실패해도 멈추지 않는다."""
    cfg = _slack_env()
    if not cfg:
        log('슬랙 설정 없음 — 경보 못 보냄')
        return
    token, channel = cfg
    try:
        r = httpx.post(
            'https://slack.com/api/chat.postMessage',
            headers={'Authorization': f'Bearer {token}'},
            json={'channel': channel, 'text': f':{emoji}: 롯데홈 파트너스 {text}'},
            timeout=15,
        )
        if not r.json().get('ok'):
            log(f'슬랙 경보 실패: {r.json().get("error")}')
    except (httpx.HTTPError, ValueError) as e:
        log(f'슬랙 경보 실패: {type(e).__name__}')


# ---------- 로그인 ----------


def is_logged_in(lh: Tool) -> bool:
    return logged_in_page(_res(lh('get_page')))


def clear_expired(lh: Tool) -> None:
    """세션 만료 알림의 [확인]을 눌러 로그인 화면으로 돌린다(롯데 화면이 확인 뒤 새로 고친다)."""
    page = _res(lh('get_page'))
    ok_id = clickable_id(page, '확인')
    if ok_id is not None:
        lh('click', id=ok_id, label='세션 만료 확인')
        time.sleep(6)
    if LOGGED_IN_MARK in _res(lh('get_page')):
        # 확인이 안 먹었으면 처음 화면을 다시 연다
        lh('navigate', url=PARTNERS_URL)
        time.sleep(8)


def close_notice(lh: Tool) -> None:
    """로그인 직후 뜨는 '공지팝업'(차세대 매뉴얼 등)을 [닫기] 로 닫는다 — 메뉴 클릭을 가린다(실측 12-09)."""
    page = _res(lh('get_page'))
    if '공지팝업' not in page:
        return
    cid = clickable_id(_res(lh('find_elements', query='닫기')), '닫기')
    if cid is not None:
        lh('click', id=cid, label='공지 닫기')
        time.sleep(1)


def login(lh: Tool, mail: Tool, email: str) -> str:
    """'already' | 'ok' | 'limit' | 'fail: 사유'. 비밀번호·인증번호는 어디에도 남기지 않는다."""
    ensure_tab(lh, 'partners.lotteimall.com', PARTNERS_URL, PARTNERS_PROFILE)
    page = _res(lh('get_page'))
    if logged_in_page(page):
        return 'already'
    if expired_alert(page):
        clear_expired(lh)
    if _attempts_today(bump=False) >= DAILY_LOGIN_LIMIT:
        return 'limit'
    _attempts_today(bump=True)
    # 앞 시도의 인증 화면·대화상자가 남아 있으면 처음 화면부터 다시
    lh('navigate', url=PARTNERS_URL)
    time.sleep(8)
    page = _res(lh('get_page'))
    if logged_in_page(page):
        return 'already'
    fields = login_fields(page)
    if not fields:
        return 'fail: 로그인 칸을 못 찾음'
    pw_id, email_id, btn_id = fields
    # 비밀번호 칸은 눌러야 비밀칸(type=password)으로 바뀐다 — click 은 안 바뀌면 진짜 마우스로 다시 누른다
    lh('click', id=pw_id, label='비밀번호칸')
    time.sleep(0.5)
    if _res(lh('fill_secret', elementId=pw_id, itemType='login', accountLabel=ACCOUNT_LABEL)) != 'ok':
        return 'fail: 저장된 비밀번호를 못 넣음(키마스터 잠김·계정 없음)'
    page = ''
    since = dt.datetime.now(KST).time()
    for typing in range(2):
        lh('type', id=email_id, text=email, human=True)
        time.sleep(0.7)
        since = dt.datetime.now(KST).time()
        # 로그인 버튼은 보통 click 이 먹었다(실측) — clickNative 는 눌리지 않았다
        lh('click', id=btn_id, label='로그인')
        for _ in range(6):
            time.sleep(2)
            page = _res(lh('get_page'))
            if CODE_SENT_MARK in page or LOGGED_IN_MARK in page:
                break
        if typing or not email_missing(page):
            break
        # 이메일 키 입력이 안 먹었다 — 사람이 1분 안에 이 탭을 만지면 앱이 키 입력을 막고 값만 넣는데,
        # 이 화면은 값만 넣으면 빈칸으로 본다(12-10 실측). 안내 [확인]을 닫고 1분 뒤 한 번만 다시 친다.
        # 인증번호가 나가기 전 단계라 다시 해도 롯데 쪽 시도 횟수에 안 걸린다
        ok_id = clickable_id(page, '확인')
        if ok_id is not None:
            lh('click', id=ok_id, label='확인')
        time.sleep(EMAIL_RETRY_WAIT_S)
    if LOGGED_IN_MARK in page:
        return 'ok'
    if CODE_SENT_MARK not in page:
        # 비밀번호 틀림 등 — 다시 누르지 않는다(계정 잠김 방지)
        msg = next((v for _, v in textboxes(page) if v and len(v) > 15 and '@' not in v), '')
        return f'fail: 인증번호 발송 안내가 안 뜸 — {msg[:80]}'
    ok_id = clickable_id(page, '확인')
    if ok_id is not None:
        lh('click', id=ok_id, label='확인')
    ensure_tab(mail, 'mail.google.com', MAIL_SEARCH_URL.format(n=0), MAIL_PROFILE)
    code = None
    deadline = time.monotonic() + CODE_WAIT_S
    n = 0
    while code is None and time.monotonic() < deadline:
        time.sleep(4)
        n += 1
        code = read_mail_code(mail, since, n)
    if code is None:
        return 'fail: 지메일에서 새 인증번호를 못 찾음(지메일 로그인 확인 필요)'
    page = _res(lh('get_page'))
    box = code_box(page, email_id)
    if box is None:
        return 'fail: 인증번호 칸을 못 찾음'
    lh('type', id=box, text=code, human=True)
    time.sleep(0.7)
    btn = clickable_id(page, '로그인') or btn_id
    lh('click', id=btn, label='로그인')
    for _ in range(6):
        time.sleep(2)
        if is_logged_in(lh):
            return 'ok'
    page = _res(lh('get_page'))
    msg = next((v for _, v in textboxes(page) if v and len(v) > 15 and '@' not in v), '')
    return f'fail: 인증 뒤에도 로그인 표시 없음 — {msg[:80]}'


# ---------- 유지 ----------


def session_left(lh: Tool) -> int | None:
    for _ in range(2):
        o = re.search(r'세션타임\s*(\d{2}):(\d{2}):(\d{2})', _res(lh('ocr')))
        if o:
            h, m, s = map(int, o.groups())
            return h * 3600 + m * 60 + s
        sid = clickable_id(_res(lh('get_page')), '세팅')
        if sid is not None:
            lh('click', id=sid, label='세팅')
        time.sleep(2)
    return None


def _find_menu(lh: Tool, n: int) -> tuple[str, int] | None:
    """돌아가며 열 보기 전용 메뉴 하나를 찾는다(방송 쪽 메뉴, 안 보이면 EC 쪽 메뉴)."""
    for names in (KEEP_MENUS, KEEP_MENUS_EC):
        for k in range(len(names)):
            menu = names[(n + k) % len(names)]
            m = re.search(r'\[(\d+)\] clickable "%s"' % re.escape(menu), _res(lh('find_elements', query=menu)))
            if m:
                return menu, int(m.group(1))
    return None


def touch(lh: Tool, n: int) -> tuple[str, bool]:
    """보기 전용 메뉴 하나를 열고 '조회'를 눌러 세션을 다시 채운다. (기록 글, 세션 끝남 여부)."""
    found = _find_menu(lh, n)
    if found is None:
        mid = clickable_id(_res(lh('get_page')), '메뉴')
        if mid is not None:
            lh('click', id=mid, label='메뉴')
            time.sleep(2)
        found = _find_menu(lh, n)
    menu = found[0] if found else '메뉴 없음'
    ok = bool(found) and bool(lh('click', id=found[1], label=menu).get('ok'))
    time.sleep(6)
    left = session_left(lh)
    # 세션타임은 화면 글자 인식으로만 읽힌다 — 파트너스 탭이 화면에 안 보이면 못 읽으니, 그때는 늘 '조회'를 누른다
    if left is None or left < 2 * 3600 + 58 * 60:
        ids = [int(x) for x in re.findall(r'\[(\d+)\] clickable "조회"', _res(lh('find_elements', query='조회')))]
        if ids:
            lh('click', id=max(ids), label='조회')
        time.sleep(5)
        left = session_left(lh)
        menu += '+조회'
    # 통신을 한 뒤라 세션이 끝났으면 만료 알림이 뜨거나(확인 전) 화면이 로그인 화면으로 돌아가 있다(확인 뒤·새로고침)
    # — 로그인 표시만 보고 ok 라고 하면 안 된다(12-10 시험: 쿠키를 지우자 조회 뒤 로그인 화면으로 돌아갔다)
    time.sleep(3)
    page = _res(lh('get_page'))
    # 세션 만료 알림은 '오류' 알림창으로 뜨고 글은 요소 목록에 안 잡힌다(12-11 실측: 메뉴가 펼쳐져 목록이 잘림).
    # 화면 글 끝이 '확인 오류' 면 알림의 [확인]을 눌러 닫는다 — 만료였다면 롯데 화면이 로그인 화면으로 돌아간다
    for _ in range(3):
        if not error_popup(page):
            break
        ok_id = clickable_id(_res(lh('find_elements', query='확인')), '확인')
        if ok_id is None:
            break
        lh('click', id=ok_id, label='오류 알림 확인')
        time.sleep(4)
        page = _res(lh('get_page'))
    time.sleep(4)
    page = _res(lh('get_page'))
    expired = (
        expired_alert(page)
        or LOGGED_IN_MARK not in page
        or (left is not None and left < EXPIRED_LEFT_S)
    )
    text = f'{menu} 열기 {"ok" if ok else "실패"} · 세션 남음 {left // 60 if left else "못 읽음"}분'
    notice = alert_text(page)
    if notice:
        text += f' · 알림 "{notice[:60]}"'
    return (text + (' · 세션 끝남' if expired else ''), expired)


def run_login(email: str) -> str:
    lh, mail = bridge(PARTNERS_LANE), bridge(MAIL_LANE)
    try:
        r = login(lh, mail, email)
    except httpx.HTTPError as e:
        r = f'fail: 삼바브라우저 연결 실패 {type(e).__name__}'
    except BridgeBusy:
        # 로그인 도중 브라우저를 뺏겼다 — 실패 알림 없이 다음 회차에 다시
        log('삼바브라우저 바쁨 — 로그인 도중 멈춤, 다음 회차에 다시')
        return 'busy'
    if r == 'ok':
        log('자동 로그인 ok')
        st = _load_state()
        msg = recover_notice(st)
        _save_state(st)
        if msg:
            alert(msg, emoji='large_green_circle')
        close_notice(lh)
    elif r == 'already':
        pass
    elif r == 'limit':
        log(f'오늘 로그인 시도 {DAILY_LOGIN_LIMIT}번을 넘겨 멈춤')
    else:
        log(f'자동 로그인 {r}')
        st = _load_state()
        msg = fail_notice(st, r[6:].strip(' —'), _attempts_today(bump=False), dt.datetime.now(KST))
        _save_state(st)
        if msg:
            alert(msg)
        else:
            log('같은 이유 실패가 이어져 슬랙 알림은 생략')
    return r


def run_keep(email: str) -> None:
    """08:00~17:00 동안 20분마다: 로그인 안 돼 있으면 자동 로그인, 돼 있으면 메뉴 열어 세션 유지."""
    log('유지 시작')
    today = dt.datetime.now(KST).strftime('%Y-%m-%d')
    msg = died_notice(_load_state(), today)
    if msg:
        log(msg)
        alert(msg, emoji='warning')
    _mark_keep(keep_date=today, keep_running=True, keep_last=None)
    lh = bridge(PARTNERS_LANE)
    n = 0
    limit_alerted = False
    while KEEP_START <= dt.datetime.now(KST).time() < KEEP_END:
        _mark_keep(keep_last=f'{dt.datetime.now(KST):%H:%M}')
        try:
            ensure_tab(lh, 'partners.lotteimall.com', PARTNERS_URL, PARTNERS_PROFILE)
            if not is_logged_in(lh):
                r = run_login(email)
                if r == 'limit' and not limit_alerted:
                    alert(f'오늘 자동 로그인 {DAILY_LOGIN_LIMIT}번 넘김 — 사장님 확인 필요')
                    limit_alerted = True
            else:
                close_notice(lh)
                text, expired = touch(lh, n)
                log(text)
                n += 1
                if expired:
                    # 로그인 표시는 남아 있어도 세션이 끝났다 — 알림을 닫고 바로 다시 로그인
                    clear_expired(lh)
                    r = run_login(email)
                    if r == 'limit' and not limit_alerted:
                        alert(f'오늘 자동 로그인 {DAILY_LOGIN_LIMIT}번 넘김 — 사장님 확인 필요')
                        limit_alerted = True
        except BridgeBusy:
            log('삼바브라우저 바쁨(자동결제 등) — 이번 회차 건너뜀')
        except Exception as e:  # noqa: BLE001 — 유지 로봇은 한 회차 실패로 멈추지 않는다
            log(f'오류 {e!r}'[:200])
        time.sleep(KEEP_INTERVAL_S)
    _mark_keep(keep_running=False)
    log('유지 끝')


def _env_value(key: str) -> str:
    """환경변수, 없으면 samba-agent/.env 에서 읽는다(Settings 는 모르는 키를 os.environ 에 넣지 않는다)."""
    if os.environ.get(key):
        return os.environ[key].strip()
    try:
        for ln in (Path(__file__).resolve().parents[3] / '.env').read_text(encoding='utf-8').splitlines():
            if ln.startswith(f'{key}='):
                return ln.split('=', 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ''


def run_touch() -> None:
    """유지 한 번(시험용)."""
    lh = bridge(PARTNERS_LANE)
    close_notice(lh)
    log(touch(lh, 0)[0])


def main(argv: list[str]) -> int:
    email = _env_value('LH_PARTNERS_EMAIL')
    if not email:
        print('LH_PARTNERS_EMAIL 이 비어 있음(.env)')
        return 2
    cmd = argv[1] if len(argv) > 1 else 'login'
    if cmd == 'keep':
        run_keep(email)
        return 0
    if cmd == 'touch':
        run_touch()
        return 0
    r = run_login(email)
    print(r)
    return 0 if r in ('ok', 'already') else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
