// 교차 견적 모드(GS샵 → 무신사, 2026-11-19): 인자에 {query, keys[]} 가 오면 품번으로 무신사를 검색하고, 검색 결과마다
// goods-detail 의 styleNo 가 품번 키로 시작하고 꼬리가 색 코드(2자 이하)인 상품만 후보로 둔다(무신사 상품명엔 품번이 없다).
// 브랜드(한글·영문) 불일치·품절·앱/오프라인 전용·래플은 뺀다. 후보는 판매가 싼 순서. 결제·장바구니 없음, 연 탭은 닫는다.
// 인자 {query, keys[], brand, option?, profile?}  반환 {found, product_url, name, model, style_no, price, candidates[], note}
// 인자에 keys 가 없으면 아래 예전 모드(29CM → 무신사, source_url) 그대로.
if (args && args.query && args.keys) {
  const K = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
  const NB = s => String(s || '').toUpperCase().replace(/\([^)]*\)/g, '').replace(/[^A-Z0-9가-힣]/g, '')
  const keys = (Array.isArray(args.keys) ? args.keys : String(args.keys).split(',')).map(K).filter(k => k.length >= 6 && /\d/.test(k))
  const q = String(args.query || '').trim()
  const bk = NB(args.brand)
  const R = { found: false, product_url: null, name: null, model: null, style_no: null, price: null, candidates: [], note: null }
  if (!q || !keys.length) return { ...R, note: '품번 없음 — 교차 안 함' }
  const pf = args.profile ? { profile: args.profile } : {}
  const own = []
  const open = async u => { const id = (String(await tabs.open({ ...pf, url: u })).match(/tab (\S+)/) || [])[1]; if (id) { own.push(id); await tabs.switch(id) } }
  const closeAll = async () => { for (const id of own) { try { await tabs.close(id) } catch (e) {} } }
  try {
    await open('https://www.musinsa.com/search/goods?gf=A&keyword=' + encodeURIComponent(q))
    let ids = []
    for (let i = 0; i < 4; i++) {
      await sleep(i ? 1500 : 3000)
      const ttl = String(await page.title() || '')
      if (/총 0건/.test(ttl)) return { ...R, note: '무신사 검색 결과 없음: ' + q }
      const t = String((await page.get({ selector: 'a[href*="/products/"]' })).tree)
      ids = [...new Set([...t.matchAll(/musinsa\.com\/products\/(\d+)/g)].map(m => m[1]))]
      if (ids.length) break
    }
    if (!ids.length) return { ...R, note: '무신사 검색 결과를 못 읽음: ' + q }
    const J = (tx, k) => (tx.match(new RegExp('"' + k + '"\\s*:\\s*"([^"]*)"')) || [])[1] || ''
    const B = (tx, k) => new RegExp('"' + k + '"\\s*:\\s*true').test(tx)
    const cands = []
    let noBrand = 0, bad = 0, other = 0, unread = 0
    for (const no of ids.slice(0, 6)) {
      await open('https://goods-detail.musinsa.com/api2/goods/' + no + '?goodsSaleType=SALE')
      let tx = ''
      for (let i = 0; i < 12; i++) { await sleep(700); tx = String((await page.get({ interactive: false })).tree); if (/"styleNo"\s*:\s*"/.test(tx)) break }
      const sn = K(J(tx, 'styleNo'))
      if (!sn) { unread++; continue }
      const key = keys.find(k => sn.startsWith(k) && sn.length - k.length <= 2)
      if (!key) { other++; continue }
      const bn = NB(J(tx, 'brandName')), be = NB(J(tx, 'brandEnglishName'))
      if (bk && ![bn, be].some(b => b.length >= 2 && (b.includes(bk) || bk.includes(b)))) { noBrand++; continue }
      if (B(tx, 'isOutOfStock') || B(tx, 'isAppGoods') || B(tx, 'isOfflineGoods') || B(tx, 'isRaffle')) { bad++; continue }
      const price = parseInt((tx.match(/"salePrice"\s*:\s*(\d+)/) || [])[1] || '0', 10)
      cands.push({ product_url: 'https://www.musinsa.com/products/' + no, name: J(tx, 'goodsNm'), model: key, style_no: sn, price })
    }
    cands.sort((a, b) => (a.price || 9e9) - (b.price || 9e9))
    R.candidates = cands.slice(0, 5)
    if (!cands.length) return { ...R, note: `무신사 품번 ${keys[0]} 일치 상품 없음(검색 ${ids.length}건, 다른 품번 ${other}${noBrand ? ', 브랜드 불일치 ' + noBrand : ''}${bad ? ', 품절·전용상품 ' + bad : ''}${unread ? ', 상세 못 읽음 ' + unread : ''})` }
    const top = cands[0]
    return { ...R, found: true, product_url: top.product_url, name: top.name, model: top.model, style_no: top.style_no, price: top.price, note: cands.length > 1 ? `같은 품번 ${cands.length}건(색 포함) — 판매가 최저` : null }
  } finally { await closeAll() }
}
const A=(typeof args!=='undefined'&&args)||{}
const src=A.source_url||A.sourceUrl||A.url||''
const out={found:false,product_url:null,name:null,model:null}
function N(s){return (s||'').toUpperCase().replace(/[^A-Z0-9가-힣]+/g,'')}
async function tree(q){let t='';for(let i=0;i<6;i++){try{t=((await page.get({query:q}))||{}).tree||''}catch(e){t=''}if(t.length>400)break;await sleep(1500)}return t}
// 1) 원본 상품 페이지 읽기
await tabs.open({url:src});await sleep(3000)
const st=await tree('브랜드 상품명 품번 가격')
const title=(((st.match(/TITLE:\s*([^\n]+)/)||[])[1])||'').split(' - ')[0].trim()
// 품번(모델코드) 추출: [CODE] / _CODE / 라벨형
let model=((title.match(/\[([A-Za-z0-9\-]{5,})\]/)||[])[1])||((title.match(/_([A-Za-z]{2}\d{2,}[A-Za-z0-9]{3,})$/)||[])[1])||''
if(!model){const m=st.match(/(?:품번|모델\s*번호|상품\s*코드|스타일\s*(?:넘버|번호))\s*[:：]?\s*([A-Za-z0-9\-]{5,})/);if(m)model=m[1]}
// 상품명 / 색상 분리
let base=title.replace(/\[[^\]]*\]/g,' ').replace(/\s+/g,' ').trim()
let color=''
const um=base.match(/[_·]\s*([^_·]+)$/)
if(um){color=um[1].trim();base=base.replace(/[_·]\s*[^_·]+$/,'').trim()}
base=base.replace(/[,\s]+$/,'')
// 브랜드 추출
let brand=''
const bm=st.match(/([가-힣A-Za-z0-9&.\s]{2,30}?)\s*브랜드(?:알림|홈|정보)/)
if(bm)brand=(bm[1].trim().split(/\s+/)[0]||'')
if(!brand){const b2=st.match(/브랜드\s*[:：]\s*([^\s]{2,20})/);if(b2)brand=b2[1]}
async function search(k){
  if(!k||!k.trim())return ''
  await tabs.open({url:'https://www.musinsa.com/search/goods?keyword='+encodeURIComponent(k.trim())})
  await sleep(3500)
  const t=await tree('검색 결과 상품 목록')
  const i=t.indexOf('장바구니'),j=t.indexOf('추천 상품')
  return (i>=0?(j>i?t.slice(i,j):t.slice(i)):t)
}
async function openHit(labels){
  for(const lab of labels){
    if(!lab)continue
    try{await page.clickText(lab)}catch(e){continue}
    await sleep(3000)
    const u=await page.url()
    if(/musinsa\.com\/(products|app\/goods)\//.test(u)){
      const tt=(((await tree('상품명')).match(/TITLE:\s*([^\n]+)/)||[])[1]||'').split(' - ')[0].trim()
      return {u,tt}
    }
  }
  return null
}
const labels=[title,base+'_'+color,base].filter(Boolean)
// 2) 품번 우선 검색
let body=''
if(model){
  body=await search(model)
  if(body&&!/검색 결과가 없습니다/.test(body)&&N(body).includes(N(model))){
    const h=await openHit([model,...labels])
    if(h){out.found=true;out.product_url=h.u;out.name=h.tt||title;out.model=model;return out}
  }
}
// 3) 브랜드+상품명 검색
const kws=[]
if(brand)kws.push(brand+' '+base)
kws.push(base)
if(brand)kws.push(brand+' '+base.split(/\s+/).slice(0,3).join(' '))
for(const k of kws){
  body=await search(k)
  if(!body||/검색 결과가 없습니다/.test(body))continue
  const nb=N(body)
  if(model&&nb.includes(N(model))){
    const h=await openHit([...labels,model])
    if(h){out.found=true;out.product_url=h.u;out.name=h.tt||title;out.model=model;return out}
  }
  if(N(base).length>=8&&nb.includes(N(base))){
    const h=await openHit(labels)
    if(h){
      const nt=N(h.tt)
      if(nt.includes(N(base))){
        out.found=true;out.product_url=h.u;out.name=h.tt
        out.model=((h.tt.match(/\[([A-Za-z0-9\-]{5,})\]/)||[])[1])||model||null
        return out
      }
    }
  }
}
out.model=null
return out