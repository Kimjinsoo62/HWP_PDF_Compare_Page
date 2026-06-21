@echo off
chcp 65001 > nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo  HWP - PDF 비교 도구 : 의존성 설치
echo ============================================================
echo.

REM --- Python 실행기 탐색 (py 우선, 없으면 python) ---
set "PYLAUNCH="
where py >nul 2>nul && set "PYLAUNCH=py -3"
if not defined PYLAUNCH (
    where python >nul 2>nul && set "PYLAUNCH=python"
)
if not defined PYLAUNCH (
    echo [오류] Python을 찾을 수 없습니다.
    echo        https://www.python.org/downloads/ 에서 Python 3.10+ 설치 후
    echo        설치 시 "Add Python to PATH" 옵션을 체크하세요.
    echo.
    pause
    exit /b 1
)
echo [1/4] Python 확인...
%PYLAUNCH% --version

REM --- 가상환경 생성 (.venv) ---
if exist ".venv\Scripts\python.exe" (
    echo [2/4] 기존 가상환경(.venv) 사용
) else (
    echo [2/4] 가상환경(.venv) 생성 중...
    %PYLAUNCH% -m venv .venv
    if errorlevel 1 (
        echo [오류] 가상환경 생성 실패
        pause
        exit /b 1
    )
)

set "VENV_PY=.venv\Scripts\python.exe"

REM --- pip 업그레이드 ---
echo [3/4] pip 업그레이드 중...
"%VENV_PY%" -m pip install --upgrade pip

REM --- 의존성 설치 ---
echo [4/4] 의존성 설치 중... (시간이 걸릴 수 있습니다)
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [오류] 의존성 설치 실패. 위 메시지를 확인하세요.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  설치 완료!
echo    - GUI 실행      : run_gui.bat
echo    - 단일 비교     : compare.bat 문서.hwpx 문서.pdf
echo    - 폴더 일괄처리 : batch.bat 입력폴더
echo ============================================================
echo.
pause
endlocal
