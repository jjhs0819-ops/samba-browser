// 슈마커 주문취소 — 12-07 사장님 시범 실측(결제완료 1건 즉시 취소). 목록 '주문일 : … (C…)' 링크로 같은 화면 안 상세를 연다.
// 상세 '주문취소' → 안 창(취소사유 선택·환불예상금액·'주문취소') → 사유 '단순변심'(기본값) → 창 '주문취소' → confirm·alert
// → 주문은 목록에서 빠지고 취소/교환/반품 목록(OrderCRXList)에 '취소완료'. check 는 안 누른다.
// 창 버튼 글자가 첫 버튼과 같아 클릭 전 id 에 없던 것 1개만 누른다. 창에 '차감/할인'이 늘 있어 결제한 금액=환불예상금액으로 본다.
// RULES·CONFIRM·VERIFIED 는 cancel_screen.py 와 같은 값(드리프트 테스트).
const RULES = {"segment": ["주문 상세 내역", "단계입니다"], "items": "수량 : \\d+", "buttons": ["주문취소"], "shipped": ["출고완료", "배송중", "배송완료", "구매확정", "교환", "반품"], "already_cancelled": ["취소완료"], "cancel_pending": ["취소접수", "취소요청", "취소신청"], "cancellable": ["결제완료"]}
const CONFIRM = ["주문취소"]
const VERIFIED = true
const DED = ["공제", "취소 수수료", "위약금", "차감"]
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const no = nz(args.source_order_no || args.orderNo).replace(/[^0-9A-Za-z]/g, '')
const mode = args.mode === 'cancel' ? 'cancel' : 'check'
const R = { source_order_no: no || null, login: true, found: false, items: 0, state: 'unknown', buttons: 0, clicked: false, after_state: '', note: null }
if (!no) return { ...R, note: '주문번호 없음' }
const pf = args.profile ? { profile: args.profile } : {}
const opened = []
const open = async url => { const id = (String(await tabs.open({ ...pf, url })).match(/tab (\S+)/) || [])[1]; if (id) { opened.push(id); await tabs.switch(id) } }
const closeAll = async () => { for (const id of opened.splice(0)) try { await tabs.close(id) } catch (e) {} }
const done = async r => { await closeAll(); return r }
const mask = s => s.replace(/\d{2,4}[-.\s]?\d{3,4}[-.\s]?\d{4}/g, '[가림]')
const tree = async () => String((await page.get({})).tree || '')
const elems = t => t.split('PAGE TEXT')[0].split('\n').map(l => l.match(/^\[(\d+)\] (\S+)(?: "([^"]*)")?/)).filter(Boolean).map(m => ({ id: +m[1], role: m[2], t: nz(m[3]), key: m[0] }))
const body = t => nz((t.split('PAGE TEXT')[1] || '').replace(/^:/, ''))
const exact = (es, labels) => { const c = es.filter(e => labels.includes(e.t)); const s = c.filter(e => /^(button|link)$/.test(e.role)); return s.length ? s : c.filter(e => e.role === 'clickable') }
const tag = '(' + no + ')'
const stateOf = seg => { for (const st of ['shipped', 'already_cancelled', 'cancel_pending', 'cancellable']) if (RULES[st].some(w => seg.includes(w))) return st; return 'unknown' }
const classify = (t, url) => {
  const b = body(t)
  const out = { login: !/login/i.test(url), found: b.includes(tag), items: 0, state: 'unknown', buttons: 0 }
  let seg = b
  const m0 = seg.match(new RegExp(RULES.segment[0])); if (!m0) return out
  seg = seg.slice(m0.index)
  const m1 = seg.match(new RegExp(RULES.segment[1])); if (m1) seg = seg.slice(0, m1.index)
  out.found = seg.includes(tag)
  out.items = [...seg.matchAll(new RegExp(RULES.items, 'g'))].length
  out.state = stateOf(seg)
  out.buttons = exact(elems(t), RULES.buttons).length
  return out
}
const noteOf = c => '상태 ' + c.state + ' · 상품행 ' + c.items + ' · 버튼 ' + c.buttons
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' ' + mask(body(t1)).slice(-150) }
const until = async (fn, n) => { for (let i = 0; i < n; i++) { const v = await fn(); if (v) return v; await sleep(500) } return null }
// 기본 1개월, 없으면 6개월
const rowLink = async () => elems(await tree()).find(e => /^(link|clickable)$/.test(e.role) && e.t.includes(tag))
const findRow = async () => {
  await until(async () => /내역이 존재하지|주문일 :/.test(body(await tree())), 16)
  let l = await rowLink()
  if (!l) { const six = await page.idOf('6개월'); if (six >= 0) { await page.click(six); l = await until(rowLink, 12) } }
  return l
}
const crx = async () => {
  await closeAll(); await open('https://www.shoemarker.co.kr/ASP/Mypage/OrderCRXList.asp')
  const l = await findRow()
  if (!l) return null
  const b = body(await tree()), i = b.indexOf(tag), j = b.indexOf('상세내역', i)
  const seg = b.slice(i, j > i ? j : i + 300)
  return { state: stateOf(seg), items: [...seg.matchAll(new RegExp(RULES.items, 'g'))].length }
}
await open('https://www.shoemarker.co.kr/ASP/Mypage/OrderList.asp')
try { await page.waitFor(/주문내역|로그인/, 10000) } catch (e) {}
if (/login/i.test(await page.url())) return done({ ...R, login: false, note: '로그인 안 됨' })
const row = await findRow()
if (!row) {
  // 취소된 주문은 이 목록에서 빠진다
  const x = await crx()
  if (!x) return done({ ...R, note: '주문번호를 목록에서 못 찾음' })
  return done({ ...R, found: true, items: x.items, state: x.state, note: '취소/교환/반품 목록 ' + x.state })
}
await page.click(row.id)
const t = await until(async () => { const t0 = await tree(); return /주문 상세 내역/.test(body(t0)) && body(t0).includes(tag) && /단계입니다/.test(body(t0)) ? t0 : null }, 16)
if (!t) return done({ ...R, note: '상세가 안 열림 · 화면 ' + await peek() })
const c = classify(t, await page.url())
const firstBtns = exact(elems(t), RULES.buttons)
c.buttons = firstBtns.length
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: noteOf(c) })
if (mode !== 'cancel') return done(R)
if (!VERIFIED) return done({ ...R, note: '조건 미충족 — 미검증 사이트: ' + noteOf(c) })
if (!(c.login && c.found && c.items === 1 && c.state === 'cancellable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + noteOf(c) })
const pre = new Set(elems(t).map(e => e.id))
const isNew = e => !pre.has(e.id)
await page.click(firstBtns[0].id)
R.clicked = true
const steps = ['클릭']
const t2 = await until(async () => { const x = await tree(); return /취소사유 선택/.test(body(x)) && /환불예상금액/.test(body(x)) ? x : null }, 16)
if (!t2) steps.push('취소 창 안 뜸 · 화면 ' + await peek())
else {
  const b2 = body(t2), es = elems(t2)
  const paid = (b2.match(/결제한 금액 ([0-9,]+)원/) || [])[1], ref = (b2.match(/환불예상금액 ([0-9,]+)원/) || [])[1]
  const sel = es.filter(e => e.role === 'combobox' && isNew(e))
  const fin = exact(es.filter(isNew), CONFIRM)
  if (!b2.includes('주문번호 : ' + no)) steps.push('창 주문번호 다름 — 안 누름')
  else if (!paid || paid !== ref || /^0$/.test(ref)) steps.push('결제·환불 금액 다름(' + paid + '/' + ref + ') — 사람 확인')
  else if (sel.length !== 1) steps.push('사유 칸 ' + sel.length + '개 — 안 누름')
  else if (fin.length !== 1) steps.push('창 주문취소 버튼 ' + fin.length + '개 — 안 누름')
  else {
    let ok = false
    try { await page.select(sel[0].id, '단순변심'); ok = true } catch (e) {}
    if (!ok) steps.push('사유 단순변심 못 고름')
    else {
      steps.push('사유 단순변심'); await sleep(500)
      await page.click(fin[0].id); steps.push('확인 주문취소')
      if (!(await until(async () => !body(await tree()).includes(tag), 20))) steps.push('목록에서 안 빠짐 · 화면 ' + await peek())
    }
  }
}
let x = null
for (let i = 0; i < 4 && !(x && x.state !== 'unknown'); i++) { if (i) await sleep(1500); x = await crx() }
R.after_state = x ? x.state : c.state
R.note = steps.join(' > ') + ' | 후: ' + (x ? '취소/교환/반품 목록 ' + x.state : '취소/교환/반품 목록에 없음')
return done(R)
