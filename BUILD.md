# 옴니스를 소스에서 실행하기

이 저장소에는 옴니스 원문, 실행기, 표준 라이브러리, 예제, 검증 도구, 실험 보고서가 있다. 이 안내의 기준은 Windows x64에서 직접 빌드한 개발판이다.

## 1. 실행기 만들기

PowerShell 7.3 이상과 Zig 0.17.0을 사용한다. Zig는 옴니스의 초기 실행기를 만드는 데 필요한 도구다. 아래 명령은 프로젝트 루트에서 실행하며 Zig의 실제 위치를 `-ZigPath`로 지정한다. 이미 있는 출력 폴더를 덮어쓰지 않으므로 새 이름을 사용한다.

```powershell
.\build-trace.ps1 -ZigPath 'C:\zig\zig.exe' -Destination .\build\first
.\build\first\omnis.exe doctor --json
.\build\first\omnis.exe run .\examples\01-혼용-더하기.omni
.\build\first\omnis.exe run .\examples\02-정확한-계산.omni
```

[제작 절차](build-trace.ps1)는 실행기를 두 세대 만들고 결과를 대조한다. 두 예제의 기대 결과는 순서대로 `5`와 `참`이다. 이 경로에 빌드한 다음에는 프로젝트 루트의 `첫걸음.cmd`를 열면 일곱 예제를 연속 실행할 수 있다. 예전 `build\omnis.exe`만 있는 폴더도 지원한다. 편집 도구의 Python 코드는 실행기를 조립하는 데 쓰이지 않는다.

## 2. 편집 검증

옴니스의 함수 하나를 실행할 때는 다음처럼 공개 이름과 인자를 지정한다. 첫 열은 원본, 둘째 열부터는 후보이며 일치하는 첫 번째 후보의 번호가 나온다.

```powershell
.\build\first\omnis.exe build .\src\stdlib\aim\목표.omni .\build\first\목표.obc
.\build\first\omnis.exe run .\build\first\목표.obc 목표::일치 --arg '[1,0]' --arg '[[0,1,1],[0,0,1]]'
```

기대 결과는 `성공([1])`이다. [실습 설명](docs/implementation/AIM.md)과 [147차 비용표](output/aim-0.23/비용표.md)를 함께 볼 수 있다.

## 3. 조건으로 예시 찾기

식당에서 손님이 1명 이상인 테라스 일행에 정액 요금을 적용하는 예제다. 함수 이름과 비교 조건을 지정한 결과가 예시 번호를 직접 지정한 결과와 일치하는지 확인한다. 별도 모델, 과거 실험 폴더, Python 추가 패키지를 사용하지 않는다.

```powershell
.\build\first\omnis.exe build .\src\stdlib\filters\조건선택.omni .\build\first\조건선택.obc
.\build\first\omnis.exe run .\build\first\조건선택.obc 조건선택::위치 --arg '[-1,0,2,3,8]' --arg '"이상"' --arg 3
python -B -X utf8 .\tests\smoke_where.py .\build\first\omnis.exe
```

두 번째 명령은 `성공([4, 5])`를 반환한다. 영어 공개 이름 `조건선택::indicesWhere`와 비교 표기 `"ge"`, `">="`로도 같은 검사를 할 수 있다. 위치는 1부터 센다. 마지막 검사는 Python 3.11 이상에서 두 사본이 같고, 24개 관찰값이 맞으며, 원본이 유지됐는지 확인한다. [검사 코드](tests/smoke_where.py)는 패키지와 예시를 새로 만들고 임시 폴더 안에서만 편집한다.

조건 연결은 정수 하나를 입력받는 기능의 공개 예시에 적용한다. 문자열이나 판정 입력을 정수로 간주하지 않는다. 권한은 프로젝트가 지정하고, AI가 제안한 조건은 권한을 늘릴 수 없다.

## 4. 무엇이 보관되나

- 이력에는 실행에 필요한 코드, 빌드 스크립트, 테스트, 개발 문서, 선택한 실험 요약과 검증 지문을 남긴다. 옴니스 원문과 제작 코드의 바이트 단위 대조를 위해 Git의 자동 줄바꿈 변환을 사용하지 않는다.
- 기존 README는 누적 연구 기록이다. 과거 실행 파일, 대용량 배포 묶음, 모델 원시 대화, 개별 실험의 임시 사본, 개인 경로가 포함된 설계 원자료는 로컬에서 관리한다. 이 파일을 가리키는 누적 기록의 일부 링크와 이력 재생용 검증기는 새로 받은 저장소만으로 열거나 재실행할 수 없다.
- 개발할 때에는 원본을 유지하고 새 폴더에서 수정안을 검증한 뒤 변경한 파일을 검토해 커밋한다. 비공개 기본 브랜치의 이력을 강제로 덮어쓰지 않는다. 자동으로 작업 폴더 전체를 동기화하지 않는다.
