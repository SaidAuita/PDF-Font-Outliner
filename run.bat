@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
if exist "%ROOT%.venv\Scripts\python.exe" (
    "%ROOT%.venv\Scripts\python.exe" -m app.main %*
) else (
    py -3.12 -m app.main %*
)
exit /b %ERRORLEVEL%
