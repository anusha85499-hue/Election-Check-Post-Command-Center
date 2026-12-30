@echo off
title Election Check Post Command Centre
cd /d "%~dp0"
echo.
echo  Election Check Post Command Centre - Shivamogga District Police
echo  ---------------------------------------------------------------
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install it from python.org and tick
  echo  "Add python.exe to PATH", then run this file again.
  pause
  exit /b 1
)
if not exist venv (
  echo  Creating the virtual environment...
  python -m venv venv
)
call venv\Scripts\activate
echo  Installing dependencies...
pip install -q -r requirements.txt
echo.
echo  Starting the server. The system starts empty; the database is created
echo  on the first run with the four login accounts and no sample data.
echo  Your browser will open in a moment.
echo  Keep this window open. Press Ctrl+C here to stop the server.
start "" http://127.0.0.1:5000
python app.py
pause
