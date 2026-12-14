// GS샵 결제수단 견적 — 11-26 개편 주문서. (a) GS Pay(#payment-gspay) + 즉시할인 최대 허용 카드(슬라이드 #payMeanPrsnlGsPay,
// 'Next/Previous slide' 버튼으로 옮겨 .swiper-slide.on 이 고른 카드) (b) 다른 결제 수단(#payment-method02) > 네이버페이(li.npay)
// 를 차례로 골라 #ord-floating '최종 결제금액'을 읽는다. 결제하기는 누르지 않는다. 별표(gspay-main-payment-flg)는 대표카드 설정이라 누르지 않는다.
// args: profile, tab · 반환 {quotes:[{method,card,cost,reward,points_used,discount_pct}],base_cost,order_tab,methods_seen,note}
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const sq = s => String(s || '').replace(/\s+/g, '')
const finalAmt = t => { const s = sq(t), i = s.lastIndexOf('최종결제금액'); const m = (i >= 0 ? s.slice(i) : s).match(/([\d,]+)원/); return m ? num(m[1]) : 0 }
const OKCARD = /현대|KB|국민|롯데|신한|농협|NH|우리|BC|비씨|삼성/
const out = (note, x) => ({ quotes: [], base_cost: null, note, ...(x || {}) })
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return out(cand.length ? `order form ambiguous: ${cand.length} tabs` : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
if (!(await page.waitFor('결제하기', 8000))) return out('order form not loaded', { order_tab: tab })
const total = async () => { await sleep(1200); let v = 0; for (let i = 0; i < 4 && !v; i++) { v = finalAmt(textOf(await tree('#ord-floating'))); if (!v) await sleep(500) } return v }
const radio = async id => {
  const ls = linesOf(await tree(`#${id}, label[for="${id}"]`))
  const inp = ls.find(l => /\] radio /.test(l)), lab = ls.find(l => /\] label /.test(l))
  if (inp && /value="on"/.test(inp)) return 'on'
  const el = lab || inp
  if (!el) return 'missing'
  await page.click(idOf(el)); await sleep(700)
  const again = linesOf(await tree(`#${id}`)).find(l => /\] radio /.test(l))
  return !again || /value="on"/.test(again) ? 'on' : 'off'
}
const G = '#payMeanPrsnlGsPay'
const slides = async () => {
  const arr = []
  for (let k = 1; k <= 12; k++) {
    const t = textOf(await tree(`${G} .swiper-slide:nth-of-type(${k})`))
    if (!t) break
    const m = t.match(/([^\s()]*카드)\s*\(\s*(\d{4})\s*\)/)
    arr.push({ k, card: m ? `${m[1]}(${m[2]})` : null, last4: m ? m[2] : null, pct: num((t.match(/(\d+)\s*%\s*즉시\s*할인/) || [])[1]), t })
  }
  return arr
}
const onIdx = async all => { const t = sq(textOf(await tree(`${G} .swiper-slide.on`))); const s = all.find(x => x.last4 && t.includes(`(${x.last4})`)); return s ? s.k : 0 }
const moveTo = async (all, k) => {
  for (let i = 0; i < 12; i++) {
    const cur = await onIdx(all)
    if (cur === k) return true
    const nav = linesOf(await tree(G)).find(l => new RegExp(`\\] button "${cur && cur > k ? 'Previous' : 'Next'} slide"`).test(l))
    if (!nav) return false
    await page.click(idOf(nav)); await sleep(700)
  }
  return (await onIdx(all)) === k
}
const notes = [], quotes = [], methods_seen = []
const base_cost = num((sq(textOf(await tree('#ord-floating'))).match(/상품금액([\d,]+)원/) || [])[1]) || null

// (a) GS Pay
const g = await radio('payment-gspay')
if (g === 'on') {
  methods_seen.push('GS Pay 간편결제')
  const all = await slides()
  const ok = all.filter(s => s.card && OKCARD.test(s.card) && !/무신사\s*\S*카드\s*\(/.test(s.t))
  // 동률이면 지금 고른 카드(.on, 대표카드)를 그대로 — 슬라이드 넘김 클릭은 앱 폴백 때문에 두 칸씩 튈 수 있다(실측)
  const cur0 = await onIdx(all)
  const best = ok.slice().sort((a, b) => b.pct - a.pct || (b.k === cur0) - (a.k === cur0) || a.k - b.k)[0]
  if (!best) notes.push(`GS Pay 허용 카드 없음(${all.map(s => s.card).join(',')})`)
  else if (!(await moveTo(all, best.k))) notes.push(`GS Pay 카드 ${best.card} 선택 안 됨`)
  else {
    const cost = await total()
    if (cost > 0) quotes.push({ method: 'GS Pay 간편결제', card: best.card, cost, reward: 0, points_used: 0, discount_pct: best.pct, registered: true, allowed: true })
  }
} else notes.push('GS Pay 라디오 ' + g)

// (b) 다른 결제 수단 > 네이버페이
const o = await radio('payment-method02')
if (o === 'on') {
  const np = linesOf(await tree('#payMeanPrsnlOther li.npay')).find(l => /네이버페이/.test(l))
  if (np) { await page.click(idOf(np)); await sleep(800) }
  if (linesOf(await tree('#payMeanPrsnlOther li.npay.on')).length || /네이버페이/.test(textOf(await tree('#payMeanPrsnlOther li.on')))) {
    methods_seen.push('네이버페이')
    const cost = await total()
    if (cost > 0) quotes.push({ method: '네이버페이', card: null, cost, reward: 0, points_used: 0, registered: true, allowed: true })
  } else notes.push('네이버페이 선택 안 됨')
  await radio('payment-gspay')
} else notes.push('다른 결제 수단 라디오 ' + o)

quotes.sort((a, b) => a.cost - b.cost || (a.method === '네이버페이' ? 1 : -1))
return { quotes, base_cost, order_tab: tab, methods_seen, note: notes.join('; ') || null }
