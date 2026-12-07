@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" start_local.py
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python start_local.py
    ) else (
        py -3 start_local.py
    )
)
if errorlevel 1 (
    echo See START-HERE.txt for setup. Python 3.12 is recommended.
    pause
    exit /b 1
)
exit /b 0
