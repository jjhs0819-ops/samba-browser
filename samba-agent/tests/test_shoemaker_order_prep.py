"""슈마커 주문서 정돈 스크립트(site-scripts/shoemaker_order_prep)를 가짜 화면으로 끝까지 돌린다.

실기 2026-12-22: 쿠폰을 못 쓰는 상품은 쿠폰 창 대신 '쿠폰을 적용할 수 없는 상품 입니다.' 안내창만 떠서
'order form stale'(죽은 주문서)로 멈췄다. 포인트 창이 열리면 주문서는 살아 있는 것이다.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'site-scripts' / 'shoemaker_order_prep.js'
NODE = shutil.which('node')

pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')

# 시계는 sleep 만큼만 간다 — 창 대기 시간을 실제로 기다리지 않는다
RUNNER = r"""
const fs = require('fs')
const [file, cfgJson] = process.argv.slice(1)
const cfg = JSON.parse(cfgJson)
const S = { coupon: 0, points: 0, open: '', picked: false, clicks: [] }
let now = 0
Date.now = () => now
const sleep = async (ms) => { now += ms }
const won = n => n.toLocaleString('en-US')
const NAME = '에어맥스 [DV5695-100]'
const tree = (els, text) => 'INTERACTIVE ELEMENTS:\n' + els.join('\n') + '\n\nPAGE TEXT:\n' + text
const page = {
  get: async (o) => {
    const sel = (o && o.selector) || ''
    if (/chg_OrderSalePriceType/.test(sel)) return { tree: tree([], '') }
    if (/openUseCoupon/.test(sel)) return { tree: tree(['[10] link "쿠폰 사용"'], '') }
    if (/openUsePoint/.test(sel)) return { tree: tree(['[20] link "포인트 사용"'], '') }
    if (sel === '#UseCoupon') return { tree: tree(S.open === 'coupon' ? ['[11] checkbox "3,000원 할인"', '[12] checkbox "5,000원 할인"', '[13] button "적용"', '[14] button "취소"'] : [], '') }
    if (sel === '#UsePoint') return { tree: S.open === 'point' ? tree(['[21] button "모두 사용"', '[22] button "적용"', '[23] button "취소"'], '보유 포인트 : ' + won(cfg.balance)) : tree([], '') }
    return { tree: tree(['[1] link "' + NAME + '" href=/ASP/Product/ProductDetail.asp?ProductCode=28532'],
      NAME + ' 사이즈 : 240 수량 : 1 상품가격 59,400원 쿠폰할인 -' + won(S.coupon) + '원 포인트 사용 -' + won(S.points) +
      '원 슈머니 사용 -0원 최종 주문금액 ' + won(59400 - S.coupon - S.points) + '원') }
  },
  waitFor: async () => true,
  click: async (id) => {
    S.clicks.push(id)
    if (id === 10 && cfg.couponOpens) S.open = 'coupon'
    if (id === 20 && cfg.pointOpens) S.open = 'point'
    if (id === 12) S.picked = true
    if (id === 13) { S.coupon = S.picked ? 5000 : 0; S.open = '' }
    if (id === 22) { S.points = cfg.balance; S.open = '' }
    if (id === 14 || id === 23) S.open = ''
  },
}
const tabs = { list: async () => [{ id: 't1', url: 'https://www.shoemarker.co.kr/ASP/Order/Order.asp' }], switch: async () => {} }
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))({}, page, tabs, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: S.clicks })))
"""


def _run(*, coupon_opens: bool, point_opens: bool, balance: int = 0) -> dict:
    assert NODE
    cfg = {'couponOpens': coupon_opens, 'pointOpens': point_opens, 'balance': balance}
    out = subprocess.run(
        [NODE, '-e', RUNNER, str(SCRIPT), json.dumps(cfg)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize('balance', [0, 569])
def test_쿠폰_못_쓰는_상품은_쿠폰_없이_계속한다(balance: int) -> None:
    r = _run(coupon_opens=False, point_opens=True, balance=balance)['r']
    assert r['ok'] is True
    assert (r['coupon'], r['points_used'], r['total']) == (0, balance, 59400 - balance)
    assert 'coupon not usable' in r['note']


def test_쿠폰_창도_포인트_창도_안_열리면_죽은_주문서로_멈춘다() -> None:
    r = _run(coupon_opens=False, point_opens=False)['r']
    assert r['ok'] is False
    assert r['note'] == 'order form stale'
    assert 'coupon' in r['why'] and 'point' in r['why']


def test_쿠폰_창이_열리면_가장_큰_쿠폰을_쓴다() -> None:
    out = _run(coupon_opens=True, point_opens=True, balance=569)
    r = out['r']
    assert (r['ok'], r['coupon'], r['points_used'], r['total']) == (True, 5000, 569, 53831)
    assert 12 in out['clicks'] and 11 not in out['clicks']


def test_앱_스크립트_글자_한도를_넘지_않는다() -> None:
    assert len(SCRIPT.read_text(encoding='utf-8')) <= 8000


def test_정돈_실패_사유에_자세한_이유가_붙는다() -> None:
    from samba_agent.agents import buyer as buyer_mod

    agent = buyer_mod.BuyerAgent.__new__(buyer_mod.BuyerAgent)
    agent.spec = type('S', (), {'name': 'buyer.shoemaker'})()
    agent.step = lambda *_: None
    agent.note = lambda *_: None
    agent.script_json = lambda *_a, **_k: {
        'ok': False,
        'note': 'order form stale',
        'why': 'coupon and point popup did not open',
    }
    with pytest.raises(buyer_mod.AgentFailure) as e:
        agent._order_prep('shoemarker', {'cost': 59400})
    assert 'order form stale' in e.value.reason
    assert 'coupon and point popup did not open' in e.value.reason
