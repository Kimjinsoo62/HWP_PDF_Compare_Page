@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

if not exist ".venv\Scripts\python.exe" (
    echo [오류] 가상환경이 없습니다. 먼저 setup.bat 을 실행하세요.
    pause
    exit /b 1
)

echo 캐시 정리 중...
".venv\Scripts\python.exe" -c "from gui.hwp_cache import clear_runtime_caches; clear_runtime_caches()"

echo GUI 실행 중...
".venv\Scripts\python.exe" gui_app.py
if errorlevel 1 (
    echo.
    echo [오류] 실행 실패. 위 메시지를 확인하세요.
    pause
)
endlocal
