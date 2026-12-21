@echo off
setlocal
set "ROOT=%~dp0"
if exist "%ROOT%.venv\Scripts\python.exe" (
  "%ROOT%.venv\Scripts\python.exe" "%ROOT%tools\dev_dashboard.py" %*
) else (
  python "%ROOT%tools\dev_dashboard.py" %*
)
endlocal
