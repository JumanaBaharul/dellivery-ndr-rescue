param([switch]$Sandbox,[switch]$Eval)
Set-Location -LiteralPath $PSScriptRoot
$python = if (Test-Path .private/python/python.exe) { ".private/python/python.exe" } else { "python" }
if ($Sandbox -and !$env:TMS_API_KEY) {
    if (!(Test-Path .private/key)) { throw "Set TMS_API_KEY first." }
    $env:TMS_API_KEY = (Get-Content .private/key -Raw).Trim()
}
if ($Eval) { $env:ENABLE_EVAL = "1" }
if (!$env:PORT) { $env:PORT = "8080" }
Write-Host "Rescue desk at http://127.0.0.1:$env:PORT"
& $python server.py