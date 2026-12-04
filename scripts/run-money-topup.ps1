# 무신사머니 자동 채우기 실행 — 작업 스케줄러가 부른다(register-money-topup.ps1).
#   -Mode nightly : 매일 밤 10시, 잔액과 상관없이 200만원까지 채움
#   -Mode watch   : 30분마다, 50만원 밑인 계정이 있으면 텔레그램 알림 후 바로 200만원까지 채움
#   -Mode manual -MaxCount N : 사람이 장수를 정해 손으로 돌림(시험·급할 때). 예약과 같은 안전장치를 탄다
# 로그: samba-agent\logs\money-topup-<날짜>.log
# 점검 중지: samba-agent\PAUSE_MONEY 파일이 있으면 아무것도 하지 않는다.

param(
  [ValidateSet('nightly', 'watch', 'manual')][string]$Mode = 'watch',
  [int]$MaxCount = 0
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$agent = Join-Path $root 'samba-agent'
$python = Join-Path $agent '.venv\Scripts\python.exe'
$logDir = Join-Path $agent 'logs'

if (Test-Path (Join-Path $agent 'PAUSE_MONEY')) { exit 0 }
if ($Mode -eq 'manual' -and $MaxCount -lt 1) { throw 'manual 은 -MaxCount(장수)가 필요하다' }
$extra = if ($MaxCount -gt 0) { "--max-count $MaxCount" } else { '' }
if (-not (Test-Path $python)) { throw "파이썬 실행 파일이 없다: $python" }
New-Item -ItemType Directory -Force $logDir | Out-Null

$env:PYTHONIOENCODING = 'utf-8'
# 무신사머니 전용 설정(폰 시리얼·계정·받는 분 이름)은 samba-agent\money.env 에서 이 프로세스에만 넣는다.
# .env(하네스 공용)에 넣으면 得物·롯데ON 송장 루프까지 결제 폰을 쓰게 된다
$moneyEnv = Join-Path $agent 'money.env'
if (-not (Test-Path $moneyEnv)) { throw "설정 파일이 없다: $moneyEnv" }
Get-Content $moneyEnv -Encoding UTF8 | Where-Object { $_ -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$' } | ForEach-Object {
  [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim(), 'Process')
}
$log = Join-Path $logDir ("money-topup-{0}.log" -f (Get-Date -Format 'yyyyMMdd'))
Set-Location $agent
# 겹침은 파이썬 쪽 잠금 파일이 막는다(밤 10시 실행 중 감시가 오면 감시는 그냥 끝남)
cmd /c "`"$python`" -m samba_agent.ops.money_topup_auto --mode $Mode $extra >> `"$log`" 2>&1"
exit $LASTEXITCODE
