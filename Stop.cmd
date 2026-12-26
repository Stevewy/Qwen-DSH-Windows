@echo off
setlocal DisableDelayedExpansion
call "%~dp0qwen.cmd" stop %*
set "rc=%errorlevel%"
if not "%rc%"=="0" if "%~1"=="" pause
exit /b %rc%
