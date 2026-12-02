# Shared helpers for the Windows scripts. Dot-sourced, not run directly:
#   . "$PSScriptRoot\_common.ps1"
#
# Works on Windows PowerShell 5.1 (built in) and PowerShell 7+.

$ErrorActionPreference = 'Stop'

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Python = Join-Path $Root '.venv\Scripts\python.exe'

# Python on Windows writes to the console and to redirected files in the
# ANSI code page (cp1252), which cannot encode the em dashes and other
# characters the loader prints. UTF-8 mode avoids a UnicodeEncodeError
# mid-load -- most likely in the unattended nightly run, where nobody sees it.
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'

function Assert-Venv {
    if (-not (Test-Path $Python)) {
        Write-Host "No virtualenv. From $Root run:"
        Write-Host "  python -m venv .venv"
        Write-Host "  .\.venv\Scripts\pip install -r backend\requirements.lock"
        exit 1
    }
}

function Set-TempEnv([hashtable]$Values) {
    # Set environment variables and return their previous values, so a script
    # run from an interactive prompt does not leave them behind in the
    # caller's session (e.g. PLGA's PROJECT_MAPPING leaking into dev.ps1).
    $saved = @{}
    foreach ($name in $Values.Keys) {
        $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, [string]$Values[$name], 'Process')
    }
    return $saved
}

function Restore-Env([hashtable]$Saved) {
    foreach ($name in $Saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $Saved[$name], 'Process')
    }
}

function Start-Child([string]$File, [string[]]$Arguments, [string]$WorkDir) {
    Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $WorkDir `
        -NoNewWindow -PassThru
}

function Stop-Tree($Process) {
    # npm.cmd and uvicorn --reload both spawn children; killing only the
    # parent would leave node/python holding the port. /T takes the tree.
    # taskkill reports already-gone children on stderr; under Windows
    # PowerShell 5.1 with 'Stop' that would abort the cleanup half way.
    if ($Process -and -not $Process.HasExited) {
        $ErrorActionPreference = 'Continue'
        try { & taskkill.exe /PID $Process.Id /T /F 2>&1 | Out-Null } catch { }
    }
}

function Wait-AnyExit([object[]]$Processes) {
    # Ctrl-C interrupts the sleep and runs the caller's finally block.
    while ($true) {
        foreach ($p in $Processes) { if ($p.HasExited) { return } }
        Start-Sleep -Milliseconds 500
    }
}
