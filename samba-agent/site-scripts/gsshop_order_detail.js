// GS샵 주문 상세 읽기(읽기만) — 11-26 개편: mygsshop/myOrderDetail.gs?ordNo={}&ordTyp=S ('주문상세내역'). 옛 ordDtl.gs 는 404.
// args: source_order_no(또는 orderNo), profile · 반환 {source_order_no,status,paid,points_used,reward,card,option,qty,url,note}
const no = String(args.source_order_no || args.orderNo || '').trim()
const R = { source_order_no: no, status: '', paid: 0, points_used: 0, reward: 0, card: '', note: null }
if (!/^\d{8,}$/.test(no)) return { ...R, note: 'no source_order_no' }
const num = s => parseInt(String(s || '').replace(/[^\d]/g, ''), 10) || 0
const url = `https://www.gsshop.com/mygsshop/myOrderDetail.gs?ordNo=${no}&ordTyp=S`
const tid = (String(await tabs.open(args.profile ? { url, profile: args.profile } : { url })).match(/tab (\S+)/) || [])[1]
if (!tid) return { ...R, note: 'tab open failed' }
await tabs.switch(tid)
const close = async () => { try { await tabs.close(tid) } catch (e) {} }
if (!(await page.waitFor(/주문번호|로그인/, 12000))) { await close(); return { ...R, url, note: '주문상세 안 열림' } }
const tr = String((await page.get({})).tree || '')
const t = (tr.split('PAGE TEXT:')[1] || '').replace(/\s+/g, ' ')
if (/login/i.test(String(await page.url())) || !/주문번호/.test(t)) { await close(); return { ...R, url, note: 'login_required' } }
const got = (t.match(/주문번호\s*:?\s*(\d+)/) || [])[1] || ''
if (got && got !== no) { await close(); return { ...R, url, note: `다른 주문번호 ${got}` } }
const status = (t.match(/(결제완료|주문접수|상품준비중|배송준비중|출고완료|배송중|배송완료|취소완료|취소접수|반품[가-힣]*|교환[가-힣]*)/) || [])[1] || ''
const paid = num((t.match(/총\s*결제\s*금액\s*:?\s*([\d,]+)\s*원/) || t.match(/결제금액\s*:?\s*([\d,]+)\s*원/) || [])[1])
const used = num((t.match(/(?:포인트|적립금|상품권)\s*사용\s*:?\s*([\d,]+)/) || [])[1])
const reward = num((t.match(/적립\s*예정[^\d]{0,20}([\d,]+)\s*P/) || [])[1])
const card = ((t.match(/(GS Pay|네이버페이)\s*(?:[\d,]+\s*원)?\s*([가-힣A-Za-z]+카드)/) || []).slice(1).join(' ') || (t.match(/(GS Pay|네이버페이)/) || [])[1] || '').trim()
const option = ((t.match(/\[옵션\s*:\s*([^\]]+)\]/) || t.match(/\S+\s*([^\s]+)\s*수량\s*:/) || [])[1] || '').trim()
const qty = num((t.match(/수량\s*:\s*(\d+)/) || t.match(/[\d,]+원\s*\/\s*(\d+)\s*개/) || [])[1]) || null
await close()
return { ...R, status, paid, points_used: used, reward, card, option, qty, url, note: paid ? null : '결제금액 못 읽음' }
