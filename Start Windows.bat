@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py jamf_counter.py & goto :eof)
where python >nul 2>nul && (python jamf_counter.py & goto :eof)
echo Python wurde nicht gefunden.
echo Bitte von https://www.python.org/downloads/ installieren
echo und beim Setup "Add Python to PATH" anhaken.
pause
