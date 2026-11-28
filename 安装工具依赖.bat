@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements-toolchain.txt
if errorlevel 1 goto failed
echo.
echo 依赖安装完成。可双击“重出本期图片.bat”离线生成本期图片。
pause
exit /b 0
:failed
echo 安装失败，请确认已安装 Python 3.12 64位并能够联网。
pause
exit /b 1
