@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
) else (
    python main.py
)

if errorlevel 1 (
    echo.
    echo PyNote 退出时出现错误。请确认已安装 Python 3.10+ 和 PySide6：
    echo     python -m pip install -r requirements.txt
    pause
)
endlocal
