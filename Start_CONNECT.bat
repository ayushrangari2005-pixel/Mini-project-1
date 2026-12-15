@echo off
setlocal
cd /d "%~dp0"
call "%~dp0SETUP_CONNECT.bat"
if errorlevel 1 exit /b 1
set "VENV_PY=%~dp0.venv\Scripts\python.exe"
echo.
echo CONNECT is starting. Keep this window open.
echo Citizen portal: http://127.0.0.1:5000/
echo Admin portal:   http://127.0.0.1:5000/admin/login
echo Press Ctrl+C to stop the server.
echo.
"%VENV_PY%" app.py
endlocal
