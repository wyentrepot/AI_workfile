@echo off
setlocal
cd /d "%~dp0"
py -3 -m pip install --upgrade pyinstaller
set "PYTHONPATH=%CD%\src"
py -3 -m PyInstaller --noconfirm --clean --onefile --name mclt-log-analyzer --add-data "src\mclt_analyzer\web;mclt_analyzer\web" packaging\entrypoint.py
if errorlevel 1 exit /b 1
echo Windows executable: %CD%\dist\mclt-log-analyzer.exe
