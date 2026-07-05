@echo off
REM Register the nightly Task Scheduler job at 02:30 (run as Administrator)
REM /RU SYSTEM would run headless, but user-context keeps .env readable simply.
cd /d "%~dp0"
schtasks /Create /F /TN "JobAutomation Nightly" ^
  /TR "\"%~dp0run_pipeline.bat\"" ^
  /SC DAILY /ST 02:30 /RL LIMITED
echo.
echo Task registered. Verify with:  schtasks /Query /TN "JobAutomation Nightly"
echo To also auto-start the dashboard at boot:
echo   schtasks /Create /F /TN "JobAutomation Dashboard" /TR "\"%~dp0run_dashboard.bat\"" /SC ONSTART
pause
