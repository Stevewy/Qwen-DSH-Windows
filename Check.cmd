@echo off
setlocal DisableDelayedExpansion
call "%~dp0qwen.cmd" doctor %*
set "rc=%errorlevel%"
if "%~1"=="" pause
exit /b %rc%
