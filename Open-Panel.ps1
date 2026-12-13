$ErrorActionPreference = 'Stop'
$base = Join-Path $env:USERPROFILE '.codex-dual-agent'
$python = Join-Path $base 'venv\Scripts\pythonw.exe'
$entry = Join-Path $base 'market\plugins\codex-dual-agent\entry.py'
if (!(Test-Path -LiteralPath $entry -PathType Leaf)) { throw 'Install Dual Agent first.' }
Start-Process -WindowStyle Hidden -FilePath $python -ArgumentList @('-B','-X','utf8',('"' + $entry + '"'),'panel')
