@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
python collector\build_daily_posters.py
if errorlevel 1 (
  echo.
  echo 请先完成当天的数据采集。旧批次不会改成今天的日期。
) else (
  echo.
  echo 本期图片和配文已保存到 outputs\daily_images 对应日期与批次目录。
)
pause
