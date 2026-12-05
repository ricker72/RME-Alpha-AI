@echo off
setlocal
cd /d "%~dp0"

:: Prefer the Python launcher, then any python on PATH (including an active venv).
set "PYTHON_CMD="

where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"

if not defined PYTHON_CMD (
    where python >nul 2>nul
    if not errorlevel 1 set "PYTHON_CMD=python"
)

:: Fall back to common per-user and system install locations.
if not defined PYTHON_CMD (
    for %%p in (
        "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
        "C:\Python314\python.exe"
        "C:\Python313\python.exe"
        "C:\Python312\python.exe"
        "C:\Python311\python.exe"
    ) do (
        if exist "%%~p" (
            set "PYTHON_CMD=%%~p"
            goto found_python
        )
    )
)

:found_python
if not defined PYTHON_CMD (
    echo ERROR: Python 3.11+ was not found.
    echo Install it from https://www.python.org/downloads/ and enable "Add python.exe to PATH".
    echo Or activate the project virtual environment first: .venv\Scripts\activate
    pause
    exit /b 1
)

echo Using Python: %PYTHON_CMD%
%PYTHON_CMD% main.py %*
if errorlevel 1 pause
