@echo off
rem Double-click to type angles by hand. Close the Arduino serial monitor first.
cd /d "%~dp0"
C:\mirror-venv\Scripts\python.exe fold_tuner.py --port COM13
pause
