// GS샵 결제수단 견적 — 주문서에서 (a) GS Pay 간편결제 + 즉시할인 최대 카드 (b) 다른 결제 수단 > 네이버페이 를 차례로 골라
// 오른쪽 요약 #right_total_ord_amt '최종결제금액'을 읽는다. 결제하기는 누르지 않는다. 2026-11-16 정찰 기준.
// 카드 즉시할인은 날짜별로 바뀌고 1인 1일 20만원 한도 → 매번 다시 읽는다. 동률이면 GS Pay 줄을 앞에(11-16 실결제 3건 검증된 경로).
// args: profile, tab · 반환 {quotes:[{method,card,cost,reward,points_used,discount_pct}],base_cost,order_tab,methods_seen,note}
const OF = /gsshop\.com\/ord\/ordsht\//
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const sq = s => String(s || '').replace(/\s+/g, '')
const finalAmt = t => { const s = sq(t), i = s.lastIndexOf('최종결제금액'); const m = (i >= 0 ? s.slice(i) : s).match(/([\d,]+)원/); return m ? num(m[1]) : 0 }
// 허용 카드사(buyer.ALLOWED_CARD_ISSUERS) — 밖의 카드는 견적에서 빠지므로 고르지 않는다. 무신사 제휴카드 제외
const OKCARD = /현대|KB|국민|롯데|신한|농협|NH|우리|BC|비씨|삼성/
const out = (note, x) => ({ quotes: [], base_cost: null, note, ...(x || {}) })
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return out(cand.length ? `order form ambiguous: ${cand.length} tabs` : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
if (!(await page.waitFor('결제하기', 8000))) return out('order form not loaded', { order_tab: tab })
const total = async () => { await sleep(1200); let v = 0; for (let i = 0; i < 4 && !v; i++) { v = finalAmt(textOf(await tree('.purchase-price'))); if (!v) await sleep(500) } return v }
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
// GS Pay 카드 슬라이드(#method-gspay 범위만 — 페이지에 다른 swiper 가 있다)
const slides = async () => {
  const arr = []
  for (let k = 1; k <= 12; k++) {
    const tr = await tree(`#method-gspay .swiper-slide:nth-of-type(${k})`), t = textOf(tr)
    if (!t && !linesOf(tr).length) break
    const m = t.match(/([^\s()]*카드)\s*\(\s*(\d{4})\s*\)/) || t.match(/(\S+)\s*\(\s*(\d{4})\s*\)/)
    const pct = num((t.match(/(\d+)\s*%\s*즉시\s*할인/) || [])[1])
    arr.push({ k, t, card: m ? `${m[1]}(${m[2]})` : null, last4: m ? m[2] : null, pct, el: linesOf(tr).find(l => !/\] (combobox|option) /.test(l)) })
  }
  return arr
}
const notes = [], quotes = [], methods_seen = []
const base_cost = num(textOf(await tree('#total_ord_amt_span'))) || null

// (a) GS Pay 간편결제
const g = await radio('chk-method-gspay')
if (g === 'on') {
  methods_seen.push('GS Pay 간편결제')
  const all = await slides()
  const ok = all.filter(s => s.card && OKCARD.test(s.card) && !/무신사/.test(s.card))
  const best = ok.slice().sort((a, b) => b.pct - a.pct || a.k - b.k)[0]
  if (!best) notes.push(`GS Pay 허용 카드 없음(${all.map(s => s.card).join(',')})`)
  else {
    const onT = textOf(await tree('#method-gspay .swiper-slide.on'))
    if (!onT.includes(`(${best.last4})`) && !sq(onT).includes(`(${best.last4})`)) {
      if (best.el) { await page.click(idOf(best.el)); await sleep(800) }
      const on2 = sq(textOf(await tree('#method-gspay .swiper-slide.on')))
      if (!on2.includes(`(${best.last4})`)) notes.push(`GS Pay 카드 ${best.card} 선택 안 됨`)
    }
    const cost = await total()
    if (cost > 0 && !notes.some(n => /선택 안 됨/.test(n))) quotes.push({ method: 'GS Pay 간편결제', card: best.card, cost, reward: 0, points_used: 0, discount_pct: best.pct, registered: true, allowed: true })
  }
} else notes.push('GS Pay 라디오 ' + g)

// (b) 다른 결제 수단 > 네이버페이
const o = await radio('chk-method-other')
if (o === 'on') {
  const n = await radio('npayChoice')
  if (n === 'on') {
    methods_seen.push('네이버페이')
    const cost = await total()
    if (cost > 0) quotes.push({ method: '네이버페이', card: null, cost, reward: 0, points_used: 0, registered: true, allowed: true })
  } else notes.push('네이버페이 라디오 ' + n)
} else notes.push('다른 결제 수단 라디오 ' + o)

quotes.sort((a, b) => a.cost - b.cost || (a.method === '네이버페이' ? 1 : -1))
return { quotes, base_cost, order_tab: tab, methods_seen, note: notes.join('; ') || null }
