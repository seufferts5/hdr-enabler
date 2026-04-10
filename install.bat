@echo off
title HDR Enabler — Install
echo ============================================================
echo  HDR Enabler — Dependency Installer
echo ============================================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH.
    echo Download Python from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    echo.
    pause
    exit /b 1
)

echo Installing required packages...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo ERROR: pip install failed. See error above.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Installation complete!
echo  Run start.bat to launch HDR Enabler.
echo ============================================================
echo.
pause
