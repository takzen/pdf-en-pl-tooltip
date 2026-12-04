@echo off
rem Uruchamia aplikację w tle (bez okna konsoli). Wygodniej: ikona "PDF EN-PL" na pulpicie.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.pyw" --start
