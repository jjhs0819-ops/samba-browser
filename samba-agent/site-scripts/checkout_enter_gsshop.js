// GS샵 주문서에서 결제창을 연다(실결제 진입). 2026-11-26 개편 주문서(/mobile/ordsht/) 기준 재작성.
// card 글자로 분기: 'GS Pay 간편결제' → #payment-gspay + 카드 슬라이드(#payMeanPrsnlGsPay, Next/Previous slide 로 .on 이동)
//  · '네이버페이' → #payment-method02 + li.npay. 비밀번호·카드 선택은 결제 에이전트가 한다. 별표(대표카드)는 누르지 않는다.
// 안전장치: dryRun 은 결제하기 직전 멈춤. 실결제는 expect(옵션)·amount·tab 없으면 안 누름, 최종결제금액 > amount 면 멈춤,
//  23:50~00:10(KST)엔 안 누름. 결제하기 뒤 ordCfmError.gs 면 결제 실패 확정(돈 안 나감).
// args: card, issuer, profile, dryRun, expect{name,option,selected,product_no}, amount, tab · 반환 {ok,dry,method,card,popup_url,total,order_tab,note}
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const idOf = l => parseInt(String(l).slice(1))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const sq = s => String(s || '').replace(/\s+/g, '')
const finalAmt = t => { const s = sq(t), i = s.lastIndexOf('최종결제금액'); const m = (i >= 0 ? s.slice(i) : s).match(/([\d,]+)원/); return m ? num(m[1]) : 0 }
const OKCARD = /현대|KB|국민|롯데|신한|농협|NH|우리|BC|비씨|삼성/
const card = String(args.card || '').trim(), issuer = String(args.issuer || '').trim()
const gs = /GS\s*Pay|간편결제/i.test(card), np = /네이버/.test(card)
const R = { ok: false, method: gs ? 'GS Pay 간편결제' : np ? '네이버페이' : card, card: null, popup_url: null }
const fail = (note, x) => ({ ...R, note, ...(x || {}) })
const on = v => v != null && v !== false && !/^(false|0|no|)$/i.test(String(v).trim())
const dry = on(args.dryRun) || on(args.dry_run)
let e = args.expect
e = typeof e === 'string' ? { name: e } : e && typeof e === 'object' ? e : {}
const opt = String(e.selected || e.option || '').trim()
const amount = Math.round(Number(args.amount) || 0)
if (!gs && !np) return fail('지원 안 하는 결제수단: ' + card)
if (!dry && !opt) return fail('no expect', { why: 'need option' })
if (!dry && !(amount > 0)) return fail('no amount')
if (!dry && !args.tab) return fail('no tab')
const kst = new Date(Date.now() + 9 * 3600 * 1000), hm = kst.getUTCHours() * 60 + kst.getUTCMinutes()
if (!dry && (hm >= 23 * 60 + 50 || hm < 10)) return fail('23:50~00:10 — 카드 즉시할인 날짜 경계라 결제 보류')
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
R.order_tab = tab
await tabs.switch(tab)
if (!(await page.waitFor('결제하기', 8000))) return fail('order form not loaded')

const radio = async id => {
  const ls = linesOf(await tree(`#${id}, label[for="${id}"]`))
  const inp = ls.find(l => /\] (radio|checkbox) /.test(l)), lab = ls.find(l => /\] label /.test(l))
  if (inp && /value="on"/.test(inp)) return true
  if (!lab && !inp) return false
  await page.click(idOf(lab || inp)); await sleep(700)
  const again = linesOf(await tree(`#${id}`)).find(l => /\] (radio|checkbox) /.test(l))
  return !again || /value="on"/.test(again)
}
// 결제수단
const G = '#payMeanPrsnlGsPay'
if (gs) {
  if (!(await radio('payment-gspay'))) return fail('GS Pay 선택 안 됨')
  const all = []
  for (let k = 1; k <= 12; k++) {
    const t = textOf(await tree(`${G} .swiper-slide:nth-of-type(${k})`))
    if (!t) break
    const m = t.match(/([^\s()]*카드)\s*\(\s*(\d{4})\s*\)/)
    if (m) all.push({ k, card: `${m[1]}(${m[2]})`, last4: m[2], pct: num((t.match(/(\d+)\s*%\s*즉시\s*할인/) || [])[1]), t })
  }
  const ok = all.filter(s => OKCARD.test(s.card) && !/무신사\s*\S*카드\s*\(/.test(s.t))
  const d4 = (issuer.match(/\d{4}/) || [])[0], iname = issuer.replace(/\(.*$/, '').replace(/카드$/, '').trim()
  const pool = d4 ? ok.filter(s => s.last4 === d4) : iname ? ok.filter(s => s.card.includes(iname)) : ok
  const onK = async () => { const t = sq(textOf(await tree(`${G} .swiper-slide.on`))); const s = all.find(x => t.includes(`(${x.last4})`)); return s ? s.k : 0 }
  const cur0 = await onK()
  const best = pool.sort((a, b) => b.pct - a.pct || (b.k === cur0) - (a.k === cur0) || a.k - b.k)[0]
  if (!best) return fail(`GS Pay 카드 없음(issuer ${issuer || '-'}; ${all.map(s => s.card).join(',')})`)
  for (let i = 0; i < 12 && (await onK()) !== best.k; i++) {
    const cur = await onK()
    const nav = linesOf(await tree(G)).find(l => new RegExp(`\\] button "${cur > best.k ? 'Previous' : 'Next'} slide"`).test(l))
    if (!nav) break
    await page.click(idOf(nav)); await sleep(700)
  }
  if ((await onK()) !== best.k) return fail(`GS Pay 카드 ${best.card} 선택 안 됨`)
  R.card = best.card
} else {
  if (!(await radio('payment-method02'))) return fail('다른 결제 수단 선택 안 됨')
  const npL = linesOf(await tree('#payMeanPrsnlOther li.npay')).find(l => /네이버페이/.test(l))
  if (npL && !linesOf(await tree('#payMeanPrsnlOther li.npay.on')).length) { await page.click(idOf(npL)); await sleep(800) }
  if (!linesOf(await tree('#payMeanPrsnlOther li.npay.on')).length && !/네이버페이/.test(textOf(await tree('#payMeanPrsnlOther li.on')))) return fail('네이버페이 선택 안 됨')
}
await sleep(800)
// 동의 — '위 주문의 상품, 가격, 할인, 배송정보에 동의합니다.'(#order_ok_chk_all)
if (!(await radio('order_ok_chk_all'))) return fail('주문 동의 안 켜짐')

// 누르기 직전 재판독 — 옵션·상품번호·받는분·최종결제금액
const t1 = textOf(await tree())
if (opt && !/^단일$/.test(opt) && !sq(t1).includes(sq(opt))) return fail('order form mismatch', { why: `option ${opt} 없음` })
const pno = String(e.product_no || '').trim()
const pids = [...new Set((String(await page.find('prdid=')).match(/prdid=\d+/g) || []).map(s => s.slice(6)))]
if (pno && pids.length && !pids.includes(pno)) return fail('order form mismatch', { why: `product ${pids.join(',')} != ${pno}` })
if (!textOf(await tree('#rcvrNm0')).trim()) return fail('받는분 비었음')
const total = finalAmt(textOf(await tree('#ord-floating')))
R.total = total
if (!(total > 0)) return fail(`total ${total}`)
if (amount > 0 && total > amount) return fail(`total ${total} > expected ${amount}`)
const pay = linesOf(await tree('#btn_order_sheet_payment2'))[0]
if (!pay) return fail('pay button not found')
if (dry) return { ...R, ok: true, dry: true, order_button: idOf(pay), note: 'dryRun: 결제하기 전 멈춤' }

const before = new Set((await tabs.list()).map(t => t.id))
await page.click(idOf(pay))
const host = gs ? /kbstar\.com|wpay|kbpay/i : /pay\.naver\.com|naver\.com/
let popup = null, err = null, done = null
// GS Pay 는 결제창 없이 바로 주문완료(ordFsh.gs?ordNo=)로 가기도 한다 — 결제된 것이라 실패로 넘기면 안 된다(실기 11-17 80628B)
for (let i = 0; i < 40 && !popup && !err && !done; i++) {
  await sleep(300)
  const ls = await tabs.list()
  popup = ls.find(t => !before.has(t.id) && host.test(t.url || '')) || null
  err = ls.find(t => /ordCfmError\.gs/.test(t.url || '')) || null
  done = ls.find(t => t.id === tab && /ordFsh\.gs\?[^#]*ordNo=\d/.test(t.url || '')) || null
}
if (done && !popup && !err) { await tabs.switch(done.id); return { ...R, ok: true, paid_direct: true, order_tab: done.id, note: '결제창 없이 주문완료로 바로 감' } }
if (err) { await tabs.switch(err.id); const t = textOf(await tree()); return fail('결제 실패 확정(ordCfmError, 결제 안 됨): ' + ((t.match(/사유\s*:?\s*([^.]{0,80})/) || [])[1] || t.slice(0, 80)), { error: 'pay_failed' }) }
// 개편 뒤 GS Pay 결제창이 주문서 안 iframe 으로 뜰 수도 있다(미실측) — 그 프레임 호스트가 보이면 결제창으로 본다
if (!popup) { const fh = (String((await page.get({})).tree || '').match(/\[frame \d+: ([^\]]*(?:kbstar|wpay|kbpay|naver)[^\]]*)\]/i) || [])[1]; if (fh) return { ...R, ok: true, popup_url: 'frame:' + fh, note: '결제창(주문서 안 프레임) — 키패드 대기' } }
if (!popup) return fail('no payment popup @ ' + String(await page.url()).replace(/^https?:\/\//, '').split('?')[0].slice(0, 60))
await tabs.switch(popup.id)
return { ...R, ok: true, popup_url: popup.url, note: gs ? 'GS Pay 결제창 — 키패드 대기' : '네이버페이 결제창' }
