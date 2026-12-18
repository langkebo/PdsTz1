#requires -Version 5.1
<#
.SYNOPSIS
  pdstz build script — assemble the runnable pdstz directory from pdstz sources:
    1. LITE runtime base (DesRedTeam.exe + app.asar + bundled node/python + installed plugins)
    2. pdstz components  (DRT web/config, pentrack, vshell_mcp, c2 panel, 79 plaintext skills)
    3. pdstz vendor      (drt-lite.exe, server_winsvc.exe — extracted from DRT-DSBOT.7z, hash-locked)
    4. patches           (upstream-source main.js + noauth wiring, source-built Web dist, drt-lite 3-point patch, vault removal, mcp-workflow enabled)
  Output: <pdstz>\output\pdstz\ — a runnable directory (no EXE / no SFX / no portable archive).

.NOTES
  Requires: Node.js (>= 22.5, built-in node:sqlite), Windows PowerShell 5.1.
  Does NOT require 7z: vendor binaries are pre-extracted and hash-verified.
  Run:  powershell -NoProfile -ExecutionPolicy Bypass -File I:\REA\pdstz\scripts\build-pdstz.ps1
#>
[CmdletBinding()]
param(
  [string]$LiteBase  = 'I:\REA\DesBot\DSBOT-LITE-20261119\DSBOT-LITE',
  [string]$Root      = '',
  [string]$OutDir    = '',
  [string]$DshKernelMain = '',
  [string]$DshWebDist = '',
  [switch]$SkipStageCheck
)

$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
if (-not $OutDir) { $OutDir = Join-Path $Root 'output\pdstz' }
$stage = $OutDir
$components = Join-Path $Root 'components'
$vendor = Join-Path $Root 'vendor'
$scripts = Join-Path $Root 'scripts'
if (-not $DshKernelMain) { $DshKernelMain = Join-Path $Root 'components\dsh-kernel-source\prebuilt\main.js' }
if (-not $DshWebDist) { $DshWebDist = Join-Path $Root 'components\dsh-kernel-source\prebuilt\web-frontend-dist' }

function Say($m) { Write-Host "==> $m" }
function Assert($cond, $msg) { if (-not $cond) { throw "ASSERT FAILED: $msg" } }
function Sha256($path) { (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower() }

Say "root: $Root"
Say "LITE base: $LiteBase"
Say "output: $stage"

# ── 0. prerequisites ────────────────────────────────────────────────
foreach ($p in @(
  $LiteBase,
  (Join-Path $LiteBase 'DesRedTeam.exe'),
  (Join-Path $LiteBase 'resources\app.asar'),
  (Join-Path $Root 'reference\noauth-strip-prefix.js'),
  (Join-Path $vendor 'drt-runtime\drt-lite.exe'),
  (Join-Path $vendor 'deshell\server_winsvc.exe'),
  (Join-Path $scripts 'patch-app-asar.mjs'),
  (Join-Path $scripts 'patch-web-dist.mjs'),
  $DshKernelMain,
  $DshWebDist,
  (Join-Path $scripts 'patch-drt-entrance.mjs'),
  (Join-Path $scripts 'strip-vault-stage.mjs'),
  (Join-Path $scripts 'reset-drt-admin.mjs'),
  (Join-Path $scripts 'start-pdstz.bat'),
  (Join-Path $components 'drt-data-template\conversations.db'),
  (Join-Path $components 'workflow-pipeline\A线-workflow-pipeline\mcp_server.py'),
  (Join-Path $components 'workflow-pipeline\A线-workflow-pipeline\fs.exe'),
  (Join-Path $components 'workflow-pipeline\A线-workflow-pipeline\spray.exe'),
  (Join-Path $components 'workflow-pipeline\A线-workflow-pipeline\ehole.exe')
)) {
  Assert (Test-Path -LiteralPath $p) "missing prerequisite: $p"
}

$node = (Get-Command node -ErrorAction SilentlyContinue)
Assert ($null -ne $node) 'node not found in PATH'
& $node.Source --version
Say 'run: stop old instances first if 8080/43110/8095 are occupied:'
Say '  Get-Process DesRedTeam,drt-lite,server_winsvc -ErrorAction SilentlyContinue | Stop-Process -Force'

$drtVendorSha = Sha256 (Join-Path $vendor 'drt-runtime\drt-lite.exe')
Assert ($drtVendorSha -eq 'd5c1a35ca8babd78e480a427258532d317293a6a69c7917fd6f229a7604c52a9') "vendor drt-lite.exe hash mismatch: $drtVendorSha (expected original v1.7.9 d5c1a35c...)"
$c2VendorSha = Sha256 (Join-Path $vendor 'deshell\server_winsvc.exe')
Assert ($c2VendorSha -eq 'c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2') "vendor server_winsvc.exe hash mismatch: $c2VendorSha"
Say 'vendor binaries hash-verified (drt-lite original, server_winsvc existing DesShell)'

# workflow-pipeline component integrity (recovered from DRT-DSBOT.7z, hash-locked)
$wfComp = Join-Path $components 'workflow-pipeline\A线-workflow-pipeline'
$wfLocks = @{
  'fs.exe'       = '5b7dd1b5077a30cff2b07fa39d51391e3e8ee0c0c924e9b6d366a37d5e610420'
  'spray.exe'    = '8e43cf72b24bc3f7c804c0472b661a4e2cd4f4eff540ed0d2aa979ca29532518'
  'ehole.exe'    = '7b5817ddc922b552e94c7d9115162be7ec854a5c02bdde5cafc05bbc4b02add6'
  'finger.json'  = 'e06612ca979accb09e22c41542cf4bd3b7743f46bb22089fd17af14f184d965e'
  'dirv2.txt'    = 'b902825651d08fce39c6b4e0764120627290be46362f13e219be49aafda46021'
  'mcp_server.py'= '0199ae37e9a47eb3de4157818b09fcb045f8184bb15477687d613bdb4bbbc2e4'
}
foreach ($k in $wfLocks.Keys) {
  $got = Sha256 (Join-Path $wfComp $k)
  Assert ($got -eq $wfLocks[$k]) "workflow component hash mismatch: $k = $got"
}
$wfServer = Get-Content -Raw -LiteralPath (Join-Path $wfComp 'mcp_server.py')
$wfToolCount = ([regex]::Matches($wfServer, '@mcp\.tool\(\)')).Count
Assert ($wfToolCount -eq 25) "workflow mcp_server.py expected 25 @mcp.tool() defs, got $wfToolCount"
Say "workflow-pipeline hash-verified ($wfToolCount MCP tools, fs.exe/spray.exe/ehole.exe locked)"

# ── 1. clean + copy LITE runtime base ───────────────────────────────
if (Test-Path -LiteralPath $stage) {
  Say "1/10 clean old stage: $stage"
  Remove-Item -LiteralPath $stage -Recurse -Force
}
New-Item -ItemType Directory -Path $stage -Force | Out-Null

Say '1/10 copy LITE runtime base (robocopy /E)'
& robocopy $LiteBase $stage /E /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy base failed with $LASTEXITCODE"

# ── 2. overlay pdstz components ─────────────────────────────────────
Say '2/10 overlay pdstz components'
$map = @(
  @{ f = 'drt-platform\resources\drt-runtime\web';               s = 'components'; t = 'resources\drt-runtime\web' },
  @{ f = 'drt-platform\resources\drt-runtime\config.yaml';       s = 'components'; t = 'resources\drt-runtime\config.yaml' },
  @{ f = 'pentrack\resources\pentrack';                          s = 'components'; t = 'resources\pentrack' },
  @{ f = 'c2-deshell\resources\desshell';                        s = 'components'; t = 'resources\desshell' },
  @{ f = 'c2-panel\www';                                         s = 'components'; t = 'c2\www' },
  @{ f = 'skills';                                               s = 'components'; t = 'dsh-home\skills' },
  @{ f = 'workflow-pipeline\A线-workflow-pipeline';              s = 'components'; t = 'resources\workflow\A线-workflow-pipeline' }
)
foreach ($m in $map) {
  $src = Join-Path (Join-Path $Root $m.s) $m.f
  $dst = Join-Path $stage $m.t
  Assert (Test-Path -LiteralPath $src) "component missing: $($m.s)\$($m.f)"
  $dstParent = Split-Path -Parent $dst
  if (-not (Test-Path -LiteralPath $dstParent)) { New-Item -ItemType Directory -Path $dstParent -Force | Out-Null }
  if ((Get-Item -LiteralPath $src).PSIsContainer) {
    & robocopy $src $dst /E /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
    Assert ($LASTEXITCODE -lt 8) "robocopy overlay failed: $($m.f)"
  } else {
    Copy-Item -LiteralPath $src -Destination $dst -Force
  }
}
# c2 panel support files
foreach ($f in @('start.bat', 'listeners.json', '说明.txt')) {
  $src = Join-Path $components "c2-panel\$f"
  Assert (Test-Path -LiteralPath $src) "c2-panel file missing: $f"
  Copy-Item -LiteralPath $src -Destination (Join-Path $stage "c2\$f") -Force
}
# delivery tools (latest versions)
New-Item -ItemType Directory -Path (Join-Path $stage 'tools') -Force | Out-Null
foreach ($f in @('fix-session-cwd.mjs', 'reframe-sessions.mjs', 'ensure-console-fixes.ps1')) {
  Copy-Item -LiteralPath (Join-Path $scripts "src-tools\$f") -Destination (Join-Path $stage "tools\$f") -Force
}

# ── 3. skills sanity ────────────────────────────────────────────────
$skillDirs = (Get-ChildItem -LiteralPath (Join-Path $stage 'dsh-home\skills') -Directory).Count
$skillMds  = (Get-ChildItem -LiteralPath (Join-Path $stage 'dsh-home\skills') -Recurse -File -Filter 'SKILL.md').Count
Assert ($skillDirs -eq 79) "expected 79 skill dirs, got $skillDirs"
Assert ($skillMds -eq 79) "expected 79 SKILL.md, got $skillMds"
Say "   installed plaintext skills: $skillDirs dirs / $skillMds SKILL.md"

# ── 4. vendor binaries ──────────────────────────────────────────────
Say '4/10 copy vendor binaries into stage'
$drtDir = Join-Path $stage 'resources\drt-runtime'
New-Item -ItemType Directory -Path $drtDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $vendor 'drt-runtime\drt-lite.exe') -Destination (Join-Path $drtDir 'drt-lite.exe') -Force
New-Item -ItemType Directory -Path (Join-Path $stage 'c2') -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $vendor 'deshell\server_winsvc.exe') -Destination (Join-Path $stage 'c2\server_winsvc.exe') -Force

# ── 5. patch drt-lite (3 idempotent patches) ────────────────────────
Say '5/10 patch drt-lite.exe (IsActivated=true / no heartbeat / loopback auth base)'
& $node.Source (Join-Path $scripts 'patch-drt-entrance.mjs') (Join-Path $drtDir 'drt-lite.exe')
Assert ($LASTEXITCODE -eq 0) "patch-drt-entrance failed with $LASTEXITCODE"

# ── 6. DRT data dir: clean template DB, no auth_server.txt ──────────
Say '6/10 prepare DRT data (clean template DB admin/admin123, no auth_server.txt)'
$drtData = Join-Path $drtDir 'data'
New-Item -ItemType Directory -Path $drtData -Force | Out-Null
foreach ($stale in @(
  (Join-Path $drtData 'auth_server.txt'),
  (Join-Path $drtDir 'auth_server.txt'),
  (Join-Path $drtData 'conversations.db-wal'),
  (Join-Path $drtData 'conversations.db-shm')
)) { Remove-Item -LiteralPath $stale -Force -ErrorAction SilentlyContinue }
$drtTemplate = Join-Path $components 'drt-data-template\conversations.db'
Copy-Item -LiteralPath $drtTemplate -Destination (Join-Path $drtData 'conversations.db') -Force
& $node.Source --no-warnings (Join-Path $scripts 'reset-drt-admin.mjs') (Join-Path $drtData 'conversations.db')
Assert ($LASTEXITCODE -eq 0) "reset-drt-admin failed with $LASTEXITCODE"
Remove-Item -LiteralPath (Join-Path $drtData 'conversations.db-wal'), (Join-Path $drtData 'conversations.db-shm') -Force -ErrorAction SilentlyContinue

# ── 7. patch app.asar (noauth strip) ────────────────────────────────
Say '7/10 patch app.asar/lib/main.js (upstream-source main.js + pdstz noauth wiring)'
& $node.Source (Join-Path $scripts 'patch-app-asar.mjs') (Join-Path $stage 'resources\app.asar') "--upstream-main=$DshKernelMain"
Assert ($LASTEXITCODE -eq 0) "patch-app-asar failed with $LASTEXITCODE"

Say '7b/10 verify/replace app.asar Web frontend dist (upstream-source build)'
& $node.Source (Join-Path $scripts 'patch-web-dist.mjs') (Join-Path $stage 'resources\app.asar') "--dist=$DshWebDist"
Assert ($LASTEXITCODE -eq 0) "patch-web-dist failed with $LASTEXITCODE"

# ── 8. strip vault plugin/asset + keep mcp-workflow enabled + loopback fixes ──
Say '8/10 strip vault stage (cordis.patch.yml / vault assets / plugins / mcp-workflow enabled)'
& $node.Source (Join-Path $scripts 'strip-vault-stage.mjs') $stage
Assert ($LASTEXITCODE -eq 0) "strip-vault-stage failed with $LASTEXITCODE"

# ── 9. launcher ─────────────────────────────────────────────────────
Say '9/10 install launcher start-pdstz.bat'
Copy-Item -LiteralPath (Join-Path $scripts 'start-pdstz.bat') -Destination (Join-Path $stage 'start-pdstz.bat') -Force
if (Test-Path -LiteralPath (Join-Path $scripts 'run-hidden.vbs')) {
  Copy-Item -LiteralPath (Join-Path $scripts 'run-hidden.vbs') -Destination (Join-Path $stage 'run-hidden.vbs') -Force
}

# ── 10. static asserts ──────────────────────────────────────────────
Say '10/10 verify stage'
$mustHave = @(
  'DesRedTeam.exe', 'resources\app.asar',
  'resources\drt-runtime\drt-lite.exe', 'resources\drt-runtime\config.yaml',
  'resources\drt-runtime\data\conversations.db',
  'resources\drt-runtime\web\templates\index.html',
  'resources\drt-runtime\web\static\js\dsh-bridge-fixed3081.js',
  'resources\pentrack\mcp_server.py', 'resources\desshell\vshell_mcp\server.py',
  'resources\workflow\A线-workflow-pipeline\mcp_server.py',
  'resources\workflow\A线-workflow-pipeline\fs.exe',
  'resources\workflow\A线-workflow-pipeline\spray.exe',
  'resources\workflow\A线-workflow-pipeline\ehole.exe',
  'resources\workflow\A线-workflow-pipeline\finger.json',
  'resources\workflow\A线-workflow-pipeline\dirv2.txt',
  'resources\workflow\A线-workflow-pipeline\config.json',
  'resources\workflow\A线-workflow-pipeline\des.py',
  'resources\python\python.exe', 'c2\server_winsvc.exe', 'c2\www\index.html',
  'start-pdstz.bat', 'dsh-home\bot\state.json',
  'dsh-home\skills\airtable\SKILL.md', 'dsh-home\skills\xlsx\SKILL.md',
  'tools\fix-session-cwd.mjs'
)
foreach ($f in $mustHave) { Assert (Test-Path -LiteralPath (Join-Path $stage $f)) "stage missing: $f" }

$mustNotHave = @(
  'resources\vault-assets', 'dsh-home\vault-assets',
  'resources\dsh-desktop-vault.patch.yml',
  'resources\seed-credentials.html', 'resources\seed-credentials-preload.cjs',
  'resources\agent-presets\dsh-secure',
  'dsh-home\profiles\desktop\node_modules\dsh-desktop-vault-fs',
  'dsh-home\profiles\desktop\node_modules\dsh-desktop-vault-skills',
  'resources\drt-runtime\data\auth_server.txt',
  'resources\drt-runtime\auth_server.txt',
  'resources\workflow\A线-workflow-pipeline\url.txt',
  'resources\workflow\A线-workflow-pipeline\result.txt',
  'resources\workflow\A线-workflow-pipeline\res.json',
  'resources\workflow\A线-workflow-pipeline\_des_target.txt',
  'resources\workflow\A线-workflow-pipeline\_bline_epoch.json',
  'resources\workflow\A线-workflow-pipeline\filtered_targets.txt'
)
foreach ($f in $mustNotHave) { Assert (-not (Test-Path -LiteralPath (Join-Path $stage $f))) "stage must not contain: $f" }
New-Item -ItemType Directory -Path (Join-Path $stage 'resources\workflow\A线-workflow-pipeline\results') -Force | Out-Null
$wfStaleResults = (Get-ChildItem -LiteralPath (Join-Path $stage 'resources\workflow\A线-workflow-pipeline\results') -Recurse -File -ErrorAction SilentlyContinue).Count
Assert ($wfStaleResults -eq 0) "stage workflow results must be empty, got $wfStaleResults files"

$skillMds = (Get-ChildItem -LiteralPath (Join-Path $stage 'dsh-home\skills') -Recurse -File -Filter 'SKILL.md').Count
Assert ($skillMds -eq 79) "stage skills expected 79 SKILL.md, got $skillMds"

# drt-lite patched bytes + no remote host
$drtExeCheck = Join-Path $stage 'resources\drt-runtime\drt-lite.exe'
$fs = [IO.File]::OpenRead($drtExeCheck)
try { [void]$fs.Seek(0x1224680, [IO.SeekOrigin]::Begin); $hdr = New-Object byte[] 6; [void]$fs.Read($hdr, 0, 6) } finally { $fs.Dispose() }
$hdrHex = ($hdr | ForEach-Object { $_.ToString('x2') }) -join ''
Assert ($hdrHex -eq 'b801000000c3') "drt-lite entrance patch missing (bytes at 0x1224680 = $hdrHex)"
$fs = [IO.File]::OpenRead($drtExeCheck)
try { [void]$fs.Seek(0x1224ae0, [IO.SeekOrigin]::Begin); $beatByte = $fs.ReadByte() } finally { $fs.Dispose() }
Assert ($beatByte -eq 0xc3) ("drt-lite heartbeat patch missing (byte at 0x1224ae0 = 0x{0:x2})" -f $beatByte)
$drtSha = Sha256 $drtExeCheck
Assert ($drtSha -eq 'b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231') "patched drt-lite hash mismatch: $drtSha"
$drtAscii = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($drtExeCheck))
Assert ($drtAscii.IndexOf('47.108.214.29') -lt 0) 'drt-lite still contains remote auth host'

# web frontend clean
$webIndex = Get-Content -Raw -LiteralPath (Join-Path $stage 'resources\drt-runtime\web\templates\index.html')
$webBridge = Get-Content -Raw -LiteralPath (Join-Path $stage 'resources\drt-runtime\web\static\js\dsh-bridge-fixed3081.js')
Assert ($webIndex.IndexOf('47.108.214.29') -lt 0) 'index.html still contains remote tunnel host'
Assert ($webBridge.IndexOf('47.108.214.29') -lt 0) 'dsh-bridge still contains remote tunnel host'

# cordis assertions
$cordis = Get-Content -Raw -LiteralPath (Join-Path $stage 'dsh-home\profiles\desktop\cordis.patch.yml')
foreach ($tok in @('vault-skills', 'DSH_VAULT_', '10.10.1.157')) {
  Assert ($cordis.IndexOf($tok) -lt 0) "cordis.patch.yml still contains: $tok"
}
Assert ($cordis -match "(?s)id: mcp-workflow.*?name: '@deepseek-ai/dsh-mcp-client'.*?config:") 'mcp-workflow entry must be kept (same shape as full build)'
$wfBlockMatch = [regex]::Match($cordis, "(?s)- id: mcp-workflow\r?\n(.*?)(?=\r?\n    - id: |\z)")
Assert ($wfBlockMatch.Success) 'mcp-workflow block not found in cordis.patch.yml'
Assert ($wfBlockMatch.Value -notmatch "disabled:\s*true") 'mcp-workflow must be enabled (no disabled: true)'
$stageWfCount = (Get-ChildItem -LiteralPath (Join-Path $stage 'resources\workflow\A线-workflow-pipeline') -Recurse -File).Count
Assert ($stageWfCount -eq 66) "stage workflow pipeline expected 66 files, got $stageWfCount"

# c2 binary hash
$c2Sha = Sha256 (Join-Path $stage 'c2\server_winsvc.exe')
Assert ($c2Sha -eq 'c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2') "c2 server_winsvc.exe hash mismatch: $c2Sha"

# desredteam.exe unchanged from LITE base
$exeSha = Sha256 (Join-Path $stage 'DesRedTeam.exe')
Assert ($exeSha -eq 'df09fd8df7a5c394efcce146bce2a82d8b09d382b6bafdb2c9afb53684f2ffd1') "DesRedTeam.exe hash mismatch: $exeSha"

$count = (Get-ChildItem -LiteralPath $stage -Recurse -File).Count
Say "   stage files: $count (79 SKILL.md; no vault assets; drt-lite + app.asar patched; mcp-workflow enabled with 25 tools)"
Say "DONE: $stage"
Say ('Run: ' + (Join-Path $stage 'start-pdstz.bat'))
Say 'No EXE / no SFX / no portable archive is produced.'
