@echo off
setlocal
cd /d "%~dp0"

rem Primary entry: native desktop window with bundled Python and WebView2 runtime.
if exist "%~dp0desktop\bin\LanyueWorkbench.exe" (
  start "" "%~dp0desktop\bin\LanyueWorkbench.exe"
  exit /b 0
)

set "PYW=%~dp0runtime\python\pythonw.exe"
if defined LANYUE_PYTHONW set "PYW=%LANYUE_PYTHONW%"
if exist "%PYW%" (
  start "" "%PYW%" "%~dp0run.py"
  exit /b 0
)

where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 "%~dp0run.py"
  exit /b 0
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0run.py"
  exit /b 0
)

echo Python window interpreter not found. Install Python 3.10+ or set LANYUE_PYTHONW to pythonw.exe.
pause
exit /b 1