// 더현대Hi 주문서 배송지 입력 — '배송정보 변경' 목록에서 '배송지 추가'(주소록 최대 10개: 꽉 차면 맨 아래 항목 '수정'으로 덮어쓴다)
// 폼: 받는사람·휴대폰(비움, 하네스가 채움)·주소찾기(검색→결과→상세→창의 '배송지 저장')
// 폼의 '배송지 저장'은 누르지 않는다(확정은 confirm_shipping). 2026-10-28.
// args: name, address, address_detail, postal_code, profile, tab
// 반환 {ok,name,address,address_detail,zip,*_field_id,phone_formats,order_tab,note}
const OF = /thehyundai\.com\/shop\/order(?:[?#]|$)/
const tree = async () => String((await page.get({})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
// 번호 뒤가 '번길'·'나길'이면 건물번호가 아니다 — '…로145번길'·'선유로9나길'을 '…로'+번호로 읽어 건물번호 옮기기를 건너뛰었다(실기 10-31, GS 11-16)
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
// 받는사람에 괄호가 있으면('권수정(신남중)') 사이트가 안내 없이 저장을 막는다(실기 11-17 805F9F) — 괄호·기호는 띄어쓰기로
const name = String(args.name || '').replace(/[()[\]{}<>]+/g, ' ').replace(/\*/g, 'o').replace(/\s+/g, ' ').trim(), addr0 = String(args.address || '').replace(/\s*\(?\s*상세\s*주소\s*없음\s*\)?\s*$/, '').trim(), det0 = String(args.address_detail || '').trim().replace(/^\(?\s*상세\s*주소\s*없음\s*\)?$/, '')
// 주소에 건물번호가 없고 상세가 번호로 시작하면('…도척로' + '404-6, 101동…') 번호를 주소로 옮긴다(실기 10-29 356764)
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
let addr = n0 ? `${addr0} ${n0[1]}` : addr0, det = n0 ? (det0.slice(n0[0].length).trim() || n0[1]) : det0 // 상세가 번호뿐이면 비워지면 저장이 안 돼 폼이 안 닫힌다(실기 11-11 6F4378 '연정길'+'5-5') — 번호를 상세에도 둔다
// 롯데홈은 상세를 주소 한 칸에 붙여 보낸다('…로 12, 101동 1호') — 상세가 비면 저장이 막혀 폼이 안 닫힌다(실기 12-15~18) — 건물번호 뒤를 상세로
const sp = !det && addr.match(/^(.*?(?:로|길)\s*\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)[\s,]+([^(\s].*)$/)
if (sp) { addr = sp[1]; det = sp[2] }
// 상세가 없으면('…길 36 (상세주소 없음)') 저장이 말없이 거부된다(12-18) — 건물번호를 상세에
if (!det) det = (key(addr).match(/\d+(?:-\d+)?$/) || [''])[0]
const zipWant = String(args.postal_code || '').replace(/\D/g, '')
if (!name || !addr) return fail('name/address missing')
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const L = async re => linesOf(await tree()).filter(l => re.test(l))
const one = async re => (await L(re))[0]

// 1) 목록 → 추가(꽉 차면 맨 아래 항목 수정)
if (!(await one(/\] button "배송지 추가"$/))) {
  const open = await one(/\] button "배송정보 변경"$/)
  if (!open) return fail('배송정보 변경 버튼 없음', { order_tab: tab })
  await page.click(idOf(open))
  if (!(await page.waitFor('배송지 추가', 6000))) return fail('배송지 목록 안 열림', { order_tab: tab })
  await sleep(500)
}
let mode = 'add'
const picks = await L(/\] button "선택"$/)
if (picks.length >= 10) mode = 'edit'
else {
  await page.click(idOf(await one(/\] button "배송지 추가"$/))); await sleep(1200)
  const full = (await tree()).includes('최대 10개까지 등록')
  if (full) { const ok = (await L(/\] button "확인"$/)).pop(); if (ok) { await page.click(idOf(ok)); await sleep(500) } mode = 'edit' }
}
if (mode === 'edit') {
  // 사무실(회수지·기본) 줄은 덮지 않는다 — 고객 줄('배송지명 / 받는 분') 중 맨 아래(12-18)
  const edits = await L(/\] button "수정"$/), t = textOf(await tree())
  const bl = t.slice(t.indexOf('배송지 추가') + 6).split(/ 선택(?= |$)/).map(s => s.trim()).filter(Boolean)
  let ix = -1
  if (bl.length === edits.length) bl.forEach((b, i) => { if (/ \/ /.test(b) && !/회수지|기본 배송지/.test(b)) ix = i })
  if (ix < 1) return fail(`덮어쓸 배송지 없음(줄 ${bl.length}/${edits.length})`, { order_tab: tab })
  await page.click(idOf(edits[ix])); await sleep(1200)
}
if (!(await page.waitFor('받는사람', 6000))) return fail('배송지 폼 안 열림', { order_tab: tab })
await sleep(400)

// 2) 받는사람·휴대폰(비움)·기본 배송지 끔
let nameL = await one(/textbox .*name=receiver/), phoneL = await one(/textbox .*name=phone/)
if (!nameL || !phoneL) return fail('이름/전화 칸 없음', { order_tab: tab })
await page.type(idOf(nameL), name, false); await sleep(200)
await page.type(idOf(phoneL), '', false); await sleep(200)
const defBox = await one(/\] checkbox "기본 배송지로 선택"/)
if (defBox && /value="on"/.test(defBox)) { const lab = await one(/\] label "기본 배송지로 선택"/); await page.click(idOf(lab || defBox)); await sleep(300) }

// 3) 주소찾기 → 검색 → 결과 고르기 → 상세 주소 → 창의 '배송지 저장'
await page.click(idOf(await one(/\] button "주소찾기"$/))); await sleep(1200)
const box = await one(/textbox "주소를 검색해주세요\."/)
if (!box) return fail('주소 검색 칸 없음', { order_tab: tab })
const q = addr.replace(/\s*\(.*$/, '').trim()
await page.type(idOf(box), q, false); await sleep(200)
await page.click(idOf(await one(/\] button "주소 검색"$/))); await sleep(1200)
// 검색 결과가 늦게 그려진다 — 최대 6초 다시 읽는다(10-30 3B2507 시험: 1.8초엔 0건)
let results = await L(/\] radio "우편번호\d{5}도로명/)
for (let i = 0; !results.length && i < 10; i++) { await sleep(500); results = await L(/\] radio "우편번호\d{5}도로명/) }
if (!results.length) return fail('주소 검색 결과 없음', { order_tab: tab })
const wk = key(addr)
let pick = results.filter(l => zipWant && l.includes('우편번호' + zipWant))
if (pick.length !== 1) pick = results.filter(l => wk && key((l.match(/도로명(.*?)지번/) || [])[1]) === wk)
if (pick.length !== 1 && results.length === 1) pick = results
// 같은 도로명·같은 우편번호가 건물명만 달리 두 줄로 나온다('금산로 1570' / '금산로 1570 (금성 아파트)', 실기 11-12 714D3D) — 같은 곳이라 첫 줄
if (pick.length > 1 && new Set(pick.map(l => (l.match(/우편번호(\d{5})/) || [])[1])).size === 1) pick = [pick[0]]
if (pick.length !== 1) return fail(`주소 검색 결과 ${results.length}건 중 하나로 못 고름`, { order_tab: tab })
const zip = (pick[0].match(/우편번호(\d{5})/) || [])[1] || null
// 결과를 고르면 상세 주소 칸과 그 아래 '배송지 저장'(창)이 늦게 그려진다 — 최대 6초, 3초째 한 번 더 고름.
// 창이 뜨면 폼의 '배송지 저장'은 목록에서 빠지기도 한다 — 개수 대신 상세 칸 뒤 버튼으로 찾는다(10-29 실기)
let save = null, dBox = null
await page.click(idOf(pick[0]))
for (let i = 0; i < 12 && !save; i++) {
  await sleep(500)
  dBox = await one(/textbox "상세 주소 입력"/)
  save = dBox ? (await L(/\] button "배송지 저장"$/)).find(l => idOf(l) > idOf(dBox)) : null
  if (i === 5 && !save) await page.click(idOf(pick[0]))
}
if (!save) return fail('주소 창 저장 버튼 없음', { order_tab: tab })
// 상세 끝의 참고항목 '(다산동, …)'은 고른 도로명에 이미 붙는다 — 겹쳐 넣으면 '상세 주소를 정확히 입력해 주세요'로 저장이 막힌다(실기 10-31 FB92C)
const ref = det.match(/\s*\(([^)]*)\)\s*$/), detIn = (ref && pick[0].includes(ref[1].split(',')[0].trim()) ? det.slice(0, ref.index).trim() : det) || det
await page.type(idOf(dBox), detIn, false); await sleep(200)
await page.click(idOf(save)); await sleep(1200)

// 4) 폼 되읽기
const tr = await tree()
nameL = linesOf(tr).find(l => /textbox .*name=receiver/.test(l)); phoneL = linesOf(tr).find(l => /textbox .*name=phone/.test(l))
const roadL = linesOf(tr).find(l => /textbox .*name=baseAddr/.test(l)), detL = linesOf(tr).find(l => /textbox .*name=detailAddr/.test(l))
if (!nameL || !roadL) return fail('주소 창 저장 뒤 폼이 닫힘(폼 안 보임)', { order_tab: tab })
if (detL && detIn && norm(valOf(detL)) !== norm(detIn)) { await page.type(idOf(detL), detIn, false); await sleep(200) }
// 덮어쓸 때 폼이 옛 받는사람을 늦게 채워 이름을 덮는다 — 되읽어 다르면 다시 넣는다(11-08)
if (norm(valOf(nameL)) !== norm(name)) { await page.type(idOf(nameL), name, false); await sleep(200) }
const tr2 = await tree()
const g = re => valOf(linesOf(tr2).find(l => re.test(l)))
const road = g(/name=baseAddr/), dt = g(/name=detailAddr/)
if (key(road) !== wk) return fail('주소가 폼에 안 들어감', { order_tab: tab })
return {
  ok: true, name: g(/name=receiver/), address: road, address_detail: dt, zip,
  phone_field_id: idOf(phoneL), name_field_id: idOf(nameL), road_field_id: idOf(roadL), detail_field_id: detL ? idOf(detL) : null,
  phone_formats: ['digits'], mode, order_tab: tab, note: g(/name=phone/) ? 'phone field not empty' : null
}
