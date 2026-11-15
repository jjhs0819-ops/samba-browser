// GS샵 주문서 배송지 입력 — 매번 '새로운주소'로 새로 넣는다(주소록 재사용 안 함, sources reuse_saved_shipping:false).
// 받는분 #rcvrNm0 → '기본 배송지로 등록'(#baseDlvpRegReqFlg0) 해제 → 우편번호 찾기 search_zip('0') 팝업(JrZipCodeStart.gs)에서
// 도로명+건물번호 정확일치 줄만 고름(부분일치가 섞여 나온다) → 나머지주소 → '배송지로 등록' → 주문서 칸 되읽기.
// 전화: 앞자리 010(기본값 확인) + #genrlTxnoTelno0·#genrlDtlTelno0 을 비워 phone_field_ids 로 돌려준다(하네스가 업무폰).
// 시도명은 대조에서 뺀다(전남광주통합특별시 ↔ 전라남도) — 시군구+도로명+번호. 2026-11-16 정찰 기준.
// args: name, address, address_detail, postal_code, profile, tab
const OF = /gsshop\.com\/ord\/ordsht\//
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
// 번호 뒤가 '번길'이면 건물번호가 아니다(더현대 실기 10-31)
const key = s => { const m = String(s || '').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|번길|길)/); return m ? m[1] + m[2] : '' }
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').trim(), addr0 = String(args.address || '').trim(), det0 = String(args.address_detail || '').trim()
// 주소에 건물번호가 없고 상세가 번호로 시작하면 번호를 주소로 옮긴다(더현대 실기 10-29). 상세가 번호뿐이면 상세에도 둔다
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
const addr = n0 ? `${addr0} ${n0[1]}` : addr0, det = n0 ? (det0.slice(n0[0].length).trim() || n0[1]) : det0
const zipWant = String(args.postal_code || '').replace(/\D/g, '')
const wk = key(addr)
if (!name || !addr) return fail('name/address missing')
if (!wk) return fail('주소에서 도로명+건물번호를 못 읽음')
// 시군구(첫 토큰 시도는 뺀다) — 도로명 앞의 '…시/군/구' 토큰
const toks = addr.split(/\s+/), ri = toks.findIndex(t => /(?:로|길)\d*$/.test(t) || key(t))
const sgg = toks.slice(1, ri < 0 ? 3 : ri).filter(t => /(시|군|구)$/.test(t))
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const one = async s => linesOf(await tree(s))[0]
const R = { order_tab: tab }

// 1) 새로운주소 → 받는분 → 기본배송지 해제 → 전화(010 확인·비움)
const nw = linesOf(String(await page.find('새로운주소'))).find(l => /\] \S+ "새로운주소"$/.test(l))
if (nw) { await page.click(idOf(nw)); await sleep(800) }
let nameL = await one('#rcvrNm0')
if (!nameL) return fail('받는분 칸(#rcvrNm0) 없음', R)
await page.type(idOf(nameL), name, false); await sleep(200)
const base = async () => (await one('#baseDlvpRegReqFlg0')) || ''
if (/value="on"/.test(await base())) { const l = (await one('label[for="baseDlvpRegReqFlg0"]')) || (await base()); await page.click(idOf(l)); await sleep(300) }
if (/value="on"/.test(await base())) return fail('기본 배송지로 등록 해제 못함', R)
const pre = async () => textOf(await tree('#current_genrlRegonTelno0'))
if (!/010/.test(await pre())) {
  const c = await one('#current_genrlRegonTelno0'); if (c) { await page.click(idOf(c)); await sleep(400) }
  const o = linesOf(await tree('#list_genrlRegonTelno0 li a, #list_genrlRegonTelno0 li')).find(l => /"010"/.test(l))
  if (o) { await page.click(idOf(o)); await sleep(400) }
  if (!/010/.test(await pre())) return fail('전화 앞자리 010 아님', R)
}
const midL = await one('#genrlTxnoTelno0'), lastL = await one('#genrlDtlTelno0')
if (!midL || !lastL) return fail('전화 칸 없음', R)
await page.type(idOf(midL), '', false); await page.type(idOf(lastL), '', false)

// 2) 우편번호 찾기 팝업(새 창). 주문서에서 열어야 값이 주문서로 넘어온다
const before = new Set((await tabs.list()).map(t => t.id))
const zl = await one('a[href*="search_zip(\'0\')"]')
if (!zl) return fail('우편번호 찾기 링크 없음', R)
await page.click(idOf(zl))
let pop = null
for (let i = 0; i < 20 && !pop; i++) { await sleep(400); pop = (await tabs.list()).find(t => !before.has(t.id) && /jrzipcode/i.test(t.url || '')) || null }
if (!pop) return fail('우편번호 팝업 안 뜸', R)
await tabs.switch(pop.id)
const done = async note => { try { await tabs.close(pop.id) } catch (e) {} await tabs.switch(tab); return fail(note, R) }
let box = null
for (let i = 0; i < 12 && !box; i++) { box = linesOf(await tree()).find(l => /\] textbox /.test(l)); if (!box) await sleep(400) }
if (!box) return done('주소 검색칸 없음')
const m = addr.match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|번길|길)/)
await page.type(idOf(box), `${m[1]} ${m[2]}`, false); await sleep(200)
const sb = linesOf(await tree()).find(l => /\] (button|\S+) "검색"/.test(l) && !/textbox/.test(l))
if (sb) await page.click(idOf(sb)); else await page.type(idOf(box), `${m[1]} ${m[2]}`, true)
let rows = []
for (let i = 0; i < 16 && !rows.length; i++) { await sleep(500); rows = linesOf(await tree()).filter(l => /\] link "\d{5} /.test(l)) }
if (!rows.length) return done('주소 검색 결과 없음')
let pick = rows.filter(l => { const t = (l.match(/"([^"]*)"/) || [])[1] || ''; return key(t.split('[지번]')[0]) === wk && sgg.every(s => t.includes(s)) })
if (pick.length > 1 && zipWant) { const z = pick.filter(l => l.includes(`"${zipWant} `)); if (z.length) pick = z }
if (pick.length > 1 && new Set(pick.map(l => (l.match(/"(\d{5}) /) || [])[1])).size === 1) pick = [pick[0]]
if (pick.length !== 1) return done(`주소 검색 결과 ${rows.length}건 중 정확일치 ${pick.length}건`)
const zip = (pick[0].match(/"(\d{5}) /) || [])[1] || null
await page.click(idOf(pick[0]))
let dBox = null, reg = null
for (let i = 0; i < 12 && !reg; i++) {
  await sleep(500); const ls = linesOf(await tree())
  dBox = ls.find(l => /\] textbox ("나머지주소|.*name=addrd)/.test(l)); reg = ls.find(l => /"배송지로 등록"/.test(l))
}
if (!dBox || !reg) return done('나머지주소 칸/배송지로 등록 버튼 없음')
// 상세 끝 참고항목 '(…동, …)'은 고른 도로명에 이미 붙는다 — 겹치지 않게 뗀다
const ref = det.match(/\s*\(([^)]*)\)\s*$/), detIn = ref && pick[0].includes(ref[1].split(',')[0].trim()) ? det.slice(0, ref.index).trim() : det
await page.type(idOf(dBox), detIn, false); await sleep(200)
// 누르는 순간 팝업이 닫혀 클릭 응답이 '응답 없음' 오류로 올 수 있다 — 닫힘 여부로 판정
try { await page.click(idOf(reg)) } catch (e) {}
for (let i = 0; i < 15; i++) { await sleep(400); if (!(await tabs.list()).some(t => t.id === pop.id)) break }
if ((await tabs.list()).some(t => t.id === pop.id)) { const t = textOf(await tree()).slice(0, 60); return done('배송지로 등록 뒤 팝업이 안 닫힘: ' + t) }
await tabs.switch(tab); await sleep(600)
// 팝업이 닫힌 직후 주문서가 잠깐 응답 없음(배송지 재계산) — 살아날 때까지 기다린다
for (let i = 0; i < 12; i++) { try { await page.get({ selector: '#rcvrNm0' }); break } catch (e) { await sleep(1000) } }

// 3) 주문서 되읽기 — 등록 뒤 주소는 #roadNmbaseAddr0('서울 동대문구 답십리로 27')·#roadNmdtlAddr0 에 보인다(실측)
nameL = await one('#rcvrNm0')
if (norm(valOf(nameL)) !== norm(name)) { await page.type(idOf(nameL), name, false); await sleep(200); nameL = await one('#rcvrNm0') }
const zipL = await one('#zipCode1_0'), roadL = (await one('#roadNmbaseAddr0')) || (await one('#baseAddr0')), detL = (await one('#roadNmdtlAddr0')) || (await one('#dtlAddr0'))
const road = valOf(roadL), dt = valOf(detL), zipGot = valOf(zipL).replace(/\D/g, '')
if (key(road) !== wk) return fail('주소가 주문서에 안 들어감: ' + (road ? 'key ' + key(road) : '빈칸'), R)
if (zip && zipGot && zipGot !== zip) return fail(`우편번호 다름 ${zipGot}`, R)
if (detIn && dt && norm(dt) !== norm(detIn) && !norm(dt).includes(norm(detIn))) return fail('상세주소가 넣은 값과 다르다', R)
const notes = []
if (/value="on"/.test(await base())) notes.push('기본 배송지로 등록이 다시 켜짐')
if (valOf(await one('#genrlTxnoTelno0')) || valOf(await one('#genrlDtlTelno0'))) notes.push('phone field not empty')
return {
  ok: true, name: valOf(nameL), address: road, address_detail: dt, zip: zipGot || zip,
  phone_field_ids: [idOf(midL), idOf(lastL)], phone_formats: ['phone-mid', 'phone-last'],
  name_field_id: idOf(nameL), zip_field_id: zipL ? idOf(zipL) : null, road_field_id: roadL ? idOf(roadL) : null, detail_field_id: detL ? idOf(detL) : null,
  order_tab: tab, note: notes.join('; ') || null
}
