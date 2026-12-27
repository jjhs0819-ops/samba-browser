// 렉스몬드 주문서에서 결제하기를 눌러 롯데카드 결제창을 연다(실결제 진입). 카드 승인은 하네스가 폰으로 한다.
// 누르기 전에 주문서를 새로 열어 다시 대조한다: 상품 1개·수량 1개·상품·옵션·금액·롯데카드 일시불·받는 곳=사무실. 하나라도 다르면 멈춘다.
// 인자 tab · expect{name,selected,option} · amount · office · profile · dryRun(결제하기 직전에 멈춤)
// --- 주문서 읽기(렉스몬드 공통): 상품 1개·수량 1개, 받는 곳 칸 값 ---
const OF = /rexmonde\.com\/baskets\/order_view/i
const num = s => s ? parseInt(String(s).replace(/[^0-9]/g, ''), 10) || 0 : 0
const flat = s => String(s || '').replace(/\s+/g, '')
const tabId = r => (String(r).match(/tab (\S+)/) || [])[1] || null
async function form() {
  const tr = (await page.get({})).tree, i = tr.indexOf('PAGE TEXT:')
  const head = tr.slice(0, i), tx = tr.slice(i + 10).replace(/\s+/g, ' ')
  const v = n => (head.match(new RegExp('^\\[\\d+\\] \\S+(?: "[^"]*")? name=' + n + ' value="([^"]*)"', 'm')) || [])[1] || ''
  const seg = (tx.split('주문 요약')[1] || '').split('결제수단')[0]
  const items = [...seg.matchAll(/(\[[^\]]+\][^\[\]]+?) 옵션 : (.+?) 수량 : (\d+)개/g)].map(m => ({ name: m[1].trim(), option: m[2].trim(), qty: num(m[3]) }))
  return { head, tx, items, v, count: num((tx.match(/주문\/결제\((\d+)품목\)/) || [])[1]), total: num((tx.match(/최종 결제금액 ([\d,]+)/) || [])[1]) }
}
const sizeOf = o => o.includes(' / ') ? o.slice(o.indexOf(' / ') + 3).trim() : o
// 받는 곳이 사무실(args.office {name,road,detail,zip,phone})과 다섯 칸 모두 같은가 — 다른 칸 이름만 돌려준다(값은 싣지 않는다)
function officeBad(f, o) {
  if (!o || !['name', 'road', 'detail', 'zip', 'phone'].every(k => flat(o[k]))) return ['office args']
  const a = flat(f.v('recv_addr')), r = flat(o.road), at = a.indexOf(r), rest = at < 0 ? '' : a.slice(at + r.length).replace(/^\([^)]*\)/, '')
  const bad = []
  if (flat(f.v('recv_name')) !== flat(o.name)) bad.push('name')
  if (at < 0) bad.push('road')
  else if (rest !== flat(o.detail)) bad.push('detail')
  if (f.v('recv_zip').replace(/\D/g, '') !== String(o.zip).replace(/\D/g, '')) bad.push('zip')
  if (f.v('recv_phone').replace(/\D/g, '') !== String(o.phone).replace(/\D/g, '')) bad.push('phone')
  return bad
}
// 주문서 탭: args.tab 이 있으면 그 탭, 없으면 하나뿐일 때만
async function pickForm() {
  const c = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
  if (c.length !== 1) return null
  await tabs.switch(c[0].id)
  await page.waitFor(/주문\/결제\(\d+품목\)/, 8000)
  return c[0].id
}
const R = { ok: false, method: '카드', popup_url: null, keypad: false }
const fail = (note, why) => ({ ...R, note, ...(why ? { why } : {}) })
const dry = !!args.dryRun && !/^(false|0|no)$/i.test(String(args.dryRun))
const old = await pickForm()
if (!old) return fail('order form not found')
// 서버의 '고른 쇼핑백'이 그 사이 바뀌었으면 옛 주문서로 다른 상품이 결제될 수 있다 — 새로 연 주문서로 결제한다
const id = tabId(await tabs.open({ ...(args.profile ? { profile: args.profile } : {}), url: 'https://www.rexmonde.com/baskets/order_view' }))
if (!id) return fail('order form reopen failed')
await tabs.switch(id)
await page.waitFor(/주문\/결제\(\d+품목\)/, 10000)
if (!OF.test(await page.url())) return fail('order form gone', (await page.url()).slice(0, 80))
await tabs.close(old)
await tabs.switch(id)
R.order_tab = id
const e = args.expect || {}, want = String(e.selected || e.option || ''), amount = Math.round(Number(args.amount) || 0)
const key = s => String(s || '').normalize('NFKC').replace(/[\s\-_/·,:;.()[\]{}]+/g, '').toLowerCase()
const check = f => {
  const it = f.items[0], code = (String(e.name || '').match(/\(([^()]+)\)\s*$/) || [])[1]
  if (f.count !== 1 || f.items.length !== 1 || it.qty !== 1) return `상품 ${f.count}개·수량 ${it ? it.qty : 0}`
  if (!want || ![key(it.option), key(sizeOf(it.option))].includes(key(want))) return `옵션 ${it.option} != ${want}`
  if (!code || !it.name.includes(code)) return '상품이 다름'
  if (!amount || f.total !== amount) return `금액 ${f.total} != ${amount}`
  if (f.v('card_type') !== '롯데카드') return '롯데카드가 아님'
  if (f.v('card_installment_month') !== '일시불') return '일시불이 아님'
  const bad = officeBad(f, args.office)
  return bad.length ? '받는 곳이 사무실이 아님: ' + bad.join(',') : null
}
const f = await form(), bad = check(f)
if (bad) return fail('order form mismatch', bad)
R.total = f.total
const btn = [...f.head.matchAll(/^\[(\d+)\] link "([\d,]+)원 결제하기"/gm)].find(m => num(m[2]) === amount)
if (!btn) return fail('pay button not found')
if (dry) return { ...R, ok: true, note: 'dry-run: 결제하기 직전에 멈춤' }
await page.click(parseInt(btn[1]))
for (let i = 0; i < 40; i++) {
  const p = (await tabs.list()).filter(t => /lottecard\.co\.kr/.test(t.url || '')).pop()
  if (p) return { ...R, ok: true, popup_url: p.url, pay_window: 'lottecard' }
  await sleep(500)
}
return fail('pay window not opened', (await page.url()).slice(0, 80))
