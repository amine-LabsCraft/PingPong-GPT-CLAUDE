@echo off
rem Double-clic : lance l'assistant ping-pong Claude <-> ChatGPT.
rem Tu peux aussi passer des options : lancer.bat --lead gpt "ma tache"
chcp 65001 >nul
cd /d "%~dp0"
python pingpong.py %*
echo.
pause
