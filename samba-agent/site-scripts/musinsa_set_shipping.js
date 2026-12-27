// 2026-09-26 점검: 주문서 탭을 '가장 최근 것'으로 고르지 않는다 — args.tab, 없으면 레인에 하나뿐인 무신사 주문서(여럿이면 멈춘다, 197←196 사고). 나머지 흐름은 실적(runs/fails 0) 그대로.
async function G(){for(let i=0;i<8;i++){try{return await page.get({interactive:true});}catch(e){await sleep(800);}}throw new Error('page busy');}
async function C(id){try{return await page.click(id);}catch(e){return 'warn';}}
async function W(t,ms){try{return await page.waitFor(t,ms||8000);}catch(e){return null;}}
// 우편번호 창(iframe)은 글자 기다리기가 안 먹어 8초씩 헛기다렸다(run_js 30초 초과) — 트리를 짧게 다시 읽어 기다린다
async function P(re,ms){const t0=Date.now();let g=await G();while(!re.test(g.tree)&&Date.now()-t0<(ms||5000)){await sleep(300);g=await G();}return g;}
const nrm=s=>(s||'').replace(/[()\[\],]/g,' ').replace(/\s+/g,' ').trim();
const toks=s=>nrm(s).split(' ').filter(t=>t.length>1);
const out={name:null,address:null,phone:null,phone_field_ids:[],ok:false,note:null};
let list=await tabs.list();
const __ofs=list.filter(t=>t.url&&t.url.includes('/order/order-form'));const __one=args.tab?__ofs.find(t=>t.id===args.tab):__ofs.length===1?__ofs[0]:null;
let ot=__one;
if(!ot){out.note=__ofs.length?'order forms '+__ofs.length+' open — pass args.tab':'no order-form tab open';return out;}
let pp=list.find(t=>t.kind==='popup'&&t.openerId===ot.id);
if(!pp)pp=list.find(t=>t.kind==='popup'&&t.url&&/addresses/.test(t.url));
if(!pp){
  await tabs.switch(ot.id);await sleep(300);
  let g0=await G();
  let m0=g0.tree.match(/^\[(\d+)\] button "배송지 변경"/m);
  if(!m0)m0=g0.tree.match(/^\[(\d+)\] (?:button|link) "[^"]*배송지[^"]*(변경|추가)[^"]*"/m);
  if(!m0){out.note='배송지 변경 버튼 없음';return out;}
  await C(parseInt(m0[1]));await W('배송지',8000);await sleep(800);
  list=await tabs.list();
  pp=list.find(t=>t.kind==='popup'&&t.openerId===ot.id)||list.find(t=>t.kind==='popup'&&t.url&&/addresses/.test(t.url));
}
if(!pp){out.note='배송지 팝업 못 찾음';return out;}
await tabs.switch(pp.id);await W('배송지',8000);
let g=await G();
// 주소록에 배송지를 계속 추가하면 240개쯤에서 저장이 막힌다(실기 2026-10-26 '일시적인 문제'). 기본 배송지는 그대로 두고,
// 작업용 배송지 하나(삭제 버튼이 있는 첫 항목)를 '수정'으로 덮어써 계속 쓴다. 없을 때만 새로 추가한다(사용자 2026-10-26)
let edit=false;
if(!/name=address1/.test(g.tree)){
  // 목록 항목은 '배송지 정보' 제목보다 늦게 그려진다 — 항목(수정 버튼)이 보일 때까지 잠깐 기다린다(실기 10-26: 기다리지 않아 매번 추가)
  g=await P(/ button "수정"$|name=address1/m,4000);
  const ls=g.tree.split('\n').filter(l=>/^\[\d+\] /.test(l));
  const ei=ls.findIndex((l,i)=>/ button "수정"$/.test(l)&&/ button "삭제"$/.test(ls[i+1]||''));
  if(ei>=0){edit=true;C(parseInt(ls[ei].slice(1)));g=await P(/name=address1/,8000);}
}
if(!/name=address1/.test(g.tree)){
  let m=g.tree.match(/^\[(\d+)\] (?:link|button) "[^"]*배송지 추가[^"]*"/m);
  if(!m){out.note='배송지 추가하기 링크 없음';return out;}
  C(parseInt(m[1]));g=await P(/name=address1/,8000); // 링크 클릭은 페이지 이동으로 20초 멈춘다 — 기다리지 않고 폼을 본다
}
const nM=g.tree.match(/^\[(\d+)\] textbox name=name/m);
const mM=g.tree.match(/^\[(\d+)\] textbox name=(?:mobile|phone|tel)\b/m);
if(mM)out.phone_field_ids.push(parseInt(mM[1]));
if(nM)await page.type(parseInt(nM[1]),args.name,false);
if(mM)await page.type(parseInt(mM[1]),'',false);
await sleep(200);
const at=toks(args.address);
const qs=[at.slice(0,at.findIndex(t=>/^\d/.test(t))+1).join(' ')||args.address,args.address,args.postal_code].filter(q=>q&&(''+q).trim());
const bad=/(취소|검색|영문보기|더보기|지도|확인|안내)/;
// job 233: 하네스 실행에서만 '주소 입력 실패'(수동 재현 3/3 성공) — 결과 창이 늦게 뜨는 경우를 위해 검색어 목록을 한 번 더 돌고,
// 단계별 결과(주소 원문 없이 숫자만)를 note 에 남긴다
const dbg=[];
// 수정 폼은 앞 주문 주소가 들어 있다 — 검색으로 주소칸이 바뀌어야 채운 것이다
const A1=t=>(t.match(/name=address1 value="([^"]*)"/)||[])[1]||'';const old0=edit?A1(g.tree):'';
// 앞 주문과 같은 주소면 골라도 칸이 그대로다(12-27) — 결과를 누른 뒤 검색창이 닫혔고 시군구·도로명·번호가 같으면 채운 것
const rk=s=>{const m=nrm(s).replace(/로 (?=\d+번?길)/g,'로').match(/([가-힣\d.]+(?:로|길)) ?(\d+(?:-\d+)?)(?![\d-]|번?길)/);return m?m[1]+' '+m[2]:'';};
const gu=nrm(args.address).split(' ').slice(0,3).filter(t=>/[시군구]$/.test(t)&&!/(특별|광역|자치)시$/.test(t));
const same=a=>!!rk(a)&&rk(a)===rk(args.address)&&gu.length>0&&gu.every(x=>nrm(a).split(' ').includes(x));
let clicked=false;
const done=t=>!!A1(t)&&(A1(t)!==old0||(clicked&&same(A1(t))&&!/name=region_name/.test(t)));
for(const q of [...qs,...qs]){
  g=await G();
  if(done(g.tree))break;
  let kM=g.tree.match(/\[(\d+)\] textbox "[^"]*" name=region_name/);
  if(!kM){
    let sM=g.tree.match(/^\[(\d+)\] button "[^"]*주소[^"]*(찾기|검색)[^"]*"/m);
    if(sM){await C(parseInt(sM[1]));g=await P(/name=region_name/,5000);kM=g.tree.match(/\[(\d+)\] textbox "[^"]*" name=region_name/);}
  }
  if(!kM){dbg.push('검색창 없음');break;}
  await page.type(parseInt(kM[1]),''+q,false);await sleep(200);
  g=await G();
  const sb=g.tree.match(/\[(\d+)\] button "검색"/);
  if(sb)await C(parseInt(sb[1]));
  g=await P(/검색 결과 보기|검색 결과가 없|결과가 없습니다/,9000);
  const re=/\[(\d+)\] button "([^"]+)"/g;let bm,best=null;
  while((bm=re.exec(g.tree))){
    const id=parseInt(bm[1]),lb=bm[2];
    if(id<parseInt(kM[1])||bad.test(lb)||/^\d+$/.test(lb))continue;
    const lt=nrm(lb).split(' ');
    const sc=lt.filter(t=>at.indexOf(t)>=0).length+(/(로|길)\s?\d/.test(nrm(lb))?1:0);
    if(sc>=2&&(!best||sc>best.sc))best={id,sc};
  }
  if(best){await C(best.id);clicked=true;for(let w=0;w<20&&!done((await G()).tree);w++)await sleep(400);}
  g=await G();
  const hit=done(g.tree);
  dbg.push('q'+dbg.length+(best?':점수'+best.sc:/결과가 없/.test(g.tree)?':결과없음':':후보없음')+(hit?':OK':''));
  if(hit)break;
}
g=await G();
if(edit&&!done(g.tree)){out.note='작업용 배송지 수정: 주소 검색 실패('+dbg.join(',')+',전과같은주소'+(same(old0)?'Y':'N')+',검색창'+(/name=region_name/.test(g.tree)?'남음':'닫힘')+')';return out;}
// 우편번호 칸이 비어 있으면 args 값으로 채움
const zM=g.tree.match(/\[(\d+)\] textbox name=(?:zipcode1|zipcode|postcode)[^\n]*value="([^"]*)"/);
if(zM&&!zM[2]&&args.postal_code){await page.type(parseInt(zM[1]),''+args.postal_code,false);g=await G();}
let aM=g.tree.match(/\[(\d+)\] textbox name=address1 value="([^"]*)"/);
// 검색 결과 표기가 args 주소와 다르면(경기/경기도, (건물명) 부가) args 주소로 맞춤
if(aM&&nrm(aM[2])!==nrm(args.address)&&args.address){
  await page.type(parseInt(aM[1]),args.address,false);await sleep(200);g=await G();
  aM=g.tree.match(/\[(\d+)\] textbox name=address1 value="([^"]*)"/);
}
let base=aM?aM[2]:'';
let dt=(args.address_detail||args.memo||'').trim();
if(!dt&&base){
  const i=nrm(args.address).indexOf(nrm(base));
  dt=i>=0?args.address.replace(base,'').replace(/^[\s,]+/,'').trim():at.filter(t=>nrm(base).split(' ').indexOf(t)<0).join(' ');
}
const a2=g.tree.match(/^\[(\d+)\] textbox name=address2/m);
if(a2)await page.type(parseInt(a2[1]),dt,false);
await sleep(200);g=await G();
const nV=g.tree.match(/\[(\d+)\] textbox name=name value="([^"]*)"/);
const aV=g.tree.match(/\[(\d+)\] textbox name=address1 value="([^"]*)"/);
const d2=g.tree.match(/\[(\d+)\] textbox name=address2 value="([^"]*)"/);
out.name=nV?nV[2]:null;
out.address=aV?((aV[2]+' '+(d2?d2[2]:'')).trim()):null;
out.ok=!!(out.name&&aV&&aV[2]);
if(!out.ok)out.note='주소 입력 실패('+(!nV?'이름칸 없음 ':'')+(!aV?'주소칸 없음 ':aV[2]?'':'주소 빈칸 ')+dbg.join(',')+')';
return out;