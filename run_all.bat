@echo off
setlocal
cd /d "%~dp0"
echo Installing Python requirements and running the reproduction pipeline...
python -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
python run_all.py
exit /b %ERRORLEVEL%