param([switch]$Sandbox,[switch]$Eval)
Set-Location -LiteralPath $PSScriptRoot
$python = if (Test-Path .private/python/python.exe) { ".private/python/python.exe" } else { "python" }
$options = @()
if ($Sandbox) { $options += "--sandbox" }
if ($Eval) { $options += "--eval" }
& $python server.py @options
if ($LASTEXITCODE -ne 0) { throw "Server exited with code $LASTEXITCODE." }