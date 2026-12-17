@echo off
rem Window to move the arm and calibrate the XO pick-up, squares, lift and gripper. Close the Arduino serial monitor first.
cd /d "%~dp0"
C:\mirror-venv\Scripts\python.exe xo_calibrate.py --port COM13 %*
pause
