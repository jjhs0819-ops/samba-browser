// 렉스몬드 상품 스냅샷 — 사이즈를 골라 즉시구매로 주문서까지 연다(결제 없음). 2026-12-27 실화면으로 다시 씀.
// 옵션 목록(#viewOptionName)은 마우스를 올려야 보이지만 숨어 있어도 읽힌다. 품절 사이즈는 목록에 아예 없다.
// 삼바 옵션은 사이즈만이다(상품마다 색이 하나) — 화면 색이 하나면 사이즈만, 여럿이면 '색-사이즈'로 낸다(색을 짐작하지 않는다).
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
const H = 'https://www.rexmonde.com'
const sku = String(args.sku || '')
const no = /^\d+$/.test(sku) ? sku : (sku.match(/[?&]no=(\d+)/) || [])[1]
if (!no) return { options: [], error: 'no_product', note: 'no product number: ' + sku.slice(0, 60) }
if (Number(args.qty) > 1) return { options: [], note: '수량 2개 이상은 사람이 산다' }
const prof = args.profile ? { profile: args.profile } : {}
for (const x of await tabs.list()) if (OF.test(x.url || '')) { try { await tabs.close(x.id) } catch (e) {} }
const tid = tabId(await tabs.open({ ...prof, url: `${H}/products/view?no=${no}` }))
if (tid) await tabs.switch(tid)
await page.waitFor('즉시구매', 10000)
const product_url = await page.url()
const top = (await page.get({})).tree
const name = ((top.match(/^TITLE: (.+)$/m) || [])[1] || '').replace(/\s*\|\s*렉스몬드\s*$/, '').trim()
const base = { already_ordered: null, existing_order_no: null, coupons: {}, methods: [], cost: null, margin_pct: null, product_url, product_no: no, product_name: name, selected: null, product_tab: tid }
if (!top.includes('LOGOUT')) return { ...base, options: [], error: 'login_required', note: '로그인 필요' }
if (!product_url.includes('no=' + no)) return { ...base, options: [], note: '다른 상품으로 이동: ' + product_url.slice(0, 80) }

const cell = async (r, c) => ((await page.get({ selector: `#viewOptionName tr[name=selectOption]:nth-child(${r}) td:nth-child(${c})` })).tree.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const rows = []
for (let r = 1, miss = 0; r <= 60 && miss < 2; r++) {
  const color = await cell(r, 1), size = await cell(r, 2)
  if (!size) { miss++; continue }
  miss = 0
  rows.push({ r, color, size })
}
const one = new Set(rows.map(x => x.color)).size <= 1
const opts = rows.map(x => ({ ...x, label: one ? x.size : `${x.color}-${x.size}` }))
const options = opts.map(o => o.label)
const key = s => String(s || '').normalize('NFKC').replace(/^\s*옵션\d*\s*[::]\s*/, '').replace(/[\s\-_/·,:;.()[\]{}]+/g, '').toLowerCase()
const want = String(args.size || '').trim()
const hit = want ? opts.filter(o => key(o.label) === key(want)) : opts.length === 1 ? opts : []
if (hit.length !== 1) return { ...base, options, note: `size not available: ${want}` }
const pick = hit[0]

// 최근 3일 주문내역에 같은 상품·같은 옵션이 취소되지 않고 있으면 이미 산 것(최신 것부터). 못 읽으면 사지 않는다
const code = (name.match(/\(([^()]+)\)\s*$/) || [])[1] || name
const lt = tabId(await tabs.open({ ...prof, url: H + '/mypage/order_list' }))
if (lt) await tabs.switch(lt)
await page.waitFor(/주문번호 \d+|주문하신 내역이 없습니다/, 8000)
const ol = ((await page.get({})).tree.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
if (lt) await tabs.close(lt)
const heads = [...ol.matchAll(/(\d{4})\.(\d\d)\.(\d\d) 주문번호 (\d+)/g)]
if (!heads.length && !ol.includes('주문하신 내역이 없습니다')) return { ...base, options, note: '주문내역을 못 읽어 중복 확인 못 함' }
for (let i = 0; i < heads.length; i++) {
  const m = heads[i], blk = ol.slice(m.index, i + 1 < heads.length ? heads[i + 1].index : m.index + 1500)
  const age = Date.now() - new Date(`${m[1]}-${m[2]}-${m[3]}T00:00:00+09:00`).getTime()
  if (age < 4 * 864e5 && blk.includes(code) && blk.includes(` ${pick.color}-${pick.size} `) && !/주문취소 완료|취소완료|취소 완료/.test(blk))
    return { ...base, options, already_ordered: true, existing_order_no: m[4], note: '최근 주문내역에 같은 상품·옵션' }
}

await tabs.switch(tid)
const sel = await page.idOf('구매하려는 색상', 0)
if (sel >= 0) { await page.click(sel); await sleep(600) }
let td = -1
for (let n = 0; n < 12 && td < 0; n++) {
  const i = await page.idOfExact(pick.size, n)
  if (i === -1) break
  if ((await page.ancestorsOf(i)).includes('viewOptionName')) td = i
}
const chosen = async () => ((await page.get({ selector: '#CateOptionName' })).tree.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const label = `${pick.color}-${pick.size}`
// 선택지가 하나뿐이면 사이트가 스스로 골라 둔다 — 또 누르면 두 줄이 된다
if (await chosen() !== label) {
  if (td < 0) return { ...base, options, note: '옵션 칸을 못 찾음' }
  await page.click(td)
  await sleep(1200)
}
if (await chosen() !== label) return { ...base, options, note: `옵션이 안 골라짐: ${(await chosen()).slice(0, 40)}` }
const buy = ((await page.get({})).tree.match(/^\[(\d+)\] button "즉시구매"/m) || [])[1]
if (!buy) return { ...base, options, note: '즉시구매 버튼 없음' }
await page.click(parseInt(buy))
// 상품 화면에도 '최종 결제금액' 글자가 있다 — 주소가 주문서로 바뀔 때까지 기다린다
for (let i = 0; i < 40 && !OF.test(await page.url()); i++) await sleep(300)
if (!OF.test(await page.url())) return { ...base, options, error: 'no_checkout', note: '주문서로 못 감: ' + (await page.url()).slice(0, 80) }
await page.waitFor(/주문\/결제\(\d+품목\)/, 8000)
const f = await form(), it = f.items[0]
const bad = f.count !== 1 || f.items.length !== 1 ? `상품 ${f.count}개` : it.qty !== 1 ? `수량 ${it.qty}개` : it.option !== `${pick.color} / ${pick.size}` ? `옵션 ${it.option}` : !it.name.includes(code) ? '상품이 다름' : !f.total ? '금액 못 읽음' : null
if (bad) return { ...base, product_tab: null, options, order_tab: tid, error: 'order_form_mismatch', note: '주문서 불일치: ' + bad }
return { ...base, product_tab: null, options, already_ordered: false, methods: ['카드'], cost: f.total, reward: 0, qty: 1, selected: pick.label, order_tab: tid, order_item: `${it.name} ${it.option}` }
