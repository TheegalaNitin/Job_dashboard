@echo off
REM ============ One-time setup (run from the project folder) ============
REM Prereq: Python 3.12 installed from python.org with "Add to PATH" ticked.

cd /d "%~dp0"

echo Creating virtual environment...
py -3.12 -m venv venv || python -m venv venv

echo Installing dependencies...
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

echo Creating data folders on the HDD (edit drive letter if not E:)...
if not exist "E:\JobData" mkdir "E:\JobData"
if not exist "E:\JobData\tailored_cvs" mkdir "E:\JobData\tailored_cvs"
if not exist "E:\JobData\logs" mkdir "E:\JobData\logs"

if not exist ".env" (
    copy .env.example .env
    echo.
    echo *** Edit .env now and fill in your API keys! ***
)
if not exist "master_resume.yaml" (
    copy master_resume.example.yaml master_resume.yaml
    echo *** Edit master_resume.yaml with your real CV content! ***
)

echo.
echo Setup complete. Next steps:
echo   1. Fill in .env and master_resume.yaml
echo   2. Put your photo at assets\photo.png and CV texts in style_samples\
echo   3. Test offline:  venv\Scripts\python scripts\seed_sample_data.py
echo   4. Start dashboard: run_dashboard.bat
pause
