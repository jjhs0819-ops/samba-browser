// GS샵 주문서 배송메모 — 11-26 개편. '상품을 받을 장소'(#receiptPlaceBtn0) → '기타(직접입력)'(#sctDlvPicMsg0_4) →
// #dlvPickMsgCntnt0(한글 20자 상한)에 고객 메모를 넣고 되읽는다. 20자를 넘으면 앞 20자만(사장님 11-16).
// 라자다 해외묶음번호류는 자르면 안 되니 ok:false. args: memo, tab, profile · 반환 {ok,memo,order_tab,note}
const OF = /gsshop\.com\/(?:ord|mobile)\/ordsht\//i
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const idOf = l => parseInt(String(l).slice(1))
let memo = String(args.memo || '').trim()
const fail = (note, x) => ({ ok: false, memo: null, note, ...(x || {}) })
if (!memo) return fail('memo missing')
let cut = null
if (memo.length > 20) { if (/LAZADA|G2L|\d{6,}/i.test(memo)) return fail(`메모 ${memo.length}자 — 번호 메모라 자를 수 없음`); cut = memo.length; memo = memo.slice(0, 20) }
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
const R = { order_tab: tab }
const box = async () => linesOf(await tree('#dlvPickMsgCntnt0'))[0]
let b = await box()
if (!b || !/기타/.test(textOf(await tree('#receiptPlaceArea0')))) {
  const btn = linesOf(await tree('#receiptPlaceBtn0'))[0]
  if (!btn) return fail('받을 장소 버튼(#receiptPlaceBtn0) 없음', R)
  await page.click(idOf(btn)); await sleep(900)
  let et = null
  for (let i = 0; i < 8 && !et; i++) { et = linesOf(await tree('#sctDlvPicMsg0_4, label[for="sctDlvPicMsg0_4"]')).pop(); if (!et) await sleep(300) }
  if (!et) return fail('기타(직접입력) 선택지 없음', R)
  await page.click(idOf(et)); await sleep(900)
  for (let i = 0; i < 8 && !(b = await box()); i++) await sleep(300)
}
if (!b) return fail('메모 칸(#dlvPickMsgCntnt0) 없음', R)
if (!/기타/.test(textOf(await tree('#receiptPlaceArea0')))) return fail('받을 장소가 기타(직접입력)로 안 바뀜', R)
await page.type(idOf(b), memo, false); await sleep(300)
const got = valOf(await box()) || textOf(await tree('#dlvPickMsgCntnt0'))
if (got !== memo) return fail(`되읽기 다름(${got.length}자)`, { ...R, memo: got })
return { ok: true, memo: got, order_tab: tab, note: cut ? `메모 ${cut}자 → 앞 20자만 입력` : null }
