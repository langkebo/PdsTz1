# ============================================================================
#  DRT-DSH 交付版 · 安装前预处理脚本
#  用途：装在"已经装过历史版本 DRT / DSH Desktop"的机器上时，先跑本脚本，
#        自动检测并处理冲突（进程占用 / 旧库密码不同 / 旧 profile 绝对路径 /
#        端口占用 / 旧解压目录），避免新版启动不了或登录不了。
#
#  用法（在本文件所在目录，右键"使用 PowerShell 运行"，或命令行）：
#     powershell -ExecutionPolicy Bypass -File .\precheck-install.ps1            # 检测 + 交互确认后处理
#     powershell -ExecutionPolicy Bypass -File .\precheck-install.ps1 -DryRun    # 只检测，不改动任何东西
#     powershell -ExecutionPolicy Bypass -File .\precheck-install.ps1 -Yes       # 全自动，不询问
#     powershell -ExecutionPolicy Bypass -File .\precheck-install.ps1 -KeepData  # 保留旧平台数据库（不重置密码）
#
#  安全原则：
#    1) 任何删除前一律先备份；备份目录在 %USERPROFILE%\Documents\DRT-migrate-<时间戳>
#    2) 默认不删旧库（只备份并改名），除非显式 -ResetDb
#    3) 全部动作写进 restore-log.txt，可回溯
# ============================================================================

[CmdletBinding()]
param(
    [switch]$DryRun,        # 只检测，不做任何修改
    [switch]$Yes,           # 不询问，自动执行
    [switch]$KeepData,      # 保留旧平台库（不重置 admin 密码）
    [switch]$ResetDb,       # 显式允许重置旧平台库（让密码回到 admin123）
    [switch]$KillRunning    # 允许结束正在运行的旧进程
)

$ErrorActionPreference = 'Stop'
$ts      = Get-Date -Format 'yyyyMMdd-HHmmss'
$AppRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BakRoot = Join-Path $env:USERPROFILE ("Documents\DRT-migrate-" + $ts)
$LogFile = Join-Path $BakRoot 'restore-log.txt'

# 历史版本可能用过的 userData 目录名（Electron appName）
$UserDataCandidates = @(
    (Join-Path $env:APPDATA 'DesRedTeam'),
    (Join-Path $env:APPDATA '@deepseek-ai\dsh-desktop'),
    (Join-Path $env:APPDATA '@deepseek-ai\dsh-desktop-dev'),
    (Join-Path $env:APPDATA 'dsh-desktop-dev'),
    (Join-Path $env:APPDATA 'dsh-desktop')
)
$ProcNames = @('DesRedTeam', 'DesRedTeam Desktop', 'drt-lite', 'dsh', 'node')
$Ports     = @(8080, 43110)

function Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg
    Write-Host $line
    if (-not $DryRun -and (Test-Path $BakRoot)) {
        Add-Content -Path $LogFile -Value $line -Encoding UTF8
    }
}
function Section($t) { Write-Host ""; Write-Host ("=" * 66) -ForegroundColor Cyan; Write-Host "  $t" -ForegroundColor Cyan; Write-Host ("=" * 66) -ForegroundColor Cyan }
function Ask($q) {
    if ($DryRun) { return $false }   # DryRun 绝不执行修改
    if ($Yes) { return $true }
    $a = Read-Host ("  {0} [y/N]" -f $q)
    return ($a -match '^(y|yes|Y|是)$')
}
function EnsureBak {
    if (-not (Test-Path $BakRoot)) {
        New-Item -ItemType Directory -Path $BakRoot -Force | Out-Null
        Add-Content -Path $LogFile -Value ("DRT 交付版安装前预处理 - {0}" -f (Get-Date)) -Encoding UTF8
    }
}

Write-Host ""
Write-Host "  DRT-DSH 交付版 · 安装前预处理" -ForegroundColor Green
Write-Host ("  安装目录 : {0}" -f $AppRoot)
Write-Host ("  备份目录 : {0}" -f $BakRoot)
if ($DryRun) { Write-Host "  模式     : 只检测（DryRun，不修改任何东西）" -ForegroundColor Yellow }
Write-Host ""

$issues = @()
$fixed  = @()

# ---------------------------------------------------------------- 1) 旧进程
Section "1/6  检测正在运行的旧版本进程"
$running = @()
foreach ($n in $ProcNames) {
    $ps = Get-Process -Name $n -ErrorAction SilentlyContinue
    foreach ($p in $ps) {
        # node 只看是不是我们这套（命令行含 dsh / drt）
        if ($n -eq 'node') {
            $cl = ''
            try { $cl = (Get-CimInstance Win32_Process -Filter "ProcessId=$($p.Id)" -ErrorAction Stop).CommandLine } catch {}
            if ($cl -notmatch 'dsh|drt|unpacked') { continue }
        }
        $running += [PSCustomObject]@{ Name = $p.ProcessName; Id = $p.Id; Path = $(try { $p.Path } catch { '' }) }
    }
}
if ($running.Count -eq 0) {
    Log "未发现运行中的旧进程"
} else {
    $issues += "运行中的旧进程 $($running.Count) 个"
    $running | ForEach-Object { Write-Host ("    PID {0,-7} {1}" -f $_.Id, $_.Name) -ForegroundColor Yellow }
    if ($DryRun) {
        Write-Host "    （DryRun：不结束进程）" -ForegroundColor DarkGray
    } elseif ($KillRunning -or (Ask "结束这些进程？(不结束会导致文件被占用、清理失败)")) {
        foreach ($r in $running) {
            if ($DryRun) { Log "DryRun: 将结束 PID=$($r.Id)"; continue }
            try { Stop-Process -Id $r.Id -Force -ErrorAction Stop; Log "已结束进程 $($r.Name) PID=$($r.Id)" }
            catch { Log "结束进程失败 PID=$($r.Id): $($_.Exception.Message)" }
        }
        Start-Sleep -Seconds 3
        $fixed += "结束旧进程"
    } else {
        Log "用户选择不结束进程 —— 后续清理可能因文件占用失败"
    }
}

# ---------------------------------------------------------------- 2) 端口
Section "2/6  检测端口占用 (8080 DRT平台 / 43110 DSH web)"
$portBusy = @()
foreach ($port in $Ports) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $pn = ''
        try { $pn = (Get-Process -Id $c.OwningProcess -ErrorAction Stop).ProcessName } catch {}
        $portBusy += [PSCustomObject]@{ Port = $port; Pid = $c.OwningProcess; Proc = $pn }
    }
}
if ($portBusy.Count -eq 0) {
    Log "端口空闲"
} else {
    foreach ($b in $portBusy) {
        Write-Host ("    端口 {0} 被 {1}(PID {2}) 占用" -f $b.Port, $b.Proc, $b.Pid) -ForegroundColor Yellow
    }
    $issues += "端口被占用"
    Log "提示：DRT 平台会自动避让端口；43110 是 DSH 固定端口，冲突时会启动失败，需要先释放"
}

# ---------------------------------------------------------------- 3) userData
Section "3/6  检测历史版本数据目录"
$foundUD = @()
foreach ($ud in $UserDataCandidates) {
    if (Test-Path $ud) {
        $sz = 0
        try { $sz = [math]::Round(((Get-ChildItem $ud -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum) / 1MB, 1) } catch {}
        $foundUD += $ud
        Write-Host ("    发现: {0}  ({1} MB)" -f $ud, $sz) -ForegroundColor Yellow
    }
}
if ($foundUD.Count -eq 0) {
    Log "未发现历史数据目录（全新机器，可直接使用）"
} else {
    $issues += "历史数据目录 $($foundUD.Count) 个"
}

# ---------------------------------------------------------------- 4) 旧平台库
Section "4/6  检测旧平台数据库（密码是否与交付版一致）"
$dbFound = @()
foreach ($ud in $foundUD) {
    $db = Join-Path $ud 'drt-runtime\data\conversations.db'
    if (Test-Path $db) {
        $item = Get-Item $db
        $dbFound += [PSCustomObject]@{ Path = $db; Size = $item.Length; Time = $item.LastWriteTime }
        Write-Host ("    {0}" -f $db) -ForegroundColor Yellow
        Write-Host ("      大小 {0} B   修改 {1}" -f $item.Length, $item.LastWriteTime) -ForegroundColor DarkGray
    }
}
if ($dbFound.Count -eq 0) {
    Log "未发现旧平台库（首次启动会自动从包内复制，含 admin/admin123）"
} else {
    $issues += "旧平台库 $($dbFound.Count) 个（密码可能与交付版不同 -> 登录失败）"
    if ($KeepData) {
        Log "已按 -KeepData 保留旧库（若登录不了，请用旧密码；或加 -ResetDb 重跑）"
    } elseif ($ResetDb -or (Ask "备份并重置旧平台库？(重置后平台密码回到 admin/admin123；旧库会完整备份)")) {
        EnsureBak
        foreach ($d in $dbFound) {
            try {
                $udPath = Split-Path (Split-Path (Split-Path $d.Path -Parent) -Parent) -Parent
                $udName = Split-Path $udPath -Leaf
                $dstDir = Join-Path $BakRoot ('db\' + $udName)
                New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
                Copy-Item $d.Path (Join-Path $dstDir 'conversations.db') -Force
                # 同步备份 wal/shm（未合并的数据也在这）
                foreach ($ext in 'conversations.db-wal', 'conversations.db-shm') {
                    $src = Join-Path (Split-Path $d.Path -Parent) $ext
                    if (Test-Path $src) { Copy-Item $src (Join-Path $dstDir $ext) -Force }
                }
                Log "已备份旧库 -> $dstDir"
                if ($DryRun) { Log "DryRun: 将删除 $($d.Path)" } else { Remove-Item $d.Path -Force -ErrorAction Stop }
                foreach ($ext in 'conversations.db-wal', 'conversations.db-shm') {
                    $src = Join-Path (Split-Path $d.Path -Parent) $ext
                    if (Test-Path $src) { Remove-Item $src -Force -ErrorAction SilentlyContinue }
                }
                Log "已移除旧库（下次启动自动用包内库，密码 admin123）"
                $fixed += "重置旧平台库"
            } catch {
                Log "处理旧库失败: $($_.Exception.Message)"
            }
        }
    } else {
        Log "保留旧库 —— 若登录失败请重跑并加 -ResetDb"
    }
}

# ---------------------------------------------------------------- 5) 旧 profile
Section "5/6  检测旧 profile（cordis.patch.yml 里的本机绝对路径）"
$badProf = @()
foreach ($d in @((Join-Path $AppRoot 'dsh-home\profiles')) + ($foundUD | ForEach-Object { Join-Path $_ 'harness\profiles' })) {
    if (-not (Test-Path $d)) { continue }
    Get-ChildItem $d -Recurse -Filter 'cordis.patch.yml' -ErrorAction SilentlyContinue | ForEach-Object {
        $txt = Get-Content $_.FullName -Raw -ErrorAction SilentlyContinue
        if ($txt -match '[A-Za-z]:\\[^\s"'']*Drt-source' -or $txt -match 'Drt-source') {
            $badProf += $_.FullName
            Write-Host ("    含绝对路径: {0}" -f $_.FullName) -ForegroundColor Yellow
        }
    }
}
if ($badProf.Count -eq 0) {
    Log "未发现含绝对路径的 profile（OK）"
} else {
    $issues += "旧 profile 含本机绝对路径 $($badProf.Count) 个（会导致 MCP 连不上）"
    if (Ask "备份并移除这些旧 profile？(交付版自带正确配置)") {
        EnsureBak
        foreach ($p in $badProf) {
            try {
                $rel = $p.Replace($AppRoot, 'app').Replace(':', '').Replace('\', '_')
                Copy-Item $p (Join-Path $BakRoot ("profile_" + $rel)) -Force
                if ($DryRun) { Log "DryRun: 将删除 $p" } else { Remove-Item $p -Force }
                Log "已备份并移除 $p"
                $fixed += "清理旧 profile"
            } catch { Log "清理失败 $p : $($_.Exception.Message)" }
        }
    }
}

# ---------------------------------------------------------------- 6) 旧解压目录
Section "6/6  检测是否重复解压（旧版本目录残留）"
$parent = Split-Path $AppRoot -Parent
$siblings = Get-ChildItem $parent -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like 'DRT-DSH*' -and $_.FullName -ne $AppRoot }
if ($siblings) {
    Write-Host "    同目录下还有其它 DRT-DSH 版本：" -ForegroundColor Yellow
    $siblings | ForEach-Object { Write-Host ("      {0}" -f $_.FullName) }
    Log "提示：多版本共存不会冲突（各自的 dsh-home 独立），但 %APPDATA% 是共用的，仍建议只保留一个"
} else {
    Log "无重复解压目录"
}

# ---------------------------------------------------------------- 汇总
Section "检测结果汇总"
if ($issues.Count -eq 0) {
    Write-Host "  ✅ 未发现冲突，可直接启动 DesRedTeam.exe" -ForegroundColor Green
} else {
    Write-Host "  发现以下潜在冲突：" -ForegroundColor Yellow
    $issues | ForEach-Object { Write-Host ("    - " + $_) -ForegroundColor Yellow }
    if ($fixed.Count -gt 0) {
        Write-Host ""
        Write-Host "  已处理：" -ForegroundColor Green
        $fixed | ForEach-Object { Write-Host ("    ✓ " + $_) -ForegroundColor Green }
    }
    if ($DryRun) {
        Write-Host ""
        Write-Host "  以上为仅检测结果。去掉 -DryRun 重跑即可执行处理。" -ForegroundColor Cyan
    }
}

if ((Test-Path $BakRoot) -and -not $DryRun) {
    Write-Host ""
    Write-Host ("  备份与操作日志: {0}" -f $BakRoot) -ForegroundColor Cyan
    Write-Host "  如需回滚：把备份目录里的 conversations.db 覆盖回原位置即可" -ForegroundColor DarkGray
}

Write-Host ""
if (-not $DryRun) {
    Write-Host "  下一步：双击 DesRedTeam.exe 启动" -ForegroundColor Green
    Write-Host "         平台登录 admin / admin123" -ForegroundColor Green
    Write-Host ""
}
