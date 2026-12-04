@echo off
rem Starts the app in the background (no console window). Easier: the "PDF EN-PL" desktop icon.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.pyw" --start
