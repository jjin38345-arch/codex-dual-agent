[CmdletBinding()]
param([string]$Python = "python", [switch]$TestInstall)
$ErrorActionPreference = 'Stop'
$opts = @('-B', '-X', 'utf8', (Join-Path $PSScriptRoot 'scripts\deploy.py'), 'uninstall')
if ($TestInstall) { $opts += @('--lab', (Join-Path $env:TEMP 'DualAgent-TestInstall')) }
& $Python @opts
if ($LASTEXITCODE -ne 0) { throw "Dual Agent rollback failed. Inspect the backup record." }
