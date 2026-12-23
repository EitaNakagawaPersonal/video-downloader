@echo off
cd /d %~dp0
python -m venv .venv
.venv\Scripts\python -m pip install -U pip -r requirements.txt
echo Setup complete. Run run.bat to start.
pause
