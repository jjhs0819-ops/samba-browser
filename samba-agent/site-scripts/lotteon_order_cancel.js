// 롯데온 주문취소. 저장 한도 8,000자 — 실측 흐름은 tests/test_lotteon_order_cancel_flow.py 머리말. 선물 주문은 대상 아님
// mode=check 는 절대 누르지 않는다. mode=cancel 은 조건이 다 맞을 때만 1번 누른다
// RULES·CONFIRM·VERIFIED·DED 는 ops/cancel_screen.py 와 같은 값(드리프트 테스트가 비교)
// 마지막 confirm 은 앱이 그 문구만 자동 '예'(dialogs.ts PREAPPROVED_CONFIRMS)
const RULES = {"segment": ["주문 상세 \\d{4}\\.\\d{2}\\.\\d{2}", "배송정보"], "items": "수량 \\d+", "buttons": ["취소하기"], "shipped": ["배송진행중", "배송중", "배송완료", "구매확정", "반품하기", "교환하기", "출고"], "already_cancelled": ["취소완료"], "cancel_pending": ["취소요청", "취소접수", "취소신청"], "cancellable": ["결제완료", "상품준비중"]}
const CONFIRM = ["취소요청"]
const VERIFIED = true
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const no = nz(args.source_order_no || args.orderNo).replace(/[^0-9A-Za-z]/g, '')
const mode = args.mode === 'cancel' ? 'cancel' : 'check'
const reason = nz(args.reason_text || '단순 변심')
const R = { source_order_no: no || null, login: true, found: false, items: 0, state: 'unknown', buttons: 0, clicked: false, after_state: '', note: null }
if (!no) return { ...R, note: 'no order number' }
const pf = args.profile ? { profile: args.profile } : {}
const opened = []
const open = async url => { const id = (String(await tabs.open({ ...pf, url })).match(/tab (\S+)/) || [])[1]; if (id) { opened.push(id); await tabs.switch(id) } }
const done = async r => { for (const id of opened) { try { await tabs.close(id) } catch (e) {} } return r }
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const mask = s => s.replace(/01\d[-.\s]?\d{3,4}[-.\s]?\d{4}|\d{2,4}-\d{3,4}-\d{4}/g, '[가림]').slice(0, 300)
const tree = async () => String((await page.get({})).tree || '')
const elems = t => t.split('PAGE TEXT')[0].split('\n').map(l => l.match(/^\[(\d+)\] (\S+)(?: "([^"]*)")?/)).filter(Boolean).map(m => ({ id: +m[1], role: m[2], t: (m[3] || '').trim(), key: m[0] }))
const body = t => nz((t.split('PAGE TEXT')[1] || '').replace(/^:/, ''))
// 정확한 글자의 button·link, 없을 때만 clickable — cancel_screen.count_buttons 와 같다
const exact = (es, labels) => { const c = es.filter(e => labels.includes(e.t)); const s = c.filter(e => /^(button|link)$/.test(e.role)); return s.length ? s : c.filter(e => e.role === 'clickable') }
const classify = (t, url) => {
  const b = body(t)
  const out = { login: !(/\/login/i.test(url) || /아이디 저장|로그인하시면/.test(b)), found: new RegExp('(?<![0-9A-Za-z])' + esc(no) + '(?![0-9A-Za-z])').test(b), items: 0, state: 'unknown', buttons: 0, seg: '', segOk: false }
  if (!b) return out
  let seg = b
  if (RULES.segment[0]) { const m = seg.match(new RegExp(RULES.segment[0])); if (m) { seg = seg.slice(m.index); out.segOk = true } }
  if (RULES.segment[1]) { const m = seg.match(new RegExp(RULES.segment[1])); if (m) seg = seg.slice(0, m.index) }
  const im = [...seg.matchAll(new RegExp(RULES.items, 'g'))]
  out.items = /\((?!\?)/.test(RULES.items) ? (im[0] ? parseInt(im[0][1], 10) || 0 : 0) : im.length
  for (const st of ['shipped', 'already_cancelled', 'cancel_pending', 'cancellable']) if (RULES[st].some(w => seg.includes(w))) { out.state = st; break }
  out.buttons = exact(elems(t), RULES.buttons).length
  out.seg = seg
  return out
}
// 상품 구간을 못 찾으면 본문 대신 요약만(고객 이름이 로그에 안 가게)
const summary = c => '상태 ' + c.state + ' · 상품행 ' + c.items + ' · 버튼 ' + c.buttons
const noteOf = c => c.segOk ? mask(c.seg) : summary(c)
// page.get({}) 는 150개까지만 나열 — 버튼은 글자 검색으로 센다
const labeled = async labels => { const seen = new Map(); for (const q of new Set(labels)) for (const e of elems(String((await page.get({ query: q })).tree || ''))) seen.set(e.id, e); return [...seen.values()] }
// 공제·수수료 글자가 클릭 전보다 늘었는가
const DED = ["공제", "취소 수수료", "위약금", "차감"]
const dedCounts = s => DED.map(p => s.split(p).length - 1)
const dedUp = (b0, b1) => { const a = dedCounts(b0), z = dedCounts(b1); return z.some((n, i) => n > a[i]) }
// 실패 증거: 지금 화면의 주소·버튼·본문 앞부분
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' [' + elems(t1).filter(e => /^(button|radio|link)$/.test(e.role) && e.t).slice(0, 15).map(e => e.t.slice(0, 20)).join('/') + '] ' + mask(body(t1)).slice(0, 150) }
await open('https://www.lotteon.com/p/order/claim/orderDetail?odNo=' + no)
try { await page.waitFor(/결제정보|로그인/, 10000) } catch (e) {}
await sleep(800)
let t = await tree()
const c = classify(t, await page.url())
const firstBtns = exact(await labeled(RULES.buttons), RULES.buttons)
c.buttons = firstBtns.length
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: noteOf(c) })
if (mode !== 'cancel') return done(R)
if (!VERIFIED) return done({ ...R, note: '조건 미충족 — 미검증 사이트: ' + summary(c) })
if (!(c.login && c.found && c.items === 1 && c.state === 'cancellable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + noteOf(c) })
const body0 = body(t)
await page.click(firstBtns[0].id)
R.clicked = true
const steps = ['클릭']
let win = /orderCancellationAccept/.test(await page.url())
for (let i = 0; i < 12 && !win; i++) {
  await sleep(1000)
  let ls = await tabs.list(); if (!Array.isArray(ls)) { try { ls = JSON.parse(ls) } catch (e) { ls = [] } }
  const w = ls.find(x => /orderCancellationAccept/.test(x.url || ''))
  if (w) { opened.push(w.id); await tabs.switch(w.id); win = true }
}
const pick = async (labels, roles) => { const es = (await labeled(labels)).filter(e => labels.some(l => e.t === l || e.t.startsWith(l))); for (const r of roles) { const f = es.find(e => e.role === r); if (f) return f } return es[0] }
// 동의 칸이 켜졌는가 — 체크박스 클릭은 'ok' 여도 off 그대로였다(12-24), 글자(label) 클릭은 on
const AGREE = '주문취소, 결제 서비스 이용 동의'
const agreed = async () => {
  const ls = String((await page.get({ query: AGREE })).tree || '').split('\n').filter(l => /^\[\d+\] checkbox /.test(l) && l.includes('"' + AGREE + '"'))
  return ls.length === 1 && / value="on"/.test(ls[0])
}
// 이미 켜졌으면 누르지 않는다(다시 누르면 꺼진다)
const agree = async () => {
  if (await agreed()) return true
  for (const role of ['label', 'checkbox', 'clickable']) {
    const e = (await labeled([AGREE])).find(x => x.role === role && x.t === AGREE)
    if (!e) continue
    await page.click(e.id)
    for (let i = 0; i < 4; i++) { await sleep(500); if (await agreed()) return true }
  }
  return false
}
if (!win) steps.push('취소 창 못 찾음 · 화면 ' + await peek())
else {
  try { await page.waitFor(/사유선택|취소 접수/, 10000) } catch (e) {}
  await sleep(800)
  const b2 = body(await tree())
  if (!b2.includes(no) || !b2.includes('(1/1)')) steps.push('취소 창 주문·수량 확인 안 됨 · 화면 ' + await peek())
  else if (dedUp(body0, b2)) steps.push('공제 금액 표시 — 사람 확인')
  else {
    const s1 = await pick(['취소사유 선택'], ['combobox', 'textbox', 'button', 'clickable'])
    if (s1) { await page.click(s1.id); await sleep(800) }
    const o1 = await pick(['구매 의사 없어짐'], ['option', 'listitem', 'clickable', 'button'])
    if (o1) { await page.click(o1.id); steps.push('사유 구매 의사 없어짐'); await sleep(800) }
    const ag = await agree()
    steps.push(ag ? '동의 체크 확인' : '동의 체크 안 됨')
    const fin = exact(await labeled(CONFIRM), CONFIRM)
    if (o1 && ag && fin.length === 1 && body(await tree()).includes('사유선택 구매 의사 없어짐')) {
      // 확인창이 승인을 기다리면 클릭이 오류로 끝난다 — 이유를 남기고 상세를 다시 읽는다
      try { await page.click(fin[0].id); steps.push('확인 ' + fin[0].t) } catch (e) { steps.push('확인 ' + fin[0].t + ' 뒤 응답 없음(앱 확인 카드 대기 가능)') }
      await sleep(3500)
    }
    else steps.push('사유·동의·버튼 확인 안 됨 — 안 누름(버튼 ' + fin.length + ') · 화면 ' + await peek())
  }
}
// 4) 상세를 다시 읽어 after_state
for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
await open('https://www.lotteon.com/p/order/claim/orderDetail?odNo=' + no)
try { await page.waitFor(/결제정보|로그인/, 8000) } catch (e) {}
await sleep(800)
let c2 = classify(await tree(), await page.url())
for (let i = 0; i < 5 && c2.state === c.state; i++) { await sleep(1500); c2 = classify(await tree(), await page.url()) }
R.after_state = c2.state
R.note = steps.join(' > ') + ' | 후: ' + noteOf(c2)
return done(R)
