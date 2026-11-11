// 2026-09-26 점검: 주문서 탭을 '가장 최근 것'으로 고르지 않는다 — args.tab, 없으면 레인에 하나뿐인 무신사 주문서(여럿이면 멈춘다, 197←196 사고). 나머지 흐름은 실적(runs/fails 0) 그대로.
const out={ok:false,name:null,address:null,note:null};
async function G(o){for(let i=0;i<8;i++){try{return await page.get(o||{interactive:true});}catch(e){await sleep(700);}}throw new Error('page busy');}
async function C(id){try{await page.clickNative(id);}catch(e){try{await page.click(id);}catch(e2){}}}
async function W(t,ms){try{return await page.waitFor(t,ms||8000);}catch(e){return null;}}
const strip=s=>(s||'').replace(/\s+/g,'');
const PRESET=['문 앞에 놔주세요','경비실에 맡겨주세요','택배함에 넣어주세요','배송 전에 연락 주세요'];
let list=await tabs.list();
const __ofs=list.filter(t=>t.url&&t.url.includes('/order/order-form'));const __one=args.tab?__ofs.find(t=>t.id===args.tab):__ofs.length===1?__ofs[0]:null;
const orderTab=__one;
if(!orderTab){out.note=__ofs.length?'order forms '+__ofs.length+' open — pass args.tab':'no order-form tab open';return out;}
let popup=list.find(t=>t.kind==='popup'&&/address/.test(t.url||''));const hadPopup=!!popup;
if(popup){
  await tabs.switch(popup.id);await sleep(300);
  let g=await G();
  if(/name=address1/.test(g.tree)){
    const a2=g.tree.match(/\[(\d+)\] textbox name=address2 value="([^"]*)"/);
    if(a2&&!a2[2]){
      let d=args.address_detail;
      if(!d){
        const a1=(g.tree.match(/textbox name=address1 value="([^"]*)"/)||[])[1]||args.address||'';
        const m=a1.match(/[0-9A-Za-z가-힣]*\d+동\s*\d+호|\d+-\d+호|\d+호|\d+층/g);
        d=m?m[m.length-1]:'-';
      }
      await page.type(parseInt(a2[1]),d,false);await sleep(300);g=await G();
    }
    // 배송 요청사항: 아직 프리셋이 안 골라졌으면 고른다(시트가 닫혀 있으면 먼저 연다)
    for(let k=0;k<3;k++){
      const done=PRESET.some(p=>new RegExp('\\[\\d+\\] button "'+p+'"').test(g.tree));
      const freeBox=g.tree.match(/\[(\d+)\] textbox "[^"]*50자[^"]*" value="([^"]*)"/);
      if(done&&!(freeBox&&!freeBox[2]))break;
      const sheetOpen=PRESET.every(p=>new RegExp('\\[\\d+\\] (?:clickable|button|radio) "'+p+'"').test(g.tree));
      if(!sheetOpen){
        const sel=g.tree.match(/\[(\d+)\] button "(배송 요청사항[^"]*|직접입력|선택해주세요)"/);
        if(!sel)break;
        await C(parseInt(sel[1]));await W(PRESET[0],5000);g=await G();
      }
      let one=null;
      for(const p of PRESET){
        const m=g.tree.match(new RegExp('\\[(\\d+)\\] (?:clickable|radio) "'+p+'"'));
        if(m){one=m;break;}
      }
      if(one){await C(parseInt(one[1]));await sleep(600);g=await G();}
      else if(freeBox){await page.type(parseInt(freeBox[1]),PRESET[0],false);await sleep(300);g=await G();break;}
      else break;
    }
    // 바텀시트가 남아 있으면 닫아 저장 버튼 위 오버레이를 없앤다
    for(let k=0;k<3;k++){
      const cl=g.tree.match(/\[(\d+)\] (?:clickable|button) "(?:바텀 시트 닫기|Close|닫기)"/);
      const open=PRESET.filter(p=>new RegExp('\\[\\d+\\] clickable "'+p+'"').test(g.tree)).length>=3;
      if(!open||!cl)break;
      await C(parseInt(cl[1]));await sleep(600);g=await G();
    }
    const sv=g.tree.match(/\[(\d+)\] button "(?:저장하기|저장|확인)"/);
    if(!sv){out.note='저장하기 없음';return out;}
    await C(parseInt(sv[1]));await sleep(1200);
  }
  let gone=false;
  for(let i=0;i<10;i++){
    list=await tabs.list();popup=list.find(t=>t.kind==='popup');
    // 작업용 배송지를 '수정'으로 저장하면 창이 그냥 닫히고 주문서엔 반영되지 않는다(실기 10-26) — 목록을 다시 열어 고른다
    if(!popup&&!gone){gone=true;await tabs.switch(orderTab.id);await sleep(500);const b=(await G()).tree.match(/^\[(\d+)\] button "배송지 변경"/m);
      if(b){await C(parseInt(b[1]));for(let k=0;k<16&&!(await tabs.list()).find(t=>t.kind==='popup');k++)await sleep(500);await sleep(1500);continue;}}
    if(!popup)break;
    await tabs.switch(popup.id);g=await G();
    if(/name=address2/.test(g.tree)){
      if(i===9){const t=g.tree.slice(g.tree.indexOf('PAGE TEXT:'));const e=t.match(/(입력해주세요|올바르지|확인해주세요)[^\n]{0,30}/);out.note='저장 안 됨: '+(e?e[0]:'폼 유지');return out;}
      await sleep(900);continue;
    }
    // 목록은 창보다 늦게 그려진다 — 항목이 보이기 전에 읽으면 아무것도 못 고르고 넘어가 주문서가 앞 배송지로 남는다(실기 11-04 2건)
    for(let w=0;w<16&&!/ button "수정"$/m.test(g.tree);w++){await sleep(500);g=await G();}
    let rows=g.tree.split('\n').filter(l=>/^\[\d+\] (clickable|radio|button)/.test(l)&&l.includes(args.name)&&!/ button "(수정|삭제)"$/.test(l));
    // 방금 쓴 작업용 배송지는 이름 대신 '최근 사용' 표시로 보인다 — set_shipping 이 덮어쓴 '삭제 가능한 첫 항목'을 고른다(되읽기에서 이름·주소를 다시 본다)
    // (실기 11-02 라자다: 같은 주소의 옛 항목(괄호 뺀 번호 이름)이 골라진 채 남아 이름 불일치로 멈췄다)
    if(!rows[0]){const ls=g.tree.split('\n').filter(l=>/^\[\d+\] /.test(l));const ix=ls.map((l,i)=>/ button "수정"$/.test(l)&&/ button "삭제"$/.test(ls[i+1]||'')?i:-1).filter(i=>i>0);if(ix.length&&/clickable/.test(ls[ix[0]-1]))rows=[ls[ix[0]-1]];}
    if(rows[0]){await C(parseInt(rows[0].match(/^\[(\d+)\]/)[1]));await sleep(600);g=await G();}
    const ch=g.tree.match(/\[(\d+)\] (?:button|link|clickable) "(?:변경하기|선택하기|선택|적용)"/);
    if(ch){await C(parseInt(ch[1]));await sleep(1500);}
    break;
  }
}
await tabs.switch(orderTab.id);await sleep(500);
await W('배송지',6000);
// 고른 배송지가 주문서에 늦게 반영될 수 있다 — 맞을 때까지 잠깐 다시 읽는다
const ad=strip(args.address||'');const nums=ad.match(/\d+/g)||[];const nm=args.name||'';
for(let r=0;r<8;r++){
  const of=await G({query:'배송지'});
  const tx=of.tree.slice(of.tree.indexOf('PAGE TEXT:'));
  // 주문서는 긴 수취인 이름을 '앞 몇 자...'로 줄여 보인다(실기 2026-09-27: 15자 이름) — 앞 5자+ 와 ... 이면 같은 이름
  let hit=!!nm&&tx.includes(nm);
  for(let k=nm.length-1;!hit&&k>=5;k--)hit=tx.includes(nm.slice(0,k)+'...')||tx.includes(nm.slice(0,k)+'…');
  out.name=hit?args.name:null;
  const st=strip(tx);
  out.address=ad&&st.includes(ad.slice(0,12))?args.address:(nums.length&&st.includes(nums[nums.length-1])?args.address:null);
  out.ok=!!(out.name&&out.address);
  if(out.ok)break;
  await sleep(700);
}
if(!out.ok)out.note='주문서 되읽기 불일치'+(out.name?'':' (이름 없음)')+(out.address?'':' (주소 없음)')+(hadPopup?'':' (주소 창 없었음)');
return out;
