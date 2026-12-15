[CmdletBinding()]
param([switch]$Publish)
$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
$version = (Get-Content -LiteralPath (Join-Path $source 'VERSION') -Raw).Trim()
$repo = 'jjin38345-arch/codex-dual-agent'
& python -B -X utf8 (Join-Path $PSScriptRoot 'release.py')
if ($LASTEXITCODE) { throw 'Build failed' }
$files = @()
foreach ($kind in @('windows','source')) {
  $file = Join-Path $source "dist\codex-dual-agent-$version-$kind.zip"
  $files += $file
  $files += "$file.sha256"
}
$files += Join-Path $source 'dist\Dual-Agent-AI-Install.txt'
$notes = Join-Path $source 'dist\RELEASE.md'
if (!$Publish) {
  Write-Output "Dry run. No publication. Repo $repo tag v$version"
  $files
  Write-Output "Release notes preview: $notes"
  exit 0
}
$remote = git -C $source remote get-url origin
if ($remote -notin @("https://github.com/$repo","https://github.com/$repo.git","git@github.com:$repo.git")) { throw 'Unexpected origin' }
if (git -C $source status --porcelain) { throw 'Commit or remove unrelated changes first.' }
$tag = git -C $source rev-list -n 1 "v$version"
if (!$tag -or $tag -ne (git -C $source rev-parse HEAD)) { throw 'Create and push the tag at the audited commit before publishing.' }
$extra = @()
if ($version.Contains('-')) { $extra += '--prerelease' } else { $extra += '--latest' }
& gh release create "v$version" @files --repo $repo --verify-tag --title "Dual Agent v$version" --notes-file $notes @extra
if ($LASTEXITCODE) { throw 'GitHub release was not created.' }
