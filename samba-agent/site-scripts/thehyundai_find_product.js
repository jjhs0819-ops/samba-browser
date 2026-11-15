// 더현대Hi 같은 상품 찾기(교차 견적, 2026-11-16) — GS샵 주문의 품번(query)으로 더현대Hi 를 검색해, 상품명 토큰이 품번(keys)과
// 정확히 같은 상품만 후보로 둔다(영숫자만 비교, '-'·'_' 뒤 꼬리는 앞부분도 토큰으로 본다). 브랜드가 상품명에 없으면 뺀다.
// 같은 품번 후보가 여럿이면 검색 표시가(최종가) 싼 순서 — 스토어픽 표시 상품은 뒤로. 결제·장바구니 없음, 연 탭은 닫는다.
// 인자 {query, keys[], brand, option?, profile?}  반환 {found, product_url, name, model, price, storepick, candidates[], note}
const K = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
const N = s => String(s || '').toUpperCase().replace(/\([^)]*\)/g, '').replace(/[^A-Z0-9가-힣]/g, '')
const keys = (Array.isArray(args.keys) ? args.keys : String(args.keys || '').split(',')).map(K).filter(k => k.length >= 6 && /\d/.test(k))
const q = String(args.query || '').trim()
const bk = N(args.brand)
const R = { found: false, product_url: null, name: null, model: null, price: null, storepick: false, candidates: [], note: null }
if (!q || !keys.length) return { ...R, note: '품번 없음 — 교차 안 함' }
const toks = s => {
  const v = new Set()
  for (const t of String(s).split(/[\s()[\]{}/,·]+/)) {
    const p = t.split(/[-_]/)
    for (let i = 1; i <= p.length; i++) { const k = K(p.slice(0, i).join('')); if (k) v.add(k) }
  }
  return v
}
const hit = s => { const v = toks(s); return keys.find(k => v.has(k)) || null }
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const pf = args.profile ? { profile: args.profile } : {}
const tid = (String(await tabs.open({ ...pf, url: 'https://hi.thehyundai.com/search?q=' + encodeURIComponent(q) + '&tab=product' })).match(/tab (\S+)/) || [])[1]
if (tid) await tabs.switch(tid)
try { await page.waitFor(/개 상품|검색결과가 없/, 12000) } catch (e) {}
await sleep(1200)
let lines = []
for (let i = 0; i < 3; i++) {
  lines = String((await page.get({ selector: 'a[href*="/product/"]' })).tree).split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
  if (lines.some(l => /href=\/product\//.test(l) && /"/.test(l))) break
  await sleep(1000)
}
const all = String((await page.get({})).tree).split('PAGE TEXT')[0].split('\n').filter(l => /^\[\d+\]/.test(l))
if (tid) { try { await tabs.close(tid) } catch (e) {} }
// 상품 줄: [n] button "브랜드 상품명 119,000원 20% 95,200" href=/product/40B…  · 뒤따르는 clickable "스토어픽" 은 그 상품 표시
const seen = new Map()
let last = null
for (const l of all) {
  const m = l.match(/^\[\d+\] \w+ "([^"]+)" href=\/product\/([0-9A-Z]+)/)
  if (m) {
    const txt = m[1], pid = m[2]
    const cut = txt.search(/\s[\d,]{4,}원/)
    const name = (cut > 0 ? txt.slice(0, cut) : txt).trim()
    const nums = cut > 0 ? (txt.slice(cut).match(/[\d,]{4,}/g) || []) : []
    if (!seen.has(pid)) seen.set(pid, { pid, name, price: nums.length ? num(nums[nums.length - 1]) : 0, storepick: false })
    last = pid
    continue
  }
  if (last && /\] clickable "스토어픽"$/.test(l)) seen.get(last).storepick = true
}
let noBrand = 0
const cands = []
for (const c of seen.values()) {
  const model = hit(c.name)
  if (!model) continue
  if (bk && !N(c.name).includes(bk)) { noBrand++; continue }
  cands.push({ ...c, model, product_url: 'https://hi.thehyundai.com/product/' + c.pid })
}
cands.sort((a, b) => (a.storepick - b.storepick) || ((a.price || 9e9) - (b.price || 9e9)))
R.candidates = cands.slice(0, 5).map(c => ({ product_url: c.product_url, name: c.name, model: c.model, price: c.price, storepick: c.storepick }))
if (!cands.length) return { ...R, note: `품번 ${keys[0]} 일치 상품 없음(검색 ${seen.size}건${noBrand ? ', 브랜드 불일치 ' + noBrand : ''})` }
const top = cands[0]
return { ...R, found: true, product_url: top.product_url, name: top.name, model: top.model, price: top.price, storepick: top.storepick, note: cands.length > 1 ? `같은 품번 ${cands.length}건 — 표시가 최저` : null }
