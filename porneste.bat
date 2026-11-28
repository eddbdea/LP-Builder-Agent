@echo off
REM Porneste botul pe Windows. Opresti cu Ctrl+C.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python bot.py
pause
