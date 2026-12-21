@echo off
rem PdsTz one-click launcher (double-click this file)
rem Starts portable PostgreSQL, proxy-pool engine and pdstz backend hidden,
rem then opens the web client at http://127.0.0.1:18810/ in the default browser.
setlocal enabledelayedexpansion
cd /d "%~dp0"
set "ROOT=%~dp0"
set "PGROOT=%ROOT%pg"
set "PGDATA=%ROOT%pgdata"
set "PGPORT=5432"
set "DSH_HOME=%ROOT%dsh-home"
set "ELECTRON_RUN_AS_NODE="
set "LOG=%ROOT%data\pdstz-run-direct.log"
if not exist "%ROOT%data" mkdir "%ROOT%data" >nul 2>&1

rem Hide own console on first launch (window style minimized)
if not defined PDSTZ_MINIMIZED (
  set "PDSTZ_MINIMIZED=1"
  start "" /min cmd /c ""%~f0""
  exit /b 0
)

rem 1. portable PostgreSQL (5432)
if exist "%PGROOT%\bin\pg_ctl.exe" (
  if not exist "%PGDATA%\PG_VERSION" (
    "%PGROOT%\bin\initdb.exe" -D "%PGDATA%" -U pdstz --auth=trust -E UTF8 --locale=C >nul 2>&1
  )
  "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" status >nul 2>&1
  if errorlevel 1 (
    "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" -l "%PGDATA%\pg.log" -o "-p %PGPORT% -c listen_addresses=127.0.0.1" -w start >nul 2>&1
  )
)

rem 2. proxy-pool engine (18812)
set "POOLPY=%ROOT%resources\runtime\primary-runtime\dependencies\python\python.exe"
set "POOLENGINE=%ROOT%resources\proxy-pool\pool-engine.py"
if exist "%POOLPY%" if exist "%POOLENGINE%" (
  netstat -ano 2>nul | findstr /C:":18812 " >nul
  if errorlevel 1 start "PdsTz ProxyPool" /min "%POOLPY%" "%POOLENGINE%" --port 18812
)

rem 3. pdstz backend (18810) in the background
netstat -ano 2>nul | findstr /C:":18810 " >nul
if errorlevel 1 (
  start "PdsTz Backend" /min /d "%ROOT%" "%ROOT%pdstz.exe" -addr :18810 -proxy 127.0.0.1:18811 >> "%LOG%" 2>&1
)

rem 4. wait for backend readiness using local netstat, then open the browser
set "READY=0"
for /L %%i in (1,1,40) do (
  if "!READY!"=="0" (
    netstat -ano 2>nul | findstr /C:":18810 " >nul
    if not errorlevel 1 set "READY=1"
    if "!READY!"=="0" ping -n 2 127.0.0.1 >nul
  )
)
start "" "http://127.0.0.1:18810/"
exit /b 0
