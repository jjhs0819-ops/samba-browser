
const s = await page.get({ selector: 'input[name="ReceiveName"], input[name="ReceiveAddr1"], input[name="ReceiveAddr2"]' });
const grab = (n) => {
  const m = s.tree.match(new RegExp('name=' + n + ' value="([^"]*)"'));
  return m ? m[1] : '';
};
const name = grab('ReceiveName');
const addr1 = grab('ReceiveAddr1');
const addr2 = grab('ReceiveAddr2');
const fieldAddr = (addr1 + addr2).replace(/\s+/g, '');

const nameOk = !args.name || name === args.name;

const addrArg = String(args.address || '');
// 도로명은 길 번호까지 통째로 — 번호 뒤가 '(번|한글)길'이면 건물번호가 아니다('선유로9나길' ≠ '선유로 9', GS 11-16)
// 주소에 건물번호가 없으면 상세 앞 번호를 붙여 보고, 그것도 없으면 도로명만 본다
const lead = /(?:로|길)\s*$/.test(addrArg) && String(args.address_detail || '').trim().match(/^\d+(?:-\d+)?(?=[,\s]|$)/);
const roadMatch = (lead ? addrArg + ' ' + lead[0] : addrArg).match(/([가-힣0-9]+(?:대로|로|길))\s*(\d+(?:-\d+)?)(?!\d|-\d|(?:번|[가-힣])?길)/);
const roadOnly = addrArg.match(/([가-힣0-9]+(?:로|길))\s*$/);
const core = roadMatch ? (roadMatch[1] + roadMatch[2]) : roadOnly ? roadOnly[1] : addrArg.replace(/\s+/g, '');
const addressOk = fieldAddr.includes(core);

return {
  ok: nameOk && addressOk,
  name,
  address: (addr1 + ' ' + addr2).trim()
};
