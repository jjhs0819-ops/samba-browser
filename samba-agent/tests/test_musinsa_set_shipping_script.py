"""무신사 배송지 입력 스크립트(site-scripts/musinsa_set_shipping.js)를 가짜 화면으로 돌려 본다.

실기 2026-12-08·12-27 라자다 창고 주소: 검색 결과를 눌러도 '주소칸이 안 바뀌었다'며 멈췄다. 앞 주문과 같은 주소면
골라도 칸이 그대로다 — 검색창이 닫혔고 시군구·도로명·번호가 같으면 통과, 아니면 전처럼 멈추는지 본다. node 가 없으면 건너뛴다.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'site-scripts' / 'musinsa_set_shipping.js'
NODE = shutil.which('node')
pytestmark = pytest.mark.skipif(NODE is None, reason='node 없음')

RUNNER = r"""
const fs = require('fs')
const [file, cfgJson, argsJson] = process.argv.slice(2)
const cfg = JSON.parse(cfgJson), args = JSON.parse(argsJson)
const st = { edit: false, search: false, name: '', a1: cfg.old, a2: '옛상세', clicks: 0 }
const tree = () => {
  if (!st.edit) return ['[1] button "수정"', '[2] button "삭제"'].join('\n')
  const ls = [`[10] textbox name=name value="${st.name}"`, '[11] textbox name=zipcode value="22822"',
    '[12] button "주소 찾기"', `[13] textbox name=address1 value="${st.a1}"`, `[14] textbox name=address2 value="${st.a2}"`]
  if (st.search) ls.push('[20] textbox "주소" name=region_name', '[21] button "검색"', `[22] button "${cfg.result}"`, '검색 결과 보기')
  return ls.join('\n')
}
const page = {
  get: async () => ({ tree: tree() }),
  waitFor: async () => true,
  type: async (id, v) => { if (id === 10) st.name = v; if (id === 13) st.a1 = v; if (id === 14) st.a2 = v; return 'ok' },
  click: async id => {
    if (id === 1) st.edit = true
    if (id === 12) st.search = true
    if (id === 22) { st.clicks++; if (cfg.clickWorks) { st.search = false; st.a1 = cfg.result } }
    return 'ok'
  },
}
const tabs = {
  list: async () => [{ id: 't1', url: 'https://www.musinsa.com/order/order-form', kind: 'tab' },
    { id: 'p1', kind: 'popup', openerId: 't1', url: 'https://www.musinsa.com/addresses' }],
  switch: async () => 'ok',
}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
// 기다림은 시간을 건너뛴다(P 의 제한 시간은 Date.now 로 잰다)
let now = 0; Date.now = () => now
const sleep = async ms => { now += ms }
new AsyncFunction('page', 'tabs', 'args', 'sleep', fs.readFileSync(file, 'utf8'))(page, tabs, args, sleep)
  .then(r => console.log(JSON.stringify({ r, clicks: st.clicks })))
"""

WAREHOUSE = '인천 서해구 백범로677번길 9'
ARGS = {'name': '4536287100', 'address': '인천광역시 서해구 백범로677번길 9 가동', 'address_detail': 'LAZADA(4536287100)', 'tab': 't1'}


def run(tmp_path: Path, old: str, result: str = WAREHOUSE, click_works: bool = True) -> dict:
    runner = tmp_path / 'run.js'
    runner.write_text(RUNNER, encoding='utf-8')
    cfg = {'old': old, 'result': result, 'clickWorks': click_works}
    done = subprocess.run(
        [str(NODE), str(runner), str(SCRIPT), json.dumps(cfg), json.dumps(ARGS)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return json.loads(done.stdout)


def test_앞_주문과_같은_주소여도_통과한다(tmp_path):
    out = run(tmp_path, old=WAREHOUSE)
    assert out['r']['ok'] is True and out['clicks'] == 1
    assert out['r']['address'].endswith('LAZADA(4536287100)')


def test_다른_주소에서_바뀌면_전처럼_통과한다(tmp_path):
    assert run(tmp_path, old='서울 마포구 독막로 266')['r']['ok'] is True


def test_누른_것이_안_먹으면_멈추고_이유를_남긴다(tmp_path):
    out = run(tmp_path, old='서울 마포구 독막로 266', click_works=False)['r']
    assert out['ok'] is False
    assert '주소 검색 실패' in out['note'] and '전과같은주소N' in out['note'] and '검색창남음' in out['note']


@pytest.mark.parametrize('wrong', ['인천 서해구 백범로677번길 91', '인천 서해구 백범로 677', '경주 남구 백범로677번길 9'])
def test_번호나_시군구가_다른_옛_주소는_같다고_보지_않는다(tmp_path, wrong):
    # 결과가 옛 주소 그대로 되돌아온 경우 — 주문과 다르므로 멈춰야 한다
    out = run(tmp_path, old=wrong, result=wrong)['r']
    assert out['ok'] is False


def test_앱_저장_한도를_넘지_않는다():
    assert len(SCRIPT.read_text(encoding='utf-8')) < 8000
