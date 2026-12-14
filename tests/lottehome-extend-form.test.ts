// 새 시스템 연장 창(넥사크로 폼) 스크립트 — 가짜 넥사크로 폼으로 돌려 본다 [2026-12-14]
import { describe, it, expect } from 'vitest'
import vm from 'node:vm'
import {
  buildLhExtendScript,
  isLhDryRun,
  type LhExtendArgs
} from '../src/main/agent/lottehome-extend'

class FakeDs {
  name: string
  cols: string[]
  data: Array<Record<string, string>>
  constructor(name: string, cols: string[], data: Array<Record<string, string>>) {
    this.name = name
    this.cols = cols
    this.data = data
  }
  getColCount(): number {
    return this.cols.length
  }
  getColID(i: number): string {
    return this.cols[i]
  }
  getRowCount(): number {
    return this.data.length
  }
  getColumn(r: number, c: string): string {
    return this.data[r][c]
  }
  setColumn(r: number, c: string, v: string): void {
    this.data[r][c] = v
  }
}

function coll<T>(items: T[]): T[] & { length: number } {
  return items
}

function makeWorld(clickEffect?: (form: Record<string, unknown>) => void): {
  sandbox: Record<string, unknown>
  grid: FakeDs
} {
  const grid = new FakeDs(
    'ds_grid',
    [
      'CHK',
      'ORD_DTL_SN',
      'ORD_NO',
      'REQ_SND_CONTR_DT',
      'REQ_CAUS_CD',
      'REQ_DTL_CAUS',
      'RCVR_NM',
      'RCVR_CELL_NO'
    ],
    [
      {
        CHK: '0',
        ORD_DTL_SN: '1145068420',
        ORD_NO: '20261214H68115',
        REQ_SND_CONTR_DT: '',
        REQ_CAUS_CD: '',
        REQ_DTL_CAUS: '',
        RCVR_NM: '홍길동',
        RCVR_CELL_NO: '010-0000-0000'
      }
    ]
  )
  const codes = new FakeDs('ds_caus', ['CD', 'CD_NM'], [{ CD: '01', CD_NM: '재고확보지연' }])
  const popupForm: Record<string, unknown> = {
    objects: coll([grid, codes]),
    components: coll([] as unknown[]),
    fn_save: function () {
      return 'this.transaction("save", "svc::nexa/x/registDlvWthdReq.lotte")'
    }
  }
  const btn = {
    name: 'btn_req',
    text: '발송약정/발송불가복구 신청',
    click: () => {
      ;(popupForm.confirm as (m: string) => boolean)('신청하시겠습니까?')
      clickEffect?.(popupForm)
    }
  }
  ;(popupForm.components as unknown[]).push(btn)
  const mainForm = { objects: coll([]), components: coll([]) }
  const sandbox: Record<string, unknown> = {
    nexacro: {
      getApplication: () => ({ mainframe: { form: mainForm, frames: coll([]) } }),
      getPopupFrames: () => coll([{ name: 'pop_wthd', form: popupForm, frames: coll([]) }])
    },
    setTimeout: (f: () => void) => f(),
    JSON
  }
  sandbox.window = sandbox
  return { sandbox, grid }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function run(args: Partial<LhExtendArgs>, sandbox: Record<string, unknown>): Promise<any> {
  const full: LhExtendArgs = {
    sns: ['1145068420'],
    rqsr_nm: 'x',
    rqsr_cell: '010-1234-5678',
    ...args
  }
  const raw = await vm.runInNewContext(buildLhExtendScript(full), sandbox)
  return JSON.parse(raw as string)
}

describe('롯데홈 연장 창(새 시스템) 스크립트', () => {
  it('inspect 는 늘 확인만이고 개인정보 칸 값은 싣지 않는다', async () => {
    expect(isLhDryRun({ mode: 'inspect', dry_run: false })).toBe(true)
    const { sandbox } = makeWorld()
    const res = await run({ mode: 'inspect' }, sandbox)
    expect(res.host).toBe('popup:pop_wthd')
    const grid = res.datasets.find((d: { id: string }) => d.id === 'ds_grid')
    expect(grid.cols).toContain('REQ_SND_CONTR_DT')
    expect(grid.sample[0].ORD_DTL_SN).toBe('1145068420')
    expect(grid.sample[0].RCVR_NM).toBeUndefined()
    expect(grid.sample[0].RCVR_CELL_NO).toBeUndefined()
    const codes = res.datasets.find((d: { id: string }) => d.id === 'ds_caus')
    expect(codes.sample[0].CD_NM).toBe('재고확보지연')
    expect(res.buttons).toContain('btn_req=발송약정/발송불가복구 신청')
    expect(JSON.stringify(res.calls)).toContain('registDlvWthdReq.lotte')
  })

  it('form 확인만: 값만 넣고 버튼은 안 누른다 · {NOTICE} 는 고정 안내문', async () => {
    let clicked = false
    const { sandbox, grid } = makeWorld(() => {
      clicked = true
    })
    const res = await run(
      {
        mode: 'form',
        set: { CHK: '1', REQ_SND_CONTR_DT: '20261223', REQ_DTL_CAUS: '{NOTICE}' },
        button: '발송약정/발송불가복구 신청'
      },
      sandbox
    )
    expect(res.result).toBe('DRY')
    expect(clicked).toBe(false)
    expect(grid.data[0].REQ_SND_CONTR_DT).toBe('20261223')
    expect(grid.data[0].REQ_DTL_CAUS).toMatch(
      /^예상 배송 일정은 \d+월 \d+일~\d+월 \d+일 입니다\. 불편을 드려 죄송합니다\./
    )
  })

  it('form 신청: 버튼을 누르고 확인창은 자동 확인, 글을 모은다', async () => {
    let clicked = false
    const { sandbox } = makeWorld(() => {
      clicked = true
    })
    const res = await run(
      { mode: 'form', dry_run: false, set: { CHK: '1' }, button: '발송약정/발송불가복구 신청' },
      sandbox
    )
    expect(res.result).toBe('CLICKED')
    expect(clicked).toBe(true)
    expect(res.msgs).toContain('fconfirm:신청하시겠습니까?')
  })

  it('없는 칸·없는 주문은 손대지 않고 알린다', async () => {
    const { sandbox, grid } = makeWorld()
    const a = await run({ mode: 'form', set: { NOPE: '1' } }, sandbox)
    expect(a.result).toBe('ERROR')
    const b = await run({ mode: 'form', sns: ['999999999'], set: { CHK: '1' } }, sandbox)
    expect(b.result).toBe('SKIP')
    expect(grid.data[0].CHK).toBe('0')
  })
})
