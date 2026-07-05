@echo off
REM Nightly pipeline run (called by Task Scheduler)
cd /d "%~dp0"
call venv\Scripts\activate.bat
python scripts\nightly_pipeline.py
