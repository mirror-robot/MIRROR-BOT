@echo off
rem Play tic-tac-toe against the arm (it is X and goes first). Close the Arduino serial monitor first.
rem The ESP32 must run firmware\Follower_arm\arduino\xo_squares\xo_squares.ino
cd /d "%~dp0"
C:\mirror-venv\Scripts\python.exe xo_game.py --port COM13 %*
pause
