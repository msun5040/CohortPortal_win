# The PLGA demo instance. Windows equivalent of scripts/run-plga.sh.
#
# Separate mapping, separate database, separate ports -- it cannot touch the
# main portal's data or processes. Built entirely from the data dictionary and
# aggregate figures; no REDCap record is ever stored.
#
#   powershell -ExecutionPolicy Bypass -File scripts\run-plga.ps1

. "$PSScriptRoot\_common.ps1"
Assert-Venv
Set-Location $Root

$saved = Set-TempEnv @{
    PROJECT_MAPPING   = (Join-Path $Root 'config\plga.yml')
    DATABASE_URL      = 'sqlite:///./data/plga.db'
    APP_NAME          = 'PLGA Portal'
    CORS_ORIGINS      = 'http://localhost:5190'
    # No token: this instance has no business talking to REDCap.
    REDCAP_API_TOKEN  = ''
    # Small-cell suppression is OFF here, deliberately -- see run-plga.sh.
    # Set to 5 to demonstrate the privacy behaviour instead.
    MIN_CELL_SIZE     = '1'
    # vite.config.ts reads these; without PORTAL_API_PORT the client would
    # proxy to the main portal's API on 8010 and show 10-417 data.
    PORTAL_API_PORT   = '8020'
    PORTAL_WEB_PORT   = '5190'
}

$api = $null; $web = $null
try {
    if (-not (Test-Path (Join-Path $Root 'data\plga.db'))) {
        Write-Host 'Building the PLGA demo database from the data dictionary...'
        Push-Location (Join-Path $Root 'backend')
        try {
            & $Python -m app.etl.load --synthetic
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally { Pop-Location }
    }

    $api = Start-Child $Python @('-m', 'uvicorn', 'app.main:app', '--port', '8020') `
        (Join-Path $Root 'backend')
    $web = Start-Child 'npm.cmd' @('run', 'dev') (Join-Path $Root 'frontend')

    Write-Host ''
    Write-Host '  PLGA demo   http://localhost:5190'
    Write-Host '  API         http://localhost:8020/docs'
    Write-Host '  (main portal is untouched on 5180 / 8010)'
    Write-Host ''
    Wait-AnyExit @($api, $web)
} finally {
    Stop-Tree $api
    Stop-Tree $web
    Restore-Env $saved
}
