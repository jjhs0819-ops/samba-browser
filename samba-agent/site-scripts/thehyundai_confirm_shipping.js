// 더현대Hi 배송지 확정 — set_shipping 이 채우고 하네스가 전화까지 넣은 폼을 '배송지 저장'으로 저장하고, 목록에서 그 항목을
// '선택'해 주문서에 반영한 뒤 주문서 '배송지 정보'를 되읽는다. 2026-10-28.
// args: name, address, address_detail, profile, tab, name_id, phone_id, road_id, detail_id · 반환 {ok,name,address,zip,order_tab,note}
const OF = /thehyundai\.com\/shop\/order(?:[?#]|$)/
const tree = async () => String((await page.get({})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
// 번호 뒤가 '번길'·'나길'이면 건물번호가 아니다 — '…로145번길'·'선유로9나길'을 '…로'+번호로 읽어 건물번호 옮기기를 건너뛰었다(실기 10-31, GS 11-16)
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
// 더현대가 11-13부터 목록·주문서의 받는 분(장*훈)·건물번호·상세(*******)를 가린다 — 가린 글자는 아무 글자로 보고, 주소는 가린 앞 도로명만 대조
// 가린 이름은 띄어쓰기도 한 글자로 센다('OO학교 홍길동 선생님' → 'O***********님', 12-21) — 띄어쓰기 둔 채·뺀 채 둘 다 대조
const mEq = (s, w) => { if (norm(s) === norm(w)) return true; s = String(s || '').replace(/\s+/g, ' ').trim(); w = String(w || '').replace(/\s+/g, ' ').trim(); return s.includes('*') && [w, w.replace(/ /g, '')].some(x => x.length === s.length && [...s].every((c, i) => c === '*' || c === x[i])) }
const stOf = s => (String(s || '').split('*')[0].match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*$/) || [])[1] || ''
const masked = s => /\*{3,}/.test(String(s || ''))
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').replace(/[()[\]{}<>]+/g, ' ').replace(/\*/g, 'o').replace(/\s+/g, ' ').trim(), addr0 = String(args.address || '').replace(/\s*\(?\s*상세\s*주소\s*없음\s*\)?\s*$/, '').trim(), det0 = String(args.address_detail || '').trim().replace(/^\(?\s*상세\s*주소\s*없음\s*\)?$/, '')
// 주소에 건물번호가 없고 상세가 번호로 시작하면('…도척로' + '404-6, 101동…') 번호를 주소로 옮긴다(실기 10-29 356764)
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
let addr = n0 ? `${addr0} ${n0[1]}` : addr0, det = n0 ? (det0.slice(n0[0].length).trim() || n0[1]) : det0 // 상세가 번호뿐이면 비워지면 저장이 안 돼 폼이 안 닫힌다(실기 11-11 6F4378 '연정길'+'5-5') — 번호를 상세에도 둔다
const sp = !det && addr.match(/^(.*?(?:로|길)\s*\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)[\s,]+([^(\s].*)$/)
if (sp) { addr = sp[1]; det = sp[2] }
// 상세가 없으면('…길 36 (상세주소 없음)') 더현대가 저장을 말없이 거부한다(실기 12-18 K44362) — 건물번호를 상세에 둔다
if (!det) det = (key(addr).match(/\d+(?:-\d+)?$/) || [''])[0]
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
const wSt = (addr.match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*\d/) || [])[1] || ''
const adOk = t => key(t) === key(addr) || (masked(t) && !!wSt && stOf(t) === wSt)
await tabs.switch(tab)
let tr = await tree()
// 폼 되읽기 — 넣은 칸이 그대로인지(번호로)
const byId = id => linesOf(tr).find(l => l.startsWith(`[${id}] `)) || ''
if (args.name_id && norm(valOf(byId(args.name_id))) !== norm(name)) return fail('폼 이름이 넣은 값과 다르다', { order_tab: tab })
if (args.phone_id && valOf(byId(args.phone_id)).replace(/\D/g, '').length < 10) return fail('폼 전화가 비었다', { order_tab: tab })
if (args.road_id && key(valOf(byId(args.road_id))) !== key(addr)) return fail('폼 주소가 넣은 값과 다르다', { order_tab: tab })
// 주소록이 쌓이면 요소 목록(150개 상한)에서 폼 맨 끝 '배송지 저장'이 잘린다(실기 10-30 3B2507: 0개) — 없으면 찾기로 찾는다
let save = linesOf(tr).filter(l => /\] button "배송지 저장"$/.test(l))
if (!save.length) save = linesOf(String(await page.find('배송지 저장'))).filter(l => /\] button "배송지 저장"/.test(l))
if (save.length !== 1) return fail(`배송지 저장 버튼 ${save.length}개`, { order_tab: tab })
await page.click(idOf(save[0]))
// 저장 뒤 목록으로 돌아온다(안내창이 뜨면 문구를 남기고 닫는다)
let notes = []
for (let i = 0; i < 12; i++) {
  await sleep(500); tr = await tree()
  const ov = tr.match(/^OVERLAY: "([^"]*)" .*close ids: \[(\d+)/m)
  if (linesOf(tr).some(l => /textbox .*name=receiver/.test(l))) {
    const ok = linesOf(tr).filter(l => /\] button "확인"$/.test(l)).pop()
    if (ok && i > 2) { notes.push(textOf(tr).slice(-60)); await page.click(idOf(ok)); await sleep(400) }
    continue
  }
  if (/배송지 추가/.test(textOf(tr))) break
  if (ov && !/배송지 목록/.test(ov[1])) { notes.push(ov[1].slice(0, 40)); try { await page.click(parseInt(ov[2])) } catch (e) {} }
}
if (linesOf(tr).some(l => /textbox .*name=receiver/.test(l))) return fail('배송지 저장 뒤 폼이 안 닫힘' + (notes.length ? `(안내: ${notes.join(' / ')})` : ''), { order_tab: tab })
// 목록에서 그 항목 '선택' — 줄 모양 '배송지명 / 받는 분 …[우편번호] 주소'. 저장 직후 목록이 다시 그려지는 중에 읽으면
// 엉뚱한 줄을 누른다(실기 10-29: 고객 대신 사무실 줄이 선택됨) — 고른 뒤 주문서를 되읽어 다르면 목록을 다시 열어 고른다
const zip = String(args.postal_code || args.zip_hint || '').replace(/\D/g, '')
const secOf = ot => (ot.split('배송지 정보')[1] || '').split('배송정보 변경')[0].trim()
// 이름에 띄어쓰기가 있으면 첫 낱말만 비교해 늘 '다름'이었다(실기 11-02 489982) — 앞부분 일치로 본다
const same = sec => (norm(sec).startsWith(norm(name)) || mEq(sec.split(/ 기본| 0\d\d-/)[0], name)) && (zip ? sec.includes(`(${zip})`) : adOk(sec.replace(/^.*?\(\d{5}\)\s*/, '')))
let sec = ''
for (let k = 0; k < 3; k++) {
  if (k) {
    const chg = linesOf(await tree()).filter(l => /\] button "배송정보 변경"$/.test(l)).pop()
    if (!chg) break
    await page.click(idOf(chg))
    for (let i = 0; i < 10 && !/배송지 추가/.test(textOf(tr = await tree())); i++) await sleep(500)
  }
  await sleep(800)
  // 사이트가 느리면 방금 저장한 줄이 늦게 보인다 — 한 번 읽고 바로 포기하지 않고 최대 5초 다시 읽는다(실기 11-06 5BC579)
  let blocks = [], picks = [], hit = -1
  for (let w = 0; w < 8 && hit < 0; w++) {
    if (w) await sleep(700)
    tr = await tree()
    const t = textOf(tr)
    // 저장이 거부되면 폼 글이 목록 뒤에 남아 줄로 세졌다(12-18 '줄 17/15') — 폼 글 앞까지만
    blocks = t.slice(t.indexOf('배송지 추가') + 6).split(/ 배송지 (?:수정|등록) 배송지 이름/)[0].split(/ 선택(?= |$)/).map(s => s.trim()).filter(Boolean)
    picks = linesOf(tr).filter(l => /\] button "선택"$/.test(l))
    if (blocks.length >= picks.length) blocks.slice(0, picks.length).forEach((b, i) => {
      if (hit >= 0) return
      const who = (/ \/ /.test(b) ? b.split(' / ')[1] : b).split(/ 기본| 수정/)[0]
      const tail = b.replace(/ 배송요청사항:.*$/, '')
      if (mEq(who, name) && (zip ? tail.includes(`[${zip}]`) : adOk(tail.replace(/^.*?\]\s*/, ''))) && (!det || masked(tail) || norm(tail).includes(norm(det)) || norm(tail).includes(norm(det.replace(/\s*\([^)]*\)\s*$/, ''))))) hit = i
    })
  }
  if (hit < 0) return fail(`${/받는사람 필수입력/.test(textOf(tr)) ? '저장 거부(폼 남음) — ' : ''}저장 뒤 목록에 없음(줄 ${blocks.length}/${picks.length})`, { order_tab: tab })
  await page.click(idOf(picks[hit])); await sleep(1500)
  const m = (await tree()).match(/^OVERLAY: "배송지 목록[^"]*" .*close ids: \[(\d+)/m)
  if (m) { try { await page.click(parseInt(m[1])) } catch (e) {} await sleep(500) }
  sec = secOf(textOf(await tree()))
  if (same(sec)) break
  notes.push(`선택 ${k + 1}회째 주문서 다름`)
}
const sh = sec.replace(/^.*?\(\d{5}\)\s*/, '')
return { ok: true, name: same(sec) ? name : sec.split(/ |기본/)[0], address: same(sec) && masked(sh) ? addr : sh, zip: (sec.match(/\((\d{5})\)/) || [])[1] || null, order_tab: tab, note: notes.join(' / ') || null }
