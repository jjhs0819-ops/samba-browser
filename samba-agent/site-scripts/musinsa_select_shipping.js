// 2026-09-26 점검: 주문서 탭을 '가장 최근 것'으로 고르지 않는다 — args.tab, 없으면 레인에 하나뿐인 무신사 주문서(여럿이면 멈춘다, 197←196 사고). 나머지 흐름은 실적(runs/fails 0) 그대로.
// 2026-11-13: 라자다 G2L 번호 이름(숫자 6자리+)은 목록 줄 이름이 정확히 같을 때만 고른다 — 주소만 같은 남의 배송지를 고르고 '앞 8자...' 되읽기로 통과해 13건이 남의 G2L 번호로 결제됐다(11-11 반스 사고).
// 주문서 배송지 변경: 팝업(있으면 재사용)에서 이름·주소 맞는 기존 배송지 선택. 신규 등록 안 함
const out={ok:false,found:false,name:null,address:null,note:null};
async function G(o){for(let i=0;i<6;i++){try{return await page.get(o||{});}catch(e){await sleep(400);}}throw new Error('busy');}
async function C(id){try{return await page.click(id);}catch(e){return 'warn';}}
// 클릭이 창 닫힘/이동으로 멈출 수 있어 최대 대기시간을 둔다
async function CX(id,ms){const p=C(id);p.catch&&p.catch(()=>{});await Promise.race([p,sleep(ms||2500)]);}
const nm=String(args.name||'').trim();const ad=String(args.address||'').trim();
const toks=ad.split(/[\s,]+/).filter(t=>t.length>=2);
const esc=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
const nmRe=new RegExp(nm.split('').map(esc).join('[*xX·]?'));
// 주문서는 8자 넘는 이름을 '앞 8자...'로 줄여 보인다(실기 11-01 라자다 10자리 번호 이름 → 앞 8자...) — 앞 5자 이상이 같으면 같은 이름
const nmCut=s=>{const m=String(s||'').match(/^(.{5,})(?:\.\.\.|…)$/);return !!m&&nm.startsWith(m[1]);};
const strictName=/^\d{6,}$/.test(nm);
const nmMask=nm.length>1?new RegExp('^'+esc(nm[0])+'[*xX]'+(nm.length>2?esc(nm[nm.length-1]):'')+'$'):/$^/;
let list=await tabs.list();
const __ofs=list.filter(t=>t.url&&t.url.includes('/order/order-form'));const __one=args.tab?__ofs.find(t=>t.id===args.tab):__ofs.length===1?__ofs[0]:null;
let orderTab=__one;
if(!orderTab){out.note=__ofs.length?'order forms '+__ofs.length+' open — pass args.tab':'no order-form tab open';return out;}
let popup=list.find(t=>t.kind==='popup'&&/address/i.test(t.url||''));
if(!popup){
  await tabs.switch(orderTab.id);
  const mb=(await G({interactive:true})).tree.match(/^\[(\d+)\] (?:button|link|clickable) "(?:배송지 변경|변경)"/m);
  if(!mb){out.note='배송지 변경 버튼 없음';return out;}
  await CX(parseInt(mb[1]),4000);
  for(let i=0;i<16;i++){await sleep(250);list=await tabs.list();
    popup=list.find(t=>t.kind==='popup'&&/address/i.test(t.url||''))||list.find(t=>t.kind==='popup');
    if(popup)break;}
}
if(!popup){out.note='배송지 팝업 못 찾음';return out;}
await tabs.switch(popup.id);
try{await page.waitFor('배송지 추가하기',8000);}catch(e){}
function rowsFrom(g){
  const lines=g.tree.split('\n');const ids=[];
  for(let i=0;i<lines.length;i++){const m=lines[i].match(/^\[(\d+)\] (?:clickable|radio|button)/);
    if(m&&/^\[\d+\] (?:button|clickable) "수정"/.test(lines[i+1]||''))ids.push(parseInt(m[1]));}
  let tx=g.tree.split('PAGE TEXT:')[1]||'';
  const a=tx.indexOf('배송지 추가하기');if(a>=0)tx=tx.slice(a+8);
  const ch=tx.split(/수정/).map(s=>s.replace(/^\s*삭제/,'').trim());
  return ids.map((id,i)=>({id,tx:(ch[i]||'').replace(/\s+/g,' ')}));
}
function pick(rs,needName){
  let best=null,bs=-1;
  for(const r of rs){
    const t=r.tx,first=(t.split(' ')[0]||'');
    const nameOk=!!nm&&(strictName?t.includes(nm):(t.includes(nm)||nmRe.test(t)||nmMask.test(first)));
    if((needName||strictName)&&!nameOk)continue;
    const hit=toks.filter(k=>t.includes(k)).length;
    if(!needName&&toks.length&&hit<Math.max(2,toks.length-1))continue;
    const s=hit+(nameOk?2:0);
    if(s>bs){bs=s;best=r;}
  }
  if(best&&needName&&toks.length&&bs<3)best=null;
  return best;
}
async function search(q){
  let g=await G({interactive:true});
  const cl=g.tree.match(/^\[(\d+)\] button "입력한 검색어 삭제"/m);
  if(cl){await CX(parseInt(cl[1]),1500);await sleep(300);g=await G({interactive:true});}
  const sb=g.tree.match(/^\[(\d+)\] (?:textbox|searchbox) "[^"]*검색[^"]*"/m);
  if(!sb)return null;
  try{await page.type(parseInt(sb[1]),q);}catch(e){return null;}
  const btn=(await G({interactive:true})).tree.match(/^\[(\d+)\] button "검색[^"]*"/m);
  if(btn)await CX(parseInt(btn[1]),2000);
  await sleep(600);return await G({});
}
let best=pick(rowsFrom(await G({})),true);
if(!best){const key=toks.filter(t=>/[0-9]/.test(t)||t.length>=3).slice(-2).join(' ')||ad;
  for(const q of [nm,key]){if(!q)continue;const g=await search(q);if(!g)break;
    const rs=rowsFrom(g);best=pick(rs,true)||pick(rs,false);if(best)break;}}
if(!best){out.note='목록에 맞는 배송지 없음';return out;}
out.found=true;
await CX(best.id,2500);await sleep(200);
let cm=(await G({query:'변경하기',interactive:true})).tree.match(/^\[(\d+)\] (?:button|link|clickable) "(?:변경하기|선택하기|선택|적용)"/m);
if(!cm)cm=(await G({interactive:true})).tree.match(/^\[(\d+)\] (?:button|link|clickable) "(?:변경하기|선택하기|선택|적용)"/m);
if(cm)await CX(parseInt(cm[1]),3000);else out.note='변경하기 버튼 없음';
for(let i=0;i<10;i++){await sleep(250);list=await tabs.list();if(!list.find(t=>t.id===popup.id))break;}
// 팝업을 닫은 뒤에도 처음 고른 주문서 탭으로 돌아간다(다른 주문서로 새지 않게)
await tabs.switch(orderTab.id);
try{await page.waitFor('배송지 변경',8000);}catch(e){}
const tx=((await G({query:'배송지'})).tree.split('PAGE TEXT:')[1]||'').replace(/\s+/g,' ');
const m2=tx.match(/주문서\s+(.{1,20}?)\s*(?:기본 배송지|최근 사용)*\s*배송지 변경\s+(.+?)\s+0\d{1,2}-\d{3,4}-\d{4}/);
if(m2){out.name=m2[1].trim();out.address=m2[2].trim();}
else{out.name=(nm&&(tx.includes(nm)||nmRe.test(tx)))?nm:null;
  out.address=toks.filter(t=>tx.includes(t)).length>=Math.min(2,toks.length)?ad:null;}
const hit2=toks.filter(t=>(out.address||'').includes(t)).length;
const nOk=!nm||out.name===nm||nmRe.test(out.name||'')||nmMask.test(out.name||'')||nmCut(out.name);
if(nm&&nmCut(out.name))out.name=nm;
out.ok=!!(out.address&&hit2>=Math.max(2,toks.length-1)&&nOk);
if(!out.ok&&!out.note)out.note='주문서 되읽기 불일치';
return out;