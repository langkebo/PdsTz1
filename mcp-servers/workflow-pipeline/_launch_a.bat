@echo off
for %%I in ("%~dp0.") do set BASE=%%~fI
cd /d "%BASE%"

echo ========================================
echo  A�?Launcher v2.0 (fs.exe)
echo  %BASE%
echo ========================================

if "%1"=="" (
    if not exist ip.txt (
        echo [ERROR] 用法: %~nx0 target1 target2 ...
        echo   或先�?%BASE%\ip.txt 写入目标（一行一个）
        pause
        exit /b 1
    )
    echo [A�?v2.0] 读取 ip.txt...
) else (
    echo [A�?v2.0] 目标: %*
    >ip.txt echo %*
)

start "A�?v2" python _launcher.py
echo [A�?v2.0] 已异步启�?echo   fs.exe(fscan) �?result.txt �?url.txt �?SPRAY+EHole �?filter �?归档
echo   存档: results\YYYYMMDD_HHMMSS\
