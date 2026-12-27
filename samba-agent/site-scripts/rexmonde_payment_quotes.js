// 렉스몬드 주문서 견적 — 제휴카드(롯데카드) 일시불 한 줄. 금액은 '최종 결제금액'(제휴 1% 할인·배송비 반영). 아무것도 누르지 않는다.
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
// 주문서 탭: args.tab 이 있으면 그 탭, 없으면 하나뿐일 때만
async function pickForm() {
  const c = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
  if (c.length !== 1) return null
  await tabs.switch(c[0].id)
  await page.waitFor(/주문\/결제\(\d+품목\)/, 8000)
  return c[0].id
}
const id = await pickForm()
if (!id) return { quotes: [], base_cost: null, note: 'order form not found' }
const f = await form()
if (f.count !== 1 || f.items.length !== 1 || f.items[0].qty !== 1 || !f.total) return { quotes: [], base_cost: null, order_tab: id, note: 'order form mismatch' }
if (f.v('card_type') !== '롯데카드') return { quotes: [], base_cost: f.total, order_tab: id, note: '결제수단이 롯데카드가 아님: ' + f.v('card_type') }
return { quotes: [{ method: '카드', card: '롯데카드', cost: f.total, reward: 0, points_used: 0 }], base_cost: f.total, order_tab: id }
