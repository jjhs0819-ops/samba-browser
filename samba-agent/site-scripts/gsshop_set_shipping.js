// GS샵 주문서 배송지 입력 — 11-26 개편 주문서(/mobile/ordsht/). '변경'(#dlvpChangeBtn0) → 배송지 목록 iframe →
// '배송 주소 추가' 폼: 이름 → 주소 찾기(도로명+건물번호 정확일치 줄) → 상세 → '배송지로 등록' → 되읽기.
// 첫 '배송 주소 추가' 클릭은 앱 클릭 폴백이 폼을 다시 닫는다(실측) → 안 열리면 첫 줄 '수정'을 열었다 닫고 다시 누른다.
// 수정 모드(버튼 '주소 변경')면 저장하지 않게 멈춘다. 전화 칸은 비워 반환(하네스가 phone-rest 로 채움). 저장은 confirm 이 한다.
// args: name, address, address_detail, postal_code, tab
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
const RX = /([가-힣A-Za-z0-9.]*?(?:로|길)(?:\d+(?:번|[가-힣])?길)?)\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(RX); return m ? m[1] + m[2] : '' }
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').trim(), addr0 = String(args.address || '').trim(), det0 = String(args.address_detail || '').trim()
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
const addr = n0 ? `${addr0} ${n0[1]}` : addr0, det = n0 ? (det0.slice(n0[0].length).trim() || n0[1]) : det0
const zipWant = String(args.postal_code || '').replace(/\D/g, '')
const wk = key(addr)
if (!name || !addr) return fail('name/address missing')
if (!wk) return fail('주소에서 도로명+건물번호를 못 읽음')
const toks = addr.split(/\s+/), ri = toks.findIndex(t => /(?:로|길)\d*$/.test(t) || key(t))
const sgg = toks.slice(1, ri < 0 ? 3 : ri).filter(t => /(시|군|구)$/.test(t))
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const R = { order_tab: tab }
// 프레임 요소까지 포함한 전체 줄
const all = async () => linesOf(await tree())
const fl = async re => (await all()).filter(l => idOf(l) >= 100000 && re.test(l))
const has = async q => /^\[\d+\]/m.test(String(await page.find(q)).split('PAGE TEXT')[0].split('INTERACTIVE ELEMENTS:')[1] || '')
const waitHas = async (q, n) => { for (let i = 0; i < (n || 12); i++) { if (await has(q)) return true; await sleep(400) } return false }

// 1) 배송지 목록 열기
const chg = linesOf(await tree('#dlvpChangeBtn0'))[0]
if (!chg) return fail('배송지 변경 버튼(#dlvpChangeBtn0) 없음', R)
await page.click(idOf(chg))
if (!(await waitHas('배송 주소 추가', 20))) return fail('배송지 목록 창 안 열림', R)
await sleep(600)
const formOpen = async () => (await fl(/\] button "저장 하기"/)).length > 0
const addBtn = async () => (await fl(/\] button "배송 주소 추가"/))[0]
// 폼을 한 번 '수정'(기본배송지 아닌 첫 줄)으로 열었다 닫아야 '추가'가 안정적으로 열린다(실측)
const md = (await fl(/\] link "수정"/))[1] || (await fl(/\] link "수정"/))[0]
if (md) {
  await page.click(idOf(md)); await sleep(1200)
  if (await formOpen()) {
    const cl = (await fl(/\] button "닫기"/))[0]
    if (!cl) return fail('수정 폼 닫기 버튼 없음', R)
    await page.click(idOf(cl)); await sleep(1200)
    if (await formOpen()) return fail('수정 폼이 안 닫힘 — 저장 안 하고 멈춤', R)
  }
}
let a = null
for (let k = 0; k < 2 && !(await formOpen()); k++) { a = await addBtn(); if (!a) return fail('배송 주소 추가 버튼 없음', R); await page.click(idOf(a)); await sleep(1200) }
if (!(await formOpen())) return fail('주소 추가 폼이 안 열림', R)
if (await has('주소 변경')) return fail('폼이 수정 모드(주소 변경) — 저장 안 하고 멈춤', R)
const tb = async re => (await fl(new RegExp('\\] textbox ' + re.source)))[0]
let nameL = await tb(/"이름"/)
if (!nameL) return fail('이름 칸 없음', R)
if (valOf(nameL)) return fail('이름 칸이 비어 있지 않음(수정 모드 의심)', R)
await page.type(idOf(nameL), name, false); await sleep(200)

// 2) 주소 찾기 → 검색 → 정확일치 줄
const os = (await fl(/\] button "주소 찾기"/))[0]
if (!os) return fail('주소 찾기 버튼 없음', R)
await page.click(idOf(os))
let box = null
for (let i = 0; i < 12 && !box; i++) { box = (await fl(/\] textbox .*name=addrKeyword/))[0]; if (!box) await sleep(400) }
if (!box) return fail('주소 검색칸 없음', R)
const m = addr.replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(RX)
await page.type(idOf(box), `${m[1]} ${m[2]}`, true); await sleep(300)
let rows = []
const rowRe = /\] \S+ "(?:도로명주소 )?\d{5} /
for (let i = 0; i < 16 && !rows.length; i++) { await sleep(500); rows = await fl(rowRe) }
if (!rows.length) {
  const L = await all(), k = L.findIndex(l => l === box)
  const sb = L.slice(Math.max(0, k - 3), k).reverse().find(l => /\] button /.test(l) && !/닫기/.test(l))
  if (sb) { await page.click(idOf(sb)); for (let i = 0; i < 12 && !rows.length; i++) { await sleep(500); rows = await fl(rowRe) } }
}
if (!rows.length) return fail('주소 검색 결과 없음', R)
const tx = l => ((l.match(/"([^"]*)"/) || [])[1] || '').replace(/^도로명주소 /, '').replace(/지번주소 /, '')
let pick = rows.filter(l => key(tx(l).split('[지번]')[0]) === wk && sgg.every(s => tx(l).includes(s)))
if (pick.length > 1 && zipWant) { const z = pick.filter(l => tx(l).startsWith(zipWant + ' ')); if (z.length) pick = z }
if (pick.length > 1 && new Set(pick.map(l => tx(l).slice(0, 5))).size === 1) pick = [pick[0]]
if (pick.length !== 1) return fail(`주소 검색 결과 ${rows.length}건 중 정확일치 ${pick.length}건`, R)
const zip = tx(pick[0]).slice(0, 5)
await page.click(idOf(pick[0]))
let dBox = null, reg = null
for (let i = 0; i < 12 && !reg; i++) {
  await sleep(500)
  reg = (await fl(/\] button "배송지로 등록"/))[0]
  dBox = (await fl(/\] textbox "상세주소/)).pop()
}
if (!dBox || !reg) return fail('상세주소 칸/배송지로 등록 버튼 없음', R)
const ref = det.match(/\s*\(([^)]*)\)\s*$/), detIn = ref && tx(pick[0]).includes(ref[1].split(',')[0].trim()) ? det.slice(0, ref.index).trim() : det
await page.type(idOf(dBox), detIn, false); await sleep(200)
await page.click(idOf(reg)); await sleep(1200)

// 3) 되읽기
nameL = await tb(/"이름"/)
if (norm(valOf(nameL)) !== norm(name)) { await page.type(idOf(nameL), name, false); await sleep(200); nameL = await tb(/"이름"/) }
const roadL = await tb(/"주소"/), detL = await tb(/"상세주소\(동/)
const road = valOf(roadL), dt = valOf(detL)
if (key(road) !== wk) return fail('주소가 폼에 안 들어감: ' + (road ? 'key ' + key(road) : '빈칸'), R)
if (detIn && norm(dt) !== norm(detIn) && !norm(dt).includes(norm(detIn))) return fail('상세주소가 넣은 값과 다르다', R)
const cb = (await fl(/\] combobox .*value="0\d{1,2}"/))[0]
if (!cb || valOf(cb) !== '010') return fail('전화 앞자리 010 아님', R)
const telL = await tb(/"휴대폰 번호/)
if (!telL) return fail('휴대폰 번호 칸 없음', R)
if (valOf(telL)) await page.type(idOf(telL), '', false)
const def = (await fl(/\] checkbox "기본배송지로 설정"/))[0]
return {
  ok: true, name: valOf(nameL), address: road, address_detail: dt, zip,
  phone_field_ids: [idOf(telL)], phone_formats: ['phone-rest'],
  name_field_id: idOf(nameL), road_field_id: idOf(roadL), detail_field_id: detL ? idOf(detL) : null,
  order_tab: tab, note: /value="on"/.test(def || '') ? '기본배송지로 설정이 켜져 있음' : null
}
