@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || python -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
.venv\Scripts\python.exe -m playwright install chromium || goto fail
echo Ready. Launch start.bat
pause
exit /b
:fail
echo Installation failed. Check Python 3.12 and internet connection.
pause
exit /b 1
