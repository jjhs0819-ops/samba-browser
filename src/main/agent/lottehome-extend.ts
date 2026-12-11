// 롯데홈 파트너스 발송약정연장 신청 — 파트너스 탭 안에서 도는 고정 스크립트.
//
// 파트너스 화면(넥사크로)의 [발송약정연장 신청] → [발송약정/발송불가복구 신청] 이 보내는 서버 호출 2개를
// 그대로 보낸다. 2026-10-29 부터 맥 크롬(~/samba-personal-secrets/scripts/lh_extend.js)에서 쓰던 것과 같은 코드다.
//   1) /nexa/delivery/searchDlvWthdReqList.lotte  (연장 대상 조회, 주문내역일련번호 1건씩)
//   2) /nexa/delivery/registDlvWthdReq.lotte      (신청 — dryRun=false 일 때만)
// run_js 는 페이지 밖 샌드박스라 넥사크로 앱 값(협력사 번호)과 세션 쿠키에 닿지 못한다. 그래서 임의 코드가 아니라
// 이 고정 스크립트만, 파트너스 주소의 탭에서만 페이지 안에 넣는다. 결과에는 쿠키·세션 값을 싣지 않는다.
import { z } from 'zod'

/** 이 도구가 일하는 파트너스 화면 호스트 */
export const LH_PARTNERS_HOST = 'partners.lotteimall.com'
/** 한 번에 받는 주문 수 — 건당 서버 호출 3번이라 도구 상한(90초) 안에 끝나게 묶음을 작게 둔다 */
export const LH_EXTEND_MAX_ORDERS = 10

const ymdRe = /^\d{4}-\d{2}-\d{2}$/

export const lhExtendInputSchema = {
  sns: z
    .array(z.string().regex(/^\d{6,20}$/))
    .min(1)
    .max(LH_EXTEND_MAX_ORDERS),
  base: z.record(z.string(), z.string().regex(ymdRe)).optional(),
  days: z.number().int().min(1).max(14).optional(),
  dry_run: z.boolean().optional(),
  caus: z.enum(['01', '02', '03', '04', '05']).optional(),
  // 상세사유는 스크립트가 사장님 지정 고정 문구로 넣는다(12-11) — 이 값은 쓰지 않는다
  dtl: z.string().max(200).optional(),
  rqsr_nm: z.string().min(1).max(20),
  rqsr_cell: z.string().regex(/^0\d{1,2}-?\d{3,4}-?\d{4}$/)
}

export interface LhExtendArgs {
  sns: string[]
  base?: Record<string, string>
  days?: number
  dry_run?: boolean
  caus?: '01' | '02' | '03' | '04' | '05'
  dtl?: string
  rqsr_nm: string
  rqsr_cell: string
}

/** 파트너스 화면 주소인지(다른 사이트 탭에는 스크립트를 넣지 않는다) */
export function isLhPartnersUrl(url: string): boolean {
  try {
    const u = new URL(url)
    return u.protocol === 'https:' && u.hostname === LH_PARTNERS_HOST
  } catch {
    return false
  }
}

/** 드라이런이 기본이다 — 신청은 dry_run:false 를 분명히 줄 때만 */
export function isLhDryRun(args: Pick<LhExtendArgs, 'dry_run'>): boolean {
  return args.dry_run !== false
}

// 맥 크롬에서 쓰던 함수 그대로(수정하면 맥 사본과 함께 고친다)
export const LH_EXTEND_FN = `async function lhExtend(cfg) {
  const RS = '\\u001e', US = '\\u001f', NUL = '\\u0003'
  const HOST = 'https://partner.lotteimall.com'
  const app = nexacro.getApplication()
  const user = (k) => String(app.gds_User.getColumn(0, k) || '').trim()
  const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const ymd = (d) => d.getFullYear() + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0')
  const today = new Date()
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
  // 고객 안내문(상세사유) — 사장님 지정 문구(12-11), 무조건 이 글로 넣는다(cfg.dtl 은 쓰지 않는다)
  const md = (d) => (d.getMonth() + 1) + '월 ' + d.getDate() + '일'
  const notice = '예상 배송 일정은 ' + md(today) + '~' + md(addDays(today, 7)) +
    ' 입니다. 불편을 드려 죄송합니다. 최대한 빠르게 배송이 될 수 있도록 노력하겠습니다. 조금만 더 기다려주시면 감사하겠습니다.'

  // 앱이 하듯 세션 쿠키를 Parameters 로 실어 보낸다
  const ck = Object.fromEntries(document.cookie.split('; ').filter(Boolean).map((s) => {
    const i = s.indexOf('='); return [s.slice(0, i), s.slice(i + 1)]
  }))
  const params = (extra = {}) => '<Parameters><Parameter id="evCookie" />' +
    Object.keys(ck).filter((n) => n === 'JSESSIONID' || /^TS/.test(n))
      .map((n) => \`<Parameter id="\${n}">\${esc(ck[n])}</Parameter>\`).join('') +
    Object.entries(extra).map(([k, v]) => \`<Parameter id="\${k}">\${esc(v)}</Parameter>\`).join('') +
    '</Parameters>'

  // rows: [{type:'normal'|'update', cur:{...}, org:{...}}]
  const dataset = (id, cols, rows) => {
    const ci = cols.map((c) => \`<Column id="\${c}" type="STRING" size="256" />\`).join('')
    const body = rows.map((r) => {
      const cells = (o) => cols.map((c) => \`<Col id="\${c}">\${esc(o[c])}</Col>\`).join('')
      const org = r.org ? \`<OrgRow>\${cells(r.org)}</OrgRow>\` : ''
      return \`<Row\${r.type && r.type !== 'normal' ? \` type="\${r.type}"\` : ''}>\${cells(r.cur)}\${org}</Row>\`
    }).join('')
    return \`<Dataset id="\${id}"><ColumnInfo>\${ci}</ColumnInfo><Rows>\${body}</Rows></Dataset>\`
  }

  const parseSSV = (txt) => {
    const out = { code: null, msg: '', ds: {} }
    const recs = txt.split(RS)
    let cur = null, cols = null
    for (const r of recs) {
      if (r.startsWith('ErrorCode:')) { out.code = Number(r.split('=')[1]); continue }
      if (r.startsWith('ErrorMsg:')) { out.msg = r.slice(r.indexOf('=') + 1); continue }
      if (r.startsWith('Dataset:')) { cur = r.slice(8); out.ds[cur] = []; cols = null; continue }
      if (cur && r.startsWith('_RowType_')) { cols = r.split(US).slice(1).map((c) => c.split(':')[0]); continue }
      if (cur && cols && r.length > 1) {
        const f = r.split(US)
        const row = {}
        cols.forEach((c, i) => { const v = f[i + 1]; row[c] = v === NUL || v === undefined ? '' : v })
        out.ds[cur].push(row)
      } else if (r === '') { cur = null; cols = null }
    }
    return out
  }

  const post = async (path, datasetsXml, extra) => {
    const body = '<?xml version="1.0" encoding="UTF-8"?>' +
      '<Root xmlns="http://www.nexacroplatform.com/platform/dataset">' + params(extra) + datasetsXml + '</Root>'
    const r = await fetch(HOST + path, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'text/xml' }, body })
    const txt = await r.text()
    if (!txt.startsWith('SSV')) {
      const m = txt.match(/alert\\(['"]([^'"]{0,120})/)
      throw new Error('LOGIN_REQUIRED: ' + (m ? m[1] : 'HTTP ' + r.status))
    }
    return parseSSV(txt)
  }
  const boHeader = (wise) => dataset('gds_boHeader', ['WISE_PARAM_DS'], [{ cur: { WISE_PARAM_DS: wise } }])

  const search = async (sn) => {
    const srch = {
      entr_no: user('entr_no'), entr_contr_no: user('entr_contr_no'), lwst_entr_no: user('lwst_entr_no'),
      search_base_gubun: 'ORD', ord_no_search: 'Y', req_sct_cd: '10',
      date_gubun: 'rlor_dtime', start_date: ymd(addDays(today, -10)), end_date: ymd(today),
      search_target: '1', order_search_gubun: 'ord_dtl_sn', order_search_text: sn,
      ord_dtl_stat_15: 'Y', ord_dtl_stat_22: 'Y', ord_dtl_stat_16: 'Y',
    }
    const res = await post('/nexa/delivery/searchDlvWthdReqList.lotte',
      boHeader('ds_srch') + dataset('ds_srch', Object.keys(srch), [{ cur: srch }]))
    if (res.code < 0) throw new Error('조회 실패: ' + res.msg)
    return (res.ds.ds_grid_dlv_wthd || []).filter((r) => r.ORD_DTL_SN === sn)
  }

  const results = []
  for (const sn of cfg.sns) {
    const out = { sn }
    try {
      const rows = await search(sn)
      if (!rows.length) { out.result = 'SKIP'; out.why = '연장 대상 조회 안 됨(이미 출고/취소/기간 밖)'; results.push(out); continue }
      const row = rows[0]
      out.stat = row.ORD_DTL_STAT_NM
      out.contrDt = row.SND_CONTR_DTIME
      if (row.REQ_MSG && row.REQ_STAT_CD !== '10') { out.result = 'BLOCKED'; out.why = row.REQ_MSG; results.push(out); continue }
      if (row.REQ_STAT_CD === '10') { out.result = 'ALREADY'; out.why = '이미 신청 중(요청번호 ' + row.REQ_NO + ')'; results.push(out); continue }
      // 연장일 = 배송기일(cfg.base[sn] 또는 현재 약정일) + days, 오늘 이전 불가
      const baseStr = (cfg.base && cfg.base[sn]) || String(row.SND_CONTR_DTIME || '').slice(0, 10)
      const base = baseStr ? new Date(baseStr.replace(/(\\d{4})(\\d{2})(\\d{2})/, '$1-$2-$3')) : today
      let target = addDays(base, cfg.days || 7)
      if (target < addDays(today, 1)) target = addDays(today, cfg.days || 7)
      const dt = ymd(target)
      out.reqDate = dt.slice(0, 4) + '-' + dt.slice(4, 6) + '-' + dt.slice(6)
      if (cfg.dryRun) { out.result = 'DRY'; results.push(out); continue }

      const cols = Object.keys(row)
      const cur = Object.assign({}, row, {
        CHK: '1', REQ_SCT_CD: '10', REQ_CAUS_CD: cfg.caus || '01', REQ_SND_CONTR_DT: out.reqDate,
        CUST_GD_YN: 'Y', REQ_DTL_CAUS: notice, RQSR_NM: cfg.rqsrNm, RQSR_CELL_NO: cfg.rqsrCell,
      })
      const res = await post('/nexa/delivery/registDlvWthdReq.lotte',
        boHeader('') + dataset('ds_param', cols, [{ type: 'update', cur, org: row }]), { inv_no: '' })
      out.result = res.code < 0 ? 'FAIL' : 'OK'
      out.why = res.msg
      if (res.code >= 0) {
        const chk = await search(sn)
        out.after = chk.length ? (chk[0].REQ_STAT_NM || chk[0].REQ_STAT_CD) + ' ' + (chk[0].REQ_SND_CONTR_DT || '') : '조회 안 됨'
      }
    } catch (e) {
      out.result = String(e.message).startsWith('LOGIN_REQUIRED') ? 'LOGIN' : 'ERROR'
      out.why = String(e.message).slice(0, 200)
      if (out.result === 'LOGIN') { results.push(out); break }
    }
    results.push(out)
  }
  return results
}`

/** 페이지에 넣을 스크립트 한 덩어리. 인자는 JSON 으로만 넘긴다(코드에 끼워 넣지 않는다) */
export function buildLhExtendScript(args: LhExtendArgs): string {
  const cfg = {
    sns: args.sns,
    base: args.base ?? {},
    days: args.days ?? 7,
    dryRun: isLhDryRun(args),
    caus: args.caus ?? '01',
    rqsrNm: args.rqsr_nm,
    rqsrCell: args.rqsr_cell
  }
  return `(async () => {\n${LH_EXTEND_FN}\nreturn await lhExtend(JSON.parse(${JSON.stringify(JSON.stringify(cfg))}))\n})()`
}
