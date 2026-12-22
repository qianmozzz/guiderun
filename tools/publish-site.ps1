param([string]$Repo='',[string]$Site='',[string]$Version='',[string]$Zip='')
$ErrorActionPreference='Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Repo) {
  $u = (git -C $root remote get-url origin 2>$null)
  if ($u -match 'github\.com[:/]([^/]+)/([^/]+?)(\.git)?$') { $Repo = "https://github.com/$($matches[1])/$($matches[2])" }
}
if (-not $Repo) { throw 'no -Repo given and no github origin remote found' }
if ($Repo -match 'github\.com/([^/]+)/([^/]+?)(\.git)?$') { $owner=$matches[1]; $name=$matches[2] } else { throw "not a github repo url: $Repo" }
if (-not $Site) { $Site = "https://$owner.github.io/$name/" }
if ($Site -notmatch '/$') { $Site = "$Site/" }
if (-not $Version) {
  $src = Get-Content (Join-Path $root 'server.py') -Raw -Encoding UTF8
  if ($src -match "APP_VERSION\s*=\s*'([^']+)'") { $Version = $matches[1] } else { throw 'cannot read APP_VERSION' }
}
if (-not $Zip) { $Zip = Join-Path (Split-Path -Parent $root) 'guiderun-release\guiderun-pc-win64.zip' }
if (-not (Test-Path $Zip)) { throw "zip not found: $Zip" }
$zi = Get-Item $Zip
$sha = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
$rel = "$Repo/releases/latest"
$upd = [ordered]@{ version=$Version; url=$rel; size=$zi.Length; sha256=$sha; note="$Version release" }
$json = ($upd | ConvertTo-Json -Compress)
$doc = Join-Path $root 'docs'
[IO.File]::WriteAllText((Join-Path $doc 'update.json'), ($upd | ConvertTo-Json), (New-Object System.Text.UTF8Encoding($false)))
$js = 'window.__GUIRUN_UPDATE && window.__GUIRUN_UPDATE(' + $json + ');' + "`n"
[IO.File]::WriteAllText((Join-Path $doc 'update.js'), $js, (New-Object System.Text.UTF8Encoding($false)))
$cfgPath = Join-Path $root 'config.ini'
if (Test-Path $cfgPath) {
  $c = Get-Content $cfgPath -Raw -Encoding UTF8
  $c = [regex]::Replace($c, '(?ms)(\[update\][^\[]*?)(?m)^\s*#?\s*url\s*=.*$', "`${1}url = $($Site)update.json")
  $c = [regex]::Replace($c, '(?ms)(\[feedback\][^\[]*?)(?m)^\s*#?\s*repo\s*=.*$', "`${1}repo = $Repo")
  [IO.File]::WriteAllText($cfgPath, $c, (New-Object System.Text.UTF8Encoding($false)))
  Write-Host "config.ini updated: [update] url = ${Site}update.json , [feedback] repo = $Repo"
}
Write-Host "update.json written: version $Version size $($zi.Length) sha256 $sha"
Write-Host "site: $Site"