@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
where.exe py.exe >nul 2>nul
if not errorlevel 1 (
    py.exe -3 -I -X utf8 -u "%~dp0qwen.py" %*
) else (
    python.exe -I -X utf8 -u "%~dp0qwen.py" %*
)
exit /b %errorlevel%
