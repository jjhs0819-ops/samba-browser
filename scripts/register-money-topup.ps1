# 무신사머니 자동 채우기를 작업 스케줄러에 등록한다(1회 실행).
#
#   등록:  powershell -ExecutionPolicy Bypass -File scripts\register-money-topup.ps1
#   해제:  powershell -ExecutionPolicy Bypass -File scripts\register-money-topup.ps1 -Remove
#
# - SambaMoneyNightly : 매일 22:00
# - SambaMoneyWatch   : 30분마다(잔액 50만원 밑 감시)
# - 삼바브라우저 화면을 쓰므로 '사용자가 로그온한 경우에만 실행'(대화형)으로 등록한다.

param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$names = @('SambaMoneyNightly', 'SambaMoneyWatch')

if ($Remove) {
  foreach ($n in $names) { Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue }
  Write-Host "해제함: $($names -join ', ')"
  exit 0
}

$script = Join-Path $PSScriptRoot 'run-money-topup.ps1'
# ssh 로 실행하면 USERDOMAIN 이 WORKGROUP 으로 잡혀 계정을 못 찾는다(0x80070534) → 결제 로봇 예약과 같이 사용자 이름만 쓴다
$user = $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)

function New-Action([string]$mode) {
  New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -Mode $mode"
}

$nightly = New-ScheduledTaskTrigger -Daily -At '22:00'
Register-ScheduledTask -TaskName 'SambaMoneyNightly' -Action (New-Action 'nightly') -Trigger $nightly `
  -Principal $principal -Settings $settings -Force | Out-Null

$watch = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddMinutes(5) `
  -RepetitionInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName 'SambaMoneyWatch' -Action (New-Action 'watch') -Trigger $watch `
  -Principal $principal -Settings $settings -Force | Out-Null

foreach ($n in $names) {
  $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  if ($t) { Write-Host "등록함: $n (상태 $($t.State))" } else { Write-Host "등록 실패: $n"; exit 1 }
}
