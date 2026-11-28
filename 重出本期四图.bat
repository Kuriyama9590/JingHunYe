@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
python tools\reproduce_publication.py
if errorlevel 1 (
  echo 生成失败，请检查数据校验和依赖安装结果。
  pause
  exit /b 1
)
echo.
echo 已按原采集日期重出本期图片，保存在 outputs\reproduced；原图和来源指针保留。
pause
