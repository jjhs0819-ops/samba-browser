// ABC마트 주문취소 — 2026-12-07 사장님 시범으로 결제완료 1건 실제 취소.
// 상세 '주문 취소'(옆 '주문 전체 취소') → create-cancel-claim-form('환불 예상 금액') → '선택' → '변심' → 아래 칸에 '단순변심'
// → '주문취소'(옆 '취소') → confirm·alert(앱이 자동 '예') → cancel-claim-detail '취소완료'.
// 결제완료·상품준비중이면 버튼 유무와 상관없이 need_inquiry=true — 실행기가 abc_cancel_inquiry 로 1:1 문의를 남긴다(사장님 12-07·12-21).
// mode=check 는 절대 누르지 않는다. mode=cancel 은 VERIFIED·login·found·items==1·state==cancellable·buttons==1 일 때만 1번 누른다.
// RULES·CONFIRM·VERIFIED 는 cancel_screen.py 의 SITE_RULES·SITE_CONFIRM·SITE_VERIFIED 와 같은 값(드리프트 테스트).
const RULES = {"segment": ["주문/배송 상세", "주문자 정보"], "items": "(?:입금대기|결제완료|상품준비중|배송준비중|배송중|배송완료|수령완료|취소완료|취소접수)", "buttons": ["주문 취소"], "shipped": ["상품준비중", "배송준비중", "배송중", "배송완료", "수령완료", "픽업준비완료", "구매확정", "교환접수", "반품접수", "반품완료"], "already_cancelled": ["취소완료"], "cancel_pending": ["취소접수", "취소요청"], "cancellable": ["결제완료"]}
const CONFIRM = ["주문취소"]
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
// 정확한 글자의 button·link, 그게 없을 때만 clickable(앱이 한 버튼을 button+clickable 로 두 번 보여 준다) — cancel_screen.count_buttons 와 같다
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
const summary = c => '상태 ' + c.state + ' · 상품행 ' + c.items + ' · 버튼 ' + c.buttons
const noteOf = c => summary(c)
// page.get({}) 는 보이는 것부터 150개만 나열한다(src/shared/snapshot.ts) — 버튼 수·확인 버튼은 글자 검색(page.get({query}), 문서 전체·원래 id)으로 센다
const labeled = async labels => { const seen = new Map(); for (const q of new Set(labels)) for (const e of elems(String((await page.get({ query: q })).tree || ''))) seen.set(e.id, e); return [...seen.values()] }
// 공제·수수료 글자가 클릭 전보다 늘었는가(전체 본문 기준) — cancel_screen.deduction_increased 와 같다
const DED = ["공제", "취소 수수료", "위약금", "차감"]
const dedCounts = s => DED.map(p => s.split(p).length - 1) // 정규식 아님 — 글자 그대로 센다(cancel_screen.deduction_counts 와 같다)
const dedUp = (b0, b1) => { const a = dedCounts(b0), z = dedCounts(b1); return z.some((n, i) => n > a[i]) }
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' [' + elems(t1).filter(e => /^(button|radio|link|checkbox)$/.test(e.role) && e.t).slice(0, 15).map(e => e.t.slice(0, 20)).join('/') + '] ' + mask(body(t1)).slice(0, 150) }
const detail = async () => { await open('https://abcmart.a-rt.com/mypage/order/read-order-detail?orderNo=' + no); try { await page.waitFor(/결제 정보|주문내역이 없|로그인/, 10000) } catch (e) {}; await sleep(800) }
await detail()
let t = await tree()
const c = classify(t, await page.url())
const firstBtns = exact(await labeled(RULES.buttons), RULES.buttons)
c.buttons = firstBtns.length
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: noteOf(c) })
// 사장님 12-21: ABC 취소는 버튼이 있어도 모두 1:1 문의로(12-20 버튼 취소가 사유 선택에서 두 번 막힘)
R.need_inquiry = c.login && c.found && c.items === 1 && (c.state === 'cancellable' || (/상품준비중|배송준비중/.test(c.seg) && !/배송중|배송완료|수령완료|픽업준비완료|구매확정|교환|반품/.test(c.seg)))
if (mode !== 'cancel' || R.need_inquiry) return done(R)
if (!VERIFIED) return done({ ...R, note: '조건 미충족 — 미검증 사이트: ' + summary(c) })
if (!(c.login && c.found && c.items === 1 && c.state === 'cancellable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + noteOf(c) })
const one = async (l, roles) => { const es = (await labeled([l])).filter(e => e.t === l); for (const r of roles) { const f = es.filter(e => e.role === r); if (f.length) return f.length === 1 ? f[0] : null } return null }
const wait = async re => { for (let i = 0; i < 20; i++) { if (re.test(await page.url() + ' ' + body(await tree()))) return true; await sleep(500) } return false }
const body0 = body(t)
await page.click(firstBtns[0].id)
R.clicked = true
const steps = ['클릭']
if (!(await wait(/create-cancel-claim-form/))) steps.push('취소 신청 화면 못 감 · 화면 ' + await peek())
else {
  await wait(/취소사유/); await sleep(800)
  const b2 = body(await tree())
  if (!b2.includes(no) || !/환불 예상 금액 [1-9][0-9,]*원/.test(b2) || !/배송비 0원/.test(b2)) steps.push('주문번호·환불금액 확인 안 됨 — 사람 확인 · 화면 ' + await peek())
  else if (dedUp(body0, b2)) steps.push('공제 금액 표시 — 사람 확인')
  else {
    const sel = await one('선택', ['combobox', 'button', 'link', 'clickable'])
    if (!sel) steps.push('사유 칸 확인 안 됨 · 화면 ' + await peek())
    else {
      await page.click(sel.id); await sleep(800)
      const opt = await one('변심', ['option', 'button', 'link', 'clickable', 'listitem'])
      if (opt) { await page.click(opt.id); await sleep(800) }
      // 사유 아래 입력칸(최대 100자)에 '단순변심'(사장님 12-07)
      const box = elems(await tree()).find(e => e.role === 'textbox' && e.key.includes('100자'))
      if (box) { await page.type(box.id, '단순변심', false); await sleep(400) }
      const fin = exact(await labeled(CONFIRM), CONFIRM)
      if (!opt || !box || !/취소사유 변심/.test(body(await tree()))) steps.push('사유 변심·입력칸 확인 안 됨 · 화면 ' + await peek())
      else if (fin.length !== 1) steps.push('주문취소 버튼 ' + fin.length + '개 — 안 누름')
      else {
        steps.push('사유 변심 단순변심')
        await page.click(fin[0].id); steps.push('확인 주문취소')
        if (!(await wait(/cancel-claim-detail|정상적으로 취소/))) steps.push('완료 화면 안 뜸 · 화면 ' + await peek())
      }
    }
  }
}
// 4) 상세를 다시 읽어 after_state
for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
await detail()
let c2 = classify(await tree(), await page.url())
for (let i = 0; i < 5 && c2.state === c.state; i++) { await sleep(1500); c2 = classify(await tree(), await page.url()) }
R.after_state = c2.state
R.note = steps.join(' > ') + ' | 후: ' + noteOf(c2)
return done(R)
