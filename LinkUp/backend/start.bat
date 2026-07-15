@echo off
REM LinkUp backend ko Windows par start karne ke liye is file par double-click karein
cd /d "%~dp0"
pip install -r requirements.txt
python run.py
pause
