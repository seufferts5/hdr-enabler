@echo off
rem Try pythonw first (no console window), fall back to python if not found.

where pythonw >nul 2>&1
if %errorlevel% equ 0 (
    start "" pythonw "%~dp0hdr_enabler.py"
    exit /b 0
)

where python >nul 2>&1
if %errorlevel% equ 0 (
    start "" python "%~dp0hdr_enabler.py"
    exit /b 0
)

echo ERROR: Python is not installed or not in PATH.
echo Please install Python from https://www.python.org/downloads/
echo Make sure to check "Add Python to PATH" during install.
pause
