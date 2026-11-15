// 롯데온 주문서 배송지 입력. 선물 주문서('받는 분 주소로 보내기' 있음)면 배송지 선택 창의 '새 배송지 등록' 폼에,
// 직배 주문서면 '변경'→'새 배송지 추가' 폼에 이름·주소를 넣는다. 전화 칸은 비워 두고 phone_field_id 로 돌려준다.
// 선물 폼의 저장·선택·빠른 선물은 lotteon_confirm_shipping 이 한다(전화가 채워진 뒤). 직배 폼은 여기서 저장한다.
// 이름의 '*' 은 롯데온이 거부한다 → 'O' 로 넣고(사용자 09-28) 대조용 name 은 원래 값으로 돌려준다.
function pe(t){const o=[];for(const l of t.split('\n')){const m=l.match(/^\[(\d+)\]\s+(\S+)(?:\s+"([^"]*)")?(?:\s+name=\S+)?(?:\s+value="([^"]*)")?/);if(m)o.push({id:+m[1],role:m[2],text:m[3]||'',value:m[4]!==undefined?m[4]:null});}return o.sort((a,b)=>a.id-b.id);}
async function E(q,sel){return pe((await page.get(q?{query:q}:{selector:sel,interactive:true})).tree);}
function L(a,f){const c=a.filter(f);return c.length?c[c.length-1]:null;}
const A=args||{};const name0=String(A.name||'').trim();const name=name0.replace(/\*/g,'O');
const addr=String(A.address||'').trim();const det0=String(A.address_detail||A.detail||'').trim();
const R={name:null,phone:null,address:null,saved:false,gift:false};
if(!name||!addr)return{...R,error:'name/address missing'};
// 검색어는 도로명+건물번호까지, 나머지는 상세주소(주소에 번호가 없고 상세가 번호로 시작하면 합친다)
const joined=!!(det0&&!det0.startsWith(addr)&&/^\d/.test(det0)&&/(로|길)\s*$/.test(addr));
// 붙여 쓴 'OO로181번길42-25' 는 '로181' 에서 끊겨 다른 건물을 검색했다(10-25) — 길 뒤 번호를 띄운다
const full=(det0&&det0.startsWith(addr)?det0:(joined?addr+' '+det0:addr)).replace(/(\d+번?[가-힣]?길)(\d)/g,'$1 $2');
// 번호 뒤가 '(번|한글)길'이면 건물번호가 아니다 — '…선유로9나길'을 '선유로9'로 검색했다(GS 11-16)
const cut=full.match(/^(.*?(?:로|길)\s+\d+(?:-\d+)?)(?![\d-])[,\s]*(.*)$/)||full.match(/^(.*?(?:로|길)\d+(?:-\d+)?)(?![\d-]|(?:번|[가-힣])?길)[,\s]*(.*)$/);
const K=s=>{const m=String(s||'').replace(/(로|길)\s+(\d+(?:번|[가-힣])?길)/g,'$1$2').match(/([가-힣A-Za-z0-9.]+(?:로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/);return m?[m[1],m[2]]:null;};
const jb=cut?null:full.match(/^(.*?[가-힣](?:동|리|가)\s+\d+(?:-\d+)?)(?![\d-])[,\s]*(.*)$/);
const query=cut?cut[1]:(jb?jb[1]:addr);const wk=(K(query)||[]).join('');
// 도로명으로 끝나고 건물번호가 없으면 엉뚱한 건물을 고르지 않고 멈춘다
if(!cut&&!jb&&/(로|길)$/.test(full.replace(/\([^)]*\)/g,'').replace(/[,\s]+$/,'')))return{...R,error:'address-no-building-number',note:'주소에 건물번호 없음'};
// 건물번호 뒤 나머지('… 9 가동')도 상세 앞에 붙인다(괄호 속은 뺀다, 10-26 Lazada '가동' 누락)
const rest=(jb?jb[2]:(cut?cut[2].replace(/\([^)]*\)/g,' ').replace(/[,\s]+/g,' '):'')).trim();
const detail=(det0&&!det0.startsWith(addr)&&!joined)?((rest&&!det0.includes(rest)?rest+' ':'')+det0):(cut?cut[2]:rest).trim();
// 선물 주문서?
// 주문서가 다 그려진 뒤에 선물·직배를 가린다 — 일찍 보면 선물 주문서를 직배로 잘못 본다
await page.waitFor(/받는 분 주소로 보내기|새 ?배송지 ?추가|변경/,8000).catch(()=>{});
const rr=(await E('받는 분 주소로 보내기')).filter(e=>e.role==='radio'&&/주소로/.test(e.text));
let add=null;
if(rr.length){
  R.gift=true;await page.click(rr[0].id);await sleep(1500);
  const b=L(await E('배송지 선택하기'),e=>e.role==='button'&&/배송지 선택하기/.test(e.text))||L(await E('배송지 수정하기'),e=>e.role==='button'&&/배송지 수정하기/.test(e.text));
  if(!b)return{...R,error:'gift-address-button-nf'};
  await page.click(b.id);await sleep(2500);
  add=L(await E('새 배송지 등록'),e=>e.role==='button'&&/새 ?배송지 ?등록/.test(e.text));
  if(!add)return{...R,error:'gift-add-button-nf'};
}else{
  // 주문서가 늦게 그려지면 버튼이 아직 없다 — 몇 초 다시 찾는다(실기 2026-09-29: change-button-nf 2건)
  const fa=async()=>(await E('새 배송지 추가')).filter(e=>/새 ?배송지 ?추가/.test(e.text)&&e.role==='button')[0]||null;
  // '변경'은 배송지·배송요청사항 두 개 — 첫 번째(배송지)를 누른다(마지막 것은 요청사항 창, 실기 2026-09-30)
  const fc=async()=>(await E('변경')).filter(e=>/^(배송지\s*)?변경$/.test(String(e.text).trim())&&e.role==='button').sort((a,b)=>a.id-b.id)[0]||null;
  let ch=null;
  for(let i=0;i<8&&!add&&!ch;i++){add=await fa();if(!add)ch=await fc();if(!add&&!ch)await sleep(1000);}
  if(!add){
    if(!ch){
      // 못 찾았으면 어느 화면이었는지 남긴다 — 다음에 원인을 바로 알 수 있게
      const seen=(await E(null,'button,a')).filter(e=>e.text).map(e=>String(e.text).slice(0,12)).slice(0,12);
      const at=String(await page.url()).replace(/^https?:\/\//,'').split('?')[0].slice(0,60);
      return{...R,error:'change-button-nf @'+at+' ['+seen.join('|')+']'};
    }
    // '새 배송지 추가'는 글자가 아니라 버튼 이름에만 있어 waitFor(글자)로는 못 기다린다 — 버튼을 몇 번 다시 찾는다
    await page.click(ch.id);for(let i=0;i<8&&!add;i++){await sleep(800);add=await fa();}
  }
  if(!add)return{...R,error:'add-address-button-nf'};
  // 주소록을 늘리지 않는다(사용자 2026-10-26) — 삭제 버튼이 있는 첫 항목(작업용)을 '수정'으로 덮어쓴다. 없을 때만 새로 추가
  const d=(await E(null,'[role=dialog]'));const k=d.findIndex((e,i)=>e.role==='button'&&e.text==='수정'&&d[i+1]&&d[i+1].role==='button'&&d[i+1].text==='삭제');
  if(k>=0){add=d[k];R.edited=true;}
}
await page.click(add.id);await sleep(1500);
const nameQ=R.gift?'받는 분':'받는 분을 입력';
let n=L(await E(nameQ),e=>e.role==='textbox');
if(!n)return{...R,error:'name-input-nf'};
await page.type(n.id,name,false);
let p=L(await E('휴대폰'),e=>e.role==='textbox');
R.phone_field_id=p?p.id:null;
// 수정 폼엔 앞 주문의 전화·배송메시지가 남아 있다 — 비운다
if(R.edited){if(p)await page.type(p.id,'',false);const mm=L(await E('직접 입력하기'),e=>e.role==='textbox');if(mm)await page.type(mm.id,'',false);}
let z=L(await E('우편번호 찾기'),e=>e.role==='button');
if(!z)return{...R,error:'zip-button-nf'};
await page.click(z.id);await sleep(1200);
const nums=s=>(String(s).match(/[0-9]+/g)||[]);const want=nums(query);
let si=L(await E('올림픽로 300'),e=>e.role==='textbox');
if(!si)return{...R,error:'address-search-input-nf'};
// 결과는 도로명(또는 지번 동·리)과 시·군·구가 같은 줄만 후보다 — 숫자만 맞는 다른 도시 주소를 골랐다(실기 10-02 나주→경주)
const NS=s=>String(s).replace(/\s+/g,'');const roadKey=((full.match(/[가-힣A-Za-z0-9.]+(?:로|길)(?=\s*\d)/)||full.match(/[가-힣]+(?:동|리|가)(?=\s+\d)/)||[''])[0]);
const guKeys=(full.match(/[가-힣]{1,6}(?:시|군|구)(?=\s)/g)||[]).filter(k=>!/(특별자치|광역|특별)시$/.test(k)&&!/^(서울|부산|대구|인천|광주|대전|울산|세종)시$/.test(k));
// 인천 개편(2026-07) — 주문은 옛 구 이름, 검색 결과는 새 이름일 수 있다
const GA=/인천/.test(full)?{서구:['서해구','검단구'],중구:['영종구','제물포구'],동구:['제물포구']}:{};
const okLine=t=>{const n=NS(t);if(roadKey&&!n.includes(NS(roadKey)))return false;if(guKeys.length&&!guKeys.some(k=>[k,...(GA[k]||[])].some(g=>n.includes(g))))return false;return true;};
async function search(q){
  await page.type(si.id,q,true);
  for(let i=0;i<8;i++){await sleep(600);
    // 앞 검색이 '결과 없음'이면 Enter 로는 다시 검색되지 않는다 — 검색 버튼을 누른다(실기 10-26)
    if(i===3){const sb=L(await E('검색'),e=>e.role==='button'&&e.text==='검색');if(sb)await page.click(sb.id);}
    const ls=(await E('[',null)).filter(e=>e.role==='link'&&/^\[\d{5}\]/.test(e.text));
    if(ls.length){let b=null,sc=-1;for(const l of ls.filter(l=>okLine(l.text))){const s=nums(l.text).filter(x=>want.includes(x)).length+(wk&&(K(l.text)||[]).join('')===wk?10:0);if(s>sc){sc=s;b=l;}}return{hit:b,count:ls.length};}
  }
  return{hit:null,count:0};
}
let {hit,count}=await search(query);
if(!hit){const sh=query.replace(/^\S*(특별자치도|특별시|광역시|특별자치시|도|시)\s+/,'');if(sh&&sh!==query)({hit,count}=await search(sh));}
// 도로명과 건물번호가 붙어 온 주소('○○로167')는 검색이 안 된다(실기 09-29) — 띄워서, 그래도 없으면 도로명+번호만으로 찾는다
if(!hit){const sp=query.replace(/([가-힣])(\d+)(?!\d|(?:번|[가-힣])?길)/g,'$1 $2');if(sp!==query)({hit,count}=await search(sp));
  if(!hit){const rd=sp.match(/[가-힣0-9]+(?:로|길)\s?\d+(?:-\d+)?(?!\d|-\d|(?:번|[가-힣])?길)/);if(rd)({hit,count}=await search(rd[0]));}}
if(!hit)return{...R,error:'address-result-nf',note:'주소 검색 결과 없음(도로명·시군구 일치 줄 없음): '+query};
R.address_results=count;
await page.click(hit.id);await sleep(1200);
const lt=hit.text;const mz=lt.match(/\[(\d{5})\]/);R.zip=mz?mz[1]:(A.postal_code||null);
let d=L(await E('상세주소'),e=>e.role==='textbox');
if(d&&detail)await page.type(d.id,detail,false);
R.address_detail=detail||null;
const use=L(await E('사용'),e=>e.role==='button'&&e.text==='사용');
if(use){await page.click(use.id);await sleep(1200);}
// 직배 폼도 저장은 confirm 이 한다 — 전화 칸이 빈 채 저장을 누르면 저장이 안 되고 폼이 남는다(실기 10-22
// 롯데온 직배 첫 주문: 전화를 채운 뒤 confirm 이 다시 저장했지만 '배송지 창이 닫히지 않음'). 수취인정보 동의만 켜 둔다
if(!R.gift){
  const ag=L(await E('수취인정보'),e=>e.role==='checkbox');
  if(ag&&ag.value!=='on')await page.click(ag.id);
}
// 되읽기 대조용 — 넣으려던 주소가 아니라 실제로 고른 검색 결과 줄을 돌려준다(입력값을 돌려주면 검증이 늘 통과한다)
R.name=name0;R.address=lt.replace(/^\[\d{5}\]\s*/,'');R.address_input=addr;
return R;
