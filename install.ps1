[CmdletBinding()]
param([string]$DataDir, [string]$Python = "python", [switch]$TestInstall)
$ErrorActionPreference = 'Stop'
$scriptFile = Join-Path $PSScriptRoot 'scripts\deploy.py'
$opts = @('-B', '-X', 'utf8', $scriptFile, 'install')
if ($TestInstall) { $opts += @('--lab', (Join-Path $env:TEMP 'DualAgent-TestInstall')) }
if ($DataDir) { $opts += @('--data', $DataDir) }
& $Python @opts
if ($LASTEXITCODE -ne 0) { throw "Dual Agent installation failed." }
