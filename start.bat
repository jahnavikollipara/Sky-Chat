@echo off
title Sky Studio Server
cd /d "%~dp0"
echo.
echo   Starting Sky Studio at http://127.0.0.1:8000 ...
echo   Press Ctrl+C to stop the server.
echo.
start "" "http://127.0.0.1:8000"
python app.py
pause
