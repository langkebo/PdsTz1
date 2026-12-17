@echo off
cd /d "%~dp0"
if not exist results mkdir results
if not exist bline_targets.txt (
    echo [ERROR] missing bline_targets.txt
    pause
    exit /b 1
)

setlocal enabledelayedexpansion
for /f "usebackq delims=" %%a in (bline_targets.txt) do (
    set "line=%%a"
    if "!line:~0,1!"=="=" set "line=!line:~1!"
    if "!line!" NEQ "" (
        if "!line:http://=!"=="!line!" (
            set "line=http://!line!"
        )
        set "safe=!line:http://=!"
        set "safe=!safe::=_!"
        set "safe=!safe:.=_!"
        set "safe=!safe:/=_!"
        start "js-!safe!" python fetch-js.py "!line!" --recurse 2 --crawl 1
        start "rt-!safe!" python route-scan.py "!line!" --output results\!safe!_route.txt
        start "jj-!safe!" python run_jjjjjjs.py "!line!" --threads 20
        echo [LAUNCHED] !line!
    )
)

python _bline_status.py --init
for /f "usebackq delims=" %%a in (bline_targets.txt) do (
    set "line2=%%a"
    if "!line2:http://=!"=="!line2!" set "line2=http://!line2!"
    python _bline_status.py --init-add !line2!
)

echo ========================================
echo  All launched. Check status:
echo    python _bline_status.py
echo    python _bline_status.py --watch
echo ========================================
endlocal
