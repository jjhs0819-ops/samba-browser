"""무신사 주문 상세 스크립트(site-scripts/musinsa_order_detail)를 가짜 화면으로 돌려 결제액을 본다.

즉시할인(하나·농협·삼성 카드 등)이 붙은 주문은 '결제 금액' 아래 '즉시 할인가'가 카드로 실제 결제한 금액이다.
실기 2026-11-25 202611250606120001: 결제 금액 82,810 · 즉시 할인가 79,810 인데 원가를 82,810 으로 적었다(16건).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'site-scripts' / 'musinsa_order_detail.js'
NODE = shutil.which('node')
NO = '202611250606120001'

RUNNER = r"""
const fs = require('fs')
const [file, text, argsJson] = process.argv.slice(1)
const args = JSON.parse(argsJson)
const page = {
  get: async () => ({ tree: 'INTERACTIVE ELEMENTS:\n\nPAGE TEXT:\n' + text }),
  waitFor: async () => {}, click: async () => {},
}
const tabs = { open: async () => 'opened tab t1 ok', switch: async () => {}, close: async () => {} }
const sleep = async () => {}
const AF = Object.getPrototypeOf(async function () {}).constructor
new AF('args', 'page', 'tabs', 'sleep', fs.readFileSync(file, 'utf8'))(args, page, tabs, sleep)
  .then(r => console.log(JSON.stringify(r)))
"""

HEAD = (
    f'무신사 주문 상세 26.11.25(수) 주문번호 {NO} 주문 상품 1개 상품 준비 중 11.25(수) 이내 출고 예정 코닥 '
    '파운디 프레임 백팩 23L BLACK Free / 1개 82,810원 취소 요청 결제 정보 영수증 거래명세서 '
    '상품 금액 159,000원 할인 금액 -69,960원 배송비 무료배송 '
)
TAIL = (
    ' 이번 주문으로 받은 혜택 총 할인 금액 76,190원 LV.9 블랙다이아몬드 · 4% 적립 3,310원 배송비 무료배송 '
    '후기 적립 최대 2,500원 받은 총 혜택 82,000원 함께 코디하기 좋은 상품 겐조 즉시 할인가 10,000원'
)


def run(pay: str) -> dict[str, object]:
    if NODE is None:
        pytest.skip('node 없음')
    out = subprocess.run(
        [NODE, '-e', RUNNER, str(SCRIPT), HEAD + pay + TAIL, json.dumps({'source_order_no': NO})],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_즉시할인가가_있으면_그_금액이_결제액이다() -> None:
    r = run('결제 금액 48% 82,810원 즉시 할인가 79,810원 결제 수단 무신사페이 - 하나카드(일시불)')
    assert r['paid'] == 79810
    assert r['instant_discount'] == 3000
    assert '하나카드' in str(r['card'])
    assert r['source_order_no'] == NO


def test_즉시할인가가_없으면_결제금액_그대로다() -> None:
    r = run('결제 금액 48% 82,810원 결제 수단 무신사머니')
    assert r['paid'] == 82810
    assert r['instant_discount'] == 0


def test_즉시할인가가_결제금액보다_크거나_0이면_무시한다() -> None:
    assert run('결제 금액 82,810원 즉시 할인가 82,810원 결제 수단 무신사페이')['paid'] == 82810
    assert run('결제 금액 82,810원 즉시 할인가 0원 결제 수단 무신사페이')['paid'] == 82810


def test_결제수단_뒤_광고의_즉시할인가는_읽지_않는다() -> None:
    # TAIL 의 '즉시 할인가 10,000원'(추천 상품)이 결제액을 덮으면 안 된다
    assert run('결제 금액 82,810원 결제 수단 무신사머니')['paid'] == 82810


def test_앱_저장_한도_8000자를_넘지_않는다() -> None:
    assert len(SCRIPT.read_text(encoding='utf-8')) <= 8000
