// 패션플러스 주문서 배송지 입력 — '배송지 변경' 창(iframe) '새 주소 입력'에 이름·주소·상세를 넣고 되읽는다.
// 전화 칸은 비워 두고 phone_field_id 로 알린다(하네스가 채운다 — 한 칸, 숫자만). '등록하기'는 확정 스크립트 몫
// 탭: args.tab > 이 레인의 주문서 탭 하나 · args: name, address, address_detail, postal_code, profile, tab
// 반환 {ok,name,address,address_detail,zip,phone_field_id,name_field_id,zip_field_id,road_field_id,detail_field_id,phone_formats,order_tab,note}
const OF = /fashionplus\.co\.kr\/order\/\d+(?:[?#]|$)/
// 창(iframe)이 넘어가는 중에 읽으면 시간 초과로 던진다 — 쉬고 다시 읽는다(10-01)
const tree = async o => { for (let i = 0; i < 4; i++) { try { return String((await page.get(o)).tree || '') } catch (e) { await sleep(1500) } } return '' }
const lines = async q => (await tree(q ? { selector: q } : {})).split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
const idOfLine = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const sq = s => String(s || '').replace(/\s+/g, '')
const name = String(args.name || '').trim(), addr = String(args.address || '').trim()
const det0 = String(args.address_detail || '').trim(), zipWant = String(args.postal_code || '').replace(/\D/g, '')
// 검색어는 도로명+건물번호까지만('…35가길 6, 401호 (…)' 통째로는 결과 없음, B05369). 나머지는 상세주소
// 주소에 건물번호가 없고 상세가 번호로 시작하면 합친다('국채보상로34길' + '12, 109동 …', C6B9E4)
const joined = !!(det0 && !det0.startsWith(addr) && /^\d/.test(det0) && !/\d\s*$/.test(addr))
// 붙여 쓴 '…로8길41' 은 '로8' 에서 끊겨 다른 건물을 검색했다(10-26 2D24FC) — 길 뒤 번호를 띄운다
const full0 = (det0 && det0.startsWith(addr) ? det0 : joined ? addr + ' ' + det0 : addr).replace(/(\d+번?[가-힣]?길)(\d)/g, '$1 $2')
// 번호 뒤가 '(번|한글)길'이면 건물번호가 아니다 — '…선유로9나길'을 '선유로 9'로 검색했다(GS 11-16)
const cut = full0.match(/^(.*?(?:로|길)\s+\d+(?:-\d+)?)(?![\d-])[,\s]*(.*)$/) || full0.match(/^(.*?(?:로|길)\d+(?:-\d+)?)(?![\d-]|(?:번|[가-힣])?길)[,\s]*(.*)$/)
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
// 도로명과 번호가 붙은 주소('…야리로90,')는 카카오 결과와 안 맞는다 — 띄운다(10-24)
const query = (cut ? cut[1] : addr).replace(/([가-힣](?:로|길))(\d+)(?!\d*[가-힣]{0,2}길)/g, '$1 $2').replace(/[,\s]+$/, '')
// 건물번호 뒤 나머지('… 9 가동')는 검색 결과에 안 붙는다 — 상세 앞에 붙인다(괄호 속은 뺀다, 10-26 Lazada '가동' 누락)
const rest0 = (cut ? cut[2] : '').replace(/\([^)]*\)/g, ' ').replace(/[,\s]+/g, ' ').trim()
const detail = det0 && !det0.startsWith(addr) && !joined ? [rest0, det0].filter(Boolean).join(' ') : (cut ? cut[2] : '').trim()
if (!name || !addr) return fail('name/address missing')
// 도로명으로 끝나고 건물번호가 어디에도 없으면 첫 결과(엉뚱한 건물)를 고르지 않고 멈춘다
const wk = key(query)
if (!cut && /(로|길)$/.test(full0.replace(/\([^)]*\)/g, '').replace(/[,\s]+$/, ''))) return fail('주소에 건물번호 없음')
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? `order form ambiguous: ${cand.length} tabs` : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const big = async () => (await lines()).filter(l => /^\[\d{6,}\]/.test(l))
let fr = await big()
if (!fr.some(l => /link "새 주소 입력"/.test(l))) {
  let ch = -1
  for (let i = 0; i < 3 && ch < 0; i++) { try { ch = await page.idOf('배송지 변경') } catch (e) { await sleep(1200) } }
  if (ch < 0) return fail('배송지 변경 링크 없음', { order_tab: tab })
  try { await page.click(ch) } catch (e) {}
  for (let i = 0; i < 20 && !(fr = await big()).some(l => /link "새 주소 입력"/.test(l)); i++) await sleep(250)
}
const nl = fr.find(l => /link "새 주소 입력"/.test(l))
if (!nl) return fail('새 주소 입력 탭 없음', { order_tab: tab })
try { await page.click(idOfLine(nl)) } catch (e) {}
let form = []
for (let i = 0; i < 12; i++) { await sleep(250); fr = await big(); const k = fr.findIndex(l => /link "우편번호 찾기"/.test(l)); if (k >= 3) { form = fr; break } }
const k = form.findIndex(l => /link "우편번호 찾기"/.test(l))
if (k < 3) return fail('주소 입력 폼 못 찾음', { order_tab: tab })
// 순서: 이름·휴대폰·우편번호 / 찾기 / 주소·상세
const [nameL, phoneL, zipL] = form.slice(k - 3, k)
const [roadL, detL] = form.slice(k + 1, k + 3)
if (![nameL, phoneL, zipL, roadL, detL].every(l => /textbox/.test(l || ''))) return fail('주소 입력 칸 모양이 다르다', { order_tab: tab })
await page.type(idOfLine(nameL), name, false)
// 상세주소는 주소를 고른 뒤에 넣는다 — 주소 선택이 상세 칸을 비운다(먼저 넣으면 '등록하기'가 막힌다, 10-22~23)

// 우편번호 팝업(카카오) — 2~3개가 뜰 수 있다. 도로명+건물번호가 같은 결과만 고른다. 예외여도 새 팝업은 모두 닫는다
const popIds = async () => (await tabs.list()).filter(t => t.kind === 'popup').map(t => t.id)
const before = new Set(await popIds())
const closePops = async () => { for (const id of await popIds()) if (!before.has(id)) { try { await tabs.close(id) } catch (e) {} } try { await tabs.switch(tab) } catch (e) {} }
// 주소 선택 뒤 팝업을 먼저 닫으면 폼이 빈다(11-03 4C35BE) — 닫힐 때까지 기다리고, 비면 한 번 더 고른다
const findAddress = async () => {
  try {
    await page.click(idOfLine(form[k]))
    let pops = []
    for (let i = 0; i < 20 && !pops.length; i++) { await sleep(300); pops = (await popIds()).filter(id => !before.has(id)) }
    if (!pops.length) return '우편번호 팝업 안 뜸'
    await sleep(600)
    pops = (await popIds()).filter(id => !before.has(id))
    const pid = pops[pops.length - 1]
    await tabs.switch(pid)
    await page.waitFor(/검색/, 6000)
    const q = (await lines()).find(l => /textbox/.test(l))
    if (!q) return '우편번호 검색칸 없음'
    const tr = String(await page.type(idOfLine(q), query, true))
    if (!/^ok/i.test(tr)) throw new Error(tr.slice(0, 60))
    const toks = query.split(/\s+/).filter(w => /\d/.test(w) || /(로|길|동|읍|면)$/.test(w))
    let hit = null
    for (let i = 0; i < 16 && !hit; i++) {
      await sleep(400)
      // 결과 묶음 줄('검색 결과 보기 …')이 아니라 도로명·지번 버튼을 눌러야 폼에 들어간다(B05369)
      const rs = (await lines()).filter(l => /^\[\d+\] button "/.test(l) && !/지도|영문|검색|취소/.test(l))
      const ok = l => toks.length && toks.every(w => sq(l).includes(sq(w))) && (!wk || !key(l) || key(l) === wk)
      hit = rs.find(l => ok(l) && (!zipWant || l.includes(zipWant))) || rs.find(ok)
    }
    if (!hit) return '주소 검색 결과 없음'
    await page.click(idOfLine(hit))
    for (let i = 0; i < 30 && (await popIds()).includes(pid); i++) await sleep(300)
    return null
  } catch (e) { return '우편번호 팝업 조작 실패: ' + String(e && e.message || e).slice(0, 80) }
}
const readRoad = async n => {
  let road = '', zip = ''
  for (let i = 0; i < n && !road; i++) {
    await sleep(300)
    const f = await big()
    road = valOf(f.find(l => l.startsWith('[' + idOfLine(roadL) + ']')))
    zip = valOf(f.find(l => l.startsWith('[' + idOfLine(zipL) + ']')))
  }
  return { road, zip }
}
let why = await findAddress()
await closePops()
if (why) return fail(why, { order_tab: tab })
let { road, zip } = await readRoad(12)
if (!road) {
  why = await findAddress()
  await closePops()
  if (why) return fail('주소가 폼에 안 들어감(재시도: ' + why + ')', { order_tab: tab })
  ;({ road, zip } = await readRoad(12))
}
if (!road) return fail('주소가 폼에 안 들어감', { order_tab: tab, name: valOf((await big()).find(l => l.startsWith('[' + idOfLine(nameL) + ']'))) })
const valById = async id => valOf((await big()).find(l => l.startsWith('[' + id + ']')))
if (detail) {
  await page.type(idOfLine(detL), detail, false)
  for (let i = 0; i < 2 && sq(await valById(idOfLine(detL))) !== sq(detail); i++) { await sleep(400); await page.type(idOfLine(detL), detail, false) }
}
const f = await big()
const got = id => valOf(f.find(l => l.startsWith('[' + id + ']')))
const nm = got(idOfLine(nameL)), dt = got(idOfLine(detL))
if (detail && sq(dt) !== sq(detail)) return fail('상세주소가 폼에 안 들어감', { order_tab: tab, name: nm })
return {
  ok: true,
  name: nm,
  address: road,
  address_detail: dt,
  zip,
  phone_field_id: idOfLine(phoneL),
  // 확정 스크립트가 같은 칸을 번호로 되읽는다(10-22)
  name_field_id: idOfLine(nameL),
  zip_field_id: idOfLine(zipL),
  road_field_id: idOfLine(roadL),
  detail_field_id: idOfLine(detL),
  phone_formats: ['digits'],
  order_tab: tab,
  note: got(idOfLine(phoneL)) ? 'phone field not empty' : null
}
