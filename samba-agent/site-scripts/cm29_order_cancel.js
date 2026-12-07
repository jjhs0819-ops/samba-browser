// 29CM 주문취소 — 2026-12-07 사장님 시범으로 결제완료 1건 실제 취소(무신사머니 결제, 즉시 취소완료).
// 주문번호 ORD…는 상세 주소(detail/<상세번호>)와 달라 목록에서 같은 날 주문 상세를 차례로 열어 대조한다(cm29_order_detail 과 같은 방식).
// 상세 '취소접수' → my-order/cancel/<상세번호>(상품 체크 → '선택완료') → 사유 단계(첫 사유 '상품이 마음에 들지 않아요.'가 기본, 사장님도 안 누름) '저장'
// → 확인 단계 '결제 금액 = 환불예정금액' 확인 → '취소 접수 하기' → '주문 취소가 완료 되었습니다' → 상세 '취소완료'.
// mode=check 는 절대 누르지 않는다. mode=cancel 은 VERIFIED·login·found·items==1·state==cancellable·buttons==1 일 때만 1번 누른다.
// RULES·CONFIRM·VERIFIED 는 cancel_screen.py 의 SITE_RULES·SITE_CONFIRM·SITE_VERIFIED 와 같은 값(드리프트 테스트). 확인 단계는 환불 안내문에 '차감' 글자가 늘 있어 공제 글자 대신 금액이 같은지로 본다.
const RULES = {"segment": ["주문 상품 \\d+개", "판매 가격은"], "items": "수량 \\d+개", "buttons": ["취소접수"], "shipped": ["배송시작", "배송중", "배송완료", "구매확정", "반품접수", "교환접수"], "already_cancelled": ["취소완료"], "cancel_pending": ["취소요청", "취소신청", "취소처리중"], "cancellable": ["결제완료"]}
const CONFIRM = ["취소 접수 하기"]
const VERIFIED = true
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const no = nz(args.source_order_no || args.orderNo).replace(/[^0-9A-Za-z-]/g, '') // ORD20261207-… 의 '-' 는 남긴다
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
const labeled = async labels => { const seen = new Map(); for (const q of new Set(labels)) for (const e of elems(String((await page.get({ query: q })).tree || ''))) seen.set(e.id, e); return [...seen.values()] }
const DED = ["공제", "취소 수수료", "위약금", "차감"]
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' [' + elems(t1).filter(e => /^(button|radio|link|checkbox)$/.test(e.role) && e.t).slice(0, 15).map(e => e.t.slice(0, 20)).join('/') + '] ' + mask(body(t1)).slice(0, 150) }
const D = 'https://www.29cm.co.kr/order/my-order/detail/'
let did = null
const detail = async () => { await open(D + did); try { await page.waitFor(/결제금액|로그인/, 10000) } catch (e) {}; await sleep(800) }
await open('https://www.29cm.co.kr/order/my-order/list')
try { await page.waitFor(/주문상세|로그인/, 10000) } catch (e) {}
await sleep(800)
const lt = await tree()
if (!/\] button "로그아웃"/.test(lt)) return done({ ...R, login: false, note: '로그인 안 됨' })
// i 번째 '주문상세' 링크 ↔ 목록 글자의 i 번째 '<날짜> 주문상세'
const ids = [...lt.matchAll(/\] link "주문상세" href=\S*\/detail\/(\d+)/g)].map(m => m[1])
const dates = [...body(lt).matchAll(/(\d{4})\. (\d{1,2})\. (\d{1,2}) 주문상세/g)].map(m => m[1] + m[2].padStart(2, '0') + m[3].padStart(2, '0'))
const day = (no.match(/(\d{8})/) || [])[1]
const cand = ids.filter((id, i) => !day || dates.length !== ids.length || dates[i] === day).slice(0, 10)
let t = ''
for (const id of cand) {
  did = id; await detail(); t = await tree()
  if ((body(t).match(/주문번호 (\S+)/) || [])[1] === no) break
  t = ''
}
if (!t) return done({ ...R, note: '주문번호를 목록(' + cand.length + '건)에서 못 찾음' })
const c = classify(t, await page.url())
const firstBtns = exact(await labeled(RULES.buttons), RULES.buttons)
c.buttons = firstBtns.length
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: noteOf(c) })
if (mode !== 'cancel') return done(R)
if (!VERIFIED) return done({ ...R, note: '조건 미충족 — 미검증 사이트: ' + summary(c) })
if (!(c.login && c.found && c.items === 1 && c.state === 'cancellable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + noteOf(c) })
const wait = async re => { for (let i = 0; i < 20; i++) { if (re.test(await page.url() + ' ' + body(await tree()))) return true; await sleep(500) } return false }
const one = async l => { const b = exact(await labeled([l]), [l]); return b.length === 1 ? b[0] : null }
await page.click(firstBtns[0].id)
R.clicked = true
const steps = ['클릭']
if (!(await wait(/my-order\/cancel\/\d+/)) || !(await wait(/취소 상품 선택/))) steps.push('취소 화면 못 감 · 화면 ' + await peek())
else {
  await sleep(800)
  const boxes = elems(await tree()).filter(e => e.role === 'checkbox')
  const sel = await one('선택완료')
  if (boxes.length !== 1 || !sel) steps.push('상품 체크칸 ' + boxes.length + '개·선택완료 확인 안 됨 · 화면 ' + await peek())
  else {
    await page.click(boxes[0].id); await sleep(500); await page.click(sel.id); steps.push('상품 선택')
    const save = (await wait(/취소 사유 작성/)) && /상품이 마음에 들지 않아요/.test(body(await tree())) ? await one('저장') : null
    if (!save) steps.push('사유 단계 확인 안 됨 · 화면 ' + await peek())
    else {
      await page.click(save.id); steps.push('사유 저장')
      await wait(/환불예정금액/); await sleep(800)
      const b3 = body(await tree())
      const paid = (b3.match(/결제 금액 ([0-9,]+)원/) || [])[1], ref = (b3.match(/환불예정금액 ([0-9,]+)원/) || [])[1]
      const fin = exact(await labeled(CONFIRM), CONFIRM)
      if (!paid || paid !== ref || /^0$/.test(ref)) steps.push('결제·환불 금액 다름 — 사람 확인')
      else if (fin.length !== 1) steps.push('취소 접수 하기 버튼 ' + fin.length + '개 — 안 누름')
      else {
        await page.click(fin[0].id); steps.push('확인 취소 접수 하기')
        if (!(await wait(/주문 취소가 완료/))) steps.push('완료 화면 안 뜸 · 화면 ' + await peek())
      }
    }
  }
}
// 상세를 다시 읽어 after_state
for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
await detail()
let c2 = classify(await tree(), await page.url())
for (let i = 0; i < 5 && c2.state === c.state; i++) { await sleep(1500); c2 = classify(await tree(), await page.url()) }
R.after_state = c2.state
R.note = steps.join(' > ') + ' | 후: ' + noteOf(c2)
return done(R)
