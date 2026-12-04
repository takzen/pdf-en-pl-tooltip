@echo off
rem Setup: creates the .venv environment, installs the dependencies and adds the desktop icon.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :err
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :err
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err
".venv\Scripts\python.exe" -m pdf_en --shortcut || goto :err
echo.
echo Done. The "PDF EN-PL" icon is on your desktop: click to start, click again to stop.
pause
exit /b 0
:err
echo Setup failed (is Python 3.10+ on PATH?).
pause
exit /b 1
