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
if not exist "%~dp0build\first\omnis.exe" goto legacy
echo [8] 고객별 주문 조회 - 무료 주문과 주문 없음 구분하기
"%OMNIS_RUNNER%" run "%~dp0examples\data\주문명단.omni" --lock "%~dp0examples\data\관계.lock" --library "%~dp0src\stdlib\relations\관계.ons"
if errorlevel 1 goto failed
echo 가람은 0원 주문이 있고 나래는 주문이 없습니다. 다온의 주문 두 건도 모두 남습니다.
echo.
echo [9] 고객별 결제 합계 - 승인 대기와 금액 없음 구분하기
"%OMNIS_RUNNER%" run "%~dp0examples\data\결제요약.omni" --lock "%~dp0examples\data\결제.lock" --library "%~dp0src\stdlib\relations\관계.ons" --library "%~dp0src\stdlib\aggregate\집계.ons"
if errorlevel 1 goto failed
echo 고객 30은 확인된 두 건의 합계가 4701원이고 승인 대기는 한 건입니다.
echo 고객 20은 주문이 없고 고객 40은 결제가 한 건이지만 금액은 없습니다.
echo.
echo [10] 금액이 같은 주문을 두 건씩 넘겨 보기
"%OMNIS_RUNNER%" run "%~dp0examples\data\주문쪽.omni" --lock "%~dp0examples\data\주문쪽.lock" --library "%~dp0src\stdlib\relations\관계-쪽조회.ons"
if errorlevel 1 goto failed
echo 금액이 같은 주문 31, 32, 33번이 두 쪽에 걸쳐 한 번씩 나옵니다.
echo.
echo 열 예제 실행을 마쳤습니다. examples 폴더에서 코드를 열어 볼 수 있습니다.
goto finished
:legacy
echo 일곱 예제 실행을 마쳤습니다. examples 폴더에서 코드를 열어 볼 수 있습니다.
:finished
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
