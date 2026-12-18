@echo off
chcp 65001 >nul
setlocal
rem Hide console on double-click: relaunch this script in a fully hidden window.
rem Prefer run-hidden.vbs (window style 0, no console at all); fall back to start /min.
rem set PDSTZ_QUIET=1 to bypass hiding (keep the console visible).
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
rem ------------------------------------------------------------------
rem  pdstz launcher (run directory; Windows host).
rem  Base  : LITE runtime (DesRedTeam.exe + app.asar + bundled node/python)
rem  Adds  : DRT SPA (:8080), DesShell C2 (:8095/:8084), 79 plaintext skills
rem  Pins  : DSH_HOME to THIS package; clears ELECTRON_RUN_AS_NODE
rem  Auth  : none. VAULT_ADMISSION_V1 verification and vault ciphertext are
rem          removed from app.asar lib\main.js; no seed injection, no
rem          network check, no license prompt. Skills load from
rem          dsh-home\skills (plaintext, 79 skills).
rem  DRT   : drt-lite.exe Entrance gate patched (license.IsActivated -> true),
rem          heartbeat disabled, embedded auth base -> loopback; so
rem          http://127.0.0.1:8080 goes straight to the platform UI.
rem          Login: admin / admin123 (template DB shipped in resources).
rem ------------------------------------------------------------------
set "ROOT=%~dp0"
set "DSH_HOME=%ROOT%dsh-home"
set "ELECTRON_RUN_AS_NODE="
cd /d "%ROOT%"

if not exist "DesRedTeam.exe" (
  echo [x] DesRedTeam.exe not found next to this script.
  exit /b 1
)

rem --- 1. session repair (same as official start-dsh.bat) -------------
set "NODE=%ROOT%resources\runtime\primary-runtime\dependencies\node\bin\node.exe"
if exist "%NODE%" if exist "%ROOT%tools\fix-session-cwd.mjs" "%NODE%" "%ROOT%tools\fix-session-cwd.mjs" "%DSH_HOME%" "%DSH_HOME%\bot\workspace" >nul 2>&1
if exist "%NODE%" if exist "%ROOT%tools\reframe-sessions.mjs" "%NODE%" "%ROOT%tools\reframe-sessions.mjs" "%DSH_HOME%" --apply --quiet >nul 2>&1
if exist "%ROOT%tools\ensure-console-fixes.ps1" powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\ensure-console-fixes.ps1" -Root "%ROOT%" >nul 2>&1

rem --- 2. DesShell C2 backend: panel :8095, agent :8084 ---------------
if exist "%ROOT%c2\server_winsvc.exe" (
  start "DesShell C2" /min /d "%ROOT%c2" "%ROOT%c2\server_winsvc.exe" -a 127.0.0.1 -p 8095 -ap 8084 -t des-redteam-2026
  echo [+] C2 backend starting   : http://127.0.0.1:8095
)

rem --- 3. DRT single-page app backend :8080 (reads config.yaml) -------
if exist "%ROOT%resources\drt-runtime\drt-lite.exe" (
  start "DRT Platform" /min /d "%ROOT%resources\drt-runtime" "%ROOT%resources\drt-runtime\drt-lite.exe"
  echo [+] DRT platform starting : http://127.0.0.1:8080
)

rem --- 4. Electron shell / DSH kernel :43110 --------------------------
echo DSH_HOME = %DSH_HOME%
echo [+] DSH kernel starting    : http://127.0.0.1:43110
start "" /min "DesRedTeam.exe"

echo.
echo   pdstz platform : http://127.0.0.1:8080   admin / admin123
echo   DesShell C2    : http://127.0.0.1:8095   admin / Wsn!7Qm2Rt9Lx4
echo   DSH chat       : http://127.0.0.1:43110  (token in URL)
echo.
exit /b 0
