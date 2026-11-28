@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
python tools\verify_package.py
if errorlevel 1 (
  pause
  exit /b 1
)
pause
