// 더현대Hi 주문서 '배송정보 변경' 목록에서 이름·주소가 같은 기존 배송지를 '선택'해 주문서에 반영한다(새로 만들지 않음). 2026-10-28.
// 목록 글자: '<이름> / <이름> [기본 배송지] 수정 [삭제] <전화> [우편번호] <주소> [배송요청사항: …] 선택' 이 항목마다 반복된다.
// args: name, address, address_detail, profile, tab · 반환 {ok,name,address,zip,order_tab,note}
const OF = /thehyundai\.com\/shop\/order(?:[?#]|$)/
const tree = async () => String((await page.get({})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
// 도로명은 길 번호까지 통째로('선유로9나길'·'…로145번길') — 번호 뒤가 '(번|한글)길'이면 건물번호가 아니다(GS 11-16)
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
// 더현대가 11-13부터 목록·주문서의 받는 분(장*훈)·건물번호·상세(*******)를 가린다 — 가린 글자는 아무 글자로 보고, 주소는 가린 앞 도로명만 대조
// 가린 이름은 띄어쓰기도 한 글자로 센다('OO학교 홍길동 선생님' → 'O***********님', 12-21) — 띄어쓰기 둔 채·뺀 채 둘 다 대조
const mEq = (s, w) => { if (norm(s) === norm(w)) return true; s = String(s || '').replace(/\s+/g, ' ').trim(); w = String(w || '').replace(/\s+/g, ' ').trim(); return s.includes('*') && [w, w.replace(/ /g, '')].some(x => x.length === s.length && [...s].every((c, i) => c === '*' || c === x[i])) }
const stOf = s => (String(s || '').split('*')[0].match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*$/) || [])[1] || ''
const masked = s => /\*{3,}/.test(String(s || ''))
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').trim(), addr0 = String(args.address || '').trim(), det0 = String(args.address_detail || '').trim()
// 주소에 건물번호가 없고 상세가 번호로 시작하면 번호를 주소로 옮겨 대조한다(입력·확정 스크립트와 같게)
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
const addr = n0 ? `${addr0} ${n0[1]}` : addr0, det = n0 ? (det0.slice(n0[0].length).trim() || n0[1]) : det0
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const close = async () => { const m = (await tree()).match(/^OVERLAY: "배송지 목록[^"]*" .*close ids: \[(\d+)/m); if (m) { try { await page.click(parseInt(m[1])) } catch (e) {} await sleep(500) } }
const open = linesOf(await tree()).find(l => /\] button "배송정보 변경"$/.test(l))
if (!open) return fail('배송정보 변경 버튼 없음', { order_tab: tab })
await page.click(parseInt(open.slice(1)))
if (!(await page.waitFor('배송지 추가', 6000))) return fail('배송지 목록 안 열림', { order_tab: tab })
// 목록이 늦게 그려지면 0/0 으로 읽고 신규 입력으로 빠졌다(실기 11-10 6B50C0) — '선택' 버튼이 뜰 때까지 기다린다
let tr = ''
for (let i = 0; i < 16; i++) { await sleep(500); tr = await tree(); if (linesOf(tr).some(l => /\] button "선택"$/.test(l))) break }
const t = textOf(tr)
const body = t.slice(t.indexOf('배송지 추가') + 6)
// 항목 = '선택' 으로 끝나는 덩어리. '선택' 버튼은 화면 순서대로 항목과 짝이다
const blocks = body.split(/ 선택(?= |$)/).map(s => s.trim()).filter(s => / \/ /.test(s))
const pickBtns = linesOf(tr).filter(l => /\] button "선택"$/.test(l))
if (!blocks.length || blocks.length !== pickBtns.length) { await close(); return fail(`목록 해석 실패(${blocks.length}/${pickBtns.length})`, { order_tab: tab }) }
const wantKey = key(addr), wantDet = norm(det), wSt = (addr.match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*\d/) || [])[1] || ''
const adOk = t => (!!wantKey && key(t) === wantKey) || (masked(t) && !!wSt && stOf(t) === wSt)
// 주소록 '수정'은 배송지명을 옛 고객 그대로 두고 받는 분만 바꾼다('차승화 / 이상구') — 배송지명이 같은 줄이 없으면 받는 분으로 찾는다(실기 11-06 5BC579)
const findBy = whoOf => blocks.findIndex(b => {
  if (!mEq(whoOf(b), name)) return false
  const tail = b.replace(/ 배송요청사항:.*$/, '')
  return adOk(tail.replace(/^.*?\]\s*/, '')) && (!wantDet || masked(tail) || norm(tail).includes(wantDet))
})
let hit = findBy(b => b.split(' / ')[0].trim())
if (hit < 0) hit = findBy(b => (b.split(' / ')[1] || '').split(/ 기본| 수정/)[0])
if (hit < 0) { await close(); return fail('목록에 없음', { order_tab: tab }) }
await page.click(parseInt(pickBtns[hit].slice(1)))
await sleep(1500)
await close()
// 주문서 '배송지 정보' 되읽기
const ot = textOf(await tree())
const sec = (ot.split('배송지 정보')[1] || '').split('배송정보 변경')[0].trim()
const zip = (sec.match(/\((\d{5})\)/) || [])[1] || null
const sh = sec.replace(/^.*?\(\d{5}\)\s*/, ''), nmOk = name && (sec.replace(/\s/g, '').startsWith(name.replace(/\s/g, '')) || mEq(sec.split(/ 기본| 0\d\d-/)[0], name))
const shownName = nmOk ? name : sec.split(/ |기본/)[0]
const shownAddr = nmOk && masked(sh) && adOk(sh) ? addr : sh
return { ok: true, name: shownName, address: shownAddr, zip, order_tab: tab, note: null }
