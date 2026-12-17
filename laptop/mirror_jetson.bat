@echo off
rem MIRROR with the Jetson as its brain. Laptop mic + laptop speaker. Press V and speak.
rem The Jetson must be running:  cd ~/mirror-jetson && python3 voice.py --serve
rem Add --port COM13 to also move the real arm.
cd /d "%~dp0"
C:\mirror-venv\Scripts\python.exe mirror_laptop.py --brain http://192.168.1.13:8090 %*
pause
