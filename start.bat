@echo off
setlocal enabledelayedexpansion
rem PdsTz one-click full launcher (portable, all paths relative to this folder)
rem Starts: portable PostgreSQL (pg\ + pgdata\) -> proxy pool engine (pool-engine.py :19991)
rem         -> pdstz.exe backend (backend auto-starts DSH kernel + C2).
title PdsTz
cd /d "%~dp0"

set "ROOT=%~dp0"
set "PGROOT=%ROOT%pg"
set "PGDATA=%ROOT%pgdata"
set "PGPORT=5432"
set "DSH_HOME=%ROOT%dsh-home"
set "ELECTRON_RUN_AS_NODE="

rem --- P0-1: 首次启动自举出厂种子（7 Bot + 1 群）；已有团队绝不覆盖 ---
if not exist "%DSH_HOME%\bot\state.json" (
  if exist "%ROOT%dsh-home-seed\bot\state.json" (
    echo [pdstz] first run: seeding factory Bot team from dsh-home-seed...
    if not exist "%DSH_HOME%\bot" mkdir "%DSH_HOME%\bot"
    copy /Y "%ROOT%dsh-home-seed\bot\state.json" "%DSH_HOME%\bot\state.json" >nul
    echo seeded> "%DSH_HOME%\.seeded"
  )
)

rem --- P1-4b: 会话 cwd 复位（把旧 cwd 的会话统一到当前 workspace；幂等）---
set "NODE=%ROOT%resources\runtime\primary-runtime\dependencies\node\bin\node.exe"
if exist "%NODE%" if exist "%ROOT%tools\fix-session-cwd.mjs" "%NODE%" "%ROOT%tools\fix-session-cwd.mjs" "%DSH_HOME%" "%DSH_HOME%\bot\workspace" >nul 2>&1

rem --- P2-12: 让市场安装器能找到 pnpm（profile/node_modules/pnpm → 随包 pnpm 联接；幂等）---
if exist "%NODE%" if exist "%ROOT%scripts\fix-pnpm-link.mjs" "%NODE%" "%ROOT%scripts\fix-pnpm-link.mjs" >nul 2>&1

rem --- P1-5: 出站强制代理池引擎服务化（DSH 的 dsh-drt-proxy 依赖 :19991；未监听则拉起）---
set "POOLPY=%ROOT%resources\runtime\primary-runtime\dependencies\python\python.exe"
set "POOLENGINE=%ROOT%resources\proxy-pool\pool-engine.py"
if exist "%POOLPY%" if exist "%POOLENGINE%" (
  netstat -ano 2>nul | findstr /C:":19991 " >nul
  if errorlevel 1 (
    echo [pdstz] starting proxy-pool engine on 127.0.0.1:19991 ...
    start "PdsTz ProxyPool" /min "%POOLPY%" "%POOLENGINE%" --port 19991
  )
)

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

"%ROOT%pdstz.exe" %*
set "code=!ERRORLEVEL!"
if "!code!"=="0" exit /b 0
echo [pdstz] exited code=!code!
pause
exit /b !code!
