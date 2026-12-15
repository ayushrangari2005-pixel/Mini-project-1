@echo off
setlocal
cd /d "%~dp0"
set "VENV_PY=%~dp0.venv\Scripts\python.exe"
echo ==============================================
echo CONNECT - Checking the included Python environment
echo ==============================================

if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import flask" >nul 2>&1
    if not errorlevel 1 goto :ready
)

echo The copied environment is not usable on this computer. Rebuilding it locally...
if exist ".venv" rmdir /s /q ".venv"
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv --system-site-packages ".venv"
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python was not found on PATH.
        pause
        exit /b 1
    )
    python -m venv --system-site-packages ".venv"
)

if not exist "%VENV_PY%" (
    echo ERROR: Could not create the virtual environment.
    pause
    exit /b 1
)
"%VENV_PY%" -c "import flask" >nul 2>&1
if errorlevel 1 (
    echo Flask is missing. Installing the project requirements...
    "%VENV_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo ERROR: Dependency installation failed. Check your internet connection.
        pause
        exit /b 1
    )
)
:ready
echo Environment ready:
"%VENV_PY%" --version
endlocal
exit /b 0
