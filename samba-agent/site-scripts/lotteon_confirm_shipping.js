// 롯데온 선물 주문서의 '새 배송지 등록' 폼(이름·전화·주소가 채워진 상태)을 저장 → 방금 저장한 배송지 선택 → 선택완료 → 빠른 선물 켬 → 주문서 되읽기.
// 직배 주문서(선물 시트 아님)면 set_shipping 이 이미 저장했으므로 주문서 되읽기만 한다. args: name, address, profile
function pe(t){const o=[];for(const l of t.split('\n')){const m=l.match(/^\[(\d+)\]\s+(\S+)(?:\s+"([^"]*)")?(?:\s+name=\S+)?(?:\s+value="([^"]*)")?/);if(m)o.push({id:+m[1],role:m[2],text:m[3]||'',value:m[4]!==undefined?m[4]:null});}return o;}
const G=async(q,sel)=>page.get(q?{query:q}:(sel?{selector:sel,interactive:true}:{}));
const els=async(q,sel)=>pe((await G(q,sel)).tree);
const text=async sel=>((await G(null,sel)).tree.split('PAGE TEXT:')[1]||'').replace(/\s+/g,' ');
const A=args||{};const name0=String(A.name||'').trim();const name=name0.replace(/\*/g,'O');const addr=String(A.address||'').trim();const det=String(A.address_detail||'').trim();
// 도로명+건물번호 대조식 — 도로명은 길 번호까지 통째로('선유로9나길 8'), 번호·길 이름이 더 이어지면 다른 곳이다(GS 11-16 '선유로 9' 오인).
// 주소에 건물번호가 없고 상세가 번호로 시작하면 그 번호를 쓴다. 화면 글자는 띄어쓰기를 둔 채로 대조한다
const RD=(()=>{const f=(det&&/^\d/.test(det)&&/(로|길)\s*$/.test(addr)?addr+' '+det:addr).replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g,'$1$2');const m=f.match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/);return m?new RegExp(m[1].replace(/\./g,'\\.')+'\\s*'+m[2]+'(?![-\\d]|(?:번|[가-힣])?길)'):null;})();
const hasRd=t=>RD.test(String(t).replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g,'$1$2'));
const R={ok:false,name:null,address:null,note:null};
const dlg=await els(null,'[role=dialog]');
// 저장 버튼이 [role=dialog] 밖(시트 아래)에 그려지기도 한다(실기 2026-09-30) — 창 안에 없으면 전체에서 찾는다
const svb=async()=>(await els(null,'[role=dialog]')).find(e=>e.role==='button'&&e.text==='저장')||(await els('저장')).find(e=>e.role==='button'&&e.text==='저장');
const saved=dlg.length>0&&!!(await svb());
if(saved){
  // (필수) 동의 칸은 등록 창 안쪽이라 첫 [role=dialog] 목록에 안 잡힌다 — 전체에서 찾는다(안 누르면 '필수 약관 항목에 동의해 주세요' 알림으로 저장 안 됨, 실기 2026-09-30)
  const req=(await els('(필수)')).filter(e=>e.role==='checkbox'&&/\(필수\)/.test(e.text)).concat((await els('수취인정보')).filter(e=>e.role==='checkbox'));
  const reqs=req.length?req:dlg.filter(e=>e.role==='checkbox'&&/\(필수\)/.test(e.text));
  for(const c of reqs.filter(e=>e.value!=='on'))await page.click(c.id);
  const sv=await svb();
  await page.click(sv.id);await sleep(4000);
  let L=await els(null,'[role=dialog]');
  // 목록 라벨은 배송지 별칭일 수 있다 — 라벨에 없으면 목록 안 모든 글자에서 받는 분 이름을 찾는다(실기 2026-09-30)
  const fl=()=>{let x=L.filter(e=>e.role==='label'&&e.text.includes(name));if(!x.length)x=L.filter(e=>e.role!=='radio'&&e.text&&e.text.includes(name));return x;};
  let labs=fl();
  // 목록이 늦게 갱신되면 새 항목이 아직 없다 — 한 번 더 읽는다. 그래도 없으면 도로명+번호로 찾는다(주문서 이름 검사가 뒤에서 다시 거른다)
  if(!labs.length){await sleep(2500);L=await els(null,'[role=dialog]');labs=fl();}
  if(!labs.length&&RD)labs=L.filter(e=>e.role!=='radio'&&e.text&&hasRd(e.text));
  if(!labs.length){const vt=await text();const er=(vt.match(/[^ ]{0,12}\s?[^ ]{0,12}\s?(?:입력해|선택해|확인해|동의해)\s?주세요/)||[''])[0];return{...R,note:'저장 뒤 목록에 없음'+(er?' — '+er:'')+' 첫 라벨 형태: '+((L.find(e=>e.role==='label')||{}).text||'').replace(/[가-힣]/g,'가').replace(/\d/g,'0').slice(0,60)+' / 첫 라디오: '+((L.find(e=>e.role==='radio')||{}).text||'').replace(/[가-힣]/g,'가').replace(/\d/g,'0').slice(0,60)+' / 새 등록 입력칸 '+(await els(null,'[role=dialog]')).filter(e=>e.role==='textbox').length+'개'};}
  const lid=labs[labs.length-1].id;const rid=Math.max(...L.filter(e=>e.role==='radio'&&e.id<lid).map(e=>e.id),0);
  if(rid){await page.click(rid);await sleep(800);const rv=(await els(null,'[role=dialog]')).find(e=>e.id===rid);if(!rv||rv.value!=='on'){await page.click(lid);await sleep(800);}}
  // 선물 창은 '선택완료'. 직배 '변경' 목록 창은 표기가 다를 수 있다 — 창 안 버튼에서 차례로 찾는다(실기 2026-10-22 직배: 창이 안 닫힘)
  const DONE=['선택완료','선택','적용','확인','변경하기','배송지 변경','변경'];
  const inDlg=(await els(null,'[role=dialog]')).filter(e=>e.role==='button');
  let done=(await els('선택완료')).find(e=>e.role==='button'&&e.text==='선택완료');
  for(const w of DONE){if(done)break;done=inDlg.filter(e=>String(e.text).trim()===w).pop();}
  // 주소록이 길면 창 목록이 잘려 맨 아래 '확인'이 안 보인다(실기 11-02: 라디오 37개, '… 27 more') — 글자로 찾되 창 목록 뒤 번호만
  const top=Math.max(0,...(await els(null,'[role=dialog]')).map(e=>e.id));
  for(const w of DONE){if(done)break;done=(await els(w)).filter(e=>e.role==='button'&&String(e.text).trim()===w&&e.id>top).shift();}
  // 직배 주문서는 저장하면 바로 반영되고 선택완료가 없기도 하다 — 없으면 주문서 되읽기로 넘어간다(실기 2026-09-30)
  if(done){R.done_button=String(done.text).trim();await page.click(done.id);await sleep(3000);}else await sleep(1500);
  // 저장 직후 새 항목 라디오가 켜져 보여도 사이트 선택은 기본배송지 그대로일 때가 있다 — 확인 뒤 주문서에 이름이 없으면
  // '변경'으로 다시 열어 그 항목을 눌러 고른다(실기 11-02: 수동으로 라디오→확인 하면 반영됨)
  if(done&&!(await text()).includes(name)){
    const ch=(await els('변경')).find(e=>e.role==='button'&&e.text==='변경');
    if(ch){await page.click(ch.id);await sleep(2000);const L2=await els(null,'[role=dialog]');const lb=L2.filter(e=>e.role==='label'&&e.text.includes(name)).pop();
      if(lb){const r2=Math.max(...L2.filter(e=>e.role==='radio'&&e.id<lb.id).map(e=>e.id),0);if(r2){await page.click(r2);await sleep(800);}
        const t2=Math.max(0,...L2.map(e=>e.id));const ok2=(await els('확인')).filter(e=>e.role==='button'&&String(e.text).trim()==='확인'&&e.id>t2).shift();
        if(ok2){await page.click(ok2.id);await sleep(3000);R.reselected=true;}}}
  }
}
const tx=await text();
// 선물 주문서가 아닌 일반(직배) 주문서: 배송지 창이 열린 채면 화면 글자에 주소록(방금 저장한 항목 포함)이 섞여, 실제 배송지는
// 기본 주소인데도 통과한다(실기 2026-09-30: 쿠팡 직배 주문이 사무실로 갔다). 창이 닫힌 주문서에서 이름과 도로명+번호를 함께 본다
if(!/받는 분 주소로 보내기/.test(tx)){
  const left=await els(null,'[role=dialog]');
  // 12-17~ 닫힌 창이 화면 목록에 남는다 — 주문서 '받는 분 … 배송지 [우편번호] … 변경' 칸이 이름·도로명+번호와 맞으면 닫힌 것으로 본다
  const sb=tx.match(/받는 분 (.+?) 배송지 \[\d{5}\] (.+?) 변경 휴대전화번호/);
  const shown=!!sb&&[name,name0].includes(sb[1].trim())&&(!RD||hasRd(sb[2]));
  if(left.length&&!shown){
    // 무엇이 남았는지 모양만 남긴다(버튼 글자·입력칸 수·안내 문구) — 다음 수정에 바로 쓴다. 이름·주소·번호는 넣지 않는다
    const bt=[...new Set(left.filter(e=>e.role==='button'&&e.text).map(e=>String(e.text).trim().slice(0,10)))].slice(0,12).join('|');
    const vt=await text('[role=dialog]');const er=(vt.match(/[^ ]{0,12}\s?[^ ]{0,12}\s?(?:입력해|선택해|확인해|동의해)\s?주세요/)||[''])[0];
    return{...R,note:'배송지 창이 닫히지 않음 — 버튼['+bt+'] 입력칸 '+left.filter(e=>e.role==='textbox').length+'개 라디오 '+left.filter(e=>e.role==='radio').length+'개'+(er?' 안내 '+er:'')+(R.done_button?' 누른 버튼 '+R.done_button:'')+(saved?'':' (저장 창 아님)')};
  }
  if(tx.includes(name)&&RD&&!hasRd(tx))return{...R,note:'주문서에 받는 분 주소 없음(이름만 있음) — 배송지가 바뀌지 않았다'};
}else if(RD&&!(await els(null,'[role=dialog]')).length){
  // 선물 주문서도 고른 배송지가 보이면 도로명+번호가 우리 주소여야 한다 — 다른 도로명만 보이면 검색이 엉뚱한 곳을 고른 것(실기 2026-10-02 나주→경주)
  // 푸터(롯데쇼핑 회사 주소 테헤란로 507 등)는 주문 주소가 아니다 — 푸터 앞 본문만 본다(실기 2026-10-06 하네스 수리를 옮김)
  const cut=tx.search(/회사소개|롯데쇼핑 주식회사/);const body=cut>0?tx.slice(0,cut):tx;
  const flat=body.replace(/\s+/g,'');const roads=flat.match(/[가-힣A-Za-z0-9.]+(?:로|길)\d+(?:-\d+)?/g)||[];
  if(roads.length&&!hasRd(body))return{...R,note:'선물 주문서의 받는 분 주소가 주문 주소와 다르다('+roads[0].replace(/\d/g,'0')+') — 배송지 다시 확인'};
}
if(!tx.includes(name))return{...R,note:'주문서에 받는 분 이름 없음'+(saved?'(저장 창 거침)':'(저장 창 없음)')+(tx.includes(name.slice(0,2))?'(앞 두 글자는 있음)':'')+(/받는 분 주소로 보내기/.test(tx)?'(선물 주문서)':'')+' 창'+dlg.length+' 저장버튼 '+(await els('저장')).filter(e=>e.role==='button').map(e=>e.text).slice(0,3).join('/')+' 배송지칸 '+(/새 ?배송지|배송지 ?(선택|변경)/.exec(tx)||[''])[0]};
let cb=(await els('빠른 선물')).find(e=>e.role==='checkbox');
if(cb){
  if(cb.value!=='on'){await page.click(cb.id);for(let k=0;k<8&&(!cb||cb.value!=='on');k++){await sleep(800);cb=(await els('빠른 선물')).find(e=>e.role==='checkbox');}}
  if(!cb||cb.value!=='on')return{...R,name:name0,address:addr,note:'빠른 선물 못 켬'};
}
return{ok:true,name:name0,address:addr,note:null,quick_gift:!!cb};
