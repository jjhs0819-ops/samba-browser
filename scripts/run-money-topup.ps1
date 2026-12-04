# 무신사머니 자동 채우기 실행 — 작업 스케줄러가 부른다(register-money-topup.ps1).
#   -Mode nightly : 매일 밤 10시, 잔액과 상관없이 200만원까지 채움
#   -Mode watch   : 30분마다, 50만원 밑인 계정이 있으면 텔레그램 알림 후 바로 200만원까지 채움
# 로그: samba-agent\logs\money-topup-<날짜>.log
# 점검 중지: samba-agent\PAUSE_MONEY 파일이 있으면 아무것도 하지 않는다.

param([ValidateSet('nightly', 'watch')][string]$Mode = 'watch')

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$agent = Join-Path $root 'samba-agent'
$python = Join-Path $agent '.venv\Scripts\python.exe'
$logDir = Join-Path $agent 'logs'

if (Test-Path (Join-Path $agent 'PAUSE_MONEY')) { exit 0 }
if (-not (Test-Path $python)) { throw "파이썬 실행 파일이 없다: $python" }
New-Item -ItemType Directory -Force $logDir | Out-Null

$env:PYTHONIOENCODING = 'utf-8'
$log = Join-Path $logDir ("money-topup-{0}.log" -f (Get-Date -Format 'yyyyMMdd'))
Set-Location $agent
# 겹침은 파이썬 쪽 잠금 파일이 막는다(밤 10시 실행 중 감시가 오면 감시는 그냥 끝남)
cmd /c "`"$python`" -m samba_agent.ops.money_topup_auto --mode $Mode >> `"$log`" 2>&1"
exit $LASTEXITCODE
