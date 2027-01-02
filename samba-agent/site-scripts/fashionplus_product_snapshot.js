// 패플 스냅샷(결제 없음)
const H='https://www.fashionplus.co.kr'
const OF=/fashionplus\.co\.kr\/order\/\d+(?:[?#]|$)/
const num=s=>parseInt(String(s||'').replace(/[^\d]/g,''),10)||0
const tabId=r=>(String(r).match(/tab (\S+)/)||[])[1]
const lines=async q=>(await page.get(q?{selector:q}:{})).tree.split('PAGE TEXT')[0].split('\n').filter(l=>/^\[\d+\]/.test(l))
const text=async q=>((await page.get(q?{selector:q}:{})).tree.split('PAGE TEXT:')[1]||'').replace(/\s+/g,' ')
const norm=s=>String(s||'').toLowerCase().replace(/\[품절\]/g,'').replace(/[\s/·,()_-]+/g,'')
const dup=s=>String(s||'').replace(/\(([^()]+)\)\s+\1\s*$/i,'($1)')
const P=args.profile?{profile:args.profile}:{}
const sku=String(args.sku||'').trim()
const want=String(args.size||'').trim()
const qty=Math.max(1,parseInt(args.qty)||1)
if(!args.keepOrderTabs) for(const x of await tabs.list()) if(OF.test(x.url||'')){try{await tabs.close(x.id)}catch(e){}}
let pno=(sku.match(/goods\/detail\/(\d+)/)||[])[1]||(/^\d{6,}$/.test(sku)?sku:null)
const url=pno?`${H}/goods/detail/${pno}`:/^https?:/.test(sku)?sku:`${H}/search/goods/result?searchWord=${encodeURIComponent(sku)}`
const tid=tabId(await tabs.open({...P,url}))
if(tid)await tabs.switch(tid)
if(!pno){
await page.waitFor(/goods\/detail\/\d+|검색 결과/,9999)
const m=(await lines()).map(l=>l.match(/href=\/goods\/detail\/(\d+)/)).find(Boolean)
if(!m)return {options:[],error:'no_product',note:'no result',product_tab:tid}
pno=m[1]
await page.click(parseInt((await lines()).find(l=>l.includes('/goods/detail/'+pno)).slice(1)))
}
await page.waitFor('바로 구매',9999)
const product_url=`${H}/goods/detail/${pno}`,product_name=String(await page.title()).replace(/\s*-\s*패션플러스\s*$/,'').trim()
const base={already_ordered:null,existing_order_no:null,coupons:{},methods:[],cost:null,product_url,product_no:pno,product_name,selected:null,product_tab:tid}
const t0=await text()
if(!/로그아웃/.test(t0)&&/로그인/.test(t0)) return {...base,options:[],error:'login_required',note:'로그인 필요'}
const label=s=>String(s).replace(/\s+[\d,]+\s*원?\s*(\(\d+개\))?\s*$/,'').trim()
const OL='.m__option-list li',I=l=>parseInt(l.slice(1))
const rd=async(x,p)=>{let L=[];for(let i=0;i<10&&!L.length;i++){if(i)await sleep(900);L=(await lines(OL+' button')).filter(l=>/\] button "/.test(l)&&!x.has(I(l)))}
const sd=new Set((await lines(OL+'.__option-soldout button')).map(I)),seen=new Set(),o=[]
for(const l of L){const raw=l.match(/"([^"]*)"/)[1],t=label(raw);if(seen.has(t))continue;seen.add(t);o.push({id:I(l),t:p+t,s:p&&t,sold:sd.has(I(l))||/품절/.test(raw)})}
return [o,L]}
let [opts,optLines]=await rd(new Set(),'')
if(want&&(await page.idOf('옵션2'))>=0){const w=norm(want),c=opts.filter(o=>!o.sold&&(w.startsWith(norm(o.t))||opts.length<2)).sort((a,b)=>b.t.length-a.t.length)[0]
if(c&&norm(c.t)!==w){await page.click(c.id);const [o2]=await rd(new Set(optLines.map(I)),c.t+' ');if(o2.length)opts=o2}}
if(!opts.length){
const li=(await text(OL)).trim()
const one=li?label(li.split(/(?<=\))\s+/)[0].split(/\s+\d{1,3}(?:,\d{3})+/)[0].replace(/\s*\(\d+개[^)]*\)/,'').replace(/^(.+?) \S+ \1( .*)?$/,'$1')):''
if(one) opts.push({id:-1,t:one,sold:/품절/.test(li)})
}
// 하나뿐이면 가격만 나온다
if(opts.length===1&&/^[\d,]+원?$/.test(opts[0].t))for(let i=0,s='';i<12&&!s;i++){s=(await text('.m__option-selected .text_option')).replace(/^[\s/]+/,'').trim().replace(/^(.+) \/\1$/,'$1');if(s)opts=[{...opts[0],id:-1,t:s}];else await sleep(300)}
const options=opts.map(o=>o.sold?o.t+' [품절]':o.t)
const skip=(note,extra)=>({...base,options,note,...extra})
if(!opts.length){
const di=t0.indexOf('상세설명'),soldAll=di>0&&/SOLD OUT|일시품절|판매종료/.test(t0.slice(0,di))
return soldAll?skip('상품 전체 품절(SOLD OUT, 선택지 0개)',{sold_out:true,error:'sold_out'}):skip('no options')
}
const avail=opts.filter(o=>!o.sold)
let pick=null
if(want){
const w=norm(want)
pick=avail.find(o=>o.t===want)||avail.find(o=>norm(o.t)===w)||avail.find(o=>o.s&&norm(o.s)===w)
if(!pick){
const wt=want.toLowerCase().split(/[\s/·,]+/).filter(Boolean)
const hits=avail.filter(o=>{const ot=o.t.toLowerCase().split(/[\s/·,()]+/);return wt.every(x=>ot.includes(x))})
if(hits.length===1) pick=hits[0]
}
}else if(avail.length===1) pick=avail[0]
if(!pick)return skip(avail.length?`size not available: ${want}`:'all options sold out')
const PLUS='수량 더하기'
if(pick.id>=0&&(await page.idOf(PLUS))<0){
const dd=await page.idOf('옵션을 선택하세요')
if(dd>=0){await page.click(dd);await sleep(500)}
await page.click(pick.id)
await sleep(700)
if((await page.idOf(PLUS))<0){await page.click(pick.id);await sleep(700)}
}
for(let i=1;i<qty;i++){const b=await page.idOf(PLUS);if(b<0)break;await page.click(b);await sleep(300)}
const buys=(await lines()).filter(l=>/\] button "바로 구매"/.test(l)).map(I);let buy=-1
for(const b of buys){await page.click(b);await sleep(1200);const m0=(await page.get({})).tree.match(/^OVERLAY: "구매할 상품을 선택[^"]*" .*close ids: \[(\d+)/);if(!m0){buy=b;break} await page.click(+m0[1]);await sleep(400)}
if(buy<0)return skip(buys.length?'buy: 구매할 상품을 선택해주세요':'buy button not found')
let ou='',guest=false
for(let i=0;i<40&&!(OF.test(ou)||/login/i.test(ou)||guest);i++){await sleep(300);ou=await page.url();if(i%5===4) guest=/비회원 주문하기/.test((await page.get({selector:'[class*=mm_bom]',interactive:true})).tree.split('PAGE TEXT')[0])}
if(guest)return skip('로그인 필요(비회원 주문 시트)',{error:'login_required'})
if(OF.test(ou))await page.waitFor('총 결제 예상금액',8000)
if(/login/i.test(ou)) return skip('로그인 필요',{error:'login_required'})
if(!OF.test(ou))return skip('주문서로 못 감: '+ou.slice(0,80),{error:'no_checkout'})
const tr=(await page.get({})).tree,t=(tr.split('PAGE TEXT:')[1]||'').replace(/\s+/g,' ')
const items=[...tr.matchAll(/link "(.*?)(?: 옵션 ([^"]+?)(?: 수량(?: (\d+)개?)?)?)?" href=\/goods\/detail\/(\d+)/g)],it=items[0],tq=t.match(/ 옵션 (.+?) 수량 (\d+)개/)
if(it?.[2]) it[2]=it[2].replace(/\s*수량?\s*$/,'')
if(it&&!it[3]&&tq&&tq[1].startsWith(it[2]||'')){it[2]=tq[1];it[3]=tq[2]}
const selected=it?it[2].trim():null
const order_item=it?`${it[1]} 옵션 ${it[2]} 수량 ${it[3]} (${it[4]})`:null
const bad=items.length!==1?`order items ${items.length}`:it[4]!==pno?`goods ${it[4]} != ${pno}`:norm(dup(selected))!==norm(dup(pick.t))?`option ${selected} != ${pick.t}`:num(it[3])!==qty?`qty ${it[3]} != ${qty}`:null
if(bad)return skip('주문서 불일치: '+bad,{selected,order_tab:tid,product_tab:null,error:'order_form_mismatch'})
const mt=r=>num((t.match(r)||[])[1])
const cost=mt(/총 결제 예상금액 \(\d+건\) ([\d,]+)/)||null
const reward=mt(/총 예상 적립금 \+ ([\d,]+)/)
const points_used=mt(/적립금 사용액 - ([\d,]+)/)
const points_balance=mt(/보유 적립금 ([\d,]+)/)
const coupon=mt(/상품 쿠폰 - ([\d,]+)/)+mt(/장바구니 쿠폰 - ([\d,]+)/)
const labeled=['간편등록결제','신용/체크카드','무통장 입금 (가상계좌)','퀵계좌이체','내통장결제','휴대폰','결제대금예치제 (NICE)'].filter(m=>t.includes(m))
const icons=(await lines('input[name=radio_payment-way]')).length-labeled.length
const methods=[...labeled,...(icons>=4?['토스페이','네이버페이','페이코','카카오페이']:icons>0?['네이버페이']:[])]
let already_ordered=null,existing_order_no=null,note='dup unchecked',ono=null
const t2=tabId(await tabs.open({...P,url:`${H}/mypage/order`}))
if(t2){await tabs.switch(t2)
if(await page.waitFor(/신청일|내역이 없/,10000)){
const ls=await lines(),ot=await text()
already_ordered=false;note=null
for(const l of ls){
const d=l.match(/href=\/mypage\/order\/detail\/(\d+)/)
if(d){ono=d[1];continue}
const g=l.match(/link "(.*?) 옵션 (.+?)" href=\/goods\/detail\/(\d+)/)
if(!g||!ono||g[3]!==pno||((g[1]+g[2]).length>75?!norm(selected).startsWith(norm(g[2])):norm(g[2])!==norm(selected))) continue
const blk=(ot.split(ono+'(신청일: ')[1]||'').split('(신청일:')[0]
const day=(blk.match(/^(\d{4}-\d\d-\d\d)/)||[])[1]
if(day&&Date.now()-new Date(day+'T00:00:00+09:00').getTime()<3*864e5&&!/취소|환불/.test(blk.slice(0,300))){already_ordered=true;existing_order_no=ono;break}
}
}else note='list unreadable'
await tabs.close(t2)
}
if(tid) await tabs.switch(tid)
return {...base,product_tab:null,options,selected,cost,qty:num(it[3]),pay_amount:cost,reward,points_used,points_balance,coupon,coupons:{},methods,order_tab:tid,order_item,already_ordered,existing_order_no,note}