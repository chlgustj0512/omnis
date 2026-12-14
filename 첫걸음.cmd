@echo off
chcp 65001 >nul
setlocal DisableDelayedExpansion
set "OMNIS_RUNNER=%~dp0build\first\omnis.exe"
if not exist "%OMNIS_RUNNER%" set "OMNIS_RUNNER=%~dp0build\omnis.exe"
if not exist "%OMNIS_RUNNER%" goto missing
echo 옴니스 첫걸음
echo.
echo [1] 한글과 영어를 섞어 더하기 - 기대 결과: 5
"%OMNIS_RUNNER%" run "%~dp0examples\01-혼용-더하기.omni"
if errorlevel 1 goto failed
echo.
echo [2] 소수와 분수를 정확하게 계산하기 - 기대 결과: 참
"%OMNIS_RUNNER%" run "%~dp0examples\02-정확한-계산.omni"
if errorlevel 1 goto failed
echo.
echo [3] 조건에 따라 계산하고 값을 바꾸기 - 기대 결과: 10
"%OMNIS_RUNNER%" run "%~dp0examples\03-함수와-분기.omni"
if errorlevel 1 goto failed
echo.
echo [4] 2의 100제곱을 정확히 계산하기
"%OMNIS_RUNNER%" run "%~dp0examples\04-큰-정수.omni"
if errorlevel 1 goto failed
echo.
echo [5] 번호가 등록되지 않은 연락처 조회
"%OMNIS_RUNNER%" run "%~dp0examples\values\연락처.omni"
if errorlevel 1 goto failed
echo.
echo [6] 점수 목록의 합계 구하기 - 기대 결과: 60
"%OMNIS_RUNNER%" run "%~dp0examples\collections\점수판.omni"
if errorlevel 1 goto failed
echo.
echo [7] 민지의 득점 전후 점수
"%OMNIS_RUNNER%" run "%~dp0examples\records\선수.omni" 득점전후
if errorlevel 1 goto failed
echo.
echo 일곱 예제 실행을 마쳤습니다. examples 폴더에서 코드를 열어 볼 수 있습니다.
echo 이 버전은 언어의 첫 실행 실험입니다. 전체 기능은 아직 구현 중입니다.
if /I not "%~1"=="--no-pause" pause
exit /b 0
:missing
echo 아직 옴니스 실행기가 없습니다.
echo 이 폴더의 BUILD.md 1번에서 실행기를 만든 뒤 다시 열어 주세요.
if /I not "%~1"=="--no-pause" pause
exit /b 2
:failed
echo.
echo 실행에 실패했습니다. 위 오류를 확인해 주세요.
if /I not "%~1"=="--no-pause" pause
exit /b 1
