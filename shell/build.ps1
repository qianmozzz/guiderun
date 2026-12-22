# Build the GuideRun desktop shell (跟跑助手.exe / 跟跑助手.exe)
# Usage:  .\shell\build.ps1   (run from repo root or anywhere)
# Needs: .NET Framework 4.x csc.exe (shipped with Windows)
#        Microsoft.Web.WebView2.Core.dll / Microsoft.Web.WebView2.WinForms.dll / WebView2Loader.dll
#        copied into the repo root (from the Microsoft.Web.WebView2 NuGet package).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path $csc)) { throw 'csc.exe not found (need .NET Framework 4.x)' }
foreach ($l in @('Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll')) {
  if (!(Test-Path (Join-Path $root $l))) { throw "missing $l - copy it from the Microsoft.Web.WebView2 NuGet package into repo root" }
}
$exe = Join-Path $root '跟跑助手.exe'
Push-Location $root
& $csc /nologo /target:winexe /platform:x64 /out:$exe `
  /r:System.dll /r:System.Core.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Net.Http.dll `
  /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll shell\Program.cs
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "compile failed ($LASTEXITCODE)" }
Pop-Location
Write-Host "built: $exe"