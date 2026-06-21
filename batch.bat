@echo off
chcp 65001 > nul
setlocal enabledelayedexpansion
cd /d "%~dp0"
set "PYTHONUTF8=1"

if not exist ".venv\Scripts\python.exe" (
    echo [오류] 가상환경이 없습니다. 먼저 setup.bat 을 실행하세요.
    pause
    exit /b 1
)

REM --- 입력 폴더: 인자(드래그앤드롭) 또는 직접 입력 ---
set "INDIR=%~1"
if not defined INDIR (
    set /p "INDIR=입력 폴더 경로 입력 (같은 이름의 .hwpx/.pdf 쌍): "
)
if not exist "!INDIR!\" (
    echo [오류] 폴더를 찾을 수 없습니다: !INDIR!
    pause
    exit /b 1
)

set "OUTDIR=batch_output"
echo ============================================================
echo  폴더 일괄 처리
echo    입력 : !INDIR!
echo    출력 : !OUTDIR!
echo ============================================================
".venv\Scripts\python.exe" batch_cli.py --dir "!INDIR!" --out "!OUTDIR!"
if errorlevel 1 (
    echo [오류] 일괄 처리 실패.
    pause
    exit /b 1
)

echo.
echo 완료. 결과 목록을 엽니다...
if exist "!OUTDIR!\index.html" start "" "!OUTDIR!\index.html"
echo.
pause
endlocal
