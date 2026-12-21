@echo off
rem Compatibility shim: start-all.bat forwards to start.bat (single source of truth).
call "%~dp0start.bat" %*
exit /b %ERRORLEVEL%
