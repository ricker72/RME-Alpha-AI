@echo off
@echo off
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: No se encontro Python 3.11+ en PATH.
    pause
    exit /b 1
)

python main.py %*
