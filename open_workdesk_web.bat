@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting zywoo-workdesk local web workbench...
python server\main.py --web-only
pause
