@echo off
setlocal enabledelayedexpansion
rem PdsTz one-click full launcher (portable, all paths relative to this folder)
rem Starts: portable PostgreSQL (pg\ + pgdata\) -> pdstz.exe backend
rem Backend auto-starts DSH kernel (PdsTzTeam.exe) and C2 (c2\server_winsvc.exe).
title PdsTz
cd /d "%~dp0"

set "ROOT=%~dp0"
set "PGROOT=%ROOT%pg"
set "PGDATA=%ROOT%pgdata"
set "PGPORT=5432"

if exist "%PGROOT%\bin\pg_ctl.exe" (
  if not exist "%PGDATA%\PG_VERSION" (
    echo [pdstz] init portable PostgreSQL...
    "%PGROOT%\bin\initdb.exe" -D "%PGDATA%" -U pdstz --auth=trust -E UTF8 --locale=C >nul 2>&1
  )
  "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" status >nul 2>&1
  if errorlevel 1 (
    echo [pdstz] starting PostgreSQL on 127.0.0.1:%PGPORT% ...
    "%PGROOT%\bin\pg_ctl.exe" -D "%PGDATA%" -l "%PGDATA%\pg.log" -o "-p %PGPORT% -c listen_addresses=127.0.0.1" -w start >nul 2>&1
  )
)

set "ELECTRON_RUN_AS_NODE="
"%ROOT%pdstz.exe" %*
set "code=!ERRORLEVEL!"
if "!code!"=="0" exit /b 0
echo [pdstz] exited code=!code!
pause
exit /b !code!
