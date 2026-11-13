"""라자다(G2L) 배대지 주문 — 남의 G2L 배송지를 고르지 않는지 본다.

실기 2026-11-11 반스 13건: 주소록에 남은 앞 주문의 G2L 배송지(4516267686)를 주소만 보고 고르고,
주문서가 이름을 '45162676...'로 줄여 보여 되읽기도 통과해 남의 G2L 번호로 결제됐다.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from samba_agent.agents.buyer import shipping_matches

SCRIPTS = Path(__file__).resolve().parents[1] / 'site-scripts'
NODE = shutil.which('node')

ADDR = '인천광역시 서해구 백범로677번길 9 가동'


def _want(no: str) -> dict[str, object]:
    return {'name': no, 'address': ADDR, 'address_detail': f'LAZADA({no})'}


def test_shipping_matches_rejects_other_g2l_number() -> None:
    want = _want('4516267685')
    other = {'name': '4516267685', 'address': f'{ADDR} LAZADA(4516267686)'}
    assert not shipping_matches(want, other)


def test_shipping_matches_accepts_same_g2l_number() -> None:
    want = _want('4516267685')
    same = {'name': '4516267685', 'address': f'{ADDR} LAZADA(4516267685)'}
    assert shipping_matches(want, same)


def test_shipping_matches_without_lazada_in_readback_unchanged() -> None:
    want = _want('4516267685')
    assert shipping_matches(want, {'name': '4516267685', 'address': ADDR})


# 가짜 앱: 주문서 탭 + 배송지 팝업. 팝업 목록에는 남의 G2L 배송지 한 줄만 있다
RUNNER = r"""
const fs = require('fs')
const [file, argsJson, rowsJson] = process.argv.slice(2)
const args = JSON.parse(argsJson)
const rows = JSON.parse(rowsJson)
const st = { tab: 'order', picked: null }
const popupTree = () => {
  const ls = ['[50] textbox "배송지 검색"', '[51] button "검색"']
  rows.forEach((r, i) => { ls.push('[' + (100 + i * 2) + '] radio "' + r + '"'); ls.push('[' + (101 + i * 2) + '] button "수정"') })
  ls.push('[900] button "변경하기"')
  return ls.join('\n') + '\nPAGE TEXT: 배송지 추가하기 ' + rows.map(r => r + ' 수정 삭제').join(' ')
}
const orderTree = () => {
  const who = st.picked == null ? '홍길동' : rows[st.picked].split(' ')[0].slice(0, 8) + '...'
  return '[12] button "배송지 변경"\nPAGE TEXT: 주문서 ' + who + ' 배송지 변경 ' + (st.picked == null ? '서울 중구 세종대로 110' : '인천광역시 서해구 백범로677번길 9 가동') + ' 010-1566-5707'
}
const page = {
  get: async () => ({ tree: st.tab === 'popup' ? popupTree() : orderTree() }),
  click: async id => { if (id >= 100 && id < 900 && id % 2 === 0) st.picked = (id - 100) / 2; return 'ok' },
  type: async () => 'ok',
  waitFor: async () => 'ok',
}
const tabs = {
  list: async () => [{ id: 'o1', url: 'https://www.musinsa.com/order/order-form' }, { id: 'p1', kind: 'popup', url: 'https://www.musinsa.com/address/popup' }],
  switch: async id => { st.tab = id === 'p1' ? 'popup' : 'order' },
}
const sleep = ms => new Promise(r => setTimeout(r, 0))
const code = fs.readFileSync(file, 'utf8')
const fn = new Function('args', 'page', 'tabs', 'sleep', 'return (async () => {' + code + '\n})()')
fn(args, page, tabs, sleep).then(o => console.log(JSON.stringify(o)))
"""


def _run(args: dict[str, object], rows: list[str], tmp_path: Path) -> dict[str, object]:
    runner = tmp_path / 'runner.js'
    runner.write_text(RUNNER, encoding='utf-8')
    r = subprocess.run(
        [str(NODE), str(runner), str(SCRIPTS / 'musinsa_select_shipping.js'), json.dumps(args), json.dumps(rows)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(NODE is None, reason='node 없음')
def test_select_script_skips_other_g2l_row(tmp_path: Path) -> None:
    other = f'4516267686 {ADDR} LAZADA(4516267686) 010-1566-5707'
    out = _run({'name': '4516267685', 'address': ADDR}, [other], tmp_path)
    assert not out['ok']
    assert not out['found']


@pytest.mark.skipif(NODE is None, reason='node 없음')
def test_select_script_picks_exact_g2l_row(tmp_path: Path) -> None:
    rows = [
        f'4516267686 {ADDR} LAZADA(4516267686) 010-1566-5707',
        f'4516267685 {ADDR} LAZADA(4516267685) 010-1566-5707',
    ]
    out = _run({'name': '4516267685', 'address': ADDR}, rows, tmp_path)
    assert out['found']
    assert out['ok']
    assert out['name'] == '4516267685'
