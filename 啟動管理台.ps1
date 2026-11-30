$ErrorActionPreference = 'Stop'
$managerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $managerDir
python .\server.py

