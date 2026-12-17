@echo off
cd /d "%~dp0"

echo ========================================
echo  B-Line Concurrent Launcher
echo  Phase 0: fetch-js + route-scan for ALL
echo ========================================

:: Usage: B线_并发启动.bat target1 target2 target3 ...
:: If no args, read from bline_targets.txt

if "%1"=="" (
    if not exist bline_targets.txt (
        echo [ERROR] No targets. Usage: B线_并发启动.bat target1 target2 ...
        echo   or: echo target.com ^> bline_targets.txt
        exit /b 1
    )
    set /p TARGETS=<bline_targets.txt
) else (
    set TARGETS=%*
)

echo Targets: %TARGETS%
echo.

:: For each target, launch fetch-js + route-scan in parallel
for %%t in (%TARGETS%) do (
    echo [%%t] Starting fetch-js + route-scan...
    start "fetch-%%t" python fetch-js.py http://%%t --recurse 2
    start "route-%%t" python route-scan.py http://%%t --deep
)

echo.
echo [OK] All async tasks launched.
echo Phase 1: Start Edge + Yakit manually.
echo Phase 2: Check outputs in js_*/routes_* files.
