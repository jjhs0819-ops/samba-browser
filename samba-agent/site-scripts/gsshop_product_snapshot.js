// GS샵 스냅샷 — 11-26 개편(#easy-ord 라디오·품절=재입고알림·#btnArea 판매종료, 주문서 /mobile/ordsht/). 품절은 표시가 있을 때만
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const tabId = r => (String(r).match(/tab (\S+)/) || [])[1] || null
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const labOf = l => ((l || '').match(/^\[\d+\] \S+ "([^"]*)"/) || [])[1] || ''
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const sq = s => String(s || '').replace(/\s+/g, '')
const SO = /재입고알림|\(일시품절\)|\[품절\]|\(품절\)|품절/g
const bare = s => sq(s).replace(SO, '').replace(/^\[\d+\]/, '')
const P = args.profile ? { profile: args.profile } : {}
const sku = String(args.sku || '').trim()
const want = String(args.size || '').trim()
const qty = Math.max(1, parseInt(args.qty, 10) || 1)
const finalAmt = t => { const s = sq(t), i = s.lastIndexOf('최종결제금액'); const m = (i >= 0 ? s.slice(i) : s).match(/([\d,]+)원/); return m ? num(m[1]) : 0 }

if (!args.keepOrderTabs) for (const x of await tabs.list()) if (OF.test(x.url || '')) { try { await tabs.close(x.id) } catch (e) {} }
const pno = (sku.match(/[?&]prdid=(\d+)/i) || [])[1] || (/^\d{6,}$/.test(sku) ? sku : null)
if (!pno) return { options: [], error: 'no_product', note: 'prdid 없는 주소(딜·방송 상품은 1차 범위 밖): ' + sku.slice(0, 80) }
const product_url = `https://www.gsshop.com/prd/prd.gs?prdid=${pno}`
const open = async u => { const id = tabId(await tabs.open({ ...P, url: u })); if (id) await tabs.switch(id); return id }
let tid = await open(product_url)
const base = { coupons: {}, methods: [], cost: null, product_url, product_no: pno, product_tab: tid }
const LOGIN = { ...base, options: [], error: 'login_required', note: '로그인 안 됨(상품화면 로그인 링크·로그인 화면)' }
const ord = async () => linesOf(await tree('#easy-ord'))
const loaded = async () => {
  if (await page.waitFor(/구매하기|판매 ?종료|일시품절|재입고알림/, 15000)) return null
  const t = textOf(await tree())
  if (/Access Denied|비정상적인 접근|captcha|보안 정책/i.test(t) && !(await ord()).length) return { ...base, options: [], error: 'blocked', note: '차단 화면: ' + t.slice(0, 60) }
  return { ...base, options: [], error: 'no_product', note: '상품 화면 안 열림: ' + String(await page.url()).slice(0, 80) }
}
let bad = await loaded()
if (bad) return bad
await sleep(800)
const loggedOut = async () => /\] link "로그인"/.test(String(await page.find('로그인')))
if (await loggedOut()) return LOGIN
// 바로접속 OFF 일 때만 1회 켠다
const baroT = async () => textOf(await tree('a.sky-direct-access'))
if (/바로접속/.test(await baroT()) && !/바로접속\s*ON/i.test(await baroT())) {
  const ev = await open('https://event.gsshop.com/event/pc/baroOn.gs')
  await page.waitFor(/바로방문|로그인|인증/, 10000)
  if (/login|인증/i.test(await page.url())) { try { await tabs.close(ev) } catch (e) {} return LOGIN }
  const sw = linesOf(await tree('a:has(img[src*="btn_off"])'))[0]
  if (sw) { await page.click(idOf(sw)); await sleep(2000) }
  for (const x of [ev, tid]) { try { await tabs.close(x) } catch (e) {} }
  tid = await open(product_url); base.product_tab = tid
  if ((bad = await loaded())) return bad
  if (!/바로접속\s*ON/i.test(await baroT())) return { ...base, options: [], error: 'baro_off', note: '바로접속 OFF — 전환 1회 실패, 구매하기 안 누름' }
}
base.product_name = String(await page.title()).replace(/\s*[-|]\s*GS ?SHOP.*$/i, '').trim() || null
base.department = /\[백화점\]/.test(textOf(await tree('#easy-ord')) + base.product_name)
let L = await ord()
const buyL = () => L.find(l => /\] button "구매하기"/.test(l))
if (!buyL()) {
  const bt = textOf(await tree('#btnArea')) + ' ' + textOf(await tree('#easy-ord'))
  if (/판매\s*종료|일시\s*품절|품절/.test(bt)) return { ...base, options: [], sold_out: true, error: 'sold_out', note: '전체 품절: ' + bt.slice(0, 40) }
  return { ...base, options: [], note: 'buy button not found(구매하기 없음·품절 표시도 없음)' }
}
if (linesOf(await tree('#optTyp_2')).length) return { ...base, options: [], note: '옵션 2단계 상품(미지원) — 사람 확인' }
const radios = L.filter(l => /\] radio .*name=opt/.test(l)).map(l => ({ id: idOf(l), t: labOf(l).replace(/\s+/g, ' ').trim() }))
const items = radios.map(o => ({ ...o, so: /재입고알림|품절/.test(o.t), t: o.t.replace(SO, '').trim() }))
let options = [], selected = null
const qBox = async () => (await ord()).find(l => /\] textbox /.test(l))
if (!items.length) {
  const one = ((textOf(await tree('#easy-ord')).match(/:\s*([^:]+?)\s*내림/) || [])[1] || '').replace(/\/\s*\d+개$/, '')
  const w = bare(want), pre = !!(want && one && w && bare(one).includes(w))
  options = [pre ? want : '단일']
  if (want && !pre && !/단일|free|one/i.test(want)) return { ...base, options, note: 'size not available: ' + want + `(화면 옵션: ${one || '-'})` }
  if (!(await qBox())) return { ...base, options, note: '옵션 1개 상품인데 수량칸 없음' }
  selected = pre ? want : '단일'
} else {
  options = items.map(o => (o.so ? o.t + '(품절)' : o.t))
  const hits = items.filter(o => bare(o.t) === bare(want))
  if (hits.length !== 1) return { ...base, options, note: hits.length ? `option ambiguous: ${want}` : `option not matched: ${want}` }
  const hit = hits[0]
  if (hit.so) return { ...base, options, note: 'size not available: ' + want + '(품절)' }
  const picked = async () => { const t = sq(textOf(await tree('#easy-ord'))); return t.split(bare(hit.t)).length > 2 && !!(await qBox()) }
  await page.click(hit.id); await sleep(900)
  for (let i = 0; i < 6 && !(await picked()); i++) { if (i === 2) await page.clickNative(hit.id); await sleep(500) }
  if (!(await picked())) return { ...base, options, note: '옵션 선택 미반영(선택 줄·수량칸 없음)' }
  selected = hit.t
}
if (qty > 1) {
  L = await ord()
  const up = L.find(l => /\] button "올림"/.test(l))
  if (!up) return { ...base, options, selected, note: '수량 올림 버튼 없음' }
  for (let i = 1; i < qty; i++) { await page.clickNative(idOf(up)); await sleep(900) }
  if (+valOf(await qBox()) !== qty) return { ...base, options, selected, note: '수량 반영 실패' }
}
L = await ord()
await page.click(idOf(buyL()))
let ou = ''
for (let i = 0; i < 40 && !OF.test(ou) && !/login/i.test(ou); i++) { await sleep(300); ou = await page.url() }
if (/login/i.test(ou)) return { ...base, options, selected, error: 'login_required', note: '로그인 필요' }
if (!OF.test(ou)) return { ...base, options, selected, error: 'no_checkout', note: '주문서로 못 감: ' + ou.slice(0, 80) }
if (!(await page.waitFor('결제하기', 12000))) return { ...base, options, selected, error: 'no_checkout', note: '주문서 로딩 실패', order_tab: tid }
await sleep(800)

const t1 = textOf(await tree()), s1 = sq(t1)
const R = { ...base, options, selected, order_tab: tid, product_tab: null }
const lines = num((s1.match(/주문상품\(총(\d+)개\)/) || [])[1])
const sel = selected === '단일' ? '' : bare(selected)
if (sel && !s1.includes(sel)) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: option ${selected} 없음` }
const qm = sel ? s1.slice(s1.indexOf(sel) + sel.length).match(/^(\d+)개/) : null
const itQty = qm ? num(qm[1]) : null
if (itQty !== null && itQty !== qty) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: qty ${itQty} != ${qty}` }
if (lines > 1) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: 상품 줄 ${lines}개` }
if (base.product_name && !s1.includes(sq(base.product_name).slice(0, 20))) return { ...R, error: 'order_form_mismatch', note: '주문서 불일치: 상품명 없음' }
const cost = finalAmt(t1) || null
const base_cost = num((s1.match(/상품금액([\d,]+)원/) || [])[1]) || null
const methods = []
if (/GS\s*Pay/i.test(t1)) methods.push('GS Pay 간편결제')
if (/다른 결제 수단|네이버페이/.test(t1)) methods.push('네이버페이')
const notes = []
if (!qm) notes.push('주문서 옵션 줄 수량 못 읽음')
return { ...R, cost, base_cost, pay_amount: cost, qty: itQty || qty, reward: 0, points_used: 0, coupon: 0, methods, note: notes.join('; ') || null }
