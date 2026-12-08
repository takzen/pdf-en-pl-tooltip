@echo off
rem Setup: creates the .venv environment with uv, installs dependencies, downloads the offline EN->PL pack, and adds the desktop icon.
chcp 65001 >nul
cd /d "%~dp0"
where uv >nul 2>&1 || goto :nouv
uv sync --no-dev || goto :err
".venv\Scripts\python.exe" -m pdf_en --download-offline
".venv\Scripts\python.exe" -m pdf_en --shortcut || goto :err
echo.
echo Done. The "PDF EN-PL" icon is on your desktop: click to start, click again to stop.
pause
exit /b 0
:nouv
echo uv is not installed. Install it from https://docs.astral.sh/uv/ or run:
echo   winget install astral-sh.uv
pause
exit /b 1
:err
echo Setup failed.
pause
exit /b 1
