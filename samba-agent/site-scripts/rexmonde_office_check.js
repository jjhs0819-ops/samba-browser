// 렉스몬드 주문서의 받는 곳이 사무실인지 본다(2026-12-27 사용자: 무조건 사무실로 받는다). 아무것도 입력하지 않는다.
// 인자 office {name,road,detail,zip,phone} · tab. 반환 {ok, note(다른 칸 이름), order_tab}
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
const id = await pickForm()
if (!id) return { ok: false, note: 'order form not found' }
const bad = officeBad(await form(), args.office)
return { ok: !bad.length, order_tab: id, note: bad.length ? '다른 칸: ' + bad.join(',') : null }
