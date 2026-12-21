// ABC마트 취소 1:1 문의 — 사장님 12-07: 결제 뒤 조금 지나 '주문 취소' 버튼이 없거나 상품준비중이면 1:1 문의로 취소를 요청한다.
// 제목 '<주문번호> 주문취소요청' · 내용 '주문취소요청' 만 · 상담유형 '주문/결제/취소' > '취소'(사장님 시범 문의와 같은 분류).
// 주문상품은 꼭 고른다(사장님 12-07): '주문상품 조회' 창은 상품마다 '주문번호…주문일' 한 덩어리 + '선택' 1개 — 그 주문번호 덩어리의 '선택'을 누르고
// 칸에 '[ 주문번호 ]'가 들어갔는지 확인한다.
// '나의 상담내역'에 같은 제목이 이미 있으면 다시 쓰지 않는다(exists). mode=check 는 찾기만 하고 절대 쓰지 않는다.
// 인자 {source_order_no, profile, mode:'check'|'cancel'} · 반환 {source_order_no, status:'exists'|'sent'|'none'|'failed', note, answer:'done'|'waiting', refused, tracking?:{courier, number}}
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const no = nz(args.source_order_no || args.orderNo).replace(/[^0-9A-Za-z]/g, '')
const mode = args.mode === 'cancel' ? 'cancel' : 'check'
const title = no + ' 주문취소요청'
const R = { source_order_no: no || null, status: 'failed', note: null }
if (!no) return { ...R, note: 'no order number' }
const pf = args.profile ? { profile: args.profile } : {}
const opened = []
const open = async url => { const id = (String(await tabs.open({ ...pf, url })).match(/tab (\S+)/) || [])[1]; if (id) { opened.push(id); await tabs.switch(id) } }
const done = async r => { for (const id of opened) { try { await tabs.close(id) } catch (e) {} } return r }
const tree = async () => String((await page.get({})).tree || '')
const lines = t => t.split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
const elems = t => lines(t).map(l => l.match(/^\[(\d+)\] (\S+)(?: "([^"]*)")?/)).filter(Boolean).map(m => ({ id: +m[1], role: m[2], t: (m[3] || '').trim(), line: m.input }))
const body = t => nz((t.split('PAGE TEXT')[1] || '').replace(/^:/, ''))
const peek = async () => { const t1 = await tree(); return (await page.url()).replace(/^https?:\/\/[^/]+/, '').split('?')[0] + ' [' + elems(t1).filter(e => /^(button|combobox|option|textbox)$/.test(e.role) && e.t).slice(0, 15).map(e => e.t.slice(0, 20)).join('/') + ']' }
const ls = async () => elems(await tree())
const has = async () => {
  for (const id of opened.splice(0)) { try { await tabs.close(id) } catch (e) {} }
  await open('https://abcmart.a-rt.com/mypage/member-counsel/read-inqry-list')
  try { await page.waitFor(/상담내역|로그인/, 10000) } catch (e) {}
  await sleep(1000)
  if (/\/login/i.test(await page.url())) return null
  const b = body(await tree()), at = b.indexOf(title)
  if (at < 0) return false
  // 목록에 답변이 펼쳐져 보인다(12-21 실측) — '미답변'/'답변완료'와 답변 앞부분을 다음 제목 전까지 읽는다
  const seg = b.slice(at + title.length, at + title.length + 900).trim().split(/\d{4}-\d\d-\d\d \d\d:\d\d:\d\d/)[0]
  R.answer = /^.{0,40}답변완료/.test(seg) ? 'done' : 'waiting'
  R.answer_text = seg.slice(0, 300)
  // 12-21 실측 거절 문구: '출고 진행 중으로 주문취소가 어려운 점 양해'
  R.refused = R.answer === 'done' && /취소가 어려|취소가 불가|취소 불가/.test(seg)
  // 12-21 실측: 거절 답변에 '운송장번호 CJ대한통운 <번호>' 가 같이 온다 — 택배사 글자와 9~14자리 숫자가
  // 둘 다 맞을 때만 싣는다(못 뽑으면 송장 없이 '취소거부'만 → 삼바가 가송장 흐름)
  if (R.refused) {
    const cm = seg.match(/(CJ\s*대한통운|대한통운|롯데택배|롯데글로벌로지스|한진택배|로젠택배|우체국택배|경동택배|CJ\s*택배)[^0-9]{0,15}(\d[\d-]{8,17}\d)/)
    const num = cm ? cm[2].replace(/-/g, '') : ''
    if (cm && /^\d{9,14}$/.test(num)) R.tracking = { courier: cm[1].replace(/\s+/g, ''), number: num }
  }
  return true
}
const h = await has()
if (h === null) return done({ ...R, note: '로그인 안 됨' })
if (h) return done({ ...R, status: 'exists', note: R.answer === 'done' ? '답변완료: ' + R.answer_text.slice(0, 120) : '미답변' })
if (mode !== 'cancel') return done({ ...R, status: 'none' })
await open('https://abcmart.a-rt.com/board/member-counsel/read-inquiry-create-form')
try { await page.waitFor(/상담유형/, 10000) } catch (e) {}
await sleep(1000)
// 정확한 글자의 option 이 딱 1개일 때만
const opt = async l => { for (let i = 0; i < 10; i++) { const o = (await ls()).filter(e => e.role === 'option' && e.t === l); if (o.length) return o.length === 1 ? o[0] : null; await sleep(300) } return null }
const box = async re => (await ls()).filter(e => e.role === 'combobox' && re.test(e.t))
const choose = async (re, l) => { const b = await box(re); if (b.length !== 1) return false; await page.click(b[0].id); await sleep(500); const o = await opt(l); if (!o) return false; await page.click(o.id); await sleep(1500); return true }
if (!(await choose(/상담유형/, '주문/결제/취소')) || !(await choose(/상세유형/, '취소'))) return done({ ...R, note: '상담유형 고르기 실패 · 화면 ' + await peek() })
const cb = (await ls()).filter(e => e.role === 'combobox').map(e => e.t)
if (!cb.includes('주문/결제/취소') || !cb.includes('취소')) return done({ ...R, note: '상담유형 확인 안 됨 · 화면 ' + await peek() })
// 주문상품 고르기
const q = async l => elems(String((await page.get({ query: l })).tree || '')).filter(e => e.t === l)
const look = (await q('주문상품 조회')).filter(e => /^(link|button)$/.test(e.role))
if (look.length !== 1) return done({ ...R, note: '주문상품 조회 버튼 ' + look.length + '개 · 화면 ' + await peek() })
await page.click(look[0].id)
let nos = []
for (let i = 0; i < 20 && !nos.includes(no); i++) { await sleep(500); nos = [...body(await tree()).matchAll(/주문번호\s*([0-9A-Za-z]+)\s*주문일/g)].map(m => m[1]) }
const at = nos.indexOf(no)
const picks = (await q('선택')).filter(e => e.role === 'button')
if (at < 0 || nos.lastIndexOf(no) !== at || picks.length < nos.length) return done({ ...R, note: '주문상품 창에서 주문번호 ' + (at < 0 ? '못 찾음' : '확인 안 됨') + ' · 덩어리 ' + nos.length + ' 선택 ' + picks.length })
await page.click(picks[at].id); await sleep(1200)
if (!(await ls()).some(e => e.role === 'textbox' && e.line.includes('[ ' + no + ' ]'))) return done({ ...R, note: '주문상품 칸에 주문번호가 안 들어감 · 화면 ' + await peek() })
const tb = await ls()
const tIn = tb.filter(e => e.role === 'textbox' && /^제목/.test(e.t))
const cIn = tb.filter(e => e.role === 'textbox' && /^내용/.test(e.t))
if (tIn.length !== 1 || cIn.length !== 1) return done({ ...R, note: '제목·내용 칸 못 찾음 · 화면 ' + await peek() })
await page.type(tIn[0].id, title, false); await sleep(300)
await page.type(cIn[0].id, '주문취소요청', false); await sleep(400)
const got = (await ls()).filter(e => e.id === tIn[0].id).map(e => (e.line.match(/value="([^"]*)"/) || [])[1] || '')[0]
if (got !== title) return done({ ...R, note: '제목이 안 들어감 · 화면 ' + await peek() })
const sub = (await ls()).filter(e => e.role === 'button' && e.t === '접수')
if (sub.length !== 1) return done({ ...R, note: '접수 버튼 ' + sub.length + '개 — 안 누름' })
// confirm '접수하시겠습니까?' 는 앱이 자동 '예'
await page.click(sub[0].id)
for (let i = 0; i < 20 && !/read-create-inquiry-result/.test(await page.url()); i++) await sleep(500)
const h2 = await has()
return done(h2 ? { ...R, status: 'sent' } : { ...R, note: '접수 뒤 상담내역에 안 보임 · 화면 ' + await peek() })
