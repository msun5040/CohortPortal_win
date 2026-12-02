# Daily refresh from REDCap. Windows equivalent of scripts/nightly.sh.
# Task Scheduler runs this; install it with scripts\register-nightly-task.ps1.
#
# Deliberately does NOT pass --reset: a pure upsert means a failure part-way
# leaves yesterday's data intact rather than emptying the portal. Subjects that
# have disappeared from REDCap are removed by the loader's own delete pass,
# which refuses to run if the export looks partial.

. "$PSScriptRoot\_common.ps1"
# Native commands writing to stderr must not abort the run; the exit code
# decides success.
$ErrorActionPreference = 'Continue'
Assert-Venv

$LogDir = Join-Path $Root 'data\logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir ("load-{0}.log" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))

function Write-Log([string]$Text) {
    Add-Content -Path $Log -Value $Text -Encoding UTF8
}

function Invoke-Logged([string[]]$Arguments) {
    # 2>&1 so tracebacks land in the log too. Each line is converted to text
    # explicitly: Windows PowerShell otherwise wraps stderr lines in error
    # records and writes them with extra noise.
    & $Python @Arguments 2>&1 | ForEach-Object { Write-Log ([string]$_) }
    return $LASTEXITCODE
}

Push-Location (Join-Path $Root 'backend')
try {
    Write-Log ("=== {0} scheduled refresh ===" -f (Get-Date -Format 'o'))
    # Reconciliation is informational here; a drifted mapping shows in the log.
    Invoke-Logged @('-m', 'app.etl.inspect', '--cached') | Out-Null
    $status = Invoke-Logged @('-m', 'app.etl.worker', '--schedule', '--source', 'live')
} finally {
    Pop-Location
}

if ($status -ne 0) {
    # Task Scheduler records the exit code as "Last Run Result". Nothing reads
    # that unprompted -- wire this to real alerting (email, Teams webhook) if
    # the machine runs unattended. A load that fails silently is worse than none.
    Write-Error "10-417 portal: nightly load FAILED -- see $Log"
    exit $status
}

# Keep a month of logs.
Get-ChildItem -Path $LogDir -Filter 'load-*.log' |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } |
    Remove-Item -ErrorAction SilentlyContinue

Write-Host "ok -- $Log"
exit 0
