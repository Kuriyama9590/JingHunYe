@echo off
chcp 65001 >nul
title 惊魂夜数据站 - 本地后端
setlocal
set "JINGHUNYE_SOURCE=%~f1"
cd /d "%~dp0server"
if exist "..\.venv\Scripts\activate.bat" call "..\.venv\Scripts\activate.bat"

echo ============================================
echo   惊魂夜数据站 - 一键启动
echo ============================================

rem ---- 1) 依赖检查（标记文件不存在时装一次） ----
if not exist ".deps_ok" (
    echo [1/3] 首次运行：安装 Python 依赖...
    pip install -q -r requirements.txt && type nul > ".deps_ok" || (echo 依赖安装失败 & pause & exit /b 1)
) else (
    echo [1/3] 依赖已就绪
)

rem ---- 2) 校验并导入真实数据快照；失败时保留上一份库 ----
echo [2/3] 校验真实数据快照...
if defined JINGHUNYE_SOURCE (
    python import_snapshot.py --source "%JINGHUNYE_SOURCE%"
) else (
    python import_snapshot.py
)
if errorlevel 1 (
    echo 请提供通过校验的本地全员发布原始汇总文件。
    pause
    exit /b 1
)

rem ---- 3) 启动服务并打开接口文档 ----
echo [3/3] 启动 FastAPI（http://127.0.0.1:8000）
echo 按 Ctrl+C 停止服务
start "" http://127.0.0.1:8000/docs
python -m uvicorn main:app --host 127.0.0.1 --port 8000
pause
