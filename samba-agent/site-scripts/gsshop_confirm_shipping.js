// GS샵 배송지 확정 — 11-26 개편 주문서. set_shipping 이 채우고 하네스가 휴대폰(010 뒤 8자리)까지 넣은 '배송 주소 추가' 폼을
// 되읽어 확인 → '저장 하기' → 목록에서 방금 저장한 줄(이름+주소+상세 일치)의 '선택' → 주문서 #rcvrNm0·#addrInfo0·#telInfo0 되읽기.
// 수정 모드('주소 변경' 버튼)면 저장하지 않는다(남의 주소록 줄을 덮어씀).
// args: name, address, address_detail, tab, zip_hint · 반환 {ok,name,address,address_detail,zip,order_tab,note}
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]*?(?:로|길)(?:\d+(?:번|[가-힣])?길)?)\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').trim(), addr0 = String(args.address || '').trim(), det0 = String(args.address_detail || '').trim()
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
const addr = n0 ? `${addr0} ${n0[1]}` : addr0
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const R = { order_tab: tab }
const all = async () => linesOf(await tree())
const fl = async re => (await all()).filter(l => idOf(l) >= 100000 && re.test(l))
const tb = async re => (await fl(new RegExp('\\] textbox ' + re.source)))[0]
const formOpen = async () => (await fl(/\] button "저장 하기"/)).length > 0
const mainT = async s => textOf(await tree(s))

// 1) 폼 되읽기
if (!(await formOpen())) return fail('배송 주소 추가 폼이 안 열려 있음', R)
if ((await fl(/\] button "주소 변경"/)).length) return fail('폼이 수정 모드 — 저장 안 함', R)
const nm = valOf(await tb(/"이름"/)), road = valOf(await tb(/"주소"/)), dt = valOf(await tb(/"상세주소\(동/))
if (norm(nm) !== norm(name)) return fail('받는분이 넣은 값과 다르다', R)
if (!road || key(road) !== key(addr)) return fail('폼 주소가 넣은 값과 다르다', R)
const cb = (await fl(/\] combobox .*value="0\d{1,2}"/))[0]
if (valOf(cb) !== '010') return fail('전화 앞자리 010 아님', R)
const tel = valOf(await tb(/"휴대폰 번호/)).replace(/\D/g, '')
if (!/^\d{7,8}$/.test(tel)) return fail('휴대폰 칸이 비었거나 형식이 다르다', R)
if (/value="on"/.test((await fl(/\] checkbox "기본배송지로 설정"/))[0] || '')) return fail('기본배송지로 설정이 켜져 있다', R)

// 2) 저장 → 목록에서 방금 줄 '선택'
const sv = (await fl(/\] button "저장 하기"/))[0]
await page.click(idOf(sv))
for (let i = 0; i < 15 && (await formOpen()); i++) await sleep(400)
if (await formOpen()) return fail('저장 뒤에도 폼이 닫히지 않음(저장 실패 의심)', R)
await sleep(800)
const want = norm(name), dk = norm(dt)
let L = [], row = -1
for (let i = 0; i < 10 && row < 0; i++) {
  L = await all()
  row = L.findIndex(l => idOf(l) >= 100000 && /\] label "/.test(l) && norm(l).includes('label"' + want) && norm(l).includes(norm(key(addr))) && (!dk || norm(l).includes(dk)))
  if (row < 0) await sleep(500)
}
if (row < 0) return fail('저장한 배송지가 목록에 없음', R)
const pickL = L.slice(row + 1, row + 6).find(l => /\] button "선택"/.test(l))
if (!pickL) return fail('저장한 배송지의 선택 버튼 없음', R)
await page.click(idOf(pickL))
let ok = false
for (let i = 0; i < 15 && !ok; i++) { await sleep(500); ok = norm(await mainT('#rcvrNm0')) === want }
if (!ok) return fail('주문서 받는분이 바뀌지 않음', R)

// 3) 주문서 되읽기
const ai = await mainT('#addrInfo0'), ti = await mainT('#telInfo0')
if (key(ai) !== key(addr)) return fail('주문서 주소가 넣은 값과 다르다', R)
if (dk && !norm(ai).includes(dk)) return fail('주문서 상세주소가 다르다', R)
if (!/^010-?\d{3,4}-?\d{4}/.test(ti.replace(/\s/g, ''))) return fail('주문서 연락처 형식 다름', R)
const hint = String(args.zip_hint || '').replace(/\D/g, '')
return { ok: true, name, address: road, address_detail: dt, zip: hint || null, order_tab: tab, note: null }
