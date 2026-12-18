#requires -Version 5.1
<#
.SYNOPSIS
  PdsTz stage 生成脚本（Windows，便携运行目录）——为 build-pdstz-exe.mjs 提供 stage。

.DESCRIPTION
  生成一个可直接双击运行的 PdsTz 运行目录（stage），包含：
    1. pdstz.exe（从仓库构建产物复制；默认取仓库根 pdstz.exe，不存在可现场构建）
    2. skills/（90 个技能目录，含并入的 office-*）
    3. configs/（默认资产拦截规则 assets.json + assets.go）
    4. mcp-servers/（pentrack / platform_vuln_mcp.py / vshell_mcp / workflow-pipeline；排除 __pycache__、*.pyc、运行期 .drt_config.json / .drt_project_map.json / pentrack.db）
    5. c2/（DesShell 面板：server_winsvc.exe + www + start.bat + listeners.json + 说明.txt）
    6. pg/（便携 PostgreSQL 17：bin 仅 postgres/pg_ctl/initdb + 必要 DLL；lib；share 去掉 locale）
    7. config.json（portable：PG 固定 55432、trust 认证、skill_dir 相对；dsh.dsh_home 指向外部 DSH 运行目录）
    8. start.bat（隐藏黑窗、自动确保便携 PG 已初始化并运行、然后守护启动 pdstz.exe）
    9. run-hidden.vbs、README 文本

  输出：<OutDir>（默认 I:\REA\pdstz\output\pdstz-stage）。
  不触碰旧 stage（output\pdstz，DRT 时代）；不打包 EXE（交给 build-pdstz-exe.mjs）。

.PARAMETER Repo
  PdsTz 仓库根目录（默认 I:\REA\pdstz\PdsTz\PdsTz）。

.PARAMETER OutDir
  stage 输出目录（默认 I:\REA\pdstz\output\pdstz-stage）。

.PARAMETER PgDir
  便携 PostgreSQL 安装目录（默认 C:\Users\tzd\sdk\pg\pg17）。

.PARAMETER DshHome
  外部 DSH 运行目录（写进 config.json 的 dsh.dsh_home；默认 I:\REA\pdstz\output\pdstz）。

.PARAMETER C2Source
  DesShell c2 素材目录（含 www/start.bat/listeners.json/说明.txt；默认 <repo>\..\components\c2-panel）。

.PARAMETER C2Binary
  server_winsvc.exe 路径（默认 <repo>\..\vendor\deshell\server_winsvc.exe）。

.PARAMETER BuildBinary
  为 $true 时先在仓库里执行 go build -tags embedui 重新生成 pdstz.exe。

.PARAMETER PgPort
  便携 PG 端口（默认 55432，避免与本机已有 5432 冲突）。

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File I:\REA\pdstz\PdsTz\PdsTz\scripts\setup-stage.ps1
#>
[CmdletBinding()]
param(
  [string]$Repo = '',
  [string]$OutDir = '',
  [string]$PgDir = 'C:\Users\tzd\sdk\pg\pg17',
  [string]$DshHome = '',
  [string]$C2Source = '',
  [string]$C2Binary = '',
  [switch]$BuildBinary,
  [int]$PgPort = 55432
)

$ErrorActionPreference = 'Stop'
if (-not $Repo) { $Repo = Split-Path -Parent $PSScriptRoot }
$repoAbs = [IO.Path]::GetFullPath($Repo)
# 布局：<pdstz 根>\PdsTz\PdsTz(仓库)  →  <pdstz 根> = 仓库上两级（如 I://REA//pdstz）
$pdstzRoot = [IO.Path]::GetFullPath((Join-Path (Join-Path $repoAbs '..') '..'))
if (-not $OutDir) { $OutDir = Join-Path $pdstzRoot 'output\pdstz-stage' }
$OutDir = [IO.Path]::GetFullPath($OutDir)
if (-not $DshHome) { $DshHome = Join-Path $pdstzRoot 'output\pdstz' }
if (-not $C2Source) { $C2Source = Join-Path $pdstzRoot 'components\c2-panel' }
if (-not $C2Binary) { $C2Binary = Join-Path $pdstzRoot 'vendor\deshell\server_winsvc.exe' }
$C2Source = [IO.Path]::GetFullPath($C2Source)
$C2Binary = [IO.Path]::GetFullPath($C2Binary)

function Say($m) { Write-Host "==> $m" }
function Assert($cond, $msg) { if (-not $cond) { throw "ASSERT FAILED: $msg" } }
function Sha256($p) { (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower() }

$outAbs = [IO.Path]::GetFullPath($OutDir)
$legacyStage = [IO.Path]::GetFullPath((Join-Path $pdstzRoot 'output\pdstz'))
Assert ($outAbs -ne $legacyStage) "OutDir 不能等于旧 stage(output\pdstz)：$outAbs"

Say "repo      : $repoAbs"
$Repo = $repoAbs
Say "out (stage): $outAbs"
Say "pg dir    : $PgDir"
Say "dsh home  : $DshHome"

# ── 0. 前置检查 ─────────────────────────────────────────────────────
foreach ($p in @(
  (Join-Path $Repo 'skills'),
  (Join-Path $Repo 'configs'),
  (Join-Path $Repo 'mcp-servers'),
  (Join-Path $Repo 'start.bat'),
  (Join-Path $PgDir 'bin\postgres.exe'),
  (Join-Path $PgDir 'bin\initdb.exe'),
  (Join-Path $PgDir 'bin\pg_ctl.exe'),
  (Join-Path $PgDir 'lib'),
  (Join-Path $PgDir 'share'),
  $C2Source,
  $C2Binary
)) { Assert (Test-Path -LiteralPath $p) "缺少前置依赖: $p" }

if ($BuildBinary) {
  $go = (Get-Command go -ErrorAction SilentlyContinue)
  Assert ($null -ne $go) '找不到 go，无法 -BuildBinary（请先安装 Go 1.26+ 或先把 pdstz.exe 放到仓库根）'
  Say "go build -tags embedui → pdstz.exe"
  Push-Location $Repo
  try {
    & $go.Source build -tags embedui -o pdstz.exe ./cmd/pdstz
    Assert ($LASTEXITCODE -eq 0) "go build 失败: $LASTEXITCODE"
  } finally { Pop-Location }
}
$exe = Join-Path $Repo 'pdstz.exe'
Assert (Test-Path -LiteralPath $exe) "仓库根缺少 pdstz.exe（先构建或加 -BuildBinary）: $exe"
$exeInfo = Get-Item -LiteralPath $exe
Assert ($exeInfo.Length -gt 20MB) "pdstz.exe 体积异常（$($exeInfo.Length) B），不像 embedui 构建产物"

# ── 1. 独立重建 stage 目录 ──────────────────────────────────────────
if (Test-Path -LiteralPath $outAbs) {
  Say "1/9 清空并重建 stage: $outAbs"
  Remove-Item -LiteralPath $outAbs -Recurse -Force
}
New-Item -ItemType Directory -Path $outAbs -Force | Out-Null

Say '1/9 复制 pdstz.exe'
Copy-Item -LiteralPath $exe -Destination (Join-Path $outAbs 'pdstz.exe') -Force

# ── 2. skills / configs ─────────────────────────────────────────────
Say '2/9 复制 skills/（90 个技能）与 configs/'
$dstSkills = Join-Path $outAbs 'skills'
New-Item -ItemType Directory -Path $dstSkills -Force | Out-Null
& robocopy (Join-Path $Repo 'skills') $dstSkills /E /XD __pycache__ /XF *.pyc .DS_Store /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy skills 失败: $LASTEXITCODE"
$skillMds = (Get-ChildItem -LiteralPath $dstSkills -Recurse -File -Filter 'SKILL.md').Count
Assert ($skillMds -ge 90) "skills 复制不完整：SKILL.md=$skillMds（期望 >= 90）"
Say "   skills: $skillMds 个 SKILL.md"

New-Item -ItemType Directory -Path (Join-Path $outAbs 'configs') -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Repo 'configs\assets.json') -Destination (Join-Path $outAbs 'configs\assets.json') -Force
if (Test-Path -LiteralPath (Join-Path $Repo 'configs\assets.go')) {
  Copy-Item -LiteralPath (Join-Path $Repo 'configs\assets.go') -Destination (Join-Path $outAbs 'configs\assets.go') -Force
}

# ── 3. mcp-servers ─────────────────────────────────────────────────
Say '3/9 复制 mcp-servers/（排除运行期文件）'
$dstMcp = Join-Path $outAbs 'mcp-servers'
New-Item -ItemType Directory -Path $dstMcp -Force | Out-Null
$exclDirs = @('__pycache__')
$exclFiles = @('*.pyc', '.drt_config.json', '.drt_project_map.json', 'pentrack.db', 'pentrack.db-wal', 'pentrack.db-shm', '*.log', '*.tmp', '.DS_Store')
& robocopy (Join-Path $Repo 'mcp-servers') $dstMcp /E /XD @exclDirs /XF @exclFiles /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy mcp-servers 失败: $LASTEXITCODE"
foreach ($f in @(
  'mcp-servers\pentrack\mcp_server.py',
  'mcp-servers\pentrack\platform_vuln_mcp.py',
  'mcp-servers\vshell_mcp\server.py',
  'mcp-servers\workflow-pipeline\mcp_server.py'
)) { Assert (Test-Path -LiteralPath (Join-Path $outAbs $f)) "mcp-servers 缺少: $f" }

# ── 4. c2 (DesShell) ────────────────────────────────────────────────
Say '4/9 复制 c2/（DesShell 面板）'
$dstC2 = Join-Path $outAbs 'c2'
New-Item -ItemType Directory -Path $dstC2 -Force | Out-Null
& robocopy $C2Source $dstC2 /E /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy c2-panel 失败: $LASTEXITCODE"
Copy-Item -LiteralPath $C2Binary -Destination (Join-Path $dstC2 'server_winsvc.exe') -Force
Assert (Test-Path -LiteralPath (Join-Path $dstC2 'www\index.html')) 'c2 缺少 www\index.html'

# ── 5. 便携 PostgreSQL ──────────────────────────────────────────────
Say '5/9 复制便携 PostgreSQL（裁剪 bin 里的 wx*/pgevent/testplug，share 去掉 locale）'
$dstPg = Join-Path $outAbs 'pg'
$pgBin = Join-Path $dstPg 'bin'
$pgLib = Join-Path $dstPg 'lib'
$pgShare = Join-Path $dstPg 'share'
New-Item -ItemType Directory -Path $pgBin, $pgLib, $pgShare -Force | Out-Null
foreach ($f in @('postgres.exe', 'pg_ctl.exe', 'initdb.exe')) {
  Copy-Item -LiteralPath (Join-Path $PgDir "bin\$f") -Destination (Join-Path $pgBin $f) -Force
}
Get-ChildItem -LiteralPath (Join-Path $PgDir 'bin') -Filter '*.dll' -File | ForEach-Object {
  if ($_.Name -like 'wx*' -or $_.Name -eq 'pgevent.dll' -or $_.Name -eq 'testplug.dll') { return }
  Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $pgBin $_.Name) -Force
}
& robocopy (Join-Path $PgDir 'lib') $pgLib /E /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy pg lib 失败: $LASTEXITCODE"
& robocopy (Join-Path $PgDir 'share') $pgShare /E /XD locale doc /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
Assert ($LASTEXITCODE -lt 8) "robocopy pg share 失败: $LASTEXITCODE"
foreach ($f in @('pg\bin\postgres.exe', 'pg\bin\pg_ctl.exe', 'pg\bin\initdb.exe', 'pg\share\postgres.bki', 'pg\share\postgresql.conf.sample')) {
  Assert (Test-Path -LiteralPath (Join-Path $outAbs $f)) "便携 PG 缺少: $f"
}
$pgExeCount = (Get-ChildItem -LiteralPath $pgBin -Filter '*.exe').Count
Assert ($pgExeCount -eq 3) "pg\bin 应只有 3 个 exe，实际 $pgExeCount"

# ── 6. config.json（portable）────────────────────────────────────────
Say '6/9 写 portable config.json'
$cfg = [ordered]@{
  database = [ordered]@{
    host     = '127.0.0.1'
    port     = $PgPort
    user     = 'pdstz'
    password = ''
    dbname   = 'pdstz'
    sslmode  = 'disable'
  }
  skill_dir = 'skills'
  dsh = [ordered]@{
    dsh_home        = ($DshHome -replace '\\', '/')
    dsh_port        = 43110
    dsh_exe         = 'PdsTzTeam.exe'
    dsh_auto_start  = $false
  }
}
$cfgJson = $cfg | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText((Join-Path $outAbs 'config.json'), $cfgJson + "`n", (New-Object Text.UTF8Encoding($false)))

# ── 7. start.bat / run-hidden.vbs ────────────────────────────────────
Say '7/9 写 start.bat + run-hidden.vbs'
# 说明：start.bat 用 CRLF、UTF-8 无 BOM（与仓库 start.bat 一致：chcp 65001 后中文可读）。
# 流程：被双击时经 run-hidden.vbs 隐藏启动自身 → 确保便携 PG 已 initdb 且在监听 →
# 守护启动 pdstz.exe（退出码 75 重启，其余退避重拉，与仓库 start.bat 一致）。
$startBat = @'
@echo off
setlocal enabledelayedexpansion
rem ---- PdsTz portable launcher (Windows) ---------------------------------
rem  双击自隐藏（经 run-hidden.vbs，无黑窗）；PDSTZ_QUIET=1 可保持控制台可见。
rem  顺序：1) 便携 PostgreSQL（%ROOT%pg）首次自动 initdb（trust 认证、UTF8、port
rem           来自 config.json，默认 55432），未在监听则 pg_ctl 启动；
rem        2) 守护启动 pdstz.exe（退出码 75=页面一键更新后重启，其余退避重拉）。
rem  手动停止：关掉控制台窗口（若隐藏则任务管理器结束 pdstz.exe / postgres.exe）。
rem -----------------------------------------------------------------------
if not defined PDSTZ_QUIET if not defined PDSTZ_NO_HIDE (
  set "PDSTZ_QUIET=1"
  if exist "%~dp0run-hidden.vbs" (
    wscript //nologo "%~dp0run-hidden.vbs" "%~f0"
    exit /b 0
  )
  start "pdstz" /min "%~f0"
  exit /b 0
)
title pdstz
cd /d "%~dp0"
set "ROOT=%~dp0"
set "BIN=%ROOT%pdstz.exe"
if not exist "%BIN%" (
  echo [pdstz] 找不到 %BIN% 1>&2
  exit /b 1
)

rem ---- 1) 便携 PostgreSQL ------------------------------------------------
set "PGROOT=%ROOT%pg"
set "PGDATA=%PGROOT%\data"
set "PGPORT="
for /f "delims=" %%i in ('powershell -NoLogo -NoProfile -Command "try { (Get-Content -Raw -LiteralPath '%ROOT%config.json' | ConvertFrom-Json).database.port } catch { 55432 }"') do set "PGPORT=%%i"
if not defined PGPORT set "PGPORT=55432"

if exist "%PGROOT%\bin\pg_ctl.exe" (
  if not exist "%PGDATA%\PG_VERSION" (
    echo [pdstz] 首次运行：初始化便携 PostgreSQL（%PGDATA%）...
    "%PGROOT%\bin\initdb.exe" -D "%PGDATA%" -U pdstz --auth=trust -E UTF8 --locale=C >nul 2>&1
    if not exist "%PGDATA%\PG_VERSION" echo [pdstz] 警告：initdb 失败，请检查 %PGROOT% 是否完整 1>&2
  )
  if exist "%PGDATA%\PG_VERSION" (
    "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" status >nul 2>&1
    if errorlevel 1 (
      echo [pdstz] 启动便携 PostgreSQL（127.0.0.1:!PGPORT!）...
      "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" -l "%PGDATA%\pg.log" -o "-p !PGPORT! -c listen_addresses=127.0.0.1" -w start >nul 2>&1
    )
  )
)

rem ---- 2) 守护启动 pdstz.exe --------------------------------------------
set "RESTART_CODE=75"
set "MAX_DELAY=60"
set /a delay=1
:loop
"%BIN%" %*
set "code=!ERRORLEVEL!"
if "!code!"=="0" (
  echo [pdstz] 正常退出
  exit /b 0
)
if "!code!"=="%RESTART_CODE%" (
  echo [pdstz] 请求重启（应用新版本）...
  set /a delay=1
  goto loop
)
echo [pdstz] 异常退出 ^(code=!code!^)，!delay!s 后重启 1>&2
set /a pings=!delay!+1
ping -n !pings! 127.0.0.1 >nul 2>&1
set /a delay=!delay!*2
if !delay! gtr %MAX_DELAY% set /a delay=%MAX_DELAY%
goto loop
'@
$startBat = $startBat -replace "`r?`n", "`r`n"
# 批处理用 GBK(cp936) 存盘：cmd 默认代码页下中文注释/提示不会因 UTF-8 多字节边界被截断。
[IO.File]::WriteAllText((Join-Path $outAbs 'start.bat'), $startBat, [Text.Encoding]::GetEncoding(936))
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'run-hidden.vbs') -Destination (Join-Path $outAbs 'run-hidden.vbs') -Force

# ── 8. README ────────────────────────────────────────────────────────
Say '8/9 写 README-portable.txt'
$readme = @"
PdsTz 便携版（stage = $outAbs）
========================================

启动：双击 start.bat（无黑窗；PDSTZ_QUIET=1 可看控制台）
访问：http://127.0.0.1:8787  （兼容端口 http://127.0.0.1:8080，供 DSH 双写回连）
数据：便携 PostgreSQL 17（%ROOT%pg\data，端口 $PgPort，首次启动自动 initdb；用户 pdstz，trust 认证）
      若本机已有 PostgreSQL 可用，改写 config.json 的 database 段即可。

文件：
  pdstz.exe            PdsTz 后端（内嵌前端）
  skills\              90 个技能（含 office-*）
  configs\             资产拦截默认规则（configs/assets.json 内嵌进二进制，此处留档）
  mcp-servers\         pentrack / platform_vuln_mcp / vshell_mcp / workflow-pipeline
  c2\                  DesShell 面板（server_winsvc.exe，:8095 / :8084）
  pg\                  便携 PostgreSQL 17（bin/lib/share；data 首次运行时生成）
  config.json          便携配置（PG $PgPort；DSH 运行目录指向外部：$DshHome）
  start.bat / run-hidden.vbs
"@
[IO.File]::WriteAllText((Join-Path $outAbs 'README-portable.txt'), $readme + "`r`n", (New-Object Text.UTF8Encoding($false)))

# ── 9. 静态校验 ──────────────────────────────────────────────────────
Say '9/9 校验 stage'
foreach ($f in @(
  'pdstz.exe', 'config.json', 'start.bat', 'run-hidden.vbs', 'README-portable.txt',
  'skills\api-recon\SKILL.md', 'skills\office-docx\SKILL.md',
  'configs\assets.json',
  'mcp-servers\pentrack\mcp_server.py', 'mcp-servers\pentrack\platform_vuln_mcp.py',
  'mcp-servers\vshell_mcp\server.py', 'mcp-servers\workflow-pipeline\mcp_server.py',
  'c2\server_winsvc.exe', 'c2\start.bat', 'c2\listeners.json', 'c2\www\index.html',
  'pg\bin\postgres.exe', 'pg\bin\initdb.exe', 'pg\bin\pg_ctl.exe', 'pg\share\postgres.bki'
)) { Assert (Test-Path -LiteralPath (Join-Path $outAbs $f)) "stage 缺少: $f" }
foreach ($f in @(
  'mcp-servers\pentrack\.drt_config.json', 'mcp-servers\pentrack\.drt_project_map.json',
  'mcp-servers\pentrack\pentrack.db', 'pg\data\PG_VERSION'
)) { Assert (-not (Test-Path -LiteralPath (Join-Path $outAbs $f))) "stage 不应包含: $f" }

$cfgRound = Get-Content -Raw -LiteralPath (Join-Path $outAbs 'config.json') | ConvertFrom-Json
Assert ($cfgRound.database.port -eq $PgPort) "config.json database.port != $PgPort"
Assert ($cfgRound.skill_dir -eq 'skills') "config.json skill_dir 应为相对路径 skills"

$sizeMb = [math]::Round(((Get-ChildItem -LiteralPath $outAbs -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
$fileCount = (Get-ChildItem -LiteralPath $outAbs -Recurse -File).Count
Say "stage 就绪: $outAbs"
Say "   文件数 $fileCount / 体积 $sizeMb MB / pdstz.exe sha256=$(Sha256 (Join-Path $outAbs 'pdstz.exe'))"
Say '下一步：node I:\REA\pdstz\scripts\build-pdstz-exe.mjs（请先按需调整该脚本的 stage/入口断言）'
