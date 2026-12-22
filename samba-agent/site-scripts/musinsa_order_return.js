// 무신사 반품 신청(2026-12-17 실측, 읽기만): 배송 완료 상세 '반품 요청' → /order/claim/return/<주문>/<상품> → 상품 1개면 체크됨 · 사유 '단순 변심 (상품이 필요 없어짐)' · 반품 방법 '수거 요청' → '반품 요청하기 (1개 / 6,000원 차감)'.
// 구매 확정된 주문은 반품 버튼이 없다(confirmed). 인자 {source_order_no, profile, mode:'check'|'return'} · 반환 {source_order_no, login, found, items, state, buttons, clicked, after_state, fee, note}
// mode=check 는 누르지 않는다. return 은 login·found·items==1·state==returnable·버튼 1개일 때만. 판정 정본은 samba_agent/ops/source_return.py
const RULES = { segment: ['주문 상품 \\d+개', '결제 정보'], items: '주문 상품 (\\d+)개', already: ['반품 요청', '반품 접수', '반품 처리 중', '반품 완료', '반품 철회', '수거 요청', '수거 중', '교환 요청', '교환 처리 중', '교환 완료', '환불 완료', '취소 완료'], confirmed: ['구매 확정'], notyet: ['결제 완료', '상품 준비 중', '배송 준비 중', '배송중', '배송 중'], ready: ['배송 완료'] }
const BTN = '반품 요청'
const REASON = '단순 변심 (상품이 필요 없어짐)'
const METHOD = /^수거\s*요청/
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const no = nz(args.source_order_no).replace(/[^0-9A-Za-z]/g, '')
const mode = args.mode === 'return' ? 'return' : 'check'
const R = { source_order_no: no || null, login: true, found: false, items: 0, state: 'unknown', buttons: 0, clicked: false, after_state: '', fee: '', note: null }
if (!no) return { ...R, note: 'no order number' }
const pf = args.profile ? { profile: args.profile } : {}
const opened = []
const open = async url => { const id = (String(await tabs.open({ ...pf, url })).match(/tab (\S+)/) || [])[1]; if (id) { opened.push(id); await tabs.switch(id) } }
const done = async r => { for (const id of opened) { try { await tabs.close(id) } catch (e) {} } return r }
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const tree = async () => String((await page.get({})).tree || '')
const elems = t => t.split('PAGE TEXT')[0].split('\n').map(l => l.match(/^\[(\d+)\] (\S+)(?: "([^"]*)")?/)).filter(Boolean).map(m => ({ id: +m[1], role: m[2], t: (m[3] || '').trim() }))
const body = t => nz((t.split('PAGE TEXT')[1] || '').replace(/^:/, ''))
const labeled = async q => elems(String((await page.get({ query: q })).tree || ''))
const exactBtn = (es, label) => { const c = es.filter(e => e.t === label); const s = c.filter(e => /^(button|link)$/.test(e.role)); return s.length ? s : c.filter(e => e.role === 'clickable') }
const btnLabels = t => elems(t).filter(e => /^(button|radio|checkbox)$/.test(e.role) && e.t).slice(0, 20).map(e => e.t.slice(0, 24)).join('/')
const classify = async (t, url) => {
  const b = body(t)
  const out = { login: !(/\/login/i.test(url) || /아이디 저장|로그인하시면/.test(b)), found: new RegExp('(?<![0-9A-Za-z])' + esc(no) + '(?![0-9A-Za-z])').test(b), items: 0, state: 'unknown', buttons: 0, seg: '' }
  if (!b) return out
  let seg = b
  const m0 = seg.match(new RegExp(RULES.segment[0])); if (m0) seg = seg.slice(m0.index)
  const m1 = seg.match(new RegExp(RULES.segment[1])); if (m1) seg = seg.slice(0, m1.index)
  out.seg = seg
  const im = seg.match(new RegExp(RULES.items)); out.items = im ? parseInt(im[1], 10) || 0 : 0
  out.buttons = exactBtn(await labeled(BTN), BTN).length
  // 버튼 글자('구매 확정 (후기…)'·'반품 요청')를 빼고 상태 글자만 본다
  const st = seg.replace(/구매 확정 \(후기[^)]*\)/g, ' ').replace(/(반품|교환) 요청(?= (교환 요청|배송 조회|반품 요청))/g, ' ').replace(/교환 요청 배송 조회/g, ' ')
  if (out.buttons > 0 && RULES.ready.some(w => st.includes(w))) out.state = 'returnable'
  else if (RULES.already.some(w => st.includes(w))) out.state = 'already'
  else if (RULES.confirmed.some(w => st.includes(w))) out.state = 'confirmed'
  else if (RULES.notyet.some(w => st.includes(w))) out.state = 'not_delivered'
  else if (RULES.ready.some(w => st.includes(w))) out.state = 'no_button'
  return out
}
const summary = c => '상태 ' + c.state + ' · 상품행 ' + c.items + ' · 반품버튼 ' + c.buttons
const here = new RegExp('주문번호 ' + no + '|로그인')
await open('https://www.musinsa.com/order/order-detail/' + no)
try { await page.waitFor(here, 10000) } catch (e) {}
await sleep(800)
let t = await tree()
const c = await classify(t, await page.url())
Object.assign(R, { login: c.login, found: c.found, items: c.items, state: c.state, buttons: c.buttons, note: summary(c) })
if (mode !== 'return') return done(R)
if (!(c.login && c.found && c.items === 1 && c.state === 'returnable' && c.buttons === 1)) return done({ ...R, note: '조건 미충족 — 누르지 않음: ' + summary(c) })
const steps = []
// 1) 상세의 '반품 요청' 1개
await page.click(exactBtn(await labeled(BTN), BTN)[0].id)
R.clicked = true
try { await page.waitFor(/반품 사유/, 15000) } catch (e) {}
await sleep(1200)
t = await tree()
const url = await page.url()
if (!url.includes('/order/claim/return/' + no)) return done({ ...R, clicked: false, note: '반품 화면 아님 — 멈춤 · ' + url.replace(/^https?:\/\/[^/]+/, '').split('?')[0] })
const pick = async label => { const e = elems(await tree()).filter(x => x.role === 'radio' && (label.test ? label.test(x.t) : x.t === label)); if (e.length !== 1) return false; await page.click(e[0].id); await sleep(700); return true }
const submitOf = es => es.filter(e => /^button$/.test(e.role) && /^반품 요청하기 \(/.test(e.t))
// 2) 상품 줄 체크박스(전체 선택 제외)는 1개여야 한다 · 선택 0개면 1번 체크
const boxes = elems(t).filter(e => e.role === 'checkbox' && !e.t)
if (boxes.length !== 1) return done({ ...R, clicked: false, note: '상품 체크칸 ' + boxes.length + '개 — 멈춤' })
let sb = submitOf(elems(t))
if (sb.length === 1 && /\(0개/.test(sb[0].t)) { await page.click(boxes[0].id); await sleep(700); steps.push('상품 체크') }
// 3) 사유·반품 방법
if (!(await pick(REASON))) return done({ ...R, clicked: false, note: '사유 라디오 못 찾음 · ' + btnLabels(await tree()) })
steps.push('단순 변심')
if (!(await pick(METHOD))) return done({ ...R, clicked: false, note: '수거 요청 라디오 못 찾음 · ' + btnLabels(await tree()) })
steps.push('수거 요청')
t = await tree()
const b = body(t)
// 돈을 더 내야 하는 화면이면 멈춘다(로봇은 결제하지 않는다)
if (/추가 결제|결제하기|결제 수단 선택/.test(b)) return done({ ...R, clicked: false, note: '추가 결제 표시 — 멈춤' })
if (!/반품 수거지/.test(b)) return done({ ...R, clicked: false, note: '수거지 칸 없음 — 멈춤 · ' + btnLabels(t) })
sb = submitOf(elems(t))
if (sb.length !== 1 || !/^반품 요청하기 \(1개/.test(sb[0].t)) return done({ ...R, clicked: false, note: '제출 버튼 ' + sb.map(e => e.t).join('/') + ' — 멈춤' })
R.fee = (sb[0].t.match(/([\d,]+)원 차감/) || [])[1] || ''
// 4) 제출 1번 · 확인창이 뜨면 새로 생긴 '확인'·'반품 요청하기' 1개만
const pre = new Set(elems(t).map(e => e.id))
await page.click(sb[0].id)
steps.push('제출 ' + sb[0].t)
await sleep(2000)
t = await tree()
// [12-21] 확인창 글이 '바로 환불이 제한되어 일반 환불로…'처럼 질문이 아닐 때도 있다 → 새로 생긴 버튼으로 판단
const ok = elems(t).filter(e => !pre.has(e.id) && /^(button)$/.test(e.role) && /^(확인|반품 요청하기|요청하기|반품 요청)$/.test(e.t))
if (ok.length === 1) { await page.click(ok[0].id); steps.push('확인창 ' + ok[0].t); await sleep(2000) } else if (ok.length || /하시겠|할까요/.test(body(t))) steps.push('확인창 버튼 ' + ok.length + '개 — 안 누름')
// 5) 상세를 다시 읽어 반품 상태가 됐는지
for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
await open('https://www.musinsa.com/order/order-detail/' + no)
try { await page.waitFor(here, 8000) } catch (e) {}
await sleep(800)
let c2 = await classify(await tree(), await page.url())
for (let i = 0; i < 5 && c2.state !== 'already'; i++) { await sleep(1500); c2 = await classify(await tree(), await page.url()) }
R.after_state = c2.state
R.note = steps.join(' > ') + ' | 후: ' + summary(c2) + ' · ' + nz(c2.seg).slice(0, 120)
return done(R)
