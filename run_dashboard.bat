@echo off
REM Start the dashboard, reachable from your home network on port 8501
cd /d "%~dp0"
call venv\Scripts\activate.bat
streamlit run src\dashboard.py --server.port=8501 --server.address=0.0.0.0
