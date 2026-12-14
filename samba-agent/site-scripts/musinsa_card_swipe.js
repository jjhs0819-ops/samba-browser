// 무신사 주문서 무신사페이 카드 줄을 끌어 args.card('현대카드 (250*)')를 맨 앞(선택된 카드)에 둔다(2026-12-14). 결제하기는 누르지 않는다.
// 맨 앞 카드 = 마지막으로 결제한 카드라 타일 결제(농협 등) 뒤엔 넥슨 카드가 뒤로 밀린다. 카드는 클릭으로 안 넘어가고 끌기로만 넘어간다.
// 카드 줄은 놓은 자리에 멈춘다(실기 12-14) — 화면 안에 보이는 카드 글자를 잡아 목표 쪽으로 끌고, 목표가 보이면 맨 앞 자리로 끈다.
// 탭은 args.tab, 없으면 레인에 하나뿐인 무신사 주문서. 반환 {ok, active, cost(총 결제 금액), moves, note}
const nz = s => String(s || '').replace(/\s+/g, ' ').trim()
const OF = /musinsa\.com\/order\/order-form/
const get = async o => { for (let i = 0; i < 6; i++) { try { return (await page.get(o)).tree } catch (e) { await sleep(600) } } return '' }
const txt = async () => nz((await get({})).split('PAGE TEXT:')[1])
const ofs = (await tabs.list()).filter(t => OF.test(t.url || ''))
const tab = args.tab ? ofs.find(t => t.id === String(args.tab)) : ofs.length === 1 ? ofs[0] : null
if (!tab) return { ok: false, note: ofs.length ? `order forms ${ofs.length} open — pass args.tab` : 'no order form' }
await tabs.switch(tab.id)
const lab = nz(args.card)
if (!lab) return { ok: false, note: 'no card' }
const key = lab.replace(/\*?\)$/, '')
const active = async () => nz(nz((await get({ selector: '[class*=swiper-slide-active]' })).split('PAGE TEXT:')[1]).replace(/할인 적용 중/g, ' ').replace(/(신용카드|체크카드).*$/, ''))
// 무신사페이가 선택돼 있어야 카드 줄이 보인다
if (!(await txt()).includes('무신사페이 결제')) {
  const l = (await get({ interactive: 1 })).split('\n').find(x => /^\[\d+\] radio "무신사페이/.test(x))
  if (!l) return { ok: false, note: '무신사페이 없음' }
  await page.click(parseInt(l.slice(1)))
  await sleep(1200)
}
const xOf = async nm => {
  const id = await page.idOfExact(nm, 0)
  const m = id < 0 ? null : String(await page.ancestorsOf(id)).match(/^\S+ (-?\d+),/)
  return m ? [id, +m[1]] : null
}
const labs = async () => {
  const t = await txt(), sec = t.slice(t.indexOf('결제 수단'), t.indexOf('결제 금액 상품 금액'))
  return [...sec.matchAll(/([가-힣A-Za-z0-9 ]{2,30}?)\s*\((\d{3,4}\*?)\)\s*(?:할인 적용 중\s*)?(?:신용|체크)카드/g)]
    .map(m => nz(m[1].split(/혜택 관리|혜택 받기|추가 할인|적립|일시불|관리/).pop()) + ` (${m[2]})`)
}
let home = null, moves = 0
for (let i = 0; i < 14; i++) {
  const ac = await active()
  if (ac.startsWith(key)) {
    const t = await txt(), m = t.slice(t.lastIndexOf('결제 금액 상품 금액')).match(/총 결제 금액\s*(?:\d+%\s*)?([\d,]+)\s*원/)
    return { ok: true, active: ac, cost: m ? parseInt(m[1].replace(/,/g, ''), 10) : null, moves, note: null }
  }
  const xs = []
  for (const l of await labs()) { const p = await xOf(l); if (p) xs.push({ l, id: p[0], x: p[1] }) }
  const t = xs.find(e => e.l === lab), a = xs.find(e => e.l === ac)
  if (!t) return { ok: false, active: ac, moves, note: 'card not on list: ' + xs.map(e => e.l).join(', ') }
  if (!a) return { ok: false, active: ac, moves, note: 'active card not found' }
  if (home === null) home = a.x > 40 && a.x < 400 ? a.x : 189
  // 잡을 수 있는 카드 = 글자 가운데(x+47)가 카드 줄 안(140~600). 줄 밖을 누르면 안 끌린다(실기: 오른쪽 끝 646 은 안 됨)
  const R = t.x > a.x, vis = xs.filter(e => e.x + 47 > 140 && e.x + 47 < 600)
  // 목표가 보이면 맨 앞 자리(home)로, 아니면 100px 넘게 끌 수 있는 카드를 잡아 반대쪽 끝까지(손가락 10~740).
  // 오른쪽으로는 740 까지 끌어야 앞 카드 글자가 줄 안으로 들어온다(카드 간격 528, 실기 12-14)
  const far = e => R ? 10 - (e.x + 47) : 740 - (e.x + 47)
  const g = vis.includes(t) ? t : vis.sort((p, q) => R ? q.x - p.x : p.x - q.x).find(e => Math.abs(far(e)) >= 100)
  if (!g) return { ok: false, active: ac, moves, note: 'no visible card to grab' }
  let dx = g === t ? home - g.x : far(g)
  // 목표가 거의 맨 앞인데 아직 선택 전이면 왼쪽으로 조금 더 민다(줄 왼쪽 끝을 넘어야 선택된다)
  if (Math.abs(dx) < 30) dx = g === t && moves < 12 ? -40 : 0
  if (!dx) return { ok: false, active: ac, moves, note: 'target at front but not selected' }
  const r = await page.drag(g.id, dx, 0)
  if (r !== 'ok') return { ok: false, active: ac, moves, note: 'drag ' + r }
  moves++
  await sleep(1200)
}
return { ok: false, active: await active(), moves, note: 'card not reached' }
