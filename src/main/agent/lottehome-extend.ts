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
  rqsr_cell: z.string().regex(/^0\d{1,2}-?\d{3,4}-?\d{4}$/),
  // [2026-12-14] 새 시스템 — 옛 서버 호출(api)은 경로가 죽어, 열려 있는 [발송약정연장 신청] 창의 넥사크로 값을
  // 직접 다룬다. inspect = 창 구조 읽기만 / form = 대상 행에 값 넣기(dry_run:false 면 신청 버튼까지)
  mode: z.enum(['api', 'inspect', 'form']).optional(),
  ds: z
    .string()
    .regex(/^[A-Za-z0-9_]{1,60}$/)
    .optional(),
  sn_col: z
    .string()
    .regex(/^[A-Za-z0-9_]{1,40}$/)
    .optional(),
  set: z.record(z.string().regex(/^[A-Za-z0-9_]{1,40}$/), z.string().max(300)).optional(),
  button: z.string().max(40).optional(),
  // [12-15] 두 번째 창(BO02_DlvWthdReqScript_P) — 폼 경로(부분 글자)로 대상 폼을 고르고, 입력칸(컴포넌트) 값을 넣는다
  form: z
    .string()
    .regex(/^[A-Za-z0-9_:>/#.*]{1,120}$/)
    .optional(),
  comps: z.record(z.string().regex(/^[A-Za-z0-9_]{1,60}$/), z.string().max(300)).optional()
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
  mode?: 'api' | 'inspect' | 'form'
  ds?: string
  sn_col?: string
  set?: Record<string, string>
  button?: string
  form?: string
  comps?: Record<string, string>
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
export function isLhDryRun(args: Pick<LhExtendArgs, 'dry_run' | 'mode'>): boolean {
  // 구조 읽기는 늘 확인만이다
  if (args.mode === 'inspect') return true
  return args.dry_run !== false
}

// 맥 크롬에서 쓰던 함수 그대로(수정하면 맥 사본과 함께 고친다)
export const LH_EXTEND_FN = `async function lhExtend(cfg) {
  const RS = '\\u001e', US = '\\u001f', NUL = '\\u0003'
  // [12-14] 새 시스템은 partners.lotteimall.com — 지금 탭과 같은 주소로 보낸다(다른 주소면 쿠키가 안 실린다)
  const HOST = String((nexacro.getApplication() || {}).gs_BoUrl || location.origin).replace(/\\/$/, '')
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
  if (args.mode === 'inspect' || args.mode === 'form') return buildLhFormScript(args)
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

// ── [2026-12-14] 새 시스템: 열려 있는 [발송약정연장 신청] 창을 넥사크로 값으로 다룬다 ─────────────────────
// 표 칸(요청 발송약정일·사유·상세사유)은 요소 목록에 안 잡히고 좌표 클릭으로도 입력창이 안 열렸다(12-14 실측).
// 그래서 창의 데이터셋에 값을 넣고(form), 창의 [신청] 버튼을 넥사크로 click() 으로 누른다.
// inspect 는 창 구조(데이터셋·칸 이름·코드표·버튼·서버 호출 주소)만 돌려준다 — 고객 이름·연락처·주소 칸은 싣지 않는다.
export const LH_FORM_FN = `async function lhForm(cfg) {
  const app = nexacro.getApplication()
  const forms = []
  const seen = new Set()
  const walkForm = (form, path, depth) => {
    if (!form || depth > 12 || seen.has(form)) return
    seen.add(form)
    forms.push({ form, path })
    const comps = form.components
    if (comps) for (let i = 0; i < comps.length; i++) {
      const c = comps[i]
      if (!c) continue
      if (c.form) walkForm(c.form, path + '/' + c.name, depth + 1)
      if (c.tabpages) for (let t = 0; t < c.tabpages.length; t++) {
        const tp = c.tabpages[t]
        if (tp && tp.form) walkForm(tp.form, path + '/' + c.name + '#' + t, depth + 1)
      }
    }
  }
  const walkFrame = (f, path, depth) => {
    if (!f || depth > 12) return
    if (f.form) walkForm(f.form, path, depth)
    const fr = f.frames
    if (fr) for (let i = 0; i < fr.length; i++) if (fr[i]) walkFrame(fr[i], path + '>' + fr[i].name, depth + 1)
  }
  walkFrame(app.mainframe, 'main', 0)
  try {
    const ps = nexacro.getPopupFrames ? nexacro.getPopupFrames() : null
    if (ps) for (let i = 0; i < ps.length; i++) if (ps[i]) walkFrame(ps[i], 'popup:' + ps[i].name, 0)
  } catch (e) {}
  try {
    const pf = app.popupframes
    if (pf) for (let i = 0; i < pf.length; i++) if (pf[i]) walkFrame(pf[i], 'apopup:' + pf[i].name, 0)
  } catch (e) {}

  const isDs = (o) => o && typeof o.getColCount === 'function' && typeof o.getRowCount === 'function'
  const colsOf = (ds) => { const c = []; for (let i = 0; i < ds.getColCount(); i++) c.push(ds.getColID(i)); return c }
  // 고객 개인정보로 보이는 칸은 값을 싣지 않는다
  const PII = /NM$|NAME|TEL|CELL|HP|PHON|ADDR|ZIP|POST|EMAIL|MAIL|BIRTH|RCVR|ORDR|CUST_NO|MEM/i
  const SAFE = (c) => !PII.test(c) || /STAT_NM|CAUS_NM|SCT_NM|GUBUN_NM|CD_NM|REQ_.*NM|DLV.*NM/i.test(c)
  const rowOf = (ds, r, cols) => { const o = {}; for (const c of cols) if (SAFE(c)) o[c] = String(ds.getColumn(r, c) ?? ''); return o }
  const dsList = (form) => {
    const out = []
    const objs = form.objects
    if (objs) for (let i = 0; i < objs.length; i++) if (isDs(objs[i])) out.push(objs[i])
    return out
  }
  const target = /REQ_SND|SND_CONTR|WTHD|REQ_CAUS|REQ_DTL/i
  // 연장 창 = 신청 칸이 있는 데이터셋을 가진 폼(여럿이면 행이 있는 쪽)
  let host = null, hostDs = null
  for (const f of forms) {
    for (const ds of dsList(f.form)) {
      const cols = colsOf(ds)
      if ((cfg.ds && ds.name === cfg.ds) || (!cfg.ds && cols.some((c) => target.test(c)))) {
        if (!hostDs || (ds.getRowCount() > 0 && hostDs.getRowCount() === 0)) { host = f; hostDs = ds }
      }
    }
  }
  // 폼 경로를 주면 그 폼이 대상(데이터셋은 이름 지정 > 행 있는 첫 데이터셋)
  if (cfg.form) {
    host = null; hostDs = null
    for (const f of forms) {
      if (f.path.indexOf(cfg.form) < 0) continue
      host = f
      for (const ds of dsList(f.form)) {
        if (cfg.ds ? ds.name === cfg.ds : (!hostDs || (ds.getRowCount() > 0 && hostDs.getRowCount() === 0))) hostDs = ds
      }
      break
    }
  }
  // 입력칸(컴포넌트) 목록 — 화면 글자·값만(개인정보 칸 이름이면 값은 뺀다)
  const compsOf = (form, pre, depth, out) => {
    const cs = form && form.components
    if (!cs || depth > 4) return out
    for (let i = 0; i < cs.length; i++) {
      const c = cs[i]
      if (!c) continue
      const t = c._type_name || (c.constructor && c.constructor.name) || ''
      let v = ''
      try { v = c.value == null ? '' : String(c.value) } catch (e) {}
      out.push({ name: pre + c.name, type: t, text: typeof c.text === 'string' ? c.text.slice(0, 40) : '', value: PII.test(c.name) ? '(가림)' : v.slice(0, 80), bind: c.innerdataset ? String(c.innerdataset.name || c.innerdataset).slice(0, 40) : '' })
      if (c.form && !c.tabpages) compsOf(c.form, pre + c.name + '.', depth + 1, out)
    }
    return out
  }
  if (cfg.mode === 'inspect' && !cfg.button && cfg.form === '*') {
    // 모든 폼의 경로·데이터셋·버튼 목록(두 번째 창 찾기용)
    const all = forms.map((f) => ({
      path: f.path,
      url: String(f.form.url || f.form._url || '').slice(0, 120),
      ds: dsList(f.form).map((d) => d.name + ':' + d.getRowCount()),
      btns: compsOf(f.form, '', 2, []).filter((c) => c.text).map((c) => c.name + '=' + c.text).slice(0, 20)
    }))
    return JSON.stringify({ all }).slice(0, 60000)
  }
  if (cfg.mode === 'inspect' && !cfg.button && cfg.form && host) {
    const res = { path: host.path, comps: compsOf(host.form, '', 0, []), datasets: [] }
    for (const ds of dsList(host.form)) {
      const cols = colsOf(ds)
      const n = ds.getRowCount()
      const rows = []
      for (let r = 0; r < Math.min(n, 30); r++) rows.push(rowOf(ds, r, cols))
      res.datasets.push({ id: ds.name, cols, rows: n, sample: rows })
    }
    const calls = []
    for (const k of Object.keys(host.form)) {
      try {
        const v = host.form[k]
        if (typeof v !== 'function') continue
        const src = String(v)
        if (!/transaction|cfbo_Tran|\\.lotte/.test(src)) continue
        calls.push({ fn: k, src: src.slice(0, 4000) })
      } catch (e) {}
    }
    res.calls = calls
    return JSON.stringify(res).slice(0, 60000)
  }
  if (cfg.mode === 'inspect' && cfg.button && host) {
    // 함수 하나의 전체 소스(신청 버튼이 어느 서버 주소로 무엇을 보내는지 읽기용)
    const names = cfg.button.split(',')
    const out = {}
    for (const n of names) { try { out[n] = String(host.form[n]).slice(0, 12000) } catch (e) { out[n] = 'ERR ' + e } }
    return JSON.stringify(out)
  }
  if (cfg.mode === 'inspect') {
    const res = { forms: forms.length, host: host ? host.path : null, datasets: [], buttons: [], calls: [] }
    const pick = host ? [host] : forms.filter((f) => dsList(f.form).some((d) => colsOf(d).some((c) => target.test(c))))
    for (const f of pick) {
      for (const ds of dsList(f.form)) {
        const cols = colsOf(ds)
        const n = ds.getRowCount()
        const small = cols.length <= 5 && n <= 30
        const rows = []
        for (let r = 0; r < Math.min(n, small ? 30 : 3); r++) rows.push(rowOf(ds, r, cols))
        res.datasets.push({ path: f.path, id: ds.name, cols, rows: n, sample: rows })
      }
      const comps = f.form.components
      if (comps) for (let i = 0; i < comps.length; i++) {
        const c = comps[i]
        if (c && typeof c.text === 'string' && c.text && typeof c.click === 'function') {
          res.buttons.push(c.name + '=' + c.text)
          // 버튼에 걸린 처리 함수 소스(신청 버튼이 무엇을 확인하고 어디로 보내는지)
          try {
            const hs = (c.onclick && c.onclick._user_handlers) || []
            for (let h = 0; h < hs.length; h++) {
              const fn = hs[h] && (hs[h].handler || hs[h])
              if (typeof fn === 'function') res.handlers = (res.handlers || []).concat([{ btn: c.name, src: String(fn).slice(0, 15000) }])
            }
          } catch (e) {}
        }
      }
      for (const k of Object.keys(f.form)) {
        try {
          const v = f.form[k]
          if (typeof v !== 'function') continue
          const src = String(v)
          if (!/transaction|\\.lotte|\\.do\\b/.test(src)) continue
          const urls = (src.match(/["'][^"'\\s]{2,120}\\.(lotte|do)["']/g) || []).slice(0, 6)
          const svc = (src.match(/transaction\\(\\s*["'][^"']{1,60}["']/g) || []).slice(0, 6)
          res.calls.push({ fn: k, urls, svc, head: src.slice(0, 600) })
        } catch (e) {}
      }
    }
    return JSON.stringify(res).slice(0, 60000)
  }

  // form: 대상 행에 값 넣기
  if (cfg.form && host && Object.keys(cfg.comps || {}).length) {
    // 두 번째 창: 입력칸 값 넣기(콤보는 코드값) → dry 면 여기까지, 아니면 버튼
    const today0 = new Date()
    const add0 = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
    const md0 = (d) => (d.getMonth() + 1) + '월 ' + d.getDate() + '일'
    const notice0 = '예상 배송 일정은 ' + md0(today0) + '~' + md0(add0(today0, 7)) +
      ' 입니다. 불편을 드려 죄송합니다. 최대한 빠르게 배송이 될 수 있도록 노력하겠습니다. 조금만 더 기다려주시면 감사하겠습니다.'
    const all = compsOf(host.form, '', 0, [])
    const byName = (n) => {
      const parts = n.split('.')
      let form = host.form, c = null
      for (let i = 0; i < parts.length; i++) {
        c = form && form.components ? form.components[parts[i]] : null
        if (!c) return null
        form = c.form
      }
      return c
    }
    const setLog = []
    for (const [k, v0] of Object.entries(cfg.comps)) {
      const c = byName(k)
      if (!c) return JSON.stringify({ result: 'ERROR', why: '없는 입력칸: ' + k, comps: all.map((x) => x.name) })
      const v = v0 === '{NOTICE}' ? notice0 : v0
      if (typeof c.set_value === 'function') c.set_value(v)
      else c.value = v
      try { if (typeof c.on_fire_onchanged === 'function') c.on_fire_onchanged(c, '', v) } catch (e) {}
      setLog.push(k + '=' + String(c.value).slice(0, 120))
    }
    const out2 = { result: cfg.dryRun ? 'DRY' : 'SET', path: host.path, set: setLog, notice: notice0, comps: compsOf(host.form, '', 0, []) }
    if (cfg.dryRun || !cfg.button) return JSON.stringify(out2)
    let b2 = null
    for (const x of all) { const c = byName(x.name); if (c && c.text === cfg.button && typeof c.click === 'function') { b2 = c; break } }
    if (!b2) { out2.result = 'ERROR'; out2.why = '버튼 없음: ' + cfg.button; return JSON.stringify(out2) }
    const msgs2 = []
    const f2 = host.form, w2 = window
    const sv = { wc: w2.confirm, wa: w2.alert, fc: f2.confirm, fa: f2.alert, sc: f2.cfbo_ConfirmBox, sa: f2.cfbo_AlertBox }
    w2.confirm = (m) => { msgs2.push('confirm:' + String(m).slice(0, 200)); return true }
    w2.alert = (m) => { msgs2.push('alert:' + String(m).slice(0, 200)) }
    f2.confirm = (m) => { msgs2.push('fconfirm:' + String(m).slice(0, 200)); return true }
    f2.alert = (m) => { msgs2.push('falert:' + String(m).slice(0, 200)) }
    f2.cfbo_ConfirmBox = function (scope, oMsg, cb) {
      msgs2.push('ask:' + String((oMsg && oMsg.msg) || oMsg || '').slice(0, 200))
      if (typeof cb === 'function') cb.call(scope || f2, 'auto', (scope || f2).MB_YES)
      else if (typeof cb === 'string' && (scope || f2)[cb]) (scope || f2)[cb]('auto', (scope || f2).MB_YES)
    }
    f2.cfbo_AlertBox = function (scope, oMsg, cb) {
      msgs2.push('say:' + String((oMsg && oMsg.msg) || oMsg || '').slice(0, 200))
      if (typeof cb === 'function') cb.call(scope || f2, 'auto', 100)
      else if (typeof cb === 'string' && (scope || f2)[cb]) (scope || f2)[cb]('auto', 100)
    }
    try {
      b2.click()
      await new Promise((r) => setTimeout(r, 8000))
    } finally {
      w2.confirm = sv.wc; w2.alert = sv.wa; f2.confirm = sv.fc; f2.alert = sv.fa
      f2.cfbo_ConfirmBox = sv.sc; f2.cfbo_AlertBox = sv.sa
    }
    out2.result = 'CLICKED'
    out2.msgs = msgs2
    return JSON.stringify(out2)
  }
  if (!hostDs) return JSON.stringify({ result: 'NO_FORM', why: '발송약정연장 창(신청 칸 데이터셋)을 못 찾음 — 창을 먼저 열고 조회' })
  const snCol = cfg.snCol || 'ORD_DTL_SN'
  const sn = String(cfg.sns[0])
  let row = -1
  for (let r = 0; r < hostDs.getRowCount(); r++) if (String(hostDs.getColumn(r, snCol) ?? '') === sn) { row = r; break }
  if (row < 0) return JSON.stringify({ result: 'SKIP', why: '창 목록에 그 주문내역일련번호 없음', rows: hostDs.getRowCount() })
  const today = new Date()
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
  const md = (d) => (d.getMonth() + 1) + '월 ' + d.getDate() + '일'
  // 고객 안내문(상세사유) — 사장님 지정 문구(12-11), '{NOTICE}' 자리에 무조건 이 글
  const notice = '예상 배송 일정은 ' + md(today) + '~' + md(addDays(today, 7)) +
    ' 입니다. 불편을 드려 죄송합니다. 최대한 빠르게 배송이 될 수 있도록 노력하겠습니다. 조금만 더 기다려주시면 감사하겠습니다.'
  const cols = colsOf(hostDs)
  const before = rowOf(hostDs, row, cols)
  const set = cfg.set || {}
  const missing = Object.keys(set).filter((k) => !cols.includes(k))
  if (missing.length) return JSON.stringify({ result: 'ERROR', why: '없는 칸: ' + missing.join(',') })
  hostDs.set_enableevent && hostDs.set_enableevent(true)
  for (const [k, v] of Object.entries(set)) hostDs.setColumn(row, k, v === '{NOTICE}' ? notice : v)
  const after = rowOf(hostDs, row, cols)
  const out = { result: cfg.dryRun ? 'DRY' : 'SET', path: host.path, ds: hostDs.name, row, before, after, notice }
  if (cfg.dryRun || !cfg.button) return JSON.stringify(out)

  // 신청 버튼 — 창이 띄우는 확인·알림은 자동으로 '확인' 하고 글을 모은다
  let btn = null
  const comps = host.form.components
  if (comps) for (let i = 0; i < comps.length; i++) { const c = comps[i]; if (c && c.text === cfg.button && typeof c.click === 'function') { btn = c; break } }
  if (!btn) { out.result = 'ERROR'; out.why = '버튼 없음: ' + cfg.button; return JSON.stringify(out) }
  const msgs = []
  const w = window, f = host.form
  const saved = { wc: w.confirm, wa: w.alert, fc: f.confirm, fa: f.alert }
  w.confirm = (m) => { msgs.push('confirm:' + String(m).slice(0, 200)); return true }
  w.alert = (m) => { msgs.push('alert:' + String(m).slice(0, 200)) }
  f.confirm = (m) => { msgs.push('fconfirm:' + String(m).slice(0, 200)); return true }
  f.alert = (m) => { msgs.push('falert:' + String(m).slice(0, 200)) }
  // 넥사크로 확인창·알림창(cfbo_ConfirmBox·cfbo_AlertBox)은 화면 팝업이라 위 덮개로 안 잡힌다 — 글을 모으고 '예'로 답한다
  const sc = f.cfbo_ConfirmBox, sa = f.cfbo_AlertBox
  f.cfbo_ConfirmBox = function (scope, oMsg, cb) {
    msgs.push('ask:' + String((oMsg && oMsg.msg) || '').slice(0, 200))
    if (typeof cb === 'function') cb.call(scope || f, 'auto', (scope || f).MB_YES)
    else if (typeof cb === 'string' && (scope || f)[cb]) (scope || f)[cb]('auto', (scope || f).MB_YES)
  }
  f.cfbo_AlertBox = function (scope, oMsg, cb) {
    msgs.push('say:' + String((oMsg && oMsg.msg) || '').slice(0, 200))
    if (typeof cb === 'function') cb.call(scope || f, 'auto', 100)
  }
  try {
    btn.click()
    await new Promise((r) => setTimeout(r, 8000))
  } finally {
    w.confirm = saved.wc; w.alert = saved.wa; f.confirm = saved.fc; f.alert = saved.fa
    f.cfbo_ConfirmBox = sc; f.cfbo_AlertBox = sa
  }
  out.result = 'CLICKED'
  out.msgs = msgs
  out.final = hostDs.getRowCount() > row ? rowOf(hostDs, row, cols) : null
  return JSON.stringify(out)
}`

/** 새 시스템용(inspect·form) 페이지 스크립트. 인자는 JSON 으로만 넘긴다 */
export function buildLhFormScript(args: LhExtendArgs): string {
  const cfg = {
    mode: args.mode,
    sns: args.sns,
    ds: args.ds ?? '',
    snCol: args.sn_col ?? '',
    set: args.set ?? {},
    button: args.button ?? '',
    form: args.form ?? '',
    comps: args.comps ?? {},
    dryRun: isLhDryRun(args)
  }
  return `(async () => {\n${LH_FORM_FN}\nreturn await lhForm(JSON.parse(${JSON.stringify(JSON.stringify(cfg))}))\n})()`
}
