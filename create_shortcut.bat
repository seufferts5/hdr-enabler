@echo off
title HDR Enabler — Create Desktop Shortcut
echo Generating icon...
python "%~dp0hdr_enabler.py" --generate-icon

echo Creating shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0create_shortcut.ps1"

if %errorlevel% neq 0 (
    echo.
    echo ERROR: Could not create shortcut. See message above.
    pause
    exit /b 1
)

echo.
echo Done! "HDR Enabler" shortcut is now on your Desktop.
echo.
echo To pin it to the taskbar:
echo   1. Find "HDR Enabler" on your Desktop
echo   2. Right-click it
echo   3. Click "Pin to taskbar"
echo.
pause
