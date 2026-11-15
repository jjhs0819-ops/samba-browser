// GS샵 주문서 배송메모 — '수령장소' #dlvPickMsgCntnt0(한글 20자 상한)에 고객 메모(라자다 해외묶음번호 등)를 그대로 넣고 되읽는다.
// 20자를 넘으면 앞 20자만 넣는다(사장님 11-16: 잘리면 잘리는 대로). 단 라자다 해외묶음번호류는 자르면 안 되니 ok:false. args: memo, tab, profile · 반환 {ok,memo,order_tab,note}
const OF = /gsshop\.com\/ord\/ordsht\//
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
let memo = String(args.memo || '').trim()
const fail = (note, x) => ({ ok: false, memo: null, note, ...(x || {}) })
if (!memo) return fail('memo missing')
let cut = null
if (memo.length > 20) { if (/LAZADA|G2L|\d{6,}/i.test(memo)) return fail(`메모 ${memo.length}자 — 번호 메모라 자를 수 없음`); cut = memo.length; memo = memo.slice(0, 20) }
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const box = async () => linesOf(await tree('#dlvPickMsgCntnt0'))[0]
let b = await box()
if (!b) return fail('수령장소 칸(#dlvPickMsgCntnt0) 없음', { order_tab: tab })
await page.type(parseInt(b.slice(1)), memo, false); await sleep(300)
b = await box()
const got = valOf(b)
if (got !== memo) return fail(`되읽기 다름(${got.length}자)`, { order_tab: tab, memo: got })
return { ok: true, memo: got, order_tab: tab, note: cut ? `메모 ${cut}자 → 앞 20자만 입력` : null }
