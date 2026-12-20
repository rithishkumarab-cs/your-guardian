@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating local environment...
  py -3.12 -m venv .venv
  if errorlevel 1 (
    python -m venv .venv
    if errorlevel 1 goto failed
  )
)
".venv\Scripts\python.exe" -c "import cv2, numpy, scipy" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup failed. Read README.md for manual setup commands.
pause
exit /b 1
