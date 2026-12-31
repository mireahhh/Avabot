@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -m pip install pyinstaller || goto end
.venv\Scripts\python.exe -m PyInstaller --onefile --console --name Avabot --distpath . main.py
:end
pause
