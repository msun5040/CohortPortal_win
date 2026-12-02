# Start the API and the portal together. Ctrl-C stops both.
# Windows equivalent of scripts/dev.sh.
#
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1

. "$PSScriptRoot\_common.ps1"
Assert-Venv
Set-Location $Root

if (-not (Test-Path (Join-Path $Root 'data\portal.db'))) {
    Write-Host 'No portal database yet -- loading synthetic data.'
    Push-Location (Join-Path $Root 'backend')
    try {
        & $Python -m app.etl.load --synthetic
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally { Pop-Location }
}

$api = $null; $web = $null
try {
    $api = Start-Child $Python @('-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8010') `
        (Join-Path $Root 'backend')
    $web = Start-Child 'npm.cmd' @('run', 'dev') (Join-Path $Root 'frontend')

    Write-Host ''
    Write-Host '  API     http://localhost:8010/docs'
    Write-Host '  Portal  http://localhost:5180'
    Write-Host ''
    Wait-AnyExit @($api, $web)
} finally {
    Stop-Tree $api
    Stop-Tree $web
}
