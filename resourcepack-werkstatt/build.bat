@echo off
rem Startet build.py und laesst das Fenster offen, damit man die Meldungen lesen kann
chcp 65001 >nul
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 build.py
) else (
  python build.py
)
echo.
pause
