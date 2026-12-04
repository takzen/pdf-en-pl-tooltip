@echo off
rem Instalacja: tworzy środowisko .venv i instaluje zależności.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :err
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :err
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err
".venv\Scripts\python.exe" -m pdf_en --shortcut || goto :err
echo.
echo Gotowe. Na pulpicie jest ikona "PDF EN-PL": klik = wlacz, kolejny klik = wylacz.
pause
exit /b 0
:err
echo Instalacja nie powiodla sie (czy Python 3.10+ jest w PATH?).
pause
exit /b 1
