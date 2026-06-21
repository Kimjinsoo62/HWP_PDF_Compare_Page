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

set "HWPX="
set "PDF="

REM --- 인자(또는 드래그앤드롭)에서 확장자로 파일 구분 ---
for %%F in (%*) do (
    set "EXT=%%~xF"
    if /I "!EXT!"==".hwpx" set "HWPX=%%~fF"
    if /I "!EXT!"==".hwp"  set "HWPX=%%~fF"
    if /I "!EXT!"==".pdf"  set "PDF=%%~fF"
)

REM --- 인자가 없으면 직접 입력 ---
if not defined HWPX (
    set /p "HWPX=HWPX 파일 경로 입력: "
)
if not defined PDF (
    set /p "PDF=PDF 파일 경로 입력: "
)

if not exist "!HWPX!" (
    echo [오류] HWPX 파일을 찾을 수 없습니다: !HWPX!
    pause
    exit /b 1
)
if not exist "!PDF!" (
    echo [오류] PDF 파일을 찾을 수 없습니다: !PDF!
    pause
    exit /b 1
)

REM --- 출력 폴더: 파일명 기준 ---
set "OUTDIR=result_output\%~n2"
if "%~n2"=="" set "OUTDIR=result_output\compare"

echo ============================================================
echo  비교 실행
echo    HWPX : !HWPX!
echo    PDF  : !PDF!
echo    출력 : !OUTDIR!
echo ============================================================
".venv\Scripts\python.exe" run_all.py --hwpx "!HWPX!" --pdf "!PDF!" --out "!OUTDIR!"
if errorlevel 1 (
    echo [오류] 비교 실패.
    pause
    exit /b 1
)

echo.
echo 완료. 리포트를 엽니다...
if exist "!OUTDIR!\report.html" start "" "!OUTDIR!\report.html"
echo (주석 PDF: !OUTDIR!\annotated.pdf)
echo.
pause
endlocal
