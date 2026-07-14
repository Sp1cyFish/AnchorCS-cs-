@echo off
cd /d %~dp0
title AnchorCS

cls
echo.
echo ================================================
echo          AnchorCS - Prop Manager
echo ================================================
echo.

set "PYTHON_SCRIPT=app.py"
set "PORT=8080"

echo [1/4] Checking Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found. Install Python 3.8+ first.
    pause
    exit /b 1
)
echo OK: Python ready

echo.
echo [2/4] Checking dependencies...
python -c "import flask; import keyboard; import mss; import webview" >nul 2>&1
if %errorlevel% neq 0 (
    echo WARNING: Missing dependencies, installing...
    pip install flask keyboard mss pywebview
    if %errorlevel% neq 0 (
        echo ERROR: Failed to install dependencies.
        pause
        exit /b 1
    )
    echo OK: Dependencies installed
) else (
    echo OK: Dependencies ready
)

echo.
echo [3/4] Cleaning port %PORT%...
python -c "import subprocess;r=subprocess.run(['netstat','-ano'],capture_output=True,text=True);[subprocess.run(['taskkill','/F','/PID',l.split()[-1]],capture_output=True) or print(f'  Killed PID {l.split()[-1]}') for l in r.stdout.splitlines() if 'LISTENING' in l and ':%PORT% ' in l]" 2>nul
echo OK: Port %PORT% checked

echo.
echo [4/4] Starting Flask server...
echo.
echo ================================================
echo              Starting services...
echo ================================================
echo.

echo   Window will open automatically once server is ready...
echo.

python "%PYTHON_SCRIPT%"
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Python exited with code %errorlevel%
)

echo.
echo ================================================
echo              Stopping services...
echo ================================================
echo.
echo Press any key to exit...
pause >nul
