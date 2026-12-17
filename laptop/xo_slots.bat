@echo off
rem Teach the 9 tic-tac-toe squares by typing angles. Close the Arduino serial monitor first.
cd /d "%~dp0"
C:\mirror-venv\Scripts\python.exe xo_slots.py --port COM13 %*
pause
