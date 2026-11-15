// GS샵 스냅샷 — 상품 → 옵션(정확일치) → 바로구매 → 주문서 되읽기(결제 없음). 2026-11-16 정찰(rules/gsshop_recon_1115.md) 기준 재작성.
// 규칙: 바로접속 ON 이 아니면 바로구매 안 누름(error baro_off) · 옵션은 공백 뺀 정확일치만, 못 맞추면 바로구매 금지.
// args: sku(prdid 또는 상품 URL), size, qty, profile, keepOrderTabs
const OF = /gsshop\.com\/ord\/ordsht\//
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const tabId = r => (String(r).match(/tab (\S+)/) || [])[1] || null
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const labOf = l => ((l || '').match(/^\[\d+\] \S+ "([^"]*)"/) || [])[1] || ''
const sq = s => String(s || '').replace(/\s+/g, '')
const bare = s => sq(s).replace(/\[품절\]|\(품절\)|품절/g, '')
const P = args.profile ? { profile: args.profile } : {}
const sku = String(args.sku || '').trim()
const want = String(args.size || '').trim()
const qty = Math.max(1, parseInt(args.qty, 10) || 1)
// 최종결제금액(카드 즉시할인 반영) — 마지막 '최종결제금액' 뒤 첫 'N원'
const finalAmt = t => { const s = sq(t), i = s.lastIndexOf('최종결제금액'); const m = (i >= 0 ? s.slice(i) : s).match(/([\d,]+)원/); return m ? num(m[1]) : 0 }

if (!args.keepOrderTabs) for (const x of await tabs.list()) if (OF.test(x.url || '')) { try { await tabs.close(x.id) } catch (e) {} }
const pno = (sku.match(/[?&]prdid=(\d+)/i) || [])[1] || (/^\d{6,}$/.test(sku) ? sku : null)
if (!pno) return { options: [], error: 'no_product', note: 'prdid 없는 주소(딜·방송 상품은 1차 범위 밖): ' + sku.slice(0, 80) }
const product_url = `https://www.gsshop.com/prd/prd.gs?prdid=${pno}`
const open = async u => { const id = tabId(await tabs.open({ ...P, url: u })); if (id) await tabs.switch(id); return id }
let tid = await open(product_url)
const base = { coupons: {}, methods: [], cost: null, product_url, product_no: pno, product_tab: tid }
const loaded = async () => {
  if (await page.waitFor(/바로구매|판매가 종료|일시품절|품절/, 15000)) return null
  const t = textOf(await tree())
  if (/Access Denied|차단|비정상적인 접근|captcha/i.test(t)) return { ...base, options: [], error: 'blocked', note: '차단 화면: ' + t.slice(0, 60) }
  return { ...base, options: [], error: 'no_product', note: '상품 화면 안 열림' }
}
let bad = await loaded()
if (bad) return bad
const LOGIN = { ...base, options: [], error: 'login_required', note: '로그인 안 됨(로그아웃 링크 없음·인증 화면)' }
if (!/\] \S+ "로그아웃"/.test(String(await page.find('로그아웃')))) return LOGIN
// 바로접속 — 헤더 LI.baroOn / 윙 #wing-baro-on '바로접속 ON'. OFF 면 바로ON 5% 혜택이 빠진다(§17)
const baroOn = async () => /바로접속\s*ON/i.test(textOf(await tree('#members-link .baroOn, li.baroOn, #wing-baro-on')))
if (!(await baroOn())) {
  // 1회 전환: baroOn.gs 의 btn_off 스위치(부모 a) 클릭 → 2초 → 상품 재진입 → 재확인
  const ev = await open('https://event.gsshop.com/event/pc/baroOn.gs')
  await page.waitFor(/바로방문|로그인|인증/, 10000)
  if (/login|인증/i.test(await page.url())) { try { await tabs.close(ev) } catch (e) {} return LOGIN }
  const sw = linesOf(await tree('a:has(img[src*="btn_off"])'))[0]
  if (sw) { await page.click(idOf(sw)); await sleep(2000) }
  for (const x of [ev, tid]) { try { await tabs.close(x) } catch (e) {} }
  tid = await open(product_url); base.product_tab = tid
  if ((bad = await loaded())) return bad
  if (!/\] \S+ "로그아웃"/.test(String(await page.find('로그아웃')))) return LOGIN
  if (!(await baroOn())) return { ...base, options: [], error: 'baro_off', note: '바로접속 OFF — 전환 1회 실패, 바로구매 안 누름' }
}
const t0 = textOf(await tree())
base.product_name = String(await page.title()).replace(/\s*[-|]\s*GS ?SHOP.*$/i, '').trim() || null
base.department = /\[백화점\]/.test(t0)
if (!linesOf(await tree('#ordButtn')).length) {
  if (/판매가 종료|판매종료|일시품절|품절/.test(t0.slice(0, 4000))) return { ...base, options: [], sold_out: true, error: 'sold_out', note: '전체 품절' }
  return { ...base, options: [], note: 'buy button not found' }
}

// 옵션 드롭다운 #prditmidSel(id 중복→항목 중복 제거, 복제본 #prditmidSelR 안 씀). 늦으면 6초 재시도
let cur = null
for (let i = 0; i < 12 && !cur; i++) { cur = linesOf(await tree('#prditmidSel a.current'))[0]; if (!cur) await sleep(500) }
let options = [], selected = null
if (!cur) {
  options = ['단일']
  if (want && !/단일|free|one/i.test(want)) return { ...base, options, note: 'size not available: ' + want }
  selected = '단일'
} else {
  let items = []
  for (let k = 0; k < 2 && !items.length; k++) {
    if (k) await page.clickNative(idOf(cur)); else await page.click(idOf(cur))
    for (let i = 0; i < 8 && !items.length; i++) { await sleep(400); items = linesOf(await tree('#prditmidSel li a')).map(l => ({ id: idOf(l), t: labOf(l).trim() })).filter(o => o.t).filter((o, i, a) => a.findIndex(x => x.t === o.t) === i) }
  }
  if (!items.length) return { ...base, options: [], note: 'no options(옵션 목록 안 열림)' }
  options = items.map(o => o.t)
  // 품절 = 글자의 '품절'(data-value 는 스냅샷으로 못 읽음)
  const hits = items.filter(o => bare(o.t) === sq(want))
  if (hits.length !== 1) return { ...base, options, note: hits.length ? `option ambiguous: ${want}` : `option not matched: ${want}` }
  const hit = hits[0]
  if (/품절/.test(hit.t)) return { ...base, options, note: 'size not available: ' + want + '(품절)' }
  await page.click(hit.id); await sleep(800)
    let dt = ''
  for (let i = 0; i < 8 && !sq(dt).includes(bare(hit.t)); i++) { dt = textOf(await tree('#selectedOpt dt')); if (!sq(dt).includes(bare(hit.t))) { if (i === 3) await page.clickNative(hit.id); await sleep(400) } }
  if (!sq(dt).includes(bare(hit.t))) return { ...base, options, note: '옵션 선택 미반영(#selectedOpt 에 없음)' }
  selected = hit.t
}
// 수량 — #selectedOpt 수량칸에 직접 넣는다(증감 버튼 글자 미확인). 주문서 되읽기로 검증
if (qty > 1) {
  const q = linesOf(await tree('#selectedOpt')).find(l => /\] textbox /.test(l))
  if (!q) return { ...base, options, selected, note: '수량칸 없음' }
  await page.type(idOf(q), String(qty), false); await sleep(800)
}
const buy = linesOf(await tree('#ordButtn'))[0]
await page.click(idOf(buy))
let ou = ''
for (let i = 0; i < 40 && !OF.test(ou) && !/login/i.test(ou); i++) { await sleep(300); ou = await page.url() }
if (/login/i.test(ou)) return { ...base, options, selected, error: 'login_required', note: '로그인 필요' }
if (!OF.test(ou)) return { ...base, options, selected, error: 'no_checkout', note: '주문서로 못 감: ' + ou.slice(0, 80) }
if (!(await page.waitFor('결제하기', 12000))) return { ...base, options, selected, error: 'no_checkout', note: '주문서 로딩 실패', order_tab: tid }
await sleep(800)

// 주문서 되읽기 — 옵션 글자·수량·상품번호(prdid 링크)
const t1 = textOf(await tree())
const R = { ...base, options, selected, order_tab: tid, product_tab: null }
if (selected !== '단일' && !sq(t1).includes(bare(selected))) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: option ${selected} 없음` }
const pids = [...new Set((String(await page.find('prdid=')).match(/prdid=\d+/g) || []).map(s => s.slice(6)))]
if (pids.length && !pids.includes(pno)) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: 상품번호 ${pids.join(',')}` }
// 수량 = 상품 줄 textbox name=qty<단품번호> value. 줄이 2개 이상이면 불일치
const qms = [...(await tree()).matchAll(/name=qty\d+ value="(\d+)"/g)]
if (qms.length > 1) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: 상품 줄 ${qms.length}개` }
const itQty = qms.length ? num(qms[0][1]) : null
if (itQty !== null && itQty !== qty) return { ...R, error: 'order_form_mismatch', note: `주문서 불일치: qty ${itQty} != ${qty}` }
const cost = finalAmt(textOf(await tree('.purchase-price'))) || null
const base_cost = num(textOf(await tree('#total_ord_amt_span'))) || null
const methods = []
if (/GS\s*Pay/i.test(t1)) methods.push('GS Pay 간편결제')
if (/다른 결제 수단|네이버페이/.test(t1)) methods.push('네이버페이')
const notes = []
if (itQty === null) notes.push('주문서 수량 못 읽음')
if (!/바로ON|바로접속/.test(t1)) notes.push('주문서에 바로ON 혜택 문구 없음')
return { ...R, cost, base_cost, pay_amount: cost, qty: itQty || qty, reward: 0, points_used: 0, coupon: 0, methods, note: notes.join('; ') || null }
