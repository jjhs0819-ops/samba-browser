// 롯데온 같은 상품 찾기(교차 견적, 2026-11-16) — 판매처 '롯데백화점'(cpCode=le) 필터로 품번(query)을 검색해, 상품명 토큰이
// 품번(keys)과 정확히 같은 상품만 후보로 둔다(영숫자만 비교, '-'·'_' 뒤 꼬리는 앞부분도 토큰으로 본다). 카드 머리 브랜드가 다르면 뺀다.
// 롯데백화점은 같은 품번을 지점마다 따로 올린다 — 후보가 여럿이면 최종가 싼 순서. 결제·장바구니 없음, 연 탭은 닫는다.
// 인자 {query, keys[], brand, option?, profile?}  반환 {found, product_url, name, model, price, seller, candidates[], note}
const K = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
const N = s => String(s || '').toUpperCase().replace(/\([^)]*\)/g, '').replace(/[^A-Z0-9가-힣]/g, '')
const keys = (Array.isArray(args.keys) ? args.keys : String(args.keys || '').split(',')).map(K).filter(k => k.length >= 6 && /\d/.test(k))
const q = String(args.query || '').trim()
const bk = N(args.brand)
const R = { found: false, product_url: null, name: null, model: null, price: null, seller: null, candidates: [], note: null }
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
const url = 'https://www.lotteon.com/csearch/search/search?render=search&platform=pc&mallId=1&cpCode=le&q=' + encodeURIComponent(q)
const tid = (String(await tabs.open({ ...pf, url })).match(/tab (\S+)/) || [])[1]
if (tid) await tabs.switch(tid)
try { await page.waitFor(/좋아요 하기|검색결과가 없|결과가 없습니다/, 12000) } catch (e) {}
await sleep(2000)
let ids = [], text = ''
for (let i = 0; i < 3; i++) {
  ids = String((await page.get({ selector: 'a[href*="/p/product/"]' })).tree).split('PAGE TEXT')[0].split('\n')
    .map(l => (l.match(/^\[\d+\] link href=https:\/\/www\.lotteon\.com\/p\/product\/([0-9A-Z]+)/) || [])[1]).filter(Boolean)
  text = (String((await page.get({})).tree).split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
  if (ids.length) break
  await sleep(1200)
}
const landed = await page.url()
if (tid) { try { await tabs.close(tid) } catch (e) {} }
if (!/cpCode=le/.test(landed)) return { ...R, note: '롯데백화점 필터가 풀림 — 교차 안 함' }
// 카드: '롯데백화점 <브랜드> 좋아요 하기 <상품명> [정상가 N 할인율 N%] 최종가 N …' — 상품 링크와 같은 순서
const body = text.slice(Math.max(0, text.indexOf('리스트보기')))
const cards = [...body.matchAll(/롯데백화점 (\S[^좋]{0,40}?)? ?좋아요 하기 (.+?) (?:정상가 [\d,]+ 할인율 \d+% )?최종가 ([\d,]+)/g)]
  .map(m => ({ brand: (m[1] || '').trim(), name: m[2].trim(), price: num(m[3]) }))
if (!cards.length) return { ...R, note: '롯데백화점 검색 결과 없음: ' + q }
if (cards.length !== ids.length) return { ...R, note: `카드 ${cards.length}개와 상품 링크 ${ids.length}개가 안 맞음 — 판독 불확실` }
let noBrand = 0
const best = new Map()
cards.forEach((c, i) => {
  const model = hit(c.name)
  if (!model) return
  const cb = N(c.brand)
  if (bk && !(cb.includes(bk) || (cb.length >= 2 && bk.includes(cb)) || N(c.name).includes(bk))) { noBrand++; return }
  if (!best.has(ids[i])) best.set(ids[i], { ...c, model, product_url: 'https://www.lotteon.com/p/product/' + ids[i] })
})
const cands = [...best.values()].sort((a, b) => (a.price || 9e9) - (b.price || 9e9))
R.candidates = cands.slice(0, 5).map(c => ({ product_url: c.product_url, name: c.name, model: c.model, price: c.price }))
if (!cands.length) return { ...R, note: `롯데백화점 품번 ${keys[0]} 일치 상품 없음(카드 ${cards.length}${noBrand ? ', 브랜드 불일치 ' + noBrand : ''})` }
const top = cands[0]
return { ...R, found: true, product_url: top.product_url, name: top.name, model: top.model, price: top.price, seller: '롯데백화점', note: cands.length > 1 ? `롯데백화점 같은 품번 ${cands.length}건 — 최종가 최저` : null }
