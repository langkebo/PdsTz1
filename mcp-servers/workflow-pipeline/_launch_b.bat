@echo off
set BASE=C:\Users\Administrator\Desktop\最新版本部署教程\patc0725\desworkflow
cd /d "%BASE%"

echo ========================================
echo  B线 Launcher (写死路径)
echo  %BASE%
echo ========================================

if "%1"=="" (
    if not exist bline_targets.txt (
        echo [ERROR] 用法: %~nx0 http://target1:port http://target2:port ...
        echo   或先在 %BASE%\bline_targets.txt 写入目标（一行一个）
        pause
        exit /b 1
    )
    echo [B线] 读取 bline_targets.txt...
    start "B线" cmd /c bline.bat
) else (
    echo [B线] 目标: %*
    start "B线" cmd /c bline.bat %*
)
echo [B线] 已异步启动...
echo   fetch-js  -> js_目标名/
echo   route-scan -> results\*_route.txt
