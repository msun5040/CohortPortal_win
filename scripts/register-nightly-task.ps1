# Install (or remove) the nightly REDCap refresh in Task Scheduler.
# Windows replacement for scripts/com.10417.portal.load.plist (launchd).
#
#   powershell -ExecutionPolicy Bypass -File scripts\register-nightly-task.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\register-nightly-task.ps1 -At 03:15
#   powershell -ExecutionPolicy Bypass -File scripts\register-nightly-task.ps1 -Unregister
#
# Run from an elevated (Administrator) PowerShell: a task that runs while you
# are logged off needs it.
#
# Install this only on the ONE machine that serves the portal. Two machines
# each loading REDCap into their own database drift apart -- different
# accounts, cohorts and audit logs.

param(
    [string]$At = '02:30',
    [string]$TaskName = '10-417 Portal nightly load',
    [switch]$Unregister
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Script = Join-Path $Root 'scripts\nightly.ps1'

if ($Unregister) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed '$TaskName'."
    exit 0
}

if (-not (Test-Path (Join-Path $Root '.venv\Scripts\python.exe'))) {
    throw "No virtualenv at $Root\.venv. Set the portal up before scheduling it."
}
if (-not (Test-Path (Join-Path $Root '.env'))) {
    throw "No .env at $Root. The nightly load needs REDCAP_API_TOKEN."
}

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Script`"" `
    -WorkingDirectory $Root

$trigger = New-ScheduledTaskTrigger -Daily -At $At

# S4U: runs whether or not you are logged on, without storing your password.
# It has no access to network shares, which this job does not need -- REDCap
# is reached over HTTPS.
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType S4U -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force `
    -Description 'Refresh the de-identified 10-417 portal database from REDCap. Logs in data\logs.' |
    Out-Null

Write-Host "Registered '$TaskName', daily at $At."
Write-Host "Test it now:  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Then check:   Get-ScheduledTaskInfo -TaskName '$TaskName'  (LastTaskResult 0 = ok)"
Write-Host "              and the newest file in $Root\data\logs"
