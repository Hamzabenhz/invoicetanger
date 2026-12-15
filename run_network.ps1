$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:FLASK_CONFIG = 'production'
python -u app.py
