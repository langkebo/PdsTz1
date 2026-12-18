# ensure-console-fixes.ps1 - idempotent guard for the two Win10 console fixes.
# Runs at every start (wired into start-dsh.bat) so that copying a profile patch from
# another instance can no longer silently drop them.
#   1) dsh-drt-console/client.js: overlay/launch button yield the window caption height.
#   2) profile cordis.patch.yml: drt-lite (brand logo) stays disabled.
# ASCII-only on purpose: Windows PowerShell 5.1 mis-parses BOM-less UTF-8 scripts.
# Usage: powershell -ExecutionPolicy Bypass -File ensure-console-fixes.ps1 [-Root <dir>] [-Quiet]
param(
  [string]$Root = $PSScriptRoot,
  [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$ANCHOR = '.drt-console-overlay{position:fixed; z-index:108; inset:0; background:#f5f7fa}'
$INS = "`r`n        /* Win10 desktop: window caption occupies the top strip; fixed inset:0 would sit under it (only one edge visible). */`r`n        html[data-windows-titlebar]:not([data-fullscreen]) .drt-console-overlay{ top:var(--dsh-windows-titlebar-height,0px); }`r`n        html[data-windows-titlebar]:not([data-fullscreen]) .drt-console-launch{ top:calc(10px + var(--dsh-windows-titlebar-height,0px)); }"

function Say([string]$m) { if (-not $Quiet) { Write-Host $m } }

$dshHome = Join-Path $Root 'dsh-home'
if (-not (Test-Path -LiteralPath $dshHome)) { $dshHome = $Root }
$console = Get-ChildItem -LiteralPath $dshHome -Recurse -Directory -Filter 'dsh-drt-console' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($console) {
  $client = Join-Path $console.FullName 'client.js'
  $bytes = [IO.File]::ReadAllBytes($client)
  $ascii = [Text.Encoding]::ASCII.GetString($bytes)
  if ($ascii.Contains('data-windows-titlebar') -and $ascii.Contains($ANCHOR)) {
    Say 'console: already ok'
  } else {
    $idx = $ascii.IndexOf($ANCHOR)
    if ($idx -lt 0) { Say 'console: ANCHOR MISSING - manual fix required' }
    else {
      Copy-Item $client ($client + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmm') + '-guard') -Force
      $ins = [Text.Encoding]::ASCII.GetBytes($INS)
      $after = $idx + $ANCHOR.Length
      $new = New-Object byte[] ($bytes.Length + $ins.Length)
      [Array]::Copy($bytes, 0, $new, 0, $after)
      [Array]::Copy($ins, 0, $new, $after, $ins.Length)
      [Array]::Copy($bytes, $after, $new, $after + $ins.Length, $bytes.Length - $after)
      [IO.File]::WriteAllBytes($client, $new)
      Say 'console: patched (caption offset)'
    }
  }
} else {
  Say 'console: package not found'
}

$patch = Get-ChildItem -LiteralPath $dshHome -Recurse -File -Filter 'cordis.patch.yml' -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -match 'profiles\\[^\\]+\\cordis\.patch\.yml$' } | Select-Object -First 1
if ($patch) {
  $yml = Get-Content -LiteralPath $patch.FullName -Raw
  if ($yml -match '(?ms)-\s*id:\s*drt-lite\s*\r?\n\s*disabled:\s*true') {
    Say 'patch: drt-lite already disabled'
  } else {
    Copy-Item $patch.FullName ($patch.FullName + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmm') + '-guard') -Force
    $block = "`r`n# guard: brand logo plugin covers sidebar icons - keep disabled`r`n- id: drt-lite`r`n  disabled: true`r`n"
    Add-Content -LiteralPath $patch.FullName -Value $block -Encoding ASCII
    Say 'patch: appended drt-lite disabled'
  }
} else {
  Say 'patch: profile patch not found'
}
exit 0
