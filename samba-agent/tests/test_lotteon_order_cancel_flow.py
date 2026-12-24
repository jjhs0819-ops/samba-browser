"""롯데온 주문취소 스크립트(site-scripts/lotteon_order_cancel)를 가짜 화면 흐름으로 끝까지 돌린다.

실측 2026-12-07(사장님 시범, 결제완료 주문 1건 실제 취소):
상세 '취소하기' → **새 창** /p/order/claim/cancellation/orderCancellationAccept('취소 접수' · '전체 선택 (1/1)')
→ 입력칸 '취소사유 선택' → 목록 '구매 의사 없어짐' → '주문취소, 결제 서비스 이용 동의' → '취소요청'
→ confirm '선택한 1개 상품을 취소할까요?' → alert '주문이 취소되었어요' → 상세 '취소완료'.
2026-12-24 실측: 동의 체크박스 클릭은 ok 여도 value="off" 그대로라 '동의해주세요.' 알림만 떴고, 글자(label) 클릭은 "on".
confirm 은 앱이 그 문구만 자동 '예' 한다(dialogs.ts PREAPPROVED_CONFIRMS, 사장님 승인 12-24).
예전 스크립트는 원래 창에서 확인 버튼('취소 신청')을 찾아 늘 '확인 버튼 후보 0개'로 멈췄다(성공 0건).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'site-scripts' / 'lotteon_order_cancel.js'
NODE = shutil.which('node')
NO = '2026120700000001'
DETAIL_URL = 'https://www.lotteon.com/p/order/claim/orderDetail?odNo=' + NO
CANCEL_URL = (
    'https://www.lotteon.com/p/order/claim/cancellation/orderCancellationAccept?odNo='
    + NO
    + '&odSeq=1&procSeq=1'
)

BEFORE_TEXT = (
    f'마이롯데 주문 관리 주문 상세 2026.12.07 2026년 12월 7일 월요일 {NO} 영수증 거래명세서 전체 주문 취소 '
    '롯데백화점 택배배송 문의하기 롯데백화점 나이키 버로우 280 옵션변경 12/9(수) 이내 도착확률 86% 41,290원 '
    '수량 1 결제완료 결제가 완료되었습니다. 결제가 완료되었습니다. 취소하기 매장전달메시지: 입력된 메시지가 없습니다. '
    '변경 상품 1개 + 배송비 0원 + 무료배송 배송정보 변경 받는 분 결제정보'
)
AFTER_TEXT = (
    f'마이롯데 주문 관리 주문 상세 2026.12.07 2026년 12월 7일 월요일 {NO} 영수증 거래명세서 주문 내역 삭제 '
    '롯데백화점 택배배송 문의하기 롯데백화점 나이키 버로우 280 41,290원 수량 1 취소완료 12.07 영업일 기준 3~5일 내 '
    '카드 취소 취소현황 매장전달메시지: 입력된 메시지가 없습니다. 상품 1개 배송정보 받는 분 결제정보'
)
CLAIM_TEXT = (
    '취소 접수 일부 상품은 판매자 확인 후 취소가 진행됩니다. 이미 발송된 경우 취소가 거부될 수 있으며, '
    f'이 경우 상품 수령 후 반품을 접수해 주세요. {NO} 전체 선택 (1/1) 나이키 버로우 280 41,290원 수량 1 '
    '사유선택 {reason}상세 사유 입력 환불정보 상품 취소 금액 52,930원 상품 할인 취소 금액 -11,640원 '
    '주문취소, 결제 서비스 이용 동의 취소 취소요청'
)

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { screen: 'detail', popup: false, open: false, reason: false, agree: cfg.agreeAtStart, submitted: false, clicks: [], opens: 0 }
const tree = (url, elems, text) => 'URL: ' + url + '\nINTERACTIVE ELEMENTS:\n' + elems.join('\n') + '\n\nPAGE TEXT:\n' + text
const cur = () => {
  if (S.screen === 'detail') return S.submitted
    ? tree(cfg.detailUrl, ['[25] button "취소현황"'], cfg.after)
    : tree(cfg.detailUrl, ['[24] button "전체 주문 취소"', '[25] button "취소하기"'], cfg.before)
  const el = ['[100] textbox "취소사유 선택"', '[120] checkbox "주문취소, 결제 서비스 이용 동의" name=checkbox value="' + (S.agree ? 'on' : 'off') + '"', '[121] label "주문취소, 결제 서비스 이용 동의"', '[130] button "취소"', '[131] button "취소요청"']
  if (S.open) el.push('[110] option "구매 의사 없어짐"', '[111] option "주문 실수"')
  return tree(cfg.cancelUrl, el, cfg.claim.replace('{reason}', S.reason ? '구매 의사 없어짐 ' : ''))
}
const page = {
  get: async (o) => {
    const t = cur()
    if (o && o.query) {
      const head = t.split('PAGE TEXT')[0]
      return { tree: 'INTERACTIVE ELEMENTS:\n' + head.split('\n').filter(l => /^\[\d+\]/.test(l) && l.includes(o.query)).join('\n') + '\n' }
    }
    return { tree: t }
  },
  url: async () => (cur().match(/^URL: (\S+)/) || [])[1] || '',
  waitFor: async () => true,
  click: async (id) => {
    S.clicks.push(id)
    if (S.screen === 'detail' && id === 25 && !S.submitted) S.popup = cfg.popup
    else if (S.screen === 'claim' && id === 100) S.open = true
    else if (S.screen === 'claim' && id === 110 && S.open) { S.reason = true; S.open = false }
    else if (S.screen === 'claim' && (id === 120 || id === 121)) { if (cfg.agreeIds.includes(id)) S.agree = !S.agree }
    else if (S.screen === 'claim' && id === 131) {
      if (cfg.confirmBlocks) throw new Error('page did not respond (busy or blocked by a dialog)')
      S.submitted = S.reason && S.agree
    }
    return 'ok'
  },
}
const tabs = {
  open: async () => { S.opens++; S.screen = 'detail'; return 'opened tab t' + S.opens + ' ok' },
  list: async () => [{ id: 't' + S.opens, kind: 'tab', url: cfg.detailUrl }].concat(S.popup ? [{ id: 'p1', kind: 'popup', url: cfg.cancelUrl }] : []),
  switch: async (id) => { if (id === 'p1') S.screen = 'claim' },
  close: async (id) => { if (id === 'p1') { S.popup = false; S.screen = 'detail' } },
}
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(cfg.args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks, submitted: S.submitted })))
"""


def _run(
    mode: str,
    *,
    popup: bool = True,
    agree_ids: tuple[int, ...] = (121,),
    agree_at_start: bool = False,
    confirm_blocks: bool = False,
) -> dict:
    assert NODE
    cfg = {
        'detailUrl': DETAIL_URL,
        'cancelUrl': CANCEL_URL,
        'before': BEFORE_TEXT,
        'after': AFTER_TEXT,
        'claim': CLAIM_TEXT,
        'popup': popup,
        'agreeIds': list(agree_ids),
        'agreeAtStart': agree_at_start,
        'confirmBlocks': confirm_blocks,
        'args': {'source_order_no': NO, 'profile': 'buy-1', 'mode': mode, 'reason_text': '단순 변심'},
    }
    out = subprocess.run(
        [NODE, '-e', RUNNER, str(SCRIPT), json.dumps(cfg, ensure_ascii=False)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')


def test_결제완료는_취소_가능이고_check_는_누르지_않는다() -> None:
    out = _run('check')
    r = out['r']
    assert (r['found'], r['items'], r['state'], r['buttons']) == (True, 1, 'cancellable', 1)
    assert out['clicks'] == []


def test_새_창에서_사유_동의_취소요청까지_넣고_취소완료로_읽는다() -> None:
    out = _run('cancel')
    r = out['r']
    # 상세 '취소하기'(25) → 새 창: 사유칸(100) → '구매 의사 없어짐'(110) → 동의 글자(121) → '취소요청'(131)
    assert out['clicks'] == [25, 100, 110, 121, 131]
    assert out['submitted'] is True
    assert r['after_state'] == 'already_cancelled'
    assert '사유 구매 의사 없어짐' in r['note'] and '확인 취소요청' in r['note']


def test_창_닫기_취소_버튼은_누르지_않는다() -> None:
    assert 130 not in _run('cancel')['clicks']


def test_새_창이_안_뜨면_아무것도_더_누르지_않는다() -> None:
    out = _run('cancel', popup=False)
    assert out['clicks'] == [25]
    assert out['submitted'] is False
    assert '취소 창 못 찾음' in out['r']['note']
    assert out['r']['after_state'] == 'cancellable'


def test_글자로_안_켜지면_체크박스를_누른다() -> None:
    out = _run('cancel', agree_ids=(120,))
    assert out['clicks'] == [25, 100, 110, 121, 120, 131]
    assert out['submitted'] is True


def test_동의가_안_켜지면_취소요청을_누르지_않는다() -> None:
    # 2026-12-24 실측: 클릭은 ok 인데 value="off" 그대로라 '동의해주세요.' 알림만 뜨고 실패했다
    out = _run('cancel', agree_ids=())
    assert 131 not in out['clicks']
    assert '동의 체크 안 됨' in out['r']['note']
    assert out['r']['after_state'] == 'cancellable'


def test_이미_켜진_동의는_다시_누르지_않는다() -> None:
    out = _run('cancel', agree_at_start=True)
    assert out['clicks'] == [25, 100, 110, 131]
    assert out['submitted'] is True


def test_확인창이_승인을_기다리면_성공으로_읽지_않고_이유를_남긴다() -> None:
    out = _run('cancel', confirm_blocks=True)
    assert out['submitted'] is False
    assert out['r']['after_state'] == 'cancellable'
    assert '앱 확인 카드 대기 가능' in out['r']['note']


def test_앱_저장_한도_8000자를_넘지_않는다() -> None:
    # 넘으면 save_script 가 거절해 옛 스크립트가 그대로 돈다(src/shared/site-scripts.ts SITE_SCRIPT_CODE_MAX)
    assert len(SCRIPT.read_text(encoding='utf-8')) <= 8000
