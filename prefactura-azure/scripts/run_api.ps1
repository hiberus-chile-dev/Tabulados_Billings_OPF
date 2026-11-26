$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$logDirectory = Join-Path $projectRoot "logs"
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$logFile = Join-Path $logDirectory "api.log"

& (Join-Path $projectRoot ".venv\Scripts\uvicorn.exe") `
    prefactura.api.main:app `
    --host 127.0.0.1 `
    --port 8001 *>> $logFile

if ($LASTEXITCODE -ne 0) {
    throw "Uvicorn terminó con código $LASTEXITCODE. Revisa $logFile."
}
