@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python run_v9.py
python make_figures_v9.py
pause
