"""무신사머니 잔액 읽기 스크립트(run_js) — 원작자 ops/money_alerts.py 의 MUSINSA_BALANCE_JS 만 떼어 옴.

원작자 money_alerts 는 잔액 알림·인출·문자 알림 모듈까지 끌고 와서, 상품권 채우기에 필요한 잔액 읽기만 옮긴다.
원작자 쪽 값이 바뀌면 같이 맞춘다(원본: upstream/master samba-agent/src/samba_agent/ops/money_alerts.py).
"""

# 결제 완료 후 같은 계정의 마이페이지를 새로 읽는다. 결제 전 견적에서 차감해 추정하지 않는다.
# 이 탭만 닫고 원래 결제 완료 탭을 복원한다. 원가 기록과 결제 재시도에는 관여하지 않는다.
MUSINSA_BALANCE_JS = r'''
const old = (await tabs.list()).find(t => t.active)
let id = null
try {
  id = (String(await tabs.open({url:'https://www.musinsa.com/mypage',profile:PROFILE})).match(/tab (\S+)/)||[])[1]
  if (!id) return JSON.stringify({verified:false})
  await tabs.switch(id)
  try { await page.waitFor('무신사머니',6000) } catch(e) {}
  const tree = String((await page.get({})).tree || '')
  const values = [...tree.matchAll(/^\[\d+\] button "무신사머니\s+([\d,]+)\s*원"/gm)]
    .map(m => Number(m[1].replace(/,/g,'')))
  const unique = [...new Set(values)]
  return JSON.stringify(unique.length===1 && Number.isSafeInteger(unique[0]) && unique[0]>=0
    ? {verified:true,balance:unique[0]} : {verified:false})
} finally {
  if (id) { try { await tabs.close(id) } catch(e) {} }
  if (old) { try { await tabs.switch(old.id) } catch(e) {} }
}
'''
