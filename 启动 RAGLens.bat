@echo off
cd /d "%~dp0"
python -m raglens serve --open --port 8790
if errorlevel 1 pause
