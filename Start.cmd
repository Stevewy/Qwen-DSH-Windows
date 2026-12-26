@echo off
setlocal DisableDelayedExpansion
call "%~dp0qwen.cmd" start %*
set "rc=%errorlevel%"
if not "%rc%"=="0" if "%~1"=="" pause
exit /b %rc%
