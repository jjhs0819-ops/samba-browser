// 롯데온 로그인 여부(2026-12-21) — 로봇은 롯데온에 아이디·비번을 넣지 않는다(sources.yaml manual_login). 확인만 한다.
// 회원 전용 페이지(주문/배송 내역)를 열어 로그인 페이지로 넘어가면 비로그인, '주문/배송 내역'이 보이면 로그인.
// 아무것도 누르지 않는다. 반환 {signed_in, note}
const opened = await tabs.open({ ...(args.profile ? { profile: args.profile } : {}), url: 'https://www.lotteon.com/p/order/mylotte/orderDeliveryList' })
const tabId = (String(opened).match(/tab (\S+)/) || [])[1] || null
if (tabId) { try { await tabs.switch(tabId) } catch (e) {} }
const done = r => { if (tabId) { return tabs.close(tabId).catch(() => {}).then(() => r) } return r }
try { await page.waitFor(/주문\/배송 내역|로그인|아이디/, 15000) } catch (e) {}
const url = String(await page.url() || '')
if (/\/login|member\/login|loginForm/i.test(url)) return done({ signed_in: false, note: 'login page' })
const tx = String(((await page.get({})).tree || '').split('PAGE TEXT')[1] || '').replace(/\s+/g, ' ')
if (/주문\/배송 내역/.test(tx) && !/아이디\s*비밀번호|로그인 상태 유지/.test(tx)) return done({ signed_in: true, note: null })
return done({ signed_in: false, note: /로그인/.test(tx) ? 'login form shown' : 'unknown page' })
