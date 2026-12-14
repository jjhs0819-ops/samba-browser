// 롯데홈 발송약정연장 고정 스크립트 — 페이지 안에서 돌 코드를 가짜 넥사크로·fetch 로 돌려 본다.
import { describe, it, expect } from 'vitest'
import vm from 'node:vm'
import {
  buildLhExtendScript,
  isLhDryRun,
  isLhPartnersUrl,
  type LhExtendArgs
} from '../src/main/agent/lottehome-extend'

const RS = '\u001e'
const US = '\u001f'

// 조회 응답(SSV) 한 줄 — 연장 대상 1건
function searchSsv(sn: string, extra: Record<string, string> = {}): string {
  const row: Record<string, string> = {
    ORD_DTL_SN: sn,
    ORD_DTL_STAT_NM: '출하지시',
    SND_CONTR_DTIME: '20261208',
    REQ_STAT_CD: '',
    REQ_MSG: '',
    // 실제 응답에는 신청 칸도 빈 값으로 온다 — 스크립트는 응답 칸 그대로 신청 행을 만든다
    REQ_CAUS_CD: '',
    REQ_SND_CONTR_DT: '',
    ...extra
  }
  const cols = Object.keys(row)
  return [
    'SSV:utf-8',
    'ErrorCode:int=0',
    'ErrorMsg:string=',
    'Dataset:ds_grid_dlv_wthd',
    '_RowType_' + US + cols.map((c) => c + ':STRING(256)').join(US),
    'N' + US + cols.map((c) => row[c]).join(US),
    ''
  ].join(RS)
}

interface Call {
  path: string
  body: string
}

async function run(
  args: LhExtendArgs,
  reply: (path: string, body: string) => string
): Promise<{ out: Array<Record<string, string>>; calls: Call[] }> {
  const calls: Call[] = []
  const sandbox = {
    nexacro: {
      getApplication: () => ({
        gds_User: { getColumn: (_: number, k: string) => ({ entr_no: '039039' })[k] ?? '' }
      })
    },
    document: { cookie: 'JSESSIONID=abc; TS01=xyz; other=1' },
    location: { origin: 'https://partners.lotteimall.com' },
    fetch: async (url: string, init: { body: string }) => {
      const path = new URL(url).pathname
      calls.push({ path, body: init.body })
      const txt = reply(path, init.body)
      return { status: 200, text: async () => txt }
    }
  }
  const out = (await vm.runInNewContext(buildLhExtendScript(args), sandbox)) as Array<
    Record<string, string>
  >
  return { out, calls }
}

const base: LhExtendArgs = {
  sns: ['1139833276'],
  dtl: '소싱처 결제 완료, 출고 대기 중',
  rqsr_nm: '홍길동',
  rqsr_cell: '010-0000-0000'
}

describe('lottehome_extend 스크립트', () => {
  it('주소는 파트너스 https 만 받는다', () => {
    expect(isLhPartnersUrl('https://partners.lotteimall.com/nxuigen/indexPartners.jsp')).toBe(true)
    expect(isLhPartnersUrl('http://partners.lotteimall.com/')).toBe(false)
    expect(isLhPartnersUrl('https://partners.lotteimall.com.evil.com/')).toBe(false)
    expect(isLhPartnersUrl('about:blank')).toBe(false)
  })

  it('dry_run 을 안 주면 확인만이다', () => {
    expect(isLhDryRun({})).toBe(true)
    expect(isLhDryRun({ dry_run: true })).toBe(true)
    expect(isLhDryRun({ dry_run: false })).toBe(false)
  })

  it('확인만: 조회 1번, 신청 없음, 배송기일+7일', async () => {
    const { out, calls } = await run({ ...base, base: { '1139833276': '2026-12-20' } }, (_p) =>
      searchSsv('1139833276')
    )
    expect(calls.map((c) => c.path)).toEqual(['/nexa/delivery/searchDlvWthdReqList.lotte'])
    expect(out[0]).toMatchObject({ sn: '1139833276', result: 'DRY', reqDate: '2026-12-27' })
    // 세션 쿠키 값은 결과에 싣지 않는다
    expect(JSON.stringify(out)).not.toContain('abc')
  })

  it('신청: 조회→신청→재조회, 신청 본문에 사유·요청일', async () => {
    let registered = false
    const { out, calls } = await run(
      { ...base, dry_run: false, base: { '1139833276': '2026-12-20' } },
      (p) => {
        if (p.includes('regist')) {
          registered = true
          return ['SSV:utf-8', 'ErrorCode:int=0', 'ErrorMsg:string=처리되었습니다', ''].join(RS)
        }
        return searchSsv('1139833276', registered ? { REQ_STAT_CD: '10', REQ_STAT_NM: '요청' } : {})
      }
    )
    expect(calls.map((c) => c.path)).toEqual([
      '/nexa/delivery/searchDlvWthdReqList.lotte',
      '/nexa/delivery/registDlvWthdReq.lotte',
      '/nexa/delivery/searchDlvWthdReqList.lotte'
    ])
    expect(calls[1].body).toContain('<Col id="REQ_CAUS_CD">01</Col>')
    expect(calls[1].body).toContain('<Col id="REQ_SND_CONTR_DT">2026-12-27</Col>')
    expect(out[0]).toMatchObject({ result: 'OK', why: '처리되었습니다' })
    expect(out[0].after).toContain('요청')
  })

  it('롯데홈이 막은 건은 BLOCKED, 로그인 끊김은 LOGIN 으로 멈춘다', async () => {
    const blocked = await run(base, () =>
      searchSsv('1139833276', { REQ_MSG: '연장 횟수 초과', REQ_STAT_CD: '' })
    )
    expect(blocked.out[0]).toMatchObject({ result: 'BLOCKED', why: '연장 횟수 초과' })
    const login = await run(
      { ...base, sns: ['1111111', '2222222'] },
      () => "<script>alert('세션이 만료')</script>"
    )
    expect(login.out).toHaveLength(1)
    expect(login.out[0].result).toBe('LOGIN')
  })

  it('인자는 JSON 으로만 들어가 코드로 끼어들지 못한다', () => {
    const s = buildLhExtendScript({ ...base, dtl: "'); alert(1); ('" })
    expect(s).toContain('JSON.parse(')
    expect(s).not.toContain("'); alert(1); ('\n")
  })
})
