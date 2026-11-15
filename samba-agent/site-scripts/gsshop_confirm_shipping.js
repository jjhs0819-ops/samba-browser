// GS샵 배송지 확정 — 주문서 칸에 바로 넣는 사이트라 따로 저장할 것은 없다. set_shipping 이 넣고 하네스가 업무폰까지
// 채운 주문서 칸을 되읽어 확인만 한다: 받는분 · 전화(010 + 가운데 3~4자리 + 끝 4자리) · 우편번호·도로명+건물번호 ·
// '기본 배송지로 등록' 꺼짐. 2026-11-16 정찰 기준.
// args: name, address, address_detail, profile, tab, name_id, zip_hint · 반환 {ok,name,address,address_detail,zip,order_tab,note}
const OF = /gsshop\.com\/ord\/ordsht\//
const tree = async s => String((await page.get(s ? { selector: s } : {})).tree || '')
const linesOf = tr => tr.split('PAGE TEXT')[0].replace(/\n(?!\[\d+\])/g, ' ').split('\n').filter(l => /^\[\d+\]/.test(l))
const textOf = tr => (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ').trim()
const valOf = l => ((l || '').match(/value="([^"]*)"/) || [])[1] || ''
const norm = s => String(s || '').replace(/[\s()·,-]/g, '')
const key = s => { const m = String(s || '').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g, '$1$2').match(/([가-힣A-Za-z0-9.]*?(?:로|길)(?:\d+(?:번|[가-힣])?길)?)\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/); return m ? m[1] + m[2] : '' }
const fail = (note, x) => ({ ok: false, note, ...(x || {}) })
const name = String(args.name || '').trim(), addr0 = String(args.address || '').trim(), det0 = String(args.address_detail || '').trim()
const n0 = key(addr0) ? null : det0.match(/^\s*(\d+(?:-\d+)?)\s*,?\s*/)
const addr = n0 ? `${addr0} ${n0[1]}` : addr0
const cand = (await tabs.list()).filter(t => OF.test(t.url || '') && (!args.tab || t.id === args.tab))
if (cand.length !== 1) return fail(cand.length ? 'order form ambiguous' : 'no order tab')
const tab = cand[0].id
await tabs.switch(tab)
if (!(await page.waitFor('결제하기', 8000))) return fail('order form not loaded', { order_tab: tab })
const one = async s => linesOf(await tree(s))[0] || ''
const R = { order_tab: tab }
const nm = valOf(await one('#rcvrNm0'))
if (norm(nm) !== norm(name)) return fail('받는분이 넣은 값과 다르다', R)
if (!/010/.test(textOf(await tree('#current_genrlRegonTelno0')))) return fail('전화 앞자리 010 아님', R)
const mid = valOf(await one('#genrlTxnoTelno0')).replace(/\D/g, ''), last = valOf(await one('#genrlDtlTelno0')).replace(/\D/g, '')
if (!/^\d{3,4}$/.test(mid) || !/^\d{4}$/.test(last)) return fail('전화 칸이 비었거나 형식이 다르다', R)
const road = valOf((await one('#roadNmbaseAddr0')) || (await one('#baseAddr0'))), dt = valOf((await one('#roadNmdtlAddr0')) || (await one('#dtlAddr0'))), zip = valOf(await one('#zipCode1_0')).replace(/\D/g, '')
if (!road || key(road) !== key(addr)) return fail('주문서 주소가 넣은 값과 다르다', R)
const hint = String(args.zip_hint || '').replace(/\D/g, '')
if (hint && zip && hint !== zip) return fail(`우편번호 다름 ${zip}`, R)
if (/value="on"/.test(await one('#baseDlvpRegReqFlg0'))) return fail('기본 배송지로 등록이 켜져 있다', R)
return { ok: true, name: nm, address: road, address_detail: dt, zip: zip || null, order_tab: tab, note: null }
