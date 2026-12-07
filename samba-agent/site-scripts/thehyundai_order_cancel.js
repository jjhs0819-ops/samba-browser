// 더현대Hi 주문취소 — 2026-10-28 실측(profile buy-1) 배송완료 2건 · 2026-12-07 사장님 시범으로 결제완료 1건 실제 취소.
// 상세 /mypage/order/detail?ordNo= '취소하기' → /mypage/claims/cancel/apply('전체선택' → 환불금액·'차감금액 0원'·'취소 위약금 0원' → '단순변심' → '취소 확인')
// → 화면 안 창 '이 내용으로 주문을 취소 하시겠어요?' '확인'(옆 '취소') → '주문 취소가 완료되었습니다' → 상세 '주문취소'. 발송된 주문은 선택 때 '취소 불가' 창(사장님 설명).
// mode=check 는 절대 누르지 않는다. mode=cancel 은 VERIFIED·login·found·items==1·state==cancellable·buttons==1 일 때만 1번 누른다.
// 판정 규칙(RULES·CONFIRM·VERIFIED)은 samba_agent/ops/cancel_screen.py 의 SITE_RULES·SITE_CONFIRM·SITE_VERIFIED 와 같은 값 — 드리프트 테스트가 비교한다.
const RULES = {"segment": ["주문상품", "배송지"], "items": "원\\s*\\d+개", "buttons": ["취소하기"], "shipped": ["배송완료", "배송중", "배송준비중", "구매확정", "반품", "교환"], "already_cancelled": ["취소완료", "주문취소"], "cancel_pending": ["취소접수", "취소요청", "취소신청"], "cancellable": ["결제완료", "주문완료", "주문접수", "상품준비중"]}
const CONFIRM = ["취소 확인"]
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
// 로그 증거: 상품 구간 시작 글자를 못 찾으면 본문 대신 요약만(고객 이름이 로그에 안 가게)
const summary = c => '상태 ' + c.state + ' · 상품행 ' + c.items + ' · 버튼 ' + c.buttons
const noteOf = c => summary(c)
// page.get({}) 는 보이는 것부터 150개만 나열한다(src/shared/snapshot.ts) — 버튼 수·확인 버튼은 글자 검색(page.get({query}), 문서 전체·원래 id)으로 센다
const labeled = async labels => { const seen = new Map(); for (const q of new Set(labels)) for (const e of elems(String((await page.get({ query: q })).tree || ''))) seen.set(e.id, e); return [...seen.values()] }
// 공제·수수료 글자가 클릭 전보다 늘었는가(전체 본문 기준) — cancel_screen.deduction_increased 와 같다
const DED = ["공제", "취소 수수료", "위약금", "차감"]
const dedCounts = s => DED.map(p => s.split(p).length - 1) // 정규식 아님 — 글자 그대로 센다(cancel_screen.deduction_counts 와 같다)
const dedUp = (b0, b1) => { const a = dedCounts(b0), z = dedCounts(b1); return z.some((n, i) => n > a[i]) }
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' [' + elems(t1).filter(e => /^(button|radio|link|checkbox)$/.test(e.role) && e.t).slice(0, 15).map(e => e.t.slice(0, 20)).join('/') + '] ' + mask(body(t1)).slice(0, 150) }
await open('https://hi.thehyundai.com/mypage/order/detail?ordNo=' + encodeURIComponent(no))
try { await page.waitFor(/결제정보|로그인/, 10000) } catch (e) {}
await sleep(800)
let t = await tree()
const c = classify(t, await page.url())
// 취소 버튼 수는 문서 전체 글자 검색으로(150개 밖의 같은 버튼도 센다)
const firstBtns = exact(await labeled(RULES.buttons), RULES.buttons)
c.buttons = firstBtns.length
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: noteOf(c) })
if (mode !== 'cancel') return done(R)
if (!VERIFIED) return done({ ...R, note: '조건 미충족 — 미검증 사이트: ' + summary(c) })
if (!(c.login && c.found && c.items === 1 && c.state === 'cancellable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + noteOf(c) })
const pick = async (l, roles) => { const es = (await labeled([l])).filter(e => e.t === l); for (const r of roles) { const f = es.find(e => e.role === r); if (f) return f } return es[0] }
const wait = async re => { for (let i = 0; i < 20; i++) { if (re.test(await page.url() + ' ' + body(await tree()))) return true; await sleep(500) } return false }
await page.click(firstBtns[0].id)
R.clicked = true
const steps = ['클릭']
if (!(await wait(/claims\/cancel\/apply/))) steps.push('취소 신청 화면 못 감 · 화면 ' + await peek())
else {
  await wait(/취소 사유를 알려주세요/); await sleep(800)
  const all = await pick('전체선택', ['checkbox', 'label', 'clickable'])
  if (!all || !body(await tree()).includes(no)) steps.push('주문번호·전체선택 확인 안 됨 · 화면 ' + await peek())
  else {
    await page.click(all.id); steps.push('전체선택'); await sleep(1500)
    const b2 = body(await tree())
    if (/취소 불가|취소가 불가|취소할 수 없/.test(b2)) steps.push('취소 불가 창 — 이미 발송 추정 · 화면 ' + await peek())
    else if (/총 예상 환불금액 0원/.test(b2) || !/차감금액 0원/.test(b2) || !/취소 위약금 0원/.test(b2)) steps.push('환불금액·차감 확인 안 됨 — 사람 확인')
    else {
      const r1 = await pick('단순변심', ['radio', 'label', 'clickable'])
      const fin = exact(await labeled(CONFIRM), CONFIRM)
      if (!r1 || fin.length !== 1) steps.push('사유·취소 확인 버튼 확인 안 됨 · 화면 ' + await peek())
      else {
        await page.click(r1.id); steps.push('사유 단순변심'); await sleep(500)
        await page.click(fin[0].id); steps.push('확인 취소 확인')
        if (!(await wait(/주문을 취소 하시겠어요/))) steps.push('확인창 안 뜸 · 화면 ' + await peek())
        else {
          const ok = exact(await labeled(['확인']), ['확인'])
          if (ok.length === 1) { await page.click(ok[0].id); steps.push('확인창'); await wait(/주문 취소가 완료되었습니다/) }
          else steps.push('확인창 버튼 ' + ok.length + '개 — 안 누름')
        }
      }
    }
  }
}
// 4) 상세를 다시 읽어 after_state
for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
await open('https://hi.thehyundai.com/mypage/order/detail?ordNo=' + encodeURIComponent(no))
try { await page.waitFor(/결제정보|로그인/, 8000) } catch (e) {}
await sleep(800)
let c2 = classify(await tree(), await page.url())
for (let i = 0; i < 5 && c2.state === c.state; i++) { await sleep(1500); c2 = classify(await tree(), await page.url()) }
R.after_state = c2.state
R.note = steps.join(' > ') + ' | 후: ' + noteOf(c2)
return done(R)
