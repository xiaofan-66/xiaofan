@echo off
setlocal
cd /d "%~dp0"

echo.
echo  Personal RAG - Personal Document Assistant
echo  ==========================================
echo.

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if %errorlevel% equ 0 goto :use_py_launcher

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if %errorlevel% equ 0 goto :use_python_command

echo [ERROR] Python 3.10 or newer is required.
echo Download Python from https://www.python.org/downloads/
pause
exit /b 1

:use_py_launcher
set "PYTHON_CMD=py -3"
goto :python_ready

:use_python_command
set "PYTHON_CMD=python"

:python_ready

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating local Python environment...
    %PYTHON_CMD% -m venv .venv
    if %errorlevel% neq 0 goto :failed
) else (
    echo [1/3] Local Python environment is ready.
)

echo [2/3] Checking project dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e .
if %errorlevel% neq 0 goto :failed

echo [3/3] Starting Personal RAG...
echo The browser will open automatically. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" launcher.py
exit /b %errorlevel%

:failed
echo.
echo [ERROR] Startup preparation failed. Review the messages above.
pause
exit /b 1
