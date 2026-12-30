# 옴니스를 소스에서 실행하기

이 저장소에는 옴니스 원문, 실행기, 표준 라이브러리, 예제, 검증 도구, 실험 보고서가 있다. 이 안내의 기준은 Windows x64에서 직접 빌드한 개발판이다.

## 1. 실행기 만들기

PowerShell 7.3 이상과 Zig 0.17.0을 사용한다. Zig는 각 세대의 C 원문을 기계어로 만드는 데 쓴다. 아래 명령은 프로젝트 루트에서 실행하며 Zig의 실제 위치를 `-ZigPath`로 지정한다. 이미 있는 출력 폴더를 덮어쓰지 않으므로 새 이름을 사용한다.

```powershell
.\build-sources.ps1 -ZigPath 'C:\zig\zig.exe' -Destination .\build\first -WithSourceTools
.\build\first\omnis.exe doctor --json
.\build\first\omnis.exe run .\examples\01-혼용-더하기.omni
.\build\first\omnis.exe run .\examples\02-정확한-계산.omni
```

**오류가 난 줄 보기**　[원문줄.ps1](원문줄.ps1)은 실행 오류 아래에 해당 줄을 붙인다. 첫 예제는 의도적으로 0으로 나누므로 `E_ZERO_DIVIDE`와 `3 | 1-2 반환 값:(1 / 0)`을 표시하고 종료 코드 2를 돌려준다. 두 번째 명령은 프로그램을 실행하지 않고 2~3행을 읽는다. 여러 파일을 함께 실행할 때는 [추가 원문과 인자](docs/implementation/LINKED-SOURCES.md#10-3-4-56-5--여러-원문-바로-실행)를 지정할 수 있다.

```powershell
.\원문줄.ps1 .\examples\05-오류-위치.omni -실행
.\원문줄.ps1 .\examples\05-오류-위치.omni -첫줄 2 -줄수 2
```

**줄 번호를 모를 때**　[문구 찾기](src/stream/문구찾기.omni)는 대상 원문을 실행하지 않고 파일 경로와 줄 번호를 보여 준다. 검색어의 대소문자와 한글 자모 표기를 그대로 구분한다. 한 줄에 여러 번 나와도 한 번만 표시한다. 원문까지 보려면 `-내용`(`-ShowLine`)을 붙인다. 일치가 없으면 출력이 없고, 어느 파일에서든 읽기가 실패하면 결과 전체를 보류하고 오류를 표시한다.

```powershell
.\원문줄.ps1 .\src\stream\원문줄.omni -찾기 '파일.조각길이' -추가원문 .\src\bootstrap\파일지문.omni
.\원문줄.ps1 .\견적표.omapp -찾기 '교체'
.\원문줄.ps1 .\정산표.omapp -찾기 '글자.수에서' -내용
.\원문줄.ps1 .\견적표.omapp -실행 -함수 견적완료 -인자 7000
```

[줄 발췌](docs/implementation/STREAM-BYTES.md#10-3-4-64-11--진단에-나온-줄-보기)와 검색에는 여러 원문과 `글자.수에서`를 지원하는 실행기가 필요하다. 다른 폴더에 제작했다면 명령 끝에 `-실행기 .\build\새폴더\omnis.exe`처럼 경로를 지정한다.

앱 목록을 쓰면 `-추가원문` 없이 목록 순서대로 검색한다. 위 견적표 검색은 `표쓰기.omni`의 교체 위치를, 정산표 검색은 `경로:줄번호 | 원문` 형식으로 세 줄을 표시한다. 검색은 작성 중인 원문도 읽으며 잠금·패키지 파일은 열지 않는다. `-실행`은 기존 `run --inputs`를 통해 의존성까지 검사한다. 예제 결과는 `성공("7000")`이다. `-첫줄`로 발췌할 때는 검색에서 찾은 개별 원문을 지정한다.

`-WithSourceTools`는 선택 사항이다. 실행기 제작이 끝나면 발췌와 검색을 `lines.obc` 하나로 만들고 `rebuild.json`에 판본을 기록한다. [원문 도구](src/stream/line-program.ps1)는 실행기·도구 원문·제작본의 내용 지문이 맞을 때만 재사용한다. 준비본이 없거나 달라졌으면 요청한 기능만 임시로 제작한다. 신뢰하는 설치 폴더를 지정해야 한다. 지문 대조로는 기록과 제작본을 함께 바꾼 경우까지 인증할 수 없다.

**작성 중인 문장 읽기**　줄 맨 앞의 구조번호를 알면 [문장 조회](docs/implementation/SOURCE-LEXER.md)로 해당 문장과 이름을 볼 수 있다. 여러 줄에 걸친 문장도 한 번에 읽는다. 대상 프로그램은 실행하지 않는다.

```powershell
.\build\first\omnis.exe read-source .\examples\files\이름과글자.omni 2 2-1 --declaration
.\build\first\omnis.exe read-source .\src\stream\문구찾기.omni 503 506-1 --tokens
```

둘째 예제처럼 다른 파일에 있는 자료형을 아직 연결하지 않아도 된다. 자료형이나 고정 ID를 확인할 때는 전체 검사를 거치는 기존 `locate`를 사용한다.

**기존 제작 폴더를 재사용할 때**　`글자.구분전까지`가 빠진 옛 연산표를 담은 초기 제작본은 `-Prepared`로 넘기면 `E_BOOTSTRAP_ID`로 거절된다. 새 폴더에 `-Prepared` 없이 만들거나 아래의 `-FromCompiler`에 승인된 이전 실행 파일 하나를 지정한다. 두 세대 모두 [한 바이트 읽기](src/assembly/읽기검사.omni)를 컴파일해 실행한다. 이전 두 입력 읽기를 쓰는 사용자 프로그램은 그대로 둘 수 있다.

기본 빌드의 `rebuild.json`에 [컴파일러 입력과 사용처](docs/implementation/PORTABLE-POSITION.md#10-3-4-42-1)를 기록한다. `current`는 최종 컴파일에 필요한 프로젝트 원문, `staged`는 각 단계에서 준비한 내장 부품과 헤더, `dependencies`는 각 컴파일 단위가 사용한 경로다. 두 세대의 목록과 지문이 다르면 최종 실행기를 내지 않는다.

[제작 절차](build-sources.ps1)는 실행기를 두 세대 만들고 결과를 대조한다. 두 예제의 기대 결과는 순서대로 `5`와 `참`이다. 이 경로에 빌드한 다음에는 프로젝트 루트의 `첫걸음.cmd`를 열면 열 예제를 연속 실행할 수 있다. 예전 `build\omnis.exe`만 있는 폴더에서는 기존 일곱 예제를 실행한다. 편집 도구의 Python 코드는 실행기를 조립하는 데 쓰이지 않는다.

기본 빌드는 초기 입력 13개로 현행 원문을 읽을 임시 실행기(`bridge`)를 만든다. 이 실행기와 그 다음 세대가 각각 [조립 계획](src/bootstrap/lower/원문조립.omni)과 [부품별 제작 목록](src/assembly/기기표.omni)으로 모든 내장 부품을 다시 만든다. 두 세대 모두 초기 폴더에서 직접 복사하는 파일은 없다.

[제작 스크립트](src/assembly/source-rules.ps1)는 [기기표](src/기기표.omapp)를 먼저 만들고 지문을 확인한 뒤 `제작목록`이 지정한 순서로 11개 프로그램을 만든다. 이 중 `모으기.obc`와 `scope.obc`는 C23 `#embed`로 원본 바이트를 직접 포함한다. 두 파일은 `rebuild.json`의 `staged`에서 확인할 수 있다. 기기표의 두 차례 실행에는 모두 `run-many --expect`로 같은 프로그램 지문을 지정한다. 첫 실행에서 제작 목록과 읽을 파일명을 받고, 둘째 실행의 `제작표`가 [구성 목록](src/assembly/현재구성.omni)에 진단 부품을 더한 9개의 파일명·길이·지문을 대조한다. 이 중 주소 부품의 지문을 재사용하고 회로·명령 부품의 지문을 더해 구성표·주소표·회로표·명령표를 한 묶음으로 돌려준다.

현재 제작 규칙의 원문과 앱 목록은 각 프로그램을 만들 때, Zig가 찾은 프로젝트 파일과 조립 부품은 해당 세대를 컴파일할 때 지문을 계산한 파일을 계속 열어 둔다. 이 동안 Windows에서 해당 파일의 저장이나 교체가 일시적으로 거절될 수 있다. 같은 제작 목록에서 앞서 쓴 파일의 내용이 달라지면 `E_RULE_INPUT`으로 중단한다. 의존성을 조사한 뒤 각 파일을 열기 전까지 바뀐 경로나 새로 생긴 파일까지 고정하지는 않는다.

[초기 제작](src/rom/manifest.ps1)과 현행 기기표는 [같은 원문](src/assembly/제작표.omni)으로 네 표를 만든다. 초기 실행기는 [초기 목록](src/rom/구성검사.omni)을 `components.obc`로 만들고, 회로·명령·한도 목록과 함께 `headers.obc`에 값으로 전달한다. 두 프로그램은 임시 실행기에 복사하지 않는다. 현행 기기표는 초기 목록을 읽지 않는다. [승인 지문](src/assembly/approved-tables.psd1)은 제작 프로그램과 출력에 대해 각각 검토한다. 빌드가 이 기준을 바꾸지 않는다.

두 경로의 내장 `doctor.obc`는 [상태판정](src/assembly/상태판정.omni)만 담는다. 예전의 `doctor.obc 구성목록` 호출은 초기판에서 `components.obc 구성목록`, 현행판에서 `tables.obc 구성입력`으로 옮긴다. 현행 출력에는 진단 부품 자체가 아홉 번째로 들어간다. 기존 8개 부품의 `구성목록`과 `상태판정`을 함께 쓸 때는 [기존 앱 목록](src/assembly.omapp)을 빌드한다. `omnis doctor --json`의 사용법은 같다.

[PowerShell](src/assembly/headers.ps1)은 단계별로 승인된 출력 네 개의 이름·순서·내용 지문과 기존 파일 유무를 모두 확인한 뒤 정해진 경로에만 새 파일을 만들고 각각 다시 읽어 지문을 확인한다. 표의 입력이나 결과가 잘못되면 헤더를 하나도 쓰지 않는다. 기록 도중 장치 고장에 대한 일괄 복구는 보장하지 않는다. `rebuild.json`에서 임시 단계의 입력은 `bridge.imports`, 최종 단계의 입력은 `imports`와 `renew`로 구분한다.

**이미 만든 컴파일러 한 개로 이어 만들기**　[승인 목록](src/assembly/approved-compilers.sha256)에 있는 실행 파일을 지정하면 초기 제작기와 임시 단계를 건너뛴다. 현재 원문과 제작 스크립트, PowerShell과 Zig는 필요하다. 첫 명령으로 제작하고, 두 번째 명령은 Python으로 입력과 출처까지 확인할 때만 실행한다.

```powershell
.\build-sources.ps1 -FromCompiler .\build\first\omnis.exe -Destination .\build\next -ZigPath 'C:\zig\zig.exe'
python -B -X utf8 tests/check_build_inputs.py build/next --from-compiler build/first/omnis.exe --zig 'C:\zig\zig.exe'
```

이 경로의 `host`는 시작 실행 파일의 지문이며 `bootstrap`과 `bridge`는 없다. `-Prepared`나 `-BootstrapRules`와 함께 쓸 수 없다. `E_BOOTSTRAP_ID`가 나오면 시작 파일을 지정하지 말고 기본 빌드로 다시 만든다.

기존 부품으로 제작하려면 새 출력 경로에 `build-sources.ps1 -BootstrapRules`를 쓴다. 부품 원문을 시험할 때는 `omnis rebuild src/bootstrap 새폴더 --sources` 후 `omnis build 원본 새파일 --using 새폴더`로 사본을 사용한다. `--sources`를 생략하면 합친 원문을 포함한 기존 조립 형식을 유지한다.

[컴파일러 내부 명령표](docs/implementation/INSTRUCTION-TABLE.md)는 씨앗과 최종판에서 공유한다. 검사기가 반환한 명령의 이름이나 기록 항목이 다르면 해당 명령을 사용하지 않은 프로그램도 `E_INSTRUCTION`으로 빌드를 거절한다. 먼저 안내된 명령표와 [옴니스 기록 순서](src/bootstrap/lower/명령배치.omni)를 대조한다. 저장 번호 0~46을 유지하고 47번에 `text.take_until`을 추가했다. 새 명령을 사용한 실행 파일에는 이 명령을 지원하는 실행기가 필요하다. 직전 승인판은 같은 표의 앞 47행을 읽어 새 컴파일러를 만들 수 있다. 새 컴파일러에서 `--checker`를 따로 지정할 때는 `명령배치::전체기록순서`가 있는 현행판을 쓴다. 직전판의 명령표를 주면 `E_NAME`으로 거절한다.

현재 실행기의 [명령 진입점](src/compiler/compiler.c), [공통 문법 처리](src/compiler/gates_front.inc), [실행](src/compiler/core_execute.inc), [기기 변환](src/compiler/rv64.inc)은 직접 관리하는 소스다. 기본 빌드의 임시 단계에는 [초기 제작기](build-pages.ps1)의 두 세대에서 검증된 입력만 넘겨받는다. [목록과 기기 명령 생성](docs/implementation/DIRECT-INPUTS.md)에 이어 [검색·검산과 내부 생성기](docs/implementation/PORTABLE-INPUTS.md), [주소 계산](docs/implementation/ADDRESS-INPUTS.md), [보드 결과와 글자](docs/implementation/BOARD-INPUTS.md), [낱말과 패키지 가져오기](docs/implementation/LINK-INPUTS.md), [회로와 연결](docs/implementation/CIRCUIT-INPUTS.md)도 원문을 직접 사용한다. [초기 RISC-V 변환](docs/implementation/RV-INPUTS.md)과 파일 출력도 원문을 직접 쓴다. [씨앗과 목록](docs/implementation/SEED-INPUTS.md)까지 원문에서 직접 읽는다. 다섯 제작 명령은 [원문 선택 절차](src/assembly/inputs.ps1)를 공유한다. 그중 pages·dense·rom 세 명령은 [내장 구성 검사](src/rom/manifest.ps1)도 공유한다. 초기 제작 폴더의 각 세대에 있는 `host-plan.json`은 선택한 원문을 기록한다. [줄 이동 검사](docs/implementation/SEED-INPUTS-CHECK.json)는 선택한 8개 입력의 줄 위치를 바꿔 컴파일러에 전달되는 내용을 대조한다. [컴파일입력.omni](src/assembly/컴파일입력.omni)가 현재 실행기의 C 파일과 헤더 검색 순서를 정하고 Zig가 기록한 파일 이름을 읽는다. PowerShell은 도구 실행, 경로 범위와 파일 지문 확인을 맡는다. 출력 폴더의 `rebuild.json`에서 넘겨받은 파일을, `inputPlan`에서 이 원문과 단계별 `input-reader.obc`의 지문을 확인한다. 1-1의 검사까지 실행하면 `compiler-includes.json`에서 컴파일러가 각 파일 안에서 불러온 원문을 순서와 깊이에 따라 확인할 수 있다. 같은 폴더의 `compiler-inputs.json`은 각 프로젝트 입력의 내용 지문과 사용처를 담는다. 초기 제작본, 현재 원문과 새로 조립한 파일을 구분하고 내장한 실행용 자료까지 대조한다. [제작 단계와 과거 캐시 호환 검사](docs/implementation/FOUNDATION-CHECK.md)

[문장 수 한도를 분리한 판본](docs/implementation/DOCUMENT-SCALE.md)과 [함수 보관을 분리한 판본](docs/implementation/FUNCTION-SCALE.md)에서 원문과 실행 정보를 검사하는 규칙이 달라졌다. 함수 수가 4,096개를 넘는 실행 파일에는 새 실행기가 필요하다. [입력 9~16개의 기기 전달](docs/implementation/CALL-INPUTS.md)에 쓰는 주소 계산 규칙도 바뀌었다. [비교와 실패 전파의 자료형 추론](docs/implementation/PEER-TYPES.md)부터 이전 검사 규칙이 들어 있는 초기 제작본을 다시 쓸 수 없다. [자료형의 출처 표시](docs/implementation/TYPE-ORIGINS.md) 때는 전달 입력과 생성 규칙이 같아 두 제작본을 허용했다. [지역 이름과 실행 공간](docs/implementation/LOCAL-SCALE.md)을 분리하면서 검사 규칙이 바뀌어 [승인 목록](src/assembly/approved-bases.sha256)을 갱신했다. 한 함수의 지역 선언 표가 256칸을 넘는 실행 파일에는 새 실행기가 필요하다. [미처리 결과를 선언별로 추적하는 판본](docs/implementation/RESULT-OWNERS.md)은 전달 입력과 생성 규칙이 일치해 직전판의 초기 제작본도 허용한다. 초기 제작의 두 세대에서 각 파일의 지문을 재검사한다. 예전 제작본을 `-Prepared`로 넘겨 `E_BOOTSTRAP_ID`가 뜨면, 위 예제처럼 새 폴더에 `-Prepared` 없이 만든다. 기존 옴니스 소스와 패키지의 고정 ID를 바꿀 필요는 없다.

[실행 한도](docs/implementation/EXECUTION-BUDGET.md)를 계산할 때 새 실행기는 원문과 패키지를 읽느라 쓴 단계를 미리 빼지 않는다. 기존 바이트코드의 양수 차감값은 유지한다. 같은 소스를 다시 빌드하더라도 바이트코드와 기기 파일의 지문이 달라질 수 있다.

기본 실행기로 잠금 파일과 패키지를 함께 빌드하면 [한 번 검사한 함수 본문을 연결할 때 다시 쓴다](docs/implementation/LINKED-UNITS.md). `build`에서 일반 `.obc`를 만들 때 `--stats`의 `bodyChecks`와 `reusedBodies`로 실제 검사 횟수와 재사용 횟수를 구분한다. `build`와 `check-target`에 `--lock`, `--library`와 함께 `--recheck-libraries`를 주면 본문을 전부 다시 검사한다. 출력 파일을 비교할 때는 서로 다른 새 이름을 지정한다.

[여러 원문으로 만든 앱](docs/implementation/LINKED-SOURCES.md)은 `build 첫원문 새파일.obc --source 추가원문`처럼 파일마다 `--source`를 붙인다. `--lock`과 `--library`로 외부 패키지를 함께 지정할 수 있다. 파일 이름은 앱 안에서 서로 달라야 한다. 여러 원문으로 새로 만든 실행 파일은 이 기능을 지원하는 실행기가 필요하다. 기기·회로 대상과의 조합은 거절한다.

한 번 실행하려면 `run 첫원문.omni 함수 --source 추가원문`을 쓴다. `go`와 `trace-tasks`도 같은 원문 목록을 받는다. 실행할 때마다 다시 제작하므로 반복 실행에는 저장한 `.obc`를 권한다.

같은 파일을 계속 쓸 때는 [고객표.omapp](고객표.omapp)처럼 한 번 적어 둔다. `build`, `check-target`, `run`, `go`, `trace-tasks`의 첫 원문 자리에 `--inputs 목록파일`을 쓴다. 예를 들어 `.\build\first\omnis.exe run --inputs 고객표.omapp 오늘표`로 예제 자료를 출력한다. [경로와 판본 규칙](docs/implementation/LINKED-SOURCES.md#10-3-4-56-6--앱-입력-목록)

[검토한 여러 파일로 제작](docs/implementation/SOURCE-KEYS.md)하려면 `review-upgrade`의 앱별 `candidateInputKey` 또는 `check-target --json`의 `inputKey`를 보관한다. `build`나 원문 직접 실행에 같은 순서로 원문을 지정하고 `--expect-inputs` 뒤에 보관한 키를 준다. 단일 원문 키와 여러 원문 키는 구별한다.

함수 위치를 모르면 [여러 원문에서 계산 찾기](docs/implementation/APP-EXPLORE.md)의 `refactor.ps1 첫원문 explore --request '찾을 내용'` 뒤에 제작할 때의 `--source`와 잠금·패키지를 준다. 후보를 선택한 뒤 `--seen`으로 조회 판본을 확인할 수 있다.

제작에 쓴 [선별고객.omapp](선별고객.omapp)이 있으면 원문과 패키지를 다시 나열할 필요가 없다. 다음은 프로그램을 실행하지 않고 `검색::모두맞음`을 부르는 네 곳을 찾는다.

```powershell
$exe = '.\build\first\omnis.exe'
$found = .\refactor.ps1 선별고객.omapp explore --request '검색::모두맞음을 부르는 곳' --exe $exe --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$found.seen) { throw '조회 실패' }
.\refactor.ps1 선별고객.omapp explore 검색::모두맞음 --callers --seen $found.seen --exe $exe
```

`.omapp`은 `explore`와 앱 원문의 `extract`, `reorder`, `signature`를 지원한다. `sourcePath`는 목록 폴더 기준 경로다. 같은 이름을 구별할 때는 `--app-file 결제요약.omni`처럼 파일 이름만 쓴다. `--seen`은 목록·원문·연결한 패키지와 잠금·도구를 다시 확인한다. 전체 조회에서 한 파일로 좁힐 수 있으며 역방향은 거절한다. 제작 시 `--expect-inputs`에는 `inputKey`가 제공될 때 그 키를 쓴다.

다음은 같은 목록에서 총액 계산을 분리하는 예다. 미리보기에서 `examples/data/고객표.omni` 한 파일, 108원과 고객 불일치 실패를 확인한 뒤 마지막 줄로 새 폴더에 저장한다. 이미 있는 폴더는 거절한다.

```powershell
$exe = '.\build\first\omnis.exe'
$pick = .\refactor.ps1 선별고객.omapp explore 고객합산 --choices --exe $exe --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$pick.seen) { throw '조회 실패' }
$a = '내역(고객:9,합계:있음(125),결제모름수:1,주문수:2,결제수:1,금액수:1)'
$b = '내역(고객:9,합계:있음(-17),결제모름수:0,주문수:1,결제수:1,금액수:1)'
$editArgs = @('선별고객.omapp','extract','고객합산','총액','합산액','--seen',$pick.seen,'--exe',$exe,
              '--case','고객합산',$a,$b,'--case','고객합산',$a,$b.Replace('고객:9','고객:8'))
$trial = .\refactor.ps1 @editArgs --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$trial.basis) { throw '미리보기 실패' }
$trial.changed
$trial.results.value
.\refactor.ps1 @editArgs --expect $trial.basis --out .\build\고객분리
```

목록 파일과 그 안에 명시한 제작 입력만 상대 경로를 유지해 복사한다. 위와 같이 앱 원문만 편집하면 패키지와 잠금은 그대로 둔다. `--then extract …`로 이어서 분리할 수 있다. `--seen`은 조회한 판본, `--expect`는 미리 본 변경 요청과 실행 예시까지 확인한다. 파일을 읽는 작업 예시는 `--task-file`로 따로 허용해야 하며 `review-readers --inputs 목록.omapp`도 같은 모듈 소속으로 검사한다.

**연결 패키지 안에서 계산 분리**　다음은 주문의 승인과 대기 결과를 유지하며 `집계::요약`의 반환식을 내부 함수로 옮긴다. 사본의 `src/stdlib/aggregate/집계.ons`와 `examples/data/결제.lock` 두 곳만 바뀐다.

```powershell
$p = .\refactor.ps1 선별고객.omapp explore 집계::요약 --choices --exe $exe --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$p.seen) { throw '조회 실패' }
$edit = @('선별고객.omapp','extract','집계::요약','@return','주문집계핵심','--edit-library','집계',
          '--seen',$p.seen,'--exe',$exe,'--case','주문읽기','["9","승인","125"]','--case','주문읽기','["9","대기","125"]')
$trial = .\refactor.ps1 @edit --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$trial.basis) { throw '미리보기 실패' }
$trial.changed
$trial.results.value
.\refactor.ps1 @edit --expect $trial.basis --out .\build\집계분리
```

분리할 패키지 별명마다 `--edit-library 별명`을 지정한다. 같은 패키지의 다른 모듈도 판본을 공유하지만 편집할 별명은 따로 지정한다. `--app-file`과 함께 쓸 수 없다. 검사 범위는 목록의 앱 한 개다. 다른 앱의 잠금과 패키지를 만들 때 쓴 별도 원문은 갱신하지 않는다. 새 함수의 고정 ID는 저장할 때 발급하므로 이후 제작에는 저장된 사본의 `inputKey`를 쓴다.

[여러 원문을 유지한 앱 내부 함수 분리](docs/implementation/APP-EXTRACT.md)는 `refactor.ps1 첫원문 extract 함수 반환 새함수` 뒤에 제작과 같은 순서로 `--source`를 반복한다. `--app-file`로 한 파일만 선택할 수 있다. `check-target … --json --edit-view`는 파일별 참조와 자료형을 보여 준다.

[여러 파일에서 함수 입력 변경](docs/implementation/APP-INPUTS.md)은 `.omapp` 또는 기존 `--source` 목록을 쓴다. `entry-contract --inputs 선별고객.omapp 검색::모두맞음 --json`에서 기존 입력 순서를 보호해야 하는지 확인한다. 보호하는 함수에는 `signature`로 새 함수를 만들어 앱 호출을 옮기고, 보호할 필요가 없으면 `reorder`로 직접 바꿀 수 있다.

[여러 파일의 작업과 읽기 권한](docs/implementation/APP-TASKS.md)은 같은 앱에서 `--task-case`로 작업에 넘기는 입력과 권한을 대조한다. 파일을 읽는 예시는 `--task-file`로 입력을 지정한다.

[여러 원문의 읽기표 수명 검사](docs/implementation/APP-READERS.md)는 `review-readers`에 제작할 때와 같은 `--source`와 판본을 지정한다. 실제로 파일을 열기 전에 만료된 표를 어디서 발급하고 사용했는지 확인할 수 있다. [분석이 멈춘 위치](docs/implementation/READER-LIMITS.md)는 `limits`에서 확인한다.

[가공한 바이트를 새 파일로 저장하기](docs/implementation/STREAM-BYTES.md)에서 좌우 음향 교환과 지형 높이 내보내기를 실행할 수 있다. `check-driver`로 저장 전에 출력 자료형을 확인한다.

[읽기표 수명 검사](docs/implementation/READER-LIFETIME.md)에서 `review-readers`와 `review-readers-linked`는 실행 전에 인계한 표의 옛 복사본과 [작업 구역 종료 뒤 사용한 표](docs/implementation/READER-SCOPES.md)를 찾는다. [인계 뒤 중단된 작업](docs/implementation/READER-STOPS.md)은 본문이 돌려준 실패와 구별한다. `conditional`은 원인을 확인할 후보이고, `transfers[].taskStart`는 인계를 시도한 일반 작업을 시작한 문장이다. `unexpandedCalls`는 펼치지 못한 호출 수, `unexpandedLoops`는 [반복 상태를 요약한 횟수](docs/implementation/READER-CARRY.md)다. `iterations`는 사용을 확인한 반복과 회차를 바깥쪽부터 보여 준다. [함수에 전달한 반복 횟수나 목록 위치](docs/implementation/READER-ARGUMENTS.md)와 [같은 조건에서 정한 읽기표와 숫자의 조합](docs/implementation/READER-CHOICES.md)을 추적한다. [같은 조건값을 다시 사용](docs/implementation/READER-DECISIONS.md)하면 표의 선택과 위치를 연결하고, 중간에 다른 값을 넣은 경우를 구별한다. 경고가 없어도 요약한 반복에서 표가 만료될 수 있다. `trace-files`는 실제로 `.obc` 파일을 실행한다. `--effects`를 추가하면 열기·인계·닫기와 읽기에 사용한 표 번호를 대조할 수 있다.

새 패키지를 연결하기 전에는 [앱별 판본 검토](docs/implementation/UPGRADE-CONTRACTS.md)를 사용한다. `review-upgrade 후보.ons --consumer 이름 잠금파일 앱.omni 기존패키지.ons`는 기존 앱이 실제로 참조하는 선언, 자료형, 파일·작업 효과와 구현의 변경을 보여 준다. 종료 코드 1은 검토할 항목이 있는 경우다. 원본이나 잠금을 수정하지 않으며 실행 결과를 보장하지 않는다.

[검토한 조합으로 빌드](docs/implementation/INPUT-KEY.md)하려면 앱별 `candidateInputKey`를 `check-target`과 `build`의 `--expect-inputs`에 지정한다. 앱 원문이나 후보 잠금이 검토 당시와 다르면 출력 전에 멈춘다. 옵션을 생략하면 기존대로 빌드한다.

실행 환경을 정하기 전에 아래 명령으로 변환을 시험할 수 있다. 파일을 저장하거나 프로그램을 실행하지 않는다. 첫 예제는 값에 따라 정수 범위를 넘을 수 있는 위치 세 곳을 보여 준다. 두 번째 예제는 정확 계산을 지원하는 시험 보드를 선택한다. [대상별 차이와 결과 해석](docs/implementation/CHECK-TARGET.md)

[한 함수에 다른 값을 넘기는 예제](docs/implementation/CALL-VALUES.md)에서 첫 번째 작업은 첫 덧셈, 두 번째 작업은 다음 덧셈에서 멈춘다. 세 번째 작업은 같은 함수를 끝까지 실행한다. 기기를 켜기 전에 `check-target`으로 작업마다 입력값과 예상 중단 지점을 확인할 수 있다. [파일 한 바이트에 따른 분기](docs/implementation/BYTE-CASES.md)에서는 읽기에 성공했을 때 어떤 입력값에서 멈추는지 확인한다.

[미확인 집계](docs/implementation/TRUTH-PATHS.md)에서는 `모름`인 도착 신호와 취소 여부에 따라 중단되는 호출을 찾는다. `check-target`에 `--json`을 붙이면 확인한 판정과 논리 입력이 호출의 `truths` 목록에 나온다.

같은 예제에서 [프로그램이 처리할 실패와 기기 중단](docs/implementation/FIXED-PATHS.md)을 구별할 수 있다. 고정 폭 계산이 있으면 `valueChecks.outcomes`에서 작업별 결과를 확인한다. `error`는 실패를 돌려준 경우, `fault`는 기기가 계산을 끝내지 못하는 경우다. `unknown`이면 아직 판정하지 못했다.

자료형이나 수의 범위가 맞지 않으면 [값과 관련 선언](docs/implementation/CONTRACT-SITES.md)을 함께 확인할 수 있다. `check-target --json`은 값을 쓴 문장의 `error.id`와 해당 입력·출력·칸의 `error.contract.id`를 구분한다. 기기에서 시작할 함수의 입력 개수가 틀리면 그 함수를, 개수가 맞고 자료형이 틀리면 해당 입력을 가리킨다.

```powershell
.\build\first\omnis.exe check-target .\examples\rv64\연속득점.omni --rv64-virt
.\build\first\omnis.exe check-target .\examples\rv64\호출경계.omni --rv64-virt --task 첫번째 --task 두번째 --task 주함수
.\build\first\omnis.exe check-target .\examples\rv64\미확인집계.omni --rv64-virt --task 미확인 --task 취소됨 --task 한도초과 --task 한도안
.\build\first\omnis.exe check-target .\examples\numbers\일곱조각.omni --rv64 --exact-opt --json
```

**JSON 파일로 세션 설정 읽기**　[세션 예제](examples/data/세션.json)의 이름과 인원, 제한 시간을 옴니스에서 읽는다. 프로젝트 루트에서 아래 명령을 실행한다. 출력할 파일 이름은 새 이름이어야 한다.

```powershell
$exe = '.\build\first\omnis.exe'
& $exe build --inputs 세션설정.omapp build/first/세션.obc
& $exe fold-file build/first/세션.obc 세션준비 JSON::선별조각 세션선별완료 --read-file examples/data/세션.json --require-ok
```

[세션 설정](examples/data/세션설정.omni)은 이름이 빈 문자열이면 거절하고 인원은 정수 표기 1~1024만 받는다. 예제의 시간제한은 600초다. 키를 빼면 300초, `null`이면 제한 해제, 정수 1~86400이면 지정한 초를 쓴다. 그 밖의 키는 무시한다.

[JSON 읽기](src/stdlib/json/읽기.omni)는 글자를 한 번에 읽는 `JSON::읽기`와 바이트를 나누어 읽는 `준비 → 이어읽기 → 완료`에서 같은 규칙을 쓴다. 파일 권한이 필요 없는 일괄 실행에서는 [입력 목록](세션설정.omapp)에서 `src/stdlib/json/파일.omni`를 뺀다. 파일 전체가 필요하면 위 명령에서 `세션준비 JSON::선별조각 세션선별완료` 대신 `JSON::준비 JSON::조각읽기 JSON::완료`를 쓴다. 기존 `JSON::준비 JSON::조각읽기 세션완료`도 유지한다. [찾기](src/stdlib/json/자료.omni)는 객체 키, `항목`은 1부터 시작하는 배열 순번을 받는다. 키가 없으면 `성공(없음)`, 값이 `null`이면 형태가 `"null"`인 자료를 돌려준다. 잘못된 자료형과 입력 오류는 `실패`로 구분한다.

`JSON::선별읽기(원문:본문,경로들:[["사용자","이름"]])`은 사용자 배열 순서를 유지하고 각 객체에서 이름을 남긴다. 파일에서는 `JSON::선별준비(경로들)`로 시작해 `JSON::선별조각`과 `JSON::선별완료`를 쓴다. 경로는 객체 키의 목록이다. 부모를 고르면 그 아래 전부가 남고, 도중에 만난 숫자·문자열·참거짓·`null`도 그대로 남는다. `[[]]`는 전체, `[]`는 객체 키를 하나도 고르지 않는다. 선택하지 않은 키의 존재 여부는 결과만으로 알 수 없다.

[RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html)의 숫자를 계산하기 전에 원래 표기로 보관한다. 복호화 후 중복된 키, 짝이 맞지 않는 유니코드 표기, 옴니스 글자에 담지 못하는 `\u0000`은 거절한다. 문제 위치는 0부터 센 UTF-8 바이트다. 손상된 UTF-8은 해당 값의 시작을, 끝나지 않은 문자열은 파일 끝을 가리킨다. 선별해도 제외한 부분까지 검사한다. 파일을 나누어 읽을 때 열려 있는 객체의 키는 중복 검사를 위해 보관한다. 긴 문자열은 한 문자가 끊기지 않게 나눠 검사하고, 제외할 값은 검사한 부분부터 버린다. 보관할 값은 끝에서 한 번 합친다. 따라서 선택한 값과 출력 자체는 메모리에 들어가야 한다. 직접 이어 읽는 코드는 매번 돌려받은 상태 전체를 다음 호출에 넘긴다. `읽는중.미완성`은 문자열의 마지막 부분이고 새 선택 칸 `앞글`에 그 앞의 처리 결과가 들어간다.

**표를 JSON 파일로 내보내기**　[표내보내기](표내보내기.omapp)는 첫 줄의 열 이름을 키로 쓰고 한 행씩 처리한다. [주문 예제](src/tools/주문금액.csv)의 `001`, `1/3`, `0.20`을 글자 그대로 보관한다. 빈칸은 `""`, null이라고 적은 칸은 `"null"`이다. 머리글만 있으면 빈 배열 `[]`을 쓴다. 빈 열 이름이나 이름 중복, 열 수가 다른 행은 거절한다.

```powershell
$exe = '.\build\first\omnis.exe'
$dir = (New-Item -ItemType Directory -Path (Join-Path 'build' ([guid]::NewGuid().ToString('N')))).FullName
$app = Join-Path $dir '표내보내기.obc'
& $exe build --inputs 표내보내기.omapp $app
if ($LASTEXITCODE) { throw '제작 실패' }
$dest = Join-Path $dir '주문.json'
$job = @($app, '--csv', '내보내기시작', '행내보내기', '내보내기완료',
         '--read-file', 'src/tools/주문금액.csv', '--out', $dest)
$review = & $exe plan-stream @job | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.summary -ne '6') { throw '주문 6건 확인 실패' }
& $exe save-stream @job --expect $review.ticket
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @job --expect $review.ticket
if ($LASTEXITCODE) { throw '대조 실패' }
Get-Content -LiteralPath $dest -Raw -Encoding utf8
```

다른 입력을 쓰려면 경로와 예상 행 수를 함께 바꾼다. 탭으로 구분한 파일은 `--tsv`를 쓴다. 미리 본 뒤 입력이 바뀌거나 출력 파일이 이미 있으면 저장을 중단한다.

**JSON 배열을 표로 가져오기**　위에서 저장한 주문을 새 CSV로 되돌린다. [표가져오기](표가져오기.omapp)는 첫 객체의 키 순서를 열 순서로 삼는다. 다음 객체에서 키 순서가 바뀌면 이름으로 맞춘다. 문자열 모드에서는 값이 문자열이어야 한다. 원래 칸 내용은 유지하고 모든 칸을 따옴표로 감싸며 행 끝에는 CRLF를 쓴다.

```powershell
$importer = Join-Path $dir '표가져오기.obc'
& $exe build --inputs 표가져오기.omapp $importer
if ($LASTEXITCODE) { throw '제작 실패' }
$back = Join-Path $dir '주문복원.csv'
$take = @($importer, '쉼표시작', '표가져오기', '표가져오기완료', '--read-file', $dest)
$plan = & $exe plan-stream @take | ConvertFrom-Json
if ($LASTEXITCODE -or $plan.plan.summary -ne '6') { throw '주문 6건 확인 실패' }
& $exe save-stream @take --out $back --expect $plan.ticket
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @take --out $back --expect $plan.ticket
if ($LASTEXITCODE) { throw '대조 실패' }
```

탭 출력은 `탭시작`으로 바꾼다. `쉼표자료시작`과 `탭자료시작`은 모든 값에 JSON 표기를 쓴다. 칸을 읽으면 문자열 `"null"`과 값 `null`이 구별되고 `1.20`이나 중첩 배열도 보존된다. 위의 `행내보내기`는 모든 칸을 문자열로 읽는다. 자료 모드는 아래의 `자료행내보내기`와 짝을 이룬다. 빈 배열에는 열 정보가 없다. 빈 배열·빈 객체·빈 열 이름·열 누락·열 추가를 거절한다. `@숫자`는 원본에서 0부터 센 바이트 위치다. 출력은 입력을 끝까지 확인한 뒤에만 저장한다.

**중첩된 주문에서 정산할 열 고르기**　[주문 예제](examples/data/주문.json)에서 `품목` 안의 `명칭`을 `상품` 열로 꺼낸다. 키를 쓴 순서가 달라도 열은 지정한 순서로 나온다. 위의 `$exe`, `$dir`, `$importer`를 사용한다.

```powershell
$columns = @(
    '열지정(이름:"주문번호",경로:["주문"],형태:"string")'
    '열지정(이름:"상품",경로:["품목","명칭"],형태:"string")'
    '열지정(이름:"단가",경로:["품목","단가"],형태:"number")'
    '열지정(이름:"수량",경로:["수"],형태:"integer")'
    '열지정(이름:"상태",경로:["상태"],형태:"string")'
)
$selection = @('--arg', ('[' + ($columns -join ',') + ']'), '--arg', 'false')
$rows = @($importer, '열선별시작', '열선별', '열선별완료', '--read-file', 'examples/data/주문.json')
$orders = Join-Path $dir '정산입력.csv'
$plan = & $exe plan-stream @rows @selection | ConvertFrom-Json
if ($LASTEXITCODE -or $plan.plan.summary -ne '3') { throw '주문 3건 확인 실패' }
& $exe save-stream @rows --out $orders --expect $plan.ticket @selection
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @rows --out $orders --expect $plan.ticket @selection
if ($LASTEXITCODE) { throw '대조 실패' }
.\src\tools\정산.ps1 -실행기 $exe -파일 $orders -숫자열 단가 -곱할열 수량 -묶을열 상품 -조건열 상태 -조건값 확정
```

확정된 두 건은 `0.125 × 3 + 2e-2 × 4 = 91/200`이다. 마지막 인자 `false`를 `true`로 바꾸면 탭으로 구분한다. `열선별시작`의 경로는 모두 객체 키다. 점도 숫자도 키의 일부다. 배열의 순번은 아래 `경로선별시작`에서 지정한다. `string`은 내용을, `number`와 `boolean`은 원래 표기를 쓴다. `integer`는 소수점과 지수 표시가 없는 숫자만 받는다. 빈 배열은 머리글만 쓴다.

기존 `열지정`에도 `형태:"json"`을 쓸 수 있다. 이때 마지막 값의 `null`은 그대로 보존한다. 모든 지정 열이 필수다. 누락(`E_CELL_MISSING`)은 해당 키를 찾던 객체의 위치를, 허용되지 않은 `null`(`E_CELL_NULL`)과 잘못된 자료형(`E_CELL_TYPE`)은 값의 위치를 열 이름과 함께 돌려준다. 선택하지 않은 키도 중복과 문법을 확인한다. [배열 판독기](src/stdlib/json/배열.omni)의 `선별배열준비`, `선별배열조각`, `선별배열완료`를 다른 앱에서도 사용할 수 있다. 조각마다 완성된 항목을 처리하고 돌려받은 다음 상태 전체를 넘긴다.

**배열 순번으로 선두를 뽑고 순위 전체도 보관하기**　[경기 예제](examples/data/경기.json)에서 첫 경기의 선두는 한강이다. 아래 설정에서 열 이름 다음의 목록은 출력 형태와 그 값을 찾는 [경로](src/stdlib/json/경로.omni)다. `"순위",1,"이름"`은 순위 배열의 첫 번째 참가자 이름을 찾는다. 숫자 `1`은 첫 번째 항목을, 글자 `"1"`은 객체의 키를 뜻한다. 정수 순번은 1부터 시작하며 소수점·지수 표기를 허용하지 않는다.

```powershell
$spec = '{"경기":["string","번호"],"선두":["string","순위",1,"이름"],"기록":["json","순위"]}'
$columns = @('--arg', (ConvertTo-Json -InputObject $spec -Compress), '--arg', 'false')
$matches = @($importer, '경로선별시작', '경로선별', '경로선별완료', '--read-file', 'examples/data/경기.json')
$results = Join-Path $dir '경기.csv'
$plan = & $exe plan-stream @matches @columns | ConvertFrom-Json
if ($LASTEXITCODE -or $plan.plan.summary -ne '2') { throw '경기 2건 확인 실패' }
& $exe save-stream @matches --out $results --expect $plan.ticket @columns
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @matches --out $results --expect $plan.ticket @columns
if ($LASTEXITCODE) { throw '대조 실패' }
```

`ConvertTo-Json`은 설정 전체를 옴니스 글자 인자 하나로 인용한다. 두 번째 인자를 `true`로 바꾸면 TSV가 된다. `json`은 마지막 값의 객체·배열·글자·숫자·판정·`null`을 JSON으로 쓴다. 예를 들어 `2.50`과 `9e-2`의 표기가 유지된다. 공백과 이스케이프 표기는 달라질 수 있다. 아래 `혼합시작`에서 `["기록"]`을 지정하면 순위 배열을 다시 얻는다.

순번을 벗어나면 배열 위치에 `E_CELL_MISSING`, 경로 중간의 `null`에는 `E_CELL_NULL`을 돌려준다. 시작 단계의 위치는 설정 글자, 처리 단계의 위치는 입력 파일에서 0부터 센 UTF-8 바이트다. 읽을 때는 객체 키로 먼저 보관 범위를 줄이고 행이 완성되면 순번을 적용한다. 한 행 안의 다른 배열 원소도 메모리를 쓸 수 있다.

**자료형을 유지해 JSON으로 되돌리기**　[자료내보내기](자료내보내기.omapp)는 머리글 아래의 각 칸에서 JSON 값 하나를 읽는다. 위에서 만든 `$exe`, `$dir`을 사용한다. 예제 결과는 `[{"수":23.50,"상태":null,"이름":"null","항목":[true,false]}]`이다.

```powershell
$typed = Join-Path $dir '자료내보내기.obc'
& $exe build --inputs 자료내보내기.omapp $typed
if ($LASTEXITCODE) { throw '제작 실패' }
$source = Join-Path $dir '자료.csv'
[IO.File]::WriteAllText($source, "수,상태,이름,항목" + [char]10 + '23.50,null,"""null""","[true,false]"')
$job = @($typed, '--csv', '내보내기시작', '자료행내보내기', '내보내기완료',
         '--read-file', $source, '--out', (Join-Path $dir '자료.json'))
$review = & $exe plan-stream @job | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.summary -ne '1') { throw '자료 확인 실패' }
& $exe save-stream @job --expect $review.ticket
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @job --expect $review.ticket
if ($LASTEXITCODE) { throw '대조 실패' }
```

`쉼표자료시작`으로 만든 표는 예제의 `$source`에 그 경로를 넣고 파일 작성 줄을 건너뛴다. `탭자료시작`으로 만든 표는 `--tsv`를 쓴다. 열 순서는 머리글을 따른다. 각 칸 안의 숫자 표기, 이스케이프와 공백을 유지한다. 양끝 따옴표 안에 역슬래시나 다른 따옴표가 없는 문자열은 바이트 목록을 만들지 않고 읽는다. 중첩된 값이나 역슬래시가 있는 값도 문자열 본문은 다음 따옴표나 역슬래시까지 한 번에 읽는다. 구조와 이스케이프는 기존 읽기 함수가 512바이트씩 처리한다. 문자열 안에서는 두 유니코드 이스케이프 길이인 12바이트로 줄였다가 본문이 짧으면 다시 크게 읽는다. 두 경우 모두 UTF-8 문자가 끊기면 그 문자 끝까지 읽는다. 원래 JSON 파일의 들여쓰기나 객체마다 달랐던 키 순서까지 복원하지는 않는다.

빈 문자열은 칸에 `""`로 적는다. 빈칸, 한 칸의 여러 값, 중복 키는 거절한다. `E_JSON_ORDER@2:8`은 두 번째 열의 내용에서 처음을 0으로 센 8바이트 위치를 뜻한다. 기록 번호는 머리글을 1로 센다. 1MiB 실행 한도에서 1,024열의 짧은 값 한 행과 세 열 32,768행을 각각 확인했다. 같은 한도에서 영문자 65,535개 중 가운데 한 글자를 역슬래시·탭·따옴표로 각각 바꾼 JSON 문자열과 긴 문자열을 담은 객체도 계획·저장·재검증을 통과했다. 한 행의 계산 한도는 남으므로 이스케이프가 아주 많으면 `E_RESOURCE`로 중단될 수 있다. 모든 칸이 일반 글자라면 기존 `표내보내기.omapp`을 쓴다.

**주문번호는 글자로, 단가와 수량은 숫자로 내보내기**　위 두 예제에서 만든 주문표 `$orders`와 프로그램 `$typed`를 사용한다. `혼합시작`에 JSON 값으로 읽을 열 이름을 지정한다. 나머지 칸은 빈칸도 글자로 남긴다. 첫 주문의 `"0001"`과 둘째 주문의 숫자 `2e-2`가 그대로 유지된다. 입력 표의 열 이름과 순서로 객체를 만들며 처음 읽은 중첩 구조는 복원하지 않는다.

```powershell
$mixed = @($typed, '--csv', '혼합시작', '혼합행', '혼합완료',
           '--read-file', $orders, '--out', (Join-Path $dir '주문표.json'))
$values = @('--arg', '["단가","수량"]')
$plan = & $exe plan-stream @mixed @values | ConvertFrom-Json
if ($LASTEXITCODE -or $plan.plan.summary -ne '3') { throw '주문 3건 확인 실패' }
& $exe save-stream @mixed --expect $plan.ticket @values
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @mixed --expect $plan.ticket @values
if ($LASTEXITCODE) { throw '대조 실패' }
```

지정한 열은 숫자 외에 `null`, 논리값, 문자열, 배열과 객체도 허용한다. 예를 들어 `null`은 지정한 열에서는 JSON의 `null`, 다른 열에서는 글자 `"null"`이다. 지정한 열이 비었거나 잘못된 JSON이면 글자로 바꾸지 않고 원래 표의 열 번호로 오류를 알린다. 빈 목록, 중복 이름, 없는 열은 `E_SCHEMA`로 거절한다. 탭으로 구분한 파일은 `--tsv`를 쓴다.

[배열 읽기](src/stdlib/json/배열.omni)를 직접 쓸 때는 `JSON::배열준비()`로 시작해 `JSON::배열조각`에 파일 조각을 주거나 `JSON::배열이어읽기`에 바이트 목록을 준다. 매번 `항목들`을 순서대로 처리하고 `다음`만 넘긴다. 항목이 없어도 입력이 끝났다는 뜻은 아니다. 마지막에 `JSON::배열완료`가 전체 개수를 돌려줄 때까지 결과 확정을 미룬다. 이 읽기는 빈 배열과 서로 다른 자료형의 항목도 허용한다. 조각 하나에서 완성한 자료, 끝나지 않은 항목, 중첩된 구조와 출력에 필요한 공간은 남는다.

[JSON 쓰기](src/stdlib/json/쓰기.omni)의 `JSON::쓰기(자료값)`는 `JSON::자료`를 받아 `결과<글자,JSON::문제>`를 돌려준다. 키 순서와 숫자의 원래 표기는 유지하며 공백과 문자열 이스케이프 표기는 달라질 수 있다. 직접 만든 자료도 키 중복, 잘못된 숫자와 자료 형태를 확인한다. 선별해서 읽은 자료를 쓰면 선택한 부분만 남는다. `JSON::인용(원문)`은 양끝 따옴표를 포함한 문자열을 만든다. 표처럼 같은 키를 반복하면 `JSON::객체키표기(이름들)`로 따옴표와 콜론을 붙인 키 목록을 한 번 만들어 쓸 수 있다. 전체 자료 쓰기는 결과를 메모리에 모으고 표 변환은 한 행씩 내보낸다.

**공용 파일을 한 번만 적기**　[입력조합](입력조합.omapp)은 [경로 묶음](examples/앱입력.json)과 앱별 순서 두 파일을 읽고 기존 형식의 새 `.omapp`을 쓴다. 예를 들어 [세션 설정](examples/data/세션설정순서.json)과 [녹음 계획](examples/media/녹음계획순서.json)은 `JSON읽기`와 `정수읽기`를 공유한다. 녹음의 경로는 한 번만 적고 [녹음 음량](examples/media/녹음음량순서.json)에서는 결합 단계를 사이에 넣는다. [도구 자체](examples/입력조합순서.json)도 같은 방식으로 다시 만들 수 있다.

경로를 바꿀 때는 묶음에, 앱이 사용할 묶음이나 순서를 바꿀 때는 해당 순서 파일에 반영한다. 저장소 최상위에서 아래처럼 새 이름으로 생성해 차이를 검토한 뒤 영향을 받은 배포 목록도 함께 갱신한다. 기존 사용자는 배포된 `.omapp`을 바로 쓸 수 있다. [앱 검사](tests/check_json.py)는 생성본과 배포본의 바이트 및 각각의 명령 파일을 대조한다.

```powershell
$exe = '.\build\first\omnis.exe'
$id = [guid]::NewGuid().ToString('N')
$builder = "build/first/조합-$id.obc"
$list = "녹음계획-$id.omapp"
& $exe build --inputs 입력조합.omapp $builder
if ($LASTEXITCODE) { throw '조합 도구 제작 실패' }
& $exe fold-files $builder 조합준비 조합읽기 조합완료 `
  --read-file examples/앱입력.json --read-file examples/media/녹음계획순서.json `
  --write-text $list
if ($LASTEXITCODE) { throw '입력 목록 생성 실패' }
& $exe build --inputs $list "build/first/녹음계획-$id.obc"
if ($LASTEXITCODE) { throw '녹음 계획 제작 실패' }
```

- [조합 도구](src/tools/입력조합.omni)는 두 JSON의 문법과 중복 키를 확인하고 선택한 묶음만 나열한다. 묶음은 비어 있지 않은 경로 배열이다. 묶음 안과 묶음 사이의 순서를 지킨다. 같은 경로 문자열을 두 번 선택하거나, 원문이 없거나, 잠금 하나와 패키지 한 개 이상을 짝지을 수 없으면 쓰지 않는다. 패키지가 없으면 잠금도 생략한다.
- [경로](src/tools/입력경로.omni)는 `/`로 구분한다. 폴더와 파일 본체에는 영문자·숫자·하이픈·밑줄과 한글 등 비ASCII 문자를 쓴다. 확장자는 `.omni`, `.lock`, `.ons`만 허용한다. 별도 모듈 이름이나 공백이 필요한 경우 기존 목록을 직접 쓴다. `E_INPUT_GROUP@숫자`는 순서 파일, `E_INPUT_PATH@숫자`는 경로 묶음 파일에서 0부터 센 바이트 위치다.
- 조합할 때는 목록 속 파일을 열지 않는다. 기존 출력은 덮어쓰지 않는다. `build --inputs`가 새 목록이 있는 폴더를 기준으로 파일 접근 범위, 원문 이름 충돌과 잠금을 확인한다.

**제작 기록에서 편집용 입력 목록 복원**　[조립목록](src/조립목록.omapp)은 기본 제작 기록의 원문 순서를 읽어 `.omapp`을 만든다. 원문 내용은 같은 판본의 저장소에서 가져온다. 아래는 새 사본에서 생성기를 재제작하는 예다.

```powershell
$exe = '.\build\first\omnis.exe'
& $exe build --inputs src/조립목록.omapp build/first/목록.obc
$copy = New-Item -ItemType Directory -Path (Join-Path 'build/first' ([guid]::NewGuid().ToString('N')))
Copy-Item -LiteralPath src/bootstrap -Destination $copy.FullName -Recurse
& $exe fold-files build/first/목록.obc 기록준비 기록선별 생성기선별 --read-file build/first/rebuild.json --write-text "$copy/bootstrap/생성기.omapp"
& $exe build --inputs "$copy/bootstrap/생성기.omapp" "$copy/generator.obc"
```

마지막 함수를 `검사기선별`로 바꾸면 검사기의 원문 순서를 얻는다. 기존 전체 읽기 조합인 `JSON::준비 기록읽기 생성기입력`과 `JSON::준비 기록읽기 검사기입력`도 사용할 수 있다. 이 도구가 만드는 목록은 편집용이며 초기 제작본의 승인이나 파일 지문 대조를 대신하지 않는다.

### 1-1. 빌드부터 기본 검사와 파일 정산까지

로컬에서는 한 번에 하나씩 검사한다. [공개 자동 검사](.github/workflows/windows.yml)는 `-AppWorkers 2`로 [앱 검사](tests/check_apps.py)를 두 개씩, 이후 `-ReaderWorkers 2`로 [읽기표 선택 검사](tests/check_reader_choices.py)를 두 건씩 실행한다. 두 구간은 겹치지 않는다. 메모리 여유가 부족하면 해당 옵션을 생략한다. [측정한 시간과 메모리](docs/implementation/LANGUAGE-FOUNDATION.md#10-3-4-4--다음-개발-순서)를 참고한다.

앱 구간만 다시 실행할 때는 `python -B -X utf8 -u tests/check_apps.py --exe build/first/omnis.exe --workers 2`를 쓴다. 성공 기록은 목록 순서로 표시한다. 실패하면 해당 검사 코드와 원래 오류를 먼저 출력하고 진행 중인 검사까지 정리한 뒤 전체 빌드가 `E_APP_CHECKS`로 멈춘다. 개별 원인은 오류에 표시된 파일을 같은 `--exe`로 실행해 재현한다.

PowerShell 7.5 이상, Python 3.11 이상과 Windows x64용 Zig 0.17.0이 있는 새 폴더에서 한 번에 실행할 수 있다. 이미 1번을 마쳤다면 새 출력 폴더를 지정한다.

```powershell
.\build-check.ps1 -ZigPath 'C:\zig\zig.exe' -Destination .\build\check
```

[입력 대조](tests/check_build_inputs.py), [목록과 작업표](tests/check_list_access.py), [자료형 문맥](tests/check_type_context.py), [패키지 분리 후 상태와 오류 위치](docs/implementation/STATE-IDENTITY.md), [대상별 사전 검사와 실제 빌드 대조](tests/check_target.py), [공통 의미 검사](tests/check_common_semantics.py)도 기본 검사에 포함한다. `-QemuPath`를 생략하면 Windows 실행, 기기 빌드와 거부까지 확인한다. 기기에서 실제로 실행한 결과는 [QEMU를 지정한 검사](docs/implementation/FOUNDATION-CHECK.md)에서 확인한다.

[자동 검사](.github/workflows/windows.yml)는 커밋을 확인하고 Zig 압축 파일과 실행 파일의 SHA-256(내용 지문)을 각각 대조한다. [검사 스크립트](build-check.ps1)가 기존 제작 절차를 호출해 두 세대와 최종 실행기의 실제 지문을 제작 기록과 대조한다. 공통으로 물려받은 오류까지 검출할 수 있는 검사는 아니다. 마지막에 4번의 기본 검사와 [파일 정산 검사](tests/check_settlement.py)를 실행하고, 별도 저장 도구를 빌드해 [저장 복구 검사](tests/check_storage.py), [저장된 표의 구조 이전 검사](tests/check_migration.py), [코드 구조 변경 검사](tests/check_refactor.py), [앱의 공용 함수 분리 검사](tests/check_share.py), [여러 앱의 연결 검사](tests/check_consumers.py), [작업 폴더 검사](tests/check_workspace.py), [입력 선택 검사](tests/check_fields.py), [매개변수 변경 검사](tests/check_signature.py), [함수 합치기 검사](tests/check_inline.py), [값 자료형 검사](tests/check_value_types.py), [실행 비용 검사](tests/check_usage.py), [정수 입력 전달 검사](tests/check_unbox_inputs.py), [빌드와 실행의 메모리 한도 검사](tests/check_memory_budget.py), [계산 구간의 사전 예약과 강제 실패 검사](tests/check_regions.py), [결과 목록의 상한과 값 보존 검사](tests/check_outputs.py), [문장 분리 검사](tests/check_block.py), [구간 탐색 검사](tests/check_explore.py), [사용자 지정 이름과 분리 제안 검사](tests/check_bound_refactor.py), [분리 요청 대조](tests/check_refactor_intent.py)와 [실험 검산](tests/trial_refactor_intent.py), [계산 출처](tests/check_value_sources.py)와 [출처 실험 검산](tests/trial_refactor_sources.py), [선택형 편집 검사](tests/check_refactor_guide.py), [복제와 서비스 간 거래 검사](tests/check_replica.py)를 실행한다. [읽기표 인계와 수명](tests/check_reader_lifetime.py), [구역 종료](tests/check_reader_scopes.py), [인계와 중단](tests/check_reader_stops.py), [읽기와 인계의 순서](docs/implementation/READER-OVERLAP.md), [반복마다 달라지는 읽기표](docs/implementation/READER-CARRY.md), [함수와 패키지에 넘긴 읽기표](tests/check_reader_arguments.py), [함께 정한 표와 따로 고른 표](tests/check_reader_choices.py), [두 문장이 공유한 조건과 기기의 읽기표 수명](tests/check_reader_decisions.py), [초기 조립의 새 줄 번호 의존성](docs/implementation/LINK-INPUTS.md), [한영 혼용과 패키지 분리 전후의 값·오류 위치](tests/check_contract_sites.py), [동명 선언과 자료형 충돌](tests/check_type_origins.py), [자료형을 결정한 값과 패키지의 기존 호출](docs/implementation/TYPE-WITNESSES.md), [실행 한도의 경계와 이전 파일 호환성](tests/check_step_budget.py), [센서 상태와 글자 변경](tests/check_board_inputs.py), [이동 명령과 기기 진단](tests/check_address_inputs.py), [원문 위치·검산과 낱말 복원](tests/check_portable_inputs.py), [녹음·지형 앱과 기기의 바이트 읽기](docs/implementation/BINARY-STREAM.md), [연산 결과와 조각별 실행 비용](docs/implementation/EXECUTION-COST.md), [패키지 본문 재사용](tests/check_linked_units.py), [대형 문서](tests/check_document_scale.py), [함수 수·패키지 재배치·실행 파일 검사](tests/check_function_scale.py), [지역 이름과 실행 칸의 재사용](tests/check_local_scale.py), [선언별 결과 처리와 분기·반복](tests/check_result_owners.py), [기본 예산에서 결과 4,096개 준비와 오류 위치](tests/check_preparation.py), [분기 초기화와 순차 결과 4,608개](tests/check_flow_storage.py), [대상별 사전 검사](tests/check_target.py)와 [공통 의미 대조](tests/check_common_semantics.py)도 포함한다. 저장한 편집 선택과 결과를 다시 검사한다. 과거의 모든 실험을 반복하지는 않는다. 비공개 대화 재생과 새 모델 호출은 포함하지 않는다.

[검사 기록 차이 읽기](docs/implementation/FOUNDATION-CHECK.md)　구조 이전·구조 변경·복제 검사에서 새로 얻은 기록은 빌드 폴더의 `records`에 보관한다. 실행기 지문만 달라진 경우와 결과·원문·생성 파일까지 달라진 경우를 구분한다. 차이가 있으면 중단하며 기준 기록을 덮어쓰지 않는다.

### 1-2. 주문 파일을 계산하고 다시 쓸 수 있는 결과 남기기

PowerShell 7.5 이상을 사용한다. 1번의 실행기가 기본값이다. 실행기 위치가 다르면 `-실행기 .\build\check\omnis.exe`를 추가한다. 아래 명령은 프로젝트 루트에서 실행한다.

```powershell
.\src\tools\정산.ps1
.\src\tools\정산.ps1 -조건열 상태 -조건값 보류
.\src\tools\정산.ps1 -파일 .\src\tools\주문금액.csv -숫자열 단가 -곱할열 수량 -묶을열 상품 -조건열 상태 -조건값 확정 -결과 .\결과.json
$report = Get-Content -Raw -LiteralPath .\결과.json | ConvertFrom-Json -DateKind String
$report.root.payload.fields.총합
```

기본 예제의 확정 주문은 5건으로 총합은 `13/10`이다. 두 번째 명령은 보류 주문만 합쳐 `1/2`을 얻는다. 세 번째 명령은 [같은 입력](src/tools/주문금액.csv)을 직접 지정해 확정 주문을 집계한다. 숫자는 JSON 안에서도 문자열로 보존한다. 합계의 `tag`가 `some`이면 `payload.value`를 읽고, `none`이면 해당 주문이 없다. 0원과 구별한다.

[정산 실행 도구](src/tools/정산.ps1)는 호출마다 네 옴니스 원문을 임시 폴더에 빌드한 뒤 기존 [표계산](src/tools/표계산.ps1)을 호출한다. 배포 묶음이나 기존 합산 실행 파일이 필요 없다. `-파일`로 직접 표를 지정하면 `-숫자열`이 필요하고 나머지 열은 선택이다. UTF-8 CSV와 TSV를 확장자로 구별한다. 한 행 최대 1 MiB, 열 4,096개, 묶음 최대 256개다. 다른 파일 형식, 선택된 행의 숫자 오류, 열 개수 불일치, 기존 결과 파일이 있을 때는 새 결과를 확정하지 않는다. 소수와 분수는 단가에 사용할 수 있으며 수량은 정수다.

**상품별 정산표를 CSV로 저장하기**　[정산표](examples/data/정산표.omni)는 [기존 계산](src/tools/열합계.omni)과 [표쓰기](src/stdlib/rows/표쓰기.omni)를 연결한다. 표 머리에는 `상품`, `수량`, `단가`, `상태`가 필요하다. 선택한 상태의 주문을 상품별로 묶고 마지막에 총합을 쓴다. 입력은 CSV 또는 TSV이고 기본 방식은 한 번에 상품 256종까지 집계한다.

```powershell
$exe = '.\build\first\omnis.exe'
$dir = New-Item -ItemType Directory -Path (Join-Path build "정산-$([guid]::NewGuid())")
$program = Join-Path $dir '정산표.obc'
& $exe build --inputs 정산표.omapp $program
if ($LASTEXITCODE) { throw '제작 실패' }
$out = Join-Path $dir '상품별.csv'
$request = @($program, '--csv', '정산시작', '정산처리', '정산완료',
             '--read-file', 'src/tools/주문금액.csv', '--out', $out)
$state = '"확정"'
$review = & $exe --run-memory 1MiB plan-stream @request --arg $state | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
$review.plan
```

예제의 `rows`는 6이고, 확정 주문은 5건, `summary`는 `13/10`이다. 같은 창에서 계획을 확인한 뒤 새 파일로 저장하고 대조한다.

```powershell
& $exe --run-memory 1MiB save-stream @request --expect $review.ticket --arg $state
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe --run-memory 1MiB verify-stream @request --expect $review.ticket --arg $state
if ($LASTEXITCODE) { throw '대조 실패' }
Get-Content -LiteralPath $out -Encoding utf8
```

다른 상태를 선택할 때는 새 출력 경로로 계획부터 다시 만든다. `$state = '"보류"'`이면 총액은 `1/2`이다. 해당 주문이 없으면 총액 칸과 요약은 비고 건수는 0이다. 실제 합계 0은 `0`으로 쓴다. 탭 입력 파일에는 `--tsv`를 쓴다.

**합계를 십진수로 보고 싶을 때**　마지막 함수만 `정산완료`에서 `십진정산완료`로 바꾼다. 확정 주문의 합계는 `1.3`, 보류는 `0.5`가 된다. 아래 큰 정산에서는 `큰정산완료` 대신 `큰십진정산완료`를 쓴다. 표시 방식을 바꿀 때는 새 경로에서 새 확인표를 받는다.

**열이 많아 머리글을 읽다가 계산 한도를 넘을 때**　[넓은 정산표](examples/data/넓은정산표.omni)는 아래 큰 정산과 같이 상태와 상품 종류 수 한도를 받는다. 함수만 `넓은정산시작`, `넓은정산처리`, `넓은정산완료`로 바꾼다. 십진 표기는 `넓은십진정산완료`를 쓴다. 머리글 전체에서 이름 중복과 빈 이름을 검사하고 상품·수량·단가·상태 네 열을 골라 기존 계산에 넘긴다. 열 이름이 비거나 중복되거나 필수 열이 빠지면 `E_SCHEMA`로 거절한다. 색인에 메모리가 더 들고 긴 열 이름은 계산 한도를 넘을 수 있어 기존 시작 함수도 유지한다.

**상품이 256종을 넘을 때**　같은 프로그램에서 [큰정산표](examples/data/큰정산표.omni)를 선택한다. 위에서 만든 `$exe`, `$dir`, `$program`을 그대로 사용한다. 두 번째 인자는 선택한 주문에서 허용할 상품 종류 수다. 아래 예제는 최대 4,096종을 허용한다. 실행 메모리는 별도의 한도다. 16,384종을 한 건씩 정산한 시험에서는 아래 두 번째 인자를 `16384`로 바꾸고 미리보기·저장·대조에 모두 `16MiB`를 썼다. 마감 때 128줄씩 묶은 뒤 전체 결과를 한 번에 합치므로 긴 이름이나 금액에는 메모리가 더 필요할 수 있다.

```powershell
$large = @($program, '--csv', '큰정산시작', '큰정산처리', '큰정산완료',
           '--read-file', 'src/tools/주문금액.csv', '--out', (Join-Path $dir '큰정산.csv'))
$options = @('--arg', '"확정"', '--arg', '4096')
$plan = & $exe --run-memory 8MiB plan-stream @large @options | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
& $exe --run-memory 8MiB save-stream @large --expect $plan.ticket @options
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe --run-memory 8MiB verify-stream @large --expect $plan.ticket @options
if ($LASTEXITCODE) { throw '대조 실패' }
```

[글자색인](src/stdlib/groups/글자색인.omni)은 `시작`으로 만든 색인에 `등록`하면 갱신한 색인과 처음 받은 순번(1부터), 신규 여부를 돌려준다. `조회`는 등록하지 않은 이름에 `없음`을 돌려준다. 같은 칸에 배정돼도 이름 전체를 비교하며 공백·대소문자·한글 자모 표기를 그대로 구별한다. 두 정산 방식 모두 처음 나온 상품 순서를 따르고 서로 다른 이름의 합은 UTF-8로 1MiB까지다. 적은 종류로 반복 주문할 때는 기본 방식을 권한다.

**합계가 큰 상품부터 보기**　[합계순](examples/data/합계순.omni)은 확정 주문을 상품별로 합친 뒤 합계가 큰 순서로 쓴다. 동액이면 선택한 주문에서 상품이 처음 나온 순서다. 금액은 분수 그대로 비교한다. 아래 세 인자는 주문 상태, 상품 종류 수 한도, 정확한 십진 표기 사용 여부다. `true`를 쓰면 예제의 우유·차·물이 각각 1, 0.3, 0으로 나온다.

```powershell
$ranked = @($program, '--csv', '합계순시작', '합계순처리', '합계순완료',
            '--read-file', 'src/tools/주문금액.csv', '--out', (Join-Path $dir '합계순.csv'))
$options = @('--arg', '"확정"', '--arg', '4096', '--arg', 'true')
$plan = & $exe --run-memory 8MiB plan-stream @ranked @options | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
& $exe --run-memory 8MiB save-stream @ranked --expect $plan.ticket @options
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe --run-memory 8MiB verify-stream @ranked --expect $plan.ticket @options
if ($LASTEXITCODE) { throw '대조 실패' }
```

다른 앱도 [수정렬](src/stdlib/groups/수정렬.omni)을 원문으로 추가할 수 있다. `수정렬::정렬위치(키들:[1/3,2/3,2/6],내림:참)`은 `성공([2, 1, 3])`을 반환한다. 영어 함수는 `수정렬::orderByNumber(keys:[1/3,2/3,2/6],descending:true)`다. 자료가 계속 바뀌면 `시작`에서 받은 색인을 `반영`으로 갱신하고 `순서`로 위치를 읽는다. 순번은 1부터 연속해서 추가하며 같은 순번의 값을 바꿀 수 있다. 색인의 내부 칸은 직접 조립하지 않는다.

한 번에 정렬할 때는 호출 한 번의 계산 한도가 적용된다. 파일에서는 주문마다 바뀐 상품의 위치와 출력 줄을 갱신한다. 순번을 최대 16개씩 묶어 이진 탐색으로 대상 묶음을 찾는다. 묶음 분할과 삭제, 재주문의 값과 줄 교체에는 목록 복사 비용이 든다. Windows에서 4,096종의 주문과 역순 환불을 합친 8,192건을 8MiB로 미리 본 중앙값은 기본 등록 순서(`큰정산`) 272ms, 합계순 954ms였다. 같은 실행기로 한 번 예열 후 여섯 번씩 순서를 바꿔 측정했다. 16,384종의 주문과 환불을 합친 32,768건의 합계순 사본은 16MiB에서 중단됐고 32MiB에서 전체 출력을 Python 분수 계산과 대조했다. [자동 검사](tests/check_settlement.py)에서는 4,096종의 동액·순위 변경을 대조한다. 입력에 따라 필요한 공간이 달라진다.

### 1-3. 빌드와 실행에 쓸 공간을 따로 지정하기

```powershell
.\build\first\omnis.exe --build-memory 1MiB --run-memory 192MiB --memory-stats run .\examples\systems\메모리예산.omni 모두보관 --arg 144
.\build\first\omnis.exe --build-memory 1MiB --run-memory 8MiB --memory-stats run .\examples\systems\메모리예산.omni 하나씩 --arg 144
```

두 명령 모두 `150994944`를 출력한다. 명령 이름 앞에 한도를 지정하면 [빌드·준비와 실행의 관리 메모리 예산](docs/implementation/MEMORY-BUDGET.md)을 나누며, 두 한도를 모두 생략하면 기존 128MiB를 함께 쓴다. `--memory-stats`는 별도 출력으로 측정값을 남긴다. 운영체제가 보는 프로세스 전체 메모리에는 다른 공간도 들어간다.

[파일 명령의 공통 실행 정책](docs/implementation/ARCHITECTURE.md)은 파일 누적 3종과 미리보기·저장·대조에 같은 옵션을 적용한다. 새 파일을 확정하기 전에 예산이 부족하면 사본을 남기지 않는지 전체 검사에서 확인한다. 주 컴파일 단위의 호출 관계와 계산 한도 변경 위치는 별도 진단으로 재현한다.

[소리 조각의 처리 기한 검사](docs/implementation/PACED-INPUT.md)에서 `fold-file`에 `--pace-bytes 192000`을 주면 초당 192,000바이트를 공급할 때의 지연을 측정한다. `--gc-growth-bytes 524288`을 추가하면 실행 예산은 그대로 두고 다음 회수 시점만 앞당겨 비교할 수 있다. 기본 동작 검사에는 입력 순서와 실패 처리 검사가 포함된다. 다른 작업과 CPU를 함께 쓰는 시간 측정은 별도로 실행한다.

[멈출 수 없는 입력 재현](docs/implementation/PACED-REGIONS.md)은 검증된 실행 파일에 `run-blocks`를 사용한다. 속도를 생략하면 모든 조각을 순서대로 계산한다. `--pace-bytes 192000 --slots 2`를 지정하면 두 칸이 가득 찼을 때 들어오는 조각을 잃는 조건을 재현한다. 유실되면 종료 상태는 1이고 결과에 빠진 번호가 남는다. 기존 `fold-file`은 칸이 빌 때까지 기다린다.

[같은 CPU에서 두 작업 진행](docs/implementation/COOPERATION.md)에서 실행할 계산을 골라 `fold-file` 또는 `run-blocks`에 `--yield-every 4`를 주면 네 조각마다 다음 작업에 실행 기회를 양보한다. `--lower-priority`는 조각을 처리하는 동안만 현재 스레드의 우선순위를 낮춘다. `--trace-progress`는 두 실행의 시각을 대조할 때 쓴다. 세 옵션은 서로 독립적이며 기본값은 모두 꺼짐이다.

[한 프로그램 안의 작업 전환](docs/implementation/TASK-TURNS.md)은 Windows에서 다음과 같이 확인한다. 숫자 7은 한 차례에 실행하는 중간 명령 수의 상한이다. 기본값은 32다. 모든 작업이 멈췄을 때에는 `--turns`를 빼도 대기 대상이 나온다.

~~~powershell
.\build\first\omnis.exe trace-tasks .\examples\systems\첫값만받기.omni --turns --task-quantum 7
~~~

[실행 전에 필요한 메모리](docs/implementation/PREPARATION.md)에서 같은 프로그램을 원문으로 실행할 때와 실행 파일을 불러올 때의 차이, 직전판과의 비교 절차를 확인할 수 있다.

### 1-4. 반복 계산에 필요한 공간을 미리 준비하기

```powershell
$exe = '.\build\first\omnis.exe'
$file = '.\build\first\구간.obc'
& $exe build .\examples\systems\계산구간.omni $file --require-region 최대진폭
& $exe inspect-region $file 최대진폭
& $exe --memory-stats run-many $file --usage --region --case 최대진폭 --arg '[0,-32768,32767]'
```

[계산 구간](docs/implementation/REGIONS.md)을 쓸 수 있으면 `eligible`이 참이다. 마지막 명령은 결과 `32768`과 호출 중의 할당 횟수를 표시한다. 실행 파일에는 선택 사항이 저장되지 않는다. 일반 실행은 기존 동작을 유지한다. [결과 목록 예제](docs/implementation/OUTPUTS.md)에서는 입력 길이에 맞춰 결과 저장 공간도 미리 잡는다. 전체 검사 전용 `region-faults.exe`는 강제 할당·회수와 상한 변조 시험에만 사용한다.

### 1-5. 운영체제 없이 가상 기기에서 실행하기

```powershell
.\build\first\omnis.exe build .\examples\systems\독립실행.omni .\build\guest.elf --rv64-virt --stats
```

기기가 `OMNIS ERR` 또는 `OMNIS TASK … ERR`로 멈추면 빌드 결과의 `faultKey`와 오류 한 줄을 보관한다. [기기 오류 주소에서 원문 찾기](docs/implementation/FAULT-SITES.md)의 예제로 `check-target --fault`를 실행하면 같은 문장의 두 연산도 구별할 수 있다.

[가상 기기 실행 안내](docs/implementation/VIRT.md)에 QEMU(가상 기기)의 경로, 실행 명령, 입력 방법과 결과 해석이 있다. 기존 `run-rv64`는 시험 보드용이다. 전체 검사에 `-QemuPath`로 `qemu-system-riscv64.exe`의 위치를 지정하면 가상 기기를 부팅한다. 생략하면 실행 파일 구조와 기존 보드 대조까지 검사한다.

### 1-6. 여러 독립 계산을 번갈아 실행하기

~~~powershell
.\build\first\omnis.exe build .\examples\systems\작업전환.omni .\build\tasks.elf --rv64-virt --task 파형검산 --task 이동검산 --trace-switches --stats
~~~

[작업 전환 안내](docs/implementation/VIRT-TASKS.md)에 가상 기기 실행 명령, 계산값과 전환 횟수, 메모리 보호 시험의 범위가 있다. `--task`는 입력 없는 함수에서 시작한다. 직렬 장치를 작업에 연결하려면 1-12와 1-13을 참고한다.

### 1-7. 실행 중 작업을 시작하고 값 건네기

~~~powershell
.\build\first\omnis.exe build .\examples\systems\작업연결.omni .\build\channels.elf --rv64-virt --task 주함수 --trace-switches --stats
~~~

[작업 간 연결 안내](docs/implementation/VIRT-CHANNELS.md)의 예제는 256개 값을 한 칸과 직접 전달로 차례로 보낸다. 일반 실행과 가상 기기에서 각각 검산값 62,570을 확인한다.

### 1-8. 고정된 공간에서 작업을 반복해 실행하기

[작업재사용.omni](examples/systems/작업재사용.omni)는 매번 새 작업을 시작하고 [작업유지.omni](examples/systems/작업유지.omni)는 한 작업으로 같은 256개 값을 보낸다. [재사용 및 비용 비교 안내](docs/implementation/VIRT-REUSE.md)에서 두 예제를 함께 실행할 수 있다. [연결 보존 검사](docs/implementation/VIRT-ROOTS.md)는 64개 자리가 모두 찼을 때 다시 쓸 수 있는 자리를 어떻게 확인하는지 설명한다.

[작업표 기다림 안내](docs/implementation/VIRT-TICKETS.md)에는 [저녁 준비](examples/tasks/저녁준비.omni)와 [작업표 공유](examples/systems/작업표공유.omni)를 같은 가상 기기에서 시험한 결과가 있다. 작업표 공유 예제의 검산값은 2,502,500이다.

### 1-9. 원하는 값만 받고 취소하기

[첫값만받기.omni](examples/systems/첫값만받기.omni)는 37을 받은 뒤 99를 보내려는 작업을 취소한다. [취소 안내](docs/implementation/VIRT-CANCEL.md)에서 일반 실행기와 가상 기기를 비교할 수 있다. 전환 간격 20가지를 쓰는 추가 검사에는 `--cancel-slices`를 지정한다.

### 1-10. 하위 작업을 마치고 자원 반납하기

[구역 종료와 문제 목록](docs/implementation/VIRT-SCOPES.md)에서는 [화면 닫기](examples/tasks/화면닫기.omni)와 [정리 순서](examples/tasks/정리순서.omni)를 사용한다. 구역 본문이 끝난 시점과 정리까지 마치고 결과를 공개한 시점을 따로 확인할 수 있다.

### 1-11. 실패 기록을 읽고 자리 돌려쓰기

[실패 표본 600개](examples/systems/문제기록재사용.omni)는 각 실패에 붙인 번호를 대조한다. [재현 안내](docs/implementation/VIRT-HISTORY.md)에서 일반 실행 결과와 가상 기기에서 자리를 회수한 두 시점을 확인할 수 있다.

### 1-12. 입력을 기다리며 계산하기

[입력과 계산](examples/systems/입력과계산.omni)을 같은 원문으로 일반 실행기와 가상 기기에서 시험한다. [세 바이트 바꿔 보기](docs/implementation/VIRT-INPUT.md)에서 `--uart-in`으로 한 시작 작업에 직렬 입력을 연결하고, 요청을 늦게 보내도 다른 작업이 먼저 끝나는지 확인한다.

### 1-13. 한 바이트씩 답하기

[누적값 응답](examples/systems/누적값응답.omni)의 같은 함수에 연습용 연결과 가상 기기의 직렬 장치를 번갈아 연결한다. [내가 보낸 숫자의 누적합 받기](docs/implementation/VIRT-OUTPUT.md)에서 송신 전용 `--uart-out`과 양방향 `--uart-io`를 비교하고 응답과 진단 기록을 따로 확인한다.

### 1-14. 작업 사이에 좌표와 좌우 표본 보내기

[게임 입력과 스테레오 표본](docs/implementation/VIRT-RECORDS.md)에서 같은 원문을 일반 실행기와 가상 기기로 대조한다. `--demo`는 기기의 응답을 칸 이름과 값으로 보여 준다. `--measure`는 좌표 96쌍을 따로 보내거나 한 묶음으로 보낼 때의 명령 실행 기록을 센다.

[녹음 조각과 큰 묶음](docs/implementation/VIRT-WIDE.md)에서 192비트 예제를 실행하고 큰 묶음의 보관과 취소를 확인한다. `tests/check_virt_wide.py`의 `--measure`는 64비트 두 개를 따로 보낼 때와 128비트로 함께 보낼 때를 대조한다.

### 1-15. 가상 기기에 읽기 전용 파일 연결하기

[파일에서 처리한 만큼만 이어 읽기](docs/implementation/FILE-RANGE.md)는 요청한 구간과 실제 조각 길이가 다를 때 쓰는 옴니스 부품이다. [녹음과 지형](examples/media/구간표본.omni)의 예제와 실행 명령으로 다음 위치, 미완성 표본과 합계를 확인할 수 있다. [조각 길이 제한](docs/implementation/BOUNDED-READ.md)을 쓰려면 `파일.조각읽기(표,위치,최대)`의 세 번째 입력에 양의 정수를 준다. 두 입력만 주면 기존처럼 한 번에 최대 4,096바이트다. 한 번에 받을 길이만 정하고 파일 접근 권한은 바꾸지 않는다.

[파일 위치 계산](docs/implementation/PORTABLE-POSITION.md) 부품으로 `파일위치::계산(기준:1,순번:번호,간격:4)`을 호출하면 0부터 세는 번호를 파일 위치로 바꾸고 범위를 넘으면 `실패("E_RANGE")`를 반환한다. [연결 예제](examples/files/레코드첫값.omni)는 파일 끝과 값 0도 구별한다. 이미 계산한 위치를 마지막에 검사하는 방식은 중간 곱셈에서 기기가 중단되는 경우를 막지 못한다.

[파일을 조각으로 건네기](docs/implementation/VIRT-FILE.md)에서 일반 실행기의 `--read-file`과 기기의 `--file-in`을 같은 원문으로 비교한다. 입력은 실행 파일과 별도로 준비한다. 기기에는 최대 16 MiB의 원본 전체를 한 번 올린다. `tests/check_virt_file.py`는 읽기 구역과 취소, 다른 작업의 동시 입력, 잘린 파일을 검사한다.

[읽기표 인계](docs/implementation/VIRT-HANDOFF.md)는 `--file-in`과 `--disk-in`에서 모두 지원한다. `tests/check_reader_handoff.py`는 표를 넘기는 시점과 취소의 순서를 구별한다. 인계를 쓰는 기기 프로그램은 `check-target --json`과 `build --stats`의 `readerLeases`에 표의 개수와 관리 영역 크기를 표시한다.

### 1-16. 메모리보다 큰 파일 읽기

[디스크 연결과 실행](docs/implementation/VIRT-DISK.md)에서는 `--disk-in 주함수`로 읽기 전용 파일 하나를 가상 기기에 연결한다. `--file-in`과 함께 쓸 수 없다. `tests/check_virt_disk.py`는 장치 응답과 손상, 조각 전달, 읽기 중 취소를 검사한다. QEMU를 지정하면 기기 메모리보다 큰 파일을 읽고 장치 요청 위치를 대조한다. 추가 검사 `--stress`에서는 완료 번호가 한 바퀴 돈 뒤까지 확인한다.

### 1-17. 가상 기기에서 목록을 만들고 건네기

[작업에 목록 전달하기](docs/implementation/VIRT-LISTS.md)는 입력 개수가 기동 후에 정해지는 경우와, 녹음 도중 받은 표본을 따로 계산하는 경우를 다룬다. `tests/check_virt_lists.py`로 저장 공간을 다시 쓰는 동안의 값 보존, 취소와 한도 초과를 검사한다. `--demo-hex "ff 01 03 05"`는 실제 직렬 응답을 보여 준다.

### 1-18. 긴 목록을 처리할 때 다른 작업이 기다리는 구간

[목록과 작업 전환](docs/implementation/VIRT-LATENCY.md)에서 이어서 복사하기, 비교 중 모름 보존, 취소, 공간 재사용을 검사한다. 기본 빌드 검사는 `tests/check_virt_latency.py`를 포함한다. 명령을 하나씩 기록하는 비교 실험은 같은 검사기의 `--measure`로 별도 실행한다.

### 1-19. 여러 함수에서 보관 중인 목록 확인하기

[회수 검사와 작업 전환](docs/implementation/VIRT-SCAN.md)에서 호출이 깊을 때의 지연, 같은 자리에 있는 서로 다른 목록, 작업 간 전달과 취소를 검사한다. 기본 빌드에 `tests/check_virt_scan.py`가 포함된다. 추가 실행은 `--stress`, 두 판본의 비교는 `--measure`와 `--baseline`으로 선택한다.

### 1-20. 작업이 사용할 목록 공간을 미리 확보하기

가상 기기 빌드에서 `--list-reserve 2`를 추가하면 목록 칸을 새로 쓸 수 있는 작업마다 처음 두 칸을 보장한다. 전체 64칸 안에서 예약한다. 새 작업을 시작할 때 보장할 자리가 없으면 그 작업은 시작 실패를 반환한다. 옵션을 생략하면 기존 공유 방식을 사용한다.

[파형 차이 예제와 측정](docs/implementation/VIRT-RESERVE.md)에 명령과 조건별 비용이 있다. 기본 검사에 `tests/check_virt_reserve.py`가 포함된다. `--stress`는 동시 실행과 직렬 입출력, `--measure`는 같은 작업에서 예약을 켜고 끈 경우를 비교한다.

### 1-21. 작업에서 값의 유무까지 돌려받기

[첫 바이트 예제](examples/rv64/선택반환.omni)는 파일 끝과 실제 값 0을 구별한다. [작업 결과의 형식과 재검사](docs/implementation/TASK-STATES.md)에 기기 출력과 정확한 시험 범위를 적었다. 기본 검사는 두 방식의 파일 입력, 상태 전달과 실패 사유를 대조한다. 전체 바이트 검사는 선택해서 실행한다.

```powershell
./build/first/omnis.exe check-target examples/rv64/선택반환.omni --rv64-virt --file-in 주함수 --json
```

### 1-22. 여러 작업의 출력을 다음 작업에 넘기기

[두 바이트 예제](examples/rv64/선택전달.omni)는 두 읽기 작업이 값을 돌려주면 조립 작업을 시작한다. [입력과 실패 사유 검증](docs/implementation/TASK-INPUTS.md)에 인자 순서, 두 실행 환경의 지원 범위, 임시 결과를 사용할 때의 제한과 추가 검사 방법을 적었다.

```powershell
./build/first/omnis.exe check-target examples/rv64/선택전달.omni --rv64-virt --disk-in 주함수 --json
```

[밝기 예제](examples/rv64/선택연결.omni)는 두 차례의 응답을 받는다. 첫 응답이 ‘없음’이면 75를 유지하고 다음 응답이 0이면 불을 끈다. 합계는 `성공(75)`다. [전달과 취소 검사](docs/implementation/CHANNEL-CHOICES.md)에서 아직 기다리는 경우와 닫힌 뒤 남은 값도 다룬다.

```powershell
./build/first/omnis.exe run ./examples/rv64/선택연결.omni
```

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

### 3-1. 바꿀 값과 유지할 값을 함께 검토하기

[자리 요금 실습](examples/review/자리요금.omni)에서 실내와 테라스는 이름이 같은 요금 함수를 따로 쓴다. 아래 명령은 모델이나 네트워크 없이 옴니스 실행기로 사본을 시험한다. Python 3.11 이상과 앞에서 빌드한 실행기가 필요하다.

```powershell
python -B -X utf8 .\src\tools\guard_demo.py
```

요금 입력에서 Enter를 누르면 500원이다. 사람 수가 0명, 1명, 8명인 경우를 두 장소에서 각각 확인한다. 마지막에 Enter를 누르면 취소된다. `저장`이나 `save`를 입력하면 `build/seat-example/reviewed.ons`에 새 사본을 만든다. 기존 파일이 있으면 보존한다. 다시 실습할 때는 `--folder .\build\seat-second`처럼 새 폴더를 지정할 수 있다.

```powershell
.\build\first\omnis.exe run .\build\seat-example\reviewed.ons
.\build\first\omnis.exe run .\build\seat-example\reviewed.ons 테라스요금 --arg 8
```

500원으로 저장했다면 주함수는 `[0, 500]`, 테라스의 8인 일행은 `500`이다. [유지 조건](src/stdlib/contracts/유지계약.omni)은 바꾸지 않을 예시를 구분한다. 직접 수정으로 재시도했을 때도 원래 상태와 대조하는 부분은 [편집 도구](src/tools/guard_review.py)가 맡는다.

### 3-2. 고객과 주문을 두 표로 조회하기

[주문 명단](examples/data/주문명단.omni)은 [고정한 판본](examples/data/관계.lock)의 [관계 모듈](src/stdlib/relations/관계.ons)을 불러온다. 원문 실행과 빌드 후 실행 모두 외부 데이터베이스가 필요 없다.

```powershell
.\build\first\omnis.exe run .\examples\data\주문명단.omni --lock .\examples\data\관계.lock --library .\src\stdlib\relations\관계.ons
.\build\first\omnis.exe build .\examples\data\주문명단.omni .\build\first\주문명단.obc --lock .\examples\data\관계.lock --library .\src\stdlib\relations\관계.ons
.\build\first\omnis.exe run .\build\first\주문명단.obc
```

기대 결과는 `성공([있음(0), 없음, 있음(3500), 있음(1200)])`이다. [예제 설명과 전체 검사](docs/implementation/RELATIONS.md)에 정렬과 결합 방식, 행한도, 기본키와 외래키 오류를 정리했다.

### 3-3. 고객별 결제 금액과 승인 대기 건수 확인하기

[결제 요약](examples/data/결제요약.omni)은 고객별로 결제 여부를 확인한 뒤 금액을 합한다. [두 모듈의 판본](examples/data/결제.lock)을 고정했다.

```powershell
.\build\first\omnis.exe run .\examples\data\결제요약.omni --lock .\examples\data\결제.lock --library .\src\stdlib\relations\관계.ons --library .\src\stdlib\aggregate\집계.ons
```

고객 30의 합계는 4,701원이고 결제 여부를 모르는 주문은 한 건이다. [집계 안내](docs/implementation/AGGREGATE.md)에서 승인 여부가 불분명할 때 조회를 중단하는 방법과 전체 검사 절차를 볼 수 있다.

같은 내역을 [쉼표로 구분한 표](examples/data/결제표.omni)로 받으려면 `오늘표`를 실행한다. 합계 0원은 `0`, 금액 없음은 빈칸으로 쓰고, 결제 여부를 모르는 주문은 별도로 센다. `run`은 글자 값을 돌려주고 파일을 쓰지 않는다.

```powershell
.\build\first\omnis.exe run .\examples\data\결제요약.omni 오늘표 --source .\examples\data\결제표.omni --source .\src\stdlib\numbers\정수쓰기.omni --lock .\examples\data\결제.lock --library .\src\stdlib\relations\관계.ons --library .\src\stdlib\aggregate\집계.ons
.\build\first\omnis.exe run .\src\stdlib\numbers\정수쓰기.omni 수표기::정수쓰기 --arg -100000000000000000000
```

일반 실행기에서 `글자.수에서(26/20)` 또는 `text.from_number(26/20)`의 결과는 글자 `"13/10"`이다. 정수와 분수를 받아 약분하고, 분모가 1이면 분모를 쓰지 않는다. 소수로 반올림하지 않는다. 선택값의 없음과 관측값의 미확인은 먼저 대조해서 처리한다. 이 연산을 쓰는 원문·패키지·실행 파일과 아래 정수쓰기 원문에는 새 실행기가 필요하다. RISC-V용 제작은 지원하지 않는다.

[정수쓰기](src/stdlib/numbers/정수쓰기.omni)의 영어 이름은 `수표기::format_integer`다. 음수의 부호를 유지하며 앞에 불필요한 0을 붙이지 않는다. 두 번째 예제는 `성공("-100000000000000000000")`을 돌려준다.

**계산 결과를 새 파일로 저장하기**　다음 명령은 결제표 프로그램을 제작하고 저장할 경로와 내용을 보여 준다. 별도의 입력 자료 파일은 필요 없다. 이 단계에서는 CSV 파일이 생기지 않는다.

```powershell
$exe = '.\build\first\omnis.exe'
$dir = New-Item -ItemType Directory -Path (Join-Path build "결제-$([guid]::NewGuid())")
$program = Join-Path $dir '결제.obc'
& $exe build examples/data/결제요약.omni $program --source examples/data/결제표.omni --source src/stdlib/numbers/정수쓰기.omni --lock examples/data/결제.lock --library src/stdlib/relations/관계.ons --library src/stdlib/aggregate/집계.ons
if ($LASTEXITCODE) { throw '제작 실패' }
$out = Join-Path $dir '결제표.csv'
$request = @($program, '--result', '오늘표', '--out', $out)
$review = & $exe plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE) { throw '미리보기 실패' }
$out
$review.plan.preview
```

경로와 네 고객의 내역을 확인한 뒤 같은 창에서 아래 명령을 실행한다. 예상 크기는 118바이트다. [저장 규칙](docs/implementation/STREAM-BYTES.md#계산한-결과만-저장하기)에 따라 내용이나 경로가 바뀌면 다시 미리보기를 해야 한다. 기존 파일은 바꾸지 않는다.

```powershell
& $exe save-stream @request --expect $review.ticket
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @request --expect $review.ticket
if ($LASTEXITCODE) { throw '파일 대조 실패' }
```

**큰 주문표를 한 건씩 변환하기**　[주문표](examples/data/주문표.omni)는 고객별 합산과 달리 같은 고객의 주문도 입력 순서대로 한 줄씩 쓴다. 다음 예제는 4,096건의 환불 자료를 만든다. 실제 파일은 UTF-8로 첫 행에 `고객,결제,금액`을 적는다. 고객은 정수, 결제는 `승인`·`대기`·`취소` 중 하나, 금액은 정수 또는 빈칸이다. 탭으로 나눈 입력은 `--tsv`를 쓴다. 이 예제의 출력은 항상 CSV다.

```powershell
$exe = '.\build\first\omnis.exe'
$dir = New-Item -ItemType Directory -Path (Join-Path build "주문-$([guid]::NewGuid())")
$program = Join-Path $dir '주문표.obc'
& $exe build --inputs 고객표.omapp $program
if ($LASTEXITCODE) { throw '제작 실패' }
$orders = Join-Path $dir '주문.csv'
@('고객,결제,금액'; foreach ($n in 1..4096) { "$n,승인,-35" }) | Set-Content -LiteralPath $orders -Encoding utf8NoBOM
$out = Join-Path $dir '보고서.csv'
$request = @($program, '--csv', '주문시작', '주문처리', '주문완료', '--read-file', $orders, '--out', $out)
$review = & $exe --run-memory 64KiB plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
$out
$review.plan
```

`rows`와 `summary`가 모두 4096이고 `outputBytes`가 72682인지 확인한다. 같은 창에서 위의 `save-stream`과 `verify-stream` 두 명령을 사용한다. 두 명령에도 `$exe` 뒤에 `--run-memory 64KiB`를 지정할 수 있다. [행 처리 규칙과 실패 시 동작](docs/implementation/STREAM-BYTES.md#표를-한-행씩-변환하기)을 참고한다.

**고객별로 한 줄씩 저장하기**　[고객표](examples/data/고객표.omni)는 위에서 만든 `$program`을 그대로 쓴다. 주문에 등장한 고객만 집계한다. 고객 번호가 작아지면 `E_GROUP_ORDER`와 해당 기록 번호를 알리고 중단한다. 주문이 없는 고객까지 포함하려면 앞의 고객 명단을 사용하는 `결제집계`를 쓴다.

```powershell
$sorted = Join-Path $dir '고객순.csv'
@('고객,결제,금액'; foreach ($n in 1..4096) {
    "$n,승인,3500"
    "$n,취소,9"
    "$n,대기,"
    "$n,승인,-35"
}) | Set-Content -LiteralPath $sorted -Encoding utf8NoBOM
$out = Join-Path $dir '고객별.csv'
$request = @($program, '--csv', '고객시작', '고객처리', '고객완료', '--read-file', $sorted, '--out', $out)
$review = & $exe --run-memory 64KiB plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
$out
$review.plan
```

`rows`는 주문 16,384건, `summary`는 고객 4,096명이다. 확인 후 위의 저장과 대조 명령을 같은 창에서 실행한다. `Get-Content -LiteralPath $out -Tail 1`로 마지막 고객을 보면 `4096,3465,1,4,2,2`가 나온다. 승인 3,500원에 환불 −35원을 더한 금액이 3,465원이고 대기 한 건은 따로 센다.

**주문이 뒤섞여 있을 때**　같은 고객표 프로그램에서 아래 세 함수를 선택한다. 고객별 누계만 남기고 마지막에 고객 번호순으로 정렬한다. 입력이 이미 고객순이면 위의 `고객시작` 방식이 더 적은 메모리를 사용한다.

```powershell
$items = Join-Path $dir '섞인주문.csv'
@('고객,결제,금액', '1,승인,800', '2,대기,', '1,승인,-35') |
    Set-Content -LiteralPath $items -Encoding utf8NoBOM
$out = Join-Path $dir '미정렬집계.csv'
$request = @($program, '--csv', '미정렬시작', '미정렬처리', '미정렬완료', '--read-file', $items, '--out', $out)
$review = & $exe --run-memory 1MiB plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
$review.plan
```

앞에서 사용한 `save-stream`과 `verify-stream`에도 같은 `--run-memory 1MiB`를 사용한다. 고객 1의 합계는 765원이고 고객 2의 합계는 비어 있다. 고객 2의 대기 건수는 1이다. 고객 수가 많아질수록 누계를 찾는 일과 마지막 정렬·출력 비용이 커진다. 주문 4,096건에 고객 512명은 1MiB에서 확인했다. 이 방식은 모두 다른 고객 4,096명을 역순으로 넣으면 16MiB에서도 마감 도중 계산 한도를 넘는다.

**고객이 많고 주문 순서가 뒤섞일 때**　[색인 집계](examples/data/고객색인.omni)는 주문을 읽을 때 고객별 출력 줄을 갱신해 두고, 마지막에는 고객 번호순으로 이어 쓴다. 위에서 만든 `$program`과 `$items`를 그대로 쓸 수 있다.

```powershell
$out = Join-Path $dir '색인집계.csv'
$request = @($program, '--csv', '색인시작', '색인처리', '색인완료', '--read-file', $items, '--out', $out)
$review = & $exe --run-memory 8MiB plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE) { throw '계획 계산 실패' }
$review.plan
```

저장과 대조에도 같은 `--run-memory 8MiB`를 쓴다. 역순 4,096명으로 확인한 예산이다. 고객별로 누계와 출력 줄을 보관하므로 고객이 적고 같은 사람이 반복되면 `미정렬시작`이 유리할 수 있다. 입력이 이미 정렬돼 있으면 `고객시작`을 쓴다.

다른 앱에서도 [정수색인](src/stdlib/groups/정수색인.omni)을 원문으로 추가할 수 있다. `정수색인::시작()`에서 출발해 `등록` 성공값의 `다음`을 이어 쓴다. 새 키에 1부터 순번을 주고, 같은 키에는 기존 순번과 `신규:거짓`을 돌려준다. `조회`는 키가 없으면 `성공(없음)`이다. 30, 10, 30을 등록하면 순번은 1, 2, 1이고 `순서`는 키가 작은 것부터 순번을 모아 `[2, 1]`을 돌려준다.

**조건에 맞는 고객만 집계하기**　[선별고객.omapp](선별고객.omapp)은 순서가 섞인 주문에서 원하는 행만 골라 고객 번호순으로 집계한다. 아래는 위에서 정한 `$exe`, `$dir`, `$orders`로 승인 건만 모으는 예시다. `summary`는 선택된 고객 수다.

```powershell
$selected = Join-Path $dir '선별.obc'
& $exe build --inputs 선별고객.omapp $selected
if ($LASTEXITCODE) { throw '제작 실패' }
$job = @($selected, '--csv', '선별시작', '선별처리', '선별완료', '--read-file', $orders, '--out', (Join-Path $dir '승인.csv'))
$terms = @('--arg', '[검색::일치(열:"결제",내용:"승인")]')
$review = & $exe --run-memory 8MiB plan-stream @job @terms | ConvertFrom-Json
if ($LASTEXITCODE) { throw '미리 보기 실패' }
$review.plan
& $exe --run-memory 8MiB save-stream @job --expect $review.ticket @terms
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe --run-memory 8MiB verify-stream @job --expect $review.ticket @terms
if ($LASTEXITCODE) { throw '대조 실패' }
```

여러 조건은 목록에 쉼표로 넣는다. 원래 칸의 글자가 모든 조건과 일치해야 한다. `03`과 `3`은 여기서 구별한다. 빈 조건 목록, 같은 열의 반복, 없는 열은 거절한다. 머리글과 행 폭은 표 전체에서 확인하고, 고객 번호·상태·금액은 선택한 주문만 해석한다. 일치한 주문이 없으면 머리글만 저장한다. 조건을 바꾸면 새 출력 경로와 확인표를 쓴다.

**함수 분리 전후에 같은 주문표 비교하기**　위 `$orders`와 승인 조건을 한 번 지정하면 원래 앱과 분리한 앱을 기본 한도와 8 MiB에서 각각 실행한다. 저장 단계는 생략할 수 있다.

```powershell
$comparison = @('--table-stream-case', '선별시작', '선별처리', '선별완료', 'csv', $orders, $terms[1])
.\refactor.ps1 선별고객.omapp extract 고객합산 총액 합산액 @comparison --run-memory 8MiB --usage --exe $exe
if ($LASTEXITCODE) { throw '분리 비교 실패' }
```

`csv` 자리에 `tsv`를 쓰면 탭으로 구분한 표를 읽는다. 기록 한도는 기존 변환과 같은 1 MiB다. 변환 파일은 만들지 않는다. `--out`을 주면 검증을 통과한 원문 사본을 새 폴더에 쓴다. 앱이 실패를 반환하면 그때까지의 출력과 실패 단계, 원문 위치도 대조한다. 단독 `.omni`에서도 표 변환 예시와 함께 앱 원문 편집을 지원하는 단계만 지정하면 원래 배치를 유지하는 경로를 자동으로 쓴다. 처리 함수가 실패를 반환한 문장이 달라지면 저장을 거절한다. 옮긴 계산식의 위치는 `change.movedValue`에서 따로 확인한다.

**상품명과 메모가 있는 견적표 만들기**　[견적표](examples/data/견적표.omni)는 `상품,수량,단가,메모` 순서의 자료에 `금액` 칸을 붙인다. 수량은 양의 정수, 단가는 0 이상의 정수다. 상품명·수량·단가가 비면 중단한다. 원래 네 칸의 글자를 보존하며 수량과 단가의 곱을 더해 `summary`로 돌려준다.

```powershell
$exe = '.\build\first\omnis.exe'
$dir = New-Item -ItemType Directory -Path (Join-Path build "견적-$([guid]::NewGuid())")
$program = Join-Path $dir '견적표.obc'
& $exe build --inputs 견적표.omapp $program
if ($LASTEXITCODE) { throw '제작 실패' }
$items = Join-Path $dir '상품.csv'
@('상품,수량,단가,메모', '"케이블, 2m",2,3500,"오전 ""우선""', '배송"', '거치대,1,0,') |
    Set-Content -LiteralPath $items -Encoding utf8NoBOM
$out = Join-Path $dir '견적.csv'
$request = @($program, '--csv', '견적시작', '견적처리', '견적완료', '--read-file', $items, '--out', $out)
$review = & $exe plan-stream @request | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.rows -ne 2 -or $review.plan.summary -ne '7000') { throw '계산 확인 실패' }
& $exe save-stream @request --expect $review.ticket
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @request --expect $review.ticket
if ($LASTEXITCODE) { throw '대조 실패' }
Import-Csv -LiteralPath $out
```

첫 상품은 `케이블, 2m` 한 칸이고 메모는 두 줄이다. `--tsv`로 탭으로 나눈 자료도 읽을 수 있다. 견적표의 출력은 항상 CSV다.

**분수·소수 단가를 쓸 때**　같은 프로그램에서 위의 세 함수 이름을 각각 `분수견적시작`, `분수견적처리`, `분수견적완료`로 바꾼다. 수량은 양의 정수 그대로다. 단가에 0 이상의 정수·분수·소수·십진 지수 표기를 쓸 수 있다. 수량이 3일 때 단가 `1/3`은 금액 `1`, `0.750`은 `9/4`이며 둘의 합계는 `13/4`다. 원래 단가 표기는 보존한다. 입력이나 함수를 바꿨으면 새 경로로 다시 미리 보고 새 확인표로 저장한다. 빈 단가·음수·0인 분모와 [수 읽기 한도](docs/implementation/NUMBER-READER.md)를 넘는 표기는 거절한다.

**금액을 십진수로 보고 싶을 때**　세 함수를 `분수견적시작`, `십진견적처리`, `십진견적완료`로 지정한다. 위 두 상품의 금액은 `1`과 `2.25`, 합계는 `3.25`로 표시한다. 계산에 쓴 단가 `0.750`은 원래대로 저장한다. 이전 확인표를 다시 대조할 때는 원래 앱 실행 파일과 함수를 쓴다.

**열 순서가 다른 견적**　위의 제작 명령에서 [열견적표.omapp](열견적표.omapp)을 쓰고 새 실행 파일과 출력 경로를 정한다. 세 함수는 `열견적시작`, `열견적처리`, `열견적완료`다. 십진 표시에는 첫 함수만 `십진열견적시작`으로 바꾼다. 분수 견적과 같은 단가를 받는다. `단가,상품,메모,수량`에 `1.25,장갑,,03`을 주면 원래 순서와 글자를 보존하고 끝에 `15/4` 또는 `3.75`를 붙인다. 열 순서나 정수 단가를 엄격하게 제한할 때는 기존 견적표를 쓴다.

**견적에 다른 열도 남기기**　고객이나 주문 번호 같은 열을 보존하려면 첫 함수만 `확장견적시작` 또는 `십진확장견적시작`으로 바꾼다. 상품·수량·단가·메모는 여전히 필수다. 입력 열을 모두 같은 순서로 쓰고 금액을 덧붙인다. 이름이 비거나 중복된 열, 기존 금액 열이 있으면 거절한다.

**다른 표의 순서 바꾸기**　[열정리.omapp](열정리.omapp)은 모든 칸을 글자로 보존해 새 CSV에 쓴다. 예를 들어 위에서 정한 `$exe`, `$dir`로 탭 입력을 [고객표](고객표.omapp) 순서에 맞춘다. 쉼표 입력은 `--csv`를 쓴다. 미리 보기의 `summary`는 머리글을 뺀 행 수다.

```powershell
$sorter = Join-Path $dir '열정리.obc'
& $exe build --inputs 열정리.omapp $sorter
if ($LASTEXITCODE) { throw '제작 실패' }
$table = Join-Path $dir '고객.tsv'
@("금액`t고객`t결제", "`t1`t대기", "0`t2`t승인") | Set-Content -LiteralPath $table -Encoding utf8NoBOM
$job = @($sorter, '--tsv', '정리시작', '행정리', '정리완료', '--read-file', $table, '--out', (Join-Path $dir '정리.csv'))
$order = @('--arg', '["고객","결제","금액"]')
$review = & $exe plan-stream @job @order | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.summary -ne '2') { throw '행 수 확인 실패' }
& $exe save-stream @job --expect $review.ticket @order
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @job --expect $review.ticket @order
if ($LASTEXITCODE) { throw '대조 실패' }
```

순서를 바꾸면 새 출력 경로와 확인표를 쓴다. 기본 열 견적과 열 정리는 열 이름을 공백까지 그대로 비교하고 빈 이름, 중복, 누락, 추가 열을 거절한다. 다른 앱에서는 [열배치](src/stdlib/groups/열배치.omni)와 [모으기](src/stdlib/groups/모으기.omni)를 함께 넣고 `모으기::열배치`가 돌려준 순서를 같은 표의 각 행에 `모으기::열맞추기`로 적용한다.

열이 많아 계산 한도를 넘으면 [열정리](열정리.omapp)의 `정리시작` 대신 `색인정리시작`을 쓴다. [열색인](src/stdlib/groups/열색인.omni)은 `모으기::열색인(머리)`로 이름별 위치를 준비하고 `모으기::색인배치(색인:기준,순서:순서)`로 같은 열 순서 자료를 만든다. [글자색인](src/stdlib/groups/글자색인.omni)을 준비하는 데 메모리가 더 들므로 작은 표에서는 기존 방식을 권한다.

**필요한 열만 저장하기**　위의 표에서 결제가 승인된 행의 고객과 금액만 남긴다. 결제 열은 조건에만 쓰고 결과에는 넣지 않는다. 출력은 입력 순서를 따른다. `rows`는 읽은 자료 행 수이고 `summary`는 저장할 자료 행 수다.

```powershell
$pick = @($sorter, '--tsv', '조건선택시작', '선택처리', '선택완료',
          '--read-file', $table, '--out', (Join-Path $dir '승인.csv'))
$filters = @('--arg', '["고객","금액"]', '--arg', '[검색::일치(열:"결제",내용:"승인")]')
$review = & $exe plan-stream @pick @filters | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.summary -ne '1') { throw '선택 결과 확인 실패' }
& $exe save-stream @pick --expect $review.ticket @filters
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @pick --expect $review.ticket @filters
if ($LASTEXITCODE) { throw '대조 실패' }
```

[열 선택](src/stream/열선택.omni)은 모든 조건의 글자가 일치하는 행을 쓴다. 맞는 행이 없으면 머리글만 쓴다. 조건 목록은 비워 둘 수 없다. 모든 행이 필요하면 첫 함수를 `선택시작`으로 바꾸고 첫 번째 `--arg`와 열 목록만 넘긴다. 출력 열은 한 개 이상이어야 한다. 같은 열을 두 번 출력하거나 같은 열에 조건을 두 번 걸 수 없다.

다른 앱에서는 `모으기::열색인(머리)` 결과로 `모으기::선택배치(색인:기준,순서:순서)`를 한 번 실행하고 각 원본 행에 `모으기::열고르기(행:행,배치:배치)`를 적용한다. `위치들`은 선택 순서대로 읽을 원본 열 번호다. `목적지들`은 원본의 모든 열에 대응하며 선택에서 빠진 열의 값은 0이다.

일반 실행기에서 `글자.정확소수(13/10)` 또는 `text.exact_decimal(13/10)`은 글자 `1.3`을 돌려준다. 정수는 정수 그대로, 끝나지 않는 소수는 `1/3`처럼 약분한 분수로 쓴다. 소수점 아래 4,095자리나 앞의 0을 포함한 전체 숫자 4,096자리를 넘겨도 분수로 둔다. 반올림하지 않는다. 계산·메모리 한도는 그대로 적용된다. `글자.수에서`의 기존 표기와 패키지 저장 규칙은 같다. 새 연산을 쓴 앱에는 새 실행기가 필요하다.

다른 앱에서는 [표쓰기](src/stdlib/rows/표쓰기.omni)를 원문에 추가한다. `표쓰기::쉼표행`(`csv_row`)과 `표쓰기::탭행`(`tsv_row`)은 `목록<글자>`를 받아 `결과<글자,글자>`를 돌려준다. 모든 칸을 따옴표로 감싸고 내부 따옴표를 두 번 쓰며 줄 끝에 CRLF를 붙인다. `[""]`는 비어 있는 한 칸이고 `[]`는 열이 없어 `E_ROWS_COLUMNS`로 실패한다. 고정된 양식에 외부 글자 한 칸만 넣을 때는 `표쓰기::인용칸`(`quoted_field`)에 글자를 건넨다. 같은 따옴표 규칙을 적용해 `결과<글자,글자>`로 돌려주며 구분자와 줄 끝은 붙이지 않는다. 큰 표는 한 행씩 처리한다. 한 행의 계산 한도를 넘으면 `E_RESOURCE`로 중단한다.

일반 실행기에서 `글자.하나찾기("한글,끝",",;")` 또는 `text.find_any("한글,끝",",;")`는 `있음(6)`을 돌려준다. 쉼표와 쌍반점 중 먼저 나온 쉼표 앞에 UTF-8로 6바이트가 있다. 위치는 0부터 센다. 각각의 유니코드 코드값을 그대로 비교하며 후보가 비거나 일치하는 문자가 없으면 `없음`을 돌려준다. 이 연산을 쓴 명령 파일은 이 연산 도입 전 실행기에서 `E_OBC`로 거절된다.

`글자.구분전까지("한둘🎧셋",3,"🎧")`와 `text.take_until("한둘🎧셋",3,"🎧")`은 `있음("둘")`을 돌려준다. 처음을 0으로 센 UTF-8 바이트 위치부터 후보 중 하나가 처음 나타나기 직전까지 읽는다. 후보가 비거나 일치하지 않으면 나머지를 모두 돌려준다. 시작이 글 끝이거나 곧바로 구분 문자를 만나면 `있음("")`, 음수·끝 너머·한 문자 중간이면 `없음`이다. 일반 실행기에서 지원하고 RISC-V 두 대상은 해당 식에서 `E_RV_OP`로 거절한다.

`글자.교체(원문,찾을글,새글)` 또는 `text.replace`는 일반 실행기에서 `결과<글자,글자>`를 돌려준다. 왼쪽부터 정확히 일치하는 부분을 겹치지 않게 바꾼다. `글자.교체("aaaaa","aa","b")`는 `성공("bba")`다. 새로 넣은 글자는 다시 찾지 않는다. 새글이 비면 삭제하고, 찾을글이 비면 `실패("E_EMPTY")`다. 유니코드 표기를 자동으로 통일하지 않는다. 긴 결과에도 기존 메모리·계산 한도가 적용된다.

### 3-4. 주문을 두 건씩 넘겨 보기

[주문 쪽 조회](examples/data/주문쪽.omni)는 [쪽 조회가 추가된 관계 모듈 판본](src/stdlib/relations/관계-쪽조회.ons)을 쓴다. 8번과 9번 예제는 기존 판본을 그대로 사용한다.

```powershell
.\build\first\omnis.exe run .\examples\data\주문쪽.omni --lock .\examples\data\주문쪽.lock --library .\src\stdlib\relations\관계-쪽조회.ons
.\build\first\omnis.exe run .\examples\data\주문쪽.omni 도중변경 --lock .\examples\data\주문쪽.lock --library .\src\stdlib\relations\관계-쪽조회.ons
```

첫 명령은 금액이 같은 주문을 두 건씩 넘길 때의 결과를 보여 준다. 둘째 명령에서는 첫쪽을 읽은 뒤 주문표가 바뀐다. 이어 읽은 주문 번호는 `[32, 33]`이고 새로고침한 첫쪽은 `[35, 11]`이다. [정렬 기준과 책갈피의 적용 범위](docs/implementation/PAGINATION.md)를 참고한다.

### 3-5. 같은 번호를 쓰는 고객과 상품 구분하기

[주문 장부 예제](examples/data/주문장부.omni)에서 고객과 상품은 모두 10번이다. 아래 호출은 매번 처음부터 예제 장부를 메모리에 만들어 실행한다. 실제 파일에 주문이나 삭제 이력을 기록하지 않는다.

```powershell
$app = '.\examples\data\주문장부.omni'
$link = @('--lock', '.\examples\data\장부.lock', '--library', '.\src\stdlib\rows\행관리.ons')
.\build\first\omnis.exe run $app 주함수 @link
.\build\first\omnis.exe run $app 상품삭제 @link
.\build\first\omnis.exe run $app 주문취소 @link
.\build\first\omnis.exe run $app 중복접수 @link
```

첫 실행에서는 주문 71번에 상품 연결만 남는다. 둘째에서는 이 주문 때문에 상품 삭제가 거절된다. 셋째에서는 상세와 주문이 함께 삭제된다. 마지막은 같은 접수번호를 두 번 쓰려 할 때 판본과 유일성을 차례로 검사한다. [행 관리 설명과 전체 검사 방법](docs/implementation/ROWS.md)을 참고한다.

### 3-6. 이체 도중 실패와 취소 확인하기

[이체 실습](examples/data/이체.omni)은 세 계좌의 잔액을 100, 30, 0으로 두고 시작한다. 실행할 때마다 장부를 새로 만든다. 계좌마다 최대 120까지 보유할 수 있다. 이체 알림은 장부에 등록만 한다.

```powershell
$app = '.\examples\data\이체.omni'
$link = @('--lock', '.\examples\data\이체.lock', '--library', '.\src\stdlib\rows\행관리-거래연결.ons')
.\build\first\omnis.exe run $app 주함수 @link
.\build\first\omnis.exe run $app 한번 --arg 95 @link
.\build\first\omnis.exe run $app 경합 --arg 70 --arg 45 @link
.\build\first\omnis.exe run $app 취소시점 --arg 거짓 @link
.\build\first\omnis.exe run $app 실시간 --arg '[1,2,3,5,0]' @link
```

순서대로 잔액은 `[60, 70, 0]`, `[100, 30, 0]`, `[30, 100, 0]`, `[100, 30, 0]`, `[60, 70, 0]`이다. 둘째는 입금 한도 초과, 셋째는 두 번째 출금의 잔액 부족, 넷째는 확정 전 취소다. 마지막은 작업 간 연결로 대기하던 72번을 취소해 71번만 확정한다. [거래 규칙과 검사 범위](docs/implementation/TRANSACTIONS.md)에서 거래번호별 기록과 제어 신호를 확인한다.

### 3-7. 새 장부 파일에 기록하고 다시 열기

Windows x64, PowerShell 7.5에서 1번의 실행기를 먼저 만든 뒤 [저장 도구](build-storage.ps1)를 빌드한다. 아래 예제의 `build/store` 폴더와 `가게.odb`는 새 이름을 사용한다. 일반 사용 시 `-FaultTests`를 생략해도 된다. 이 옵션은 별도의 시험용 실행 파일을 추가로 만든다.

```powershell
.\build-storage.ps1 -ZigPath 'C:\zig\zig.exe' -FaultTests
$db = '.\build\가게.odb'
.\src\tools\저장이체.ps1 -장부 $db -개설
.\src\tools\저장이체.ps1 -장부 $db -거래번호 71 -출금 1 -입금 2 -금액 40
.\src\tools\저장이체.ps1 -장부 $db -조회
.\src\tools\저장이체.ps1 -장부 $db -거래번호 71 -출금 1 -입금 2 -금액 40
```

잔액은 `[100, 30, 0]`에서 `[60, 70, 0]`이 된다. 마지막 재접수에서 `저장판`은 1이고 알림 번호는 71 하나다. `-거래번호`는 한 번 정한 요청에 계속 같은 값을 사용한다. 이미 사용한 번호에 다른 금액을 넣으면 거절한다. 다른 경로로 빌드한 경우 `-실행기`에 실행기 파일, `-도구`에 저장 도구 폴더를 지정한다. [실습 코드](examples/data/저장장부.omni) · [저장 방식과 복구 시험](docs/implementation/STORAGE.md)

```powershell
.\build\store\omnis-store.exe backup $db .\build\가게-사본.odb
.\build\store\omnis-store.exe restore .\build\가게-사본.odb .\build\복원.odb
.\src\tools\저장이체.ps1 -장부 .\build\복원.odb -조회
python -B -X utf8 .\tests\check_storage.py --full
```

### 3-8. 계산을 분리하고 여러 호출처를 함께 바꾸기

Windows x64, PowerShell 7.3 이상, Python 3.11 이상과 1번에서 만든 실행기가 필요하다. Python 표준 라이브러리만 사용한다. 빌드 위치가 다르면 `--exe 실행기경로`를 붙인다.

```powershell
.\refactor.ps1 examples/refactor/02-고정번호.omni bundle 차이 비교값 --show --case 주함수 --case 차이 9 4
```

[차이 함수](examples/refactor/02-고정번호.omni)의 두 입력을 비교값으로 묶은 모습을 보여 준다. 주함수와 직접 호출한 차이 함수는 모두 전후에 5가 나와야 한다. 결과를 남기려면 같은 명령에 `--out build/비교사본`을 추가한다. 기존 파일을 보존하며 새 폴더에서 작업을 이어 갈 수 있다.

[공용 함수 분리](docs/implementation/SHARE.md)는 연결된 앱의 계산을 기존 패키지의 새 공개 함수로 옮긴다. `share`로 기준 앱의 계산을 고르고 `--also`로 같은 함수를 사용할 추가 위치를 지정한다.

[녹음 표본과 지형 행을 찾는 예제](docs/implementation/SEEK-SHARE.md)는 `파일위치::계산`을 사용한다. 기존 앱이 각각 가진 고정 폭 계산을 `share`로 옮기면 원래 앱이 계속 실패를 전파하거나 직접 처리한다. `--task-case`와 `--app-task-case`에 같은 파일을 변경 전후로 연결해 읽기 위치, 실패와 작업 이력을 검사한다.

[앱별 판본 유지](docs/implementation/KEEP-APP.md)는 공용 패키지를 바꿀 때 일부 앱을 기존 판본으로 함께 검사한다. `--workspace`에 `--list-apps`를 붙여 연결 범위를 먼저 살펴보고, 변경할 때 `--keep-app` 뒤에 유지할 앱의 상대 경로를 준다.

[읽기 전용 파일을 처리하는 앱](docs/implementation/FOLD-REFACTOR.md)은 `--fold-case`로 시작·누적·마무리 함수와 파일을 지정한다. 아래 명령은 함수 분리 전후에 줄바꿈 개수가 같은지 비교한다. 저장소의 입력 예제에는 19개가 있다.

```powershell
.\refactor.ps1 examples/files/줄바꿈세기.omni extract 완료 반환 결과만들기 --fold-case 시작 조각세기 완료 examples/files/공유표식위치.omni --usage
```

[표 예시](docs/implementation/ROW-REFACTOR.md)를 지정하면 읽은 칸과 행마다 바뀐 값도 비교한다. 아래 예제는 따옴표 안에 줄바꿈이 든 주문을 한 행으로 읽고, 4열과 자료 6행을 처리한 뒤 마지막 주문을 돌려준다. 탭으로 나뉜 파일은 `csv` 대신 `tsv`를 지정한다.

단독 `.omni`도 `--app-file 파일명`으로 조회·분리하면 바꾸는 식과 새 함수 외의 원문을 그대로 둔다. 기존 고정 ID를 보존하고 고정 ID가 없는 함수는 새 ID를 강제로 붙이지 않는다. 아래 명령에서 `--app-file 마지막행.omni`를 빼면 기존처럼 패키지로 변환하면서 모든 문장에 ID를 부여한다.

```powershell
.\refactor.ps1 src/tools/마지막행.omni extract 완료 반환 결과만들기 --app-file 마지막행.omni --rows-case 시작 갱신 완료 csv src/tools/주문현황.csv --run-memory 4KiB --usage
```

[동시 작업 예시](docs/implementation/TASK-REFACTOR.md)는 다른 작업을 기다리거나 값을 주고받는 함수에서 계산만 떼어 낼 때 사용한다. 아래 명령은 게임 입력에 담을 위치 계산을 분리한다. 한 차례에 32개와 1개씩 명령을 실행하고, 원본과 변경본의 전달값·작업 결과·사용량을 같은 조건끼리 비교한다. 추가 인자는 함수 이름 뒤에 붙인다.

```powershell
.\refactor.ps1 examples/tasks/게임입력전달.omni extract 입력보내기 시작점 초기위치 --task-case 주함수 --usage
```

[파일을 읽는 동시 작업](docs/implementation/TASK-FILE-REFACTOR.md)은 파일 이름을 정하고 해당 인자에 연결한다. 두 번 연 같은 파일에서 다른 읽기표를 넘기거나 같은 값이 있는 다른 위치를 읽으면 결과가 같아도 중단한다.

```powershell
.\refactor.ps1 examples/files/계산한표식위치.omni extract 표식읽기 보정 위치보정 --task-case 주함수 file:원본 --task-file 원본 examples/files/인사.txt --usage
```

[조각 보관 예산 비교](docs/implementation/CHUNK-REFACTOR.md)는 `--chunk-bytes`를 반복해 같은 편집을 여러 조건에서 확인한다. 파일에서 읽은 조각을 동시에 보관하는 공간의 한도다. 0을 지정하면 보관할 데이터가 있는 경우와 파일 끝을 구별할 수 있다. 예산을 생략하면 기존 동작을 유지한다. [작업 기록 순차 검사](docs/implementation/TASK-STREAM.md)는 편집기가 자동으로 사용한다. 임시 저장 공간이 부족하거나 기록이 누락되면 사본을 저장하지 않는다.

```powershell
.\refactor.ps1 examples/files/조각전달.omni extract 보내기작업 위치 처음위치 --task-case 주함수 file:원본 --task-file 원본 examples/files/인사.txt --chunk-bytes 49 --chunk-bytes 4144 --usage
```

이름이 같은 계산이 여러 곳에 있다면 [선택형 함수 분리](docs/implementation/REFACTOR.md)의 `guide`로 앞뒤 문장까지 보고 고른다. 번호를 입력하면 변경과 실행 결과를 보여 준다. 아래 명령은 마지막에 `저장`을 입력할 때만 새 폴더를 만든다. Enter로 취소할 수 있다.

```powershell
.\refactor.ps1 examples/refactor/05-값의출처.omni guide '가로길이와 세로길이를 「두변」 함수로 분리해줘.' --out build/두변사본
```

어떤 함수를 고를지 모르면 먼저 목록에서 입력과 호출 관계를 확인한다. 함수 하나를 펼쳐서 분리 후보를 볼 수도 있다. 두 명령은 사본을 저장하지 않는다.

```powershell
.\refactor.ps1 examples/refactor/04-구간.omni explore
.\refactor.ps1 examples/refactor/04-구간.omni explore 합계 --choices
```

옮길 값과 남길 부분을 알고 있으면 [요청 대조](docs/implementation/REFACTOR.md#9-3-1-12--계산-이름과-남길-범위를-대조하기)를 쓸 수 있다. 모델 없이 원문을 찾아 실행 결과까지 확인한다.

```powershell
.\refactor.ps1 examples/refactor/04-구간.omni assist '누적과 건수를 더하는 반복문만 「집계」 함수로 분리해줘. 추가 계산과 마지막 반환은 남겨줘.' --direct
```

계산 이름을 모두 모르면 [인화 예제](examples/refactor/05-값의출처.omni)에서 결과를 사용하는 문장을 기준으로 범위를 찾는다. 아래 두 미리보기는 각각 가로와 세로만, 또는 재단폭까지 함께 옮긴다. 면적과 반환은 그대로 둔다.

```powershell
.\refactor.ps1 examples/refactor/05-값의출처.omni assist '면적에 바로 들어가는 계산을 「치수」 함수로 분리해줘. 면적은 남겨줘.' --direct
.\refactor.ps1 examples/refactor/05-값의출처.omni block 인화 '@chain:면적' 치수 --show
```

선택 기능인 [로컬 AI 분리 제안](docs/implementation/REFACTOR.md)은 요청과 함수 목록, 선택한 함수의 본문을 지정한 모델에 전달한다. 아래 예제는 같은 컴퓨터의 Ollama 서비스와 설치된 qwen2.5-coder:7b를 사용한다. 도구가 모델을 설치하지 않는다. 모델이 필요 없는 기존 명령은 그대로 쓸 수 있다.

```powershell
.\refactor.ps1 examples/refactor/04-구간.omni assist '합계에서 반복 전체와 바로 다음 추가 계산을 가격계산 함수로 분리해줘. 마지막 반환은 남겨줘.' --local-model qwen2.5-coder:7b
```

여러 문장을 함수로 옮기려면 `block` 다음에 함수, 범위, 새 함수 이름을 쓴다. [구간 분리 예제](examples/refactor/04-구간.omni)는 반복부터 추가 계산까지 옮기며, 한도에 먼저 도달할 때와 음수를 먼저 만날 때를 검사한다.

```powershell
.\refactor.ps1 examples/refactor/04-구간.omni block 합계 반복..추가 가격계산 --case 주함수 --case 합계 '[2,-1]' 10 --case 합계 '[10,-1]' 10 --show
```

[같은 정수인 단가와 수량](docs/implementation/VALUE-TYPES.md)을 구별한다. 첫 명령으로 영향을 조회하고 다음 명령에서 주문과 청구를 함께 바꾼다. `--usage`로 [실행 비용](docs/implementation/USAGE.md)을 비교할 수 있다. `--no-growth`를 선택하면 실행 명령 수, 관측한 관리 메모리 최고치, 회수 횟수가 한 예시에서라도 늘 때 사본을 내놓지 않는다. 이전 실행기를 보관 중이면 새 폴더에 빌드한 뒤 `--exe`로 새 실행기를 지정한다.

```powershell
$p = 'examples/refactor/08-값의종류.omni'
.\refactor.ps1 $p explore 주문 --member 단가
.\refactor.ps1 $p value 주문 단가=원화 수량=개수값 메모=비고 --then value 청구 단가=@원화 수량=@개수값 --case 주함수 --case 청구 300 2 --usage --show
```

[입력 전달 실험](docs/implementation/INPUTS.md)은 같은 실행 명령 파일을 기본 방식과 포장 생략 방식으로 각각 실행해 대조한다. [녹음과 지형 파일을 검사](docs/implementation/FOLD-INPUTS.md)할 때도 `--fold-case`와 `--app-fold-case`에 `--unbox-inputs`를 추가할 수 있다. 이 옵션은 사본에 저장되지 않는다.

[결과를 그대로 돌려주는 호출](docs/implementation/CALL-STORAGE.md)은 조건이 맞으면 Windows 일반 실행기에서 자동으로 저장 공간을 재사용한다. 위 옵션과 독립적이다. `tests/check_call_storage.py`에서 호출 깊이와 오류 위치를, `tests/check_fold_inputs.py`에서 구조 변경 전후의 실행 한도를 확인한다.

[실행 예산과 출력 검사](docs/implementation/OUTPUT-BUDGET.md)는 먼저 끝났던 작업이 예산을 늘리면 중단되거나 값이 달라지는지 확인한다. `run-many --usage`의 계산 최고치와 `--memory-stats`의 출력까지 포함한 실행 최고치는 다를 수 있다. 빠른 확인은 `python -B -X utf8 tests/check_output_budget.py --exe $exe`로 한다. `--prior-exe`에 비교할 실행기를 주면 같은 명령 파일의 한도별 결과를, `--files`를 더하면 실제 녹음과 지형의 읽기 결과를 대조한다.

[작업 결과 전달 검사](docs/implementation/TASK-DELIVERY.md)도 이 명령에 포함된다. 기본 검사는 부모가 받은 목록·묶음, 작업 실패와 취소를 원문과 명령 파일에서 확인한다. `--prior-exe`와 `--files`를 함께 쓰면 이전 실행기와 정상 읽기, 자식 작업 중단, 실행기 중단을 구별해 비교한다.

일반·파일 누적·표·작업 예시에 `--run-memory 16KiB`를 주면 원본부터 각 편집 단계와 연결 앱을 같은 실행 예산으로 검사한다. [표](docs/implementation/ROW-LIMITS.md)와 [작업 예시](docs/implementation/TASK-LIMITS.md)는 기본 조건도 유지해 일찍 멈춘 두 결과가 우연히 같을 때를 검사한다. 실제 한도는 앱에 맞게 정한다. `--expect`로 저장할 때도 같은 값을 지정한다.

```powershell
.\refactor.ps1 examples/refactor/09-주기계산.omni value 이동후 속도=빠르기 --case 위치합 32000 2 --unbox-inputs
```

[할인 예제](examples/refactor/07-합치기.omni)에서 `주문`의 `합계`를 계산하는 자리만 골라 `할인액`의 본문을 넣는다. 마지막의 `합계`를 생략하면 주문 안의 두 호출에 모두 적용한다. [함수 합치기와 이전 ID 보존](docs/implementation/INLINE.md)

```powershell
.\refactor.ps1 examples/refactor/07-합치기.omni inline 할인액 주문 합계 --show
```

[주문 예제](examples/refactor/06-입력정리.omni)의 결제액에서 쓰지 않는 주문번호를 빼고 할인과 원가 순으로 받는 함수를 만든다. 주문번호 오류가 그대로 전달되는지도 함께 비교한다. [변경할 호출과 유지할 호출](docs/implementation/REFACTOR.md#9-3-1-15--쓰지-않는-입력을-빼고-순서-바꾸기)

```powershell
.\refactor.ps1 examples/refactor/06-입력정리.omni signature 결제액 금액계산 --drop 주문번호 --order 할인 원가 --case 주함수 --case 주문 0 --case 주문 7 --case 결제액 43 257 12 --show
```

아래는 [가게 앱](examples/refactor/가게/가게.omni)에 연결된 계산식 분리, 입력 묶기, 모듈 이동을 한 번에 처리한다. 마지막 줄까지 한 명령이다.

```powershell
$p = '.\examples\refactor\가게'
.\refactor.ps1 "$p\가게.omni" extract 가격::차감 중간 기초 `
    --then bundle 가격::차감 가격표 --then move 가격 별도 `
    --lock "$p\가게.lock" --out build/가게사본
```

기존 앱은 그대로이고 두 패키지와 잠금 파일이 바뀐다. 주함수 결과는 각 단계에서 `[24, 6, 6]`이다. [적용 범위와 중단 조건](docs/implementation/REFACTOR.md) · [구조 변경 시험](tests/check_refactor.py)

다른 앱도 같은 패키지를 쓴다면 다음처럼 `--siblings`를 붙인다. 같은 이름의 잠금 파일을 자동으로 찾는다. [여러 앱 실습과 제외 기준](docs/implementation/REFACTOR.md#9-3-1-5--여러-앱의-연결을-함께-검사하기)을 참고한다.

```powershell
.\refactor.ps1 examples/refactor/가게/가게.omni move 가격 별도 --siblings --show
```

**폴더가 다른 두 앱을 함께 검사하려면** 아래 명령을 쓴다. [가게](examples/refactor/가게/가게.omni)와 [정산](examples/refactor/정산/가게.omni)은 파일 이름이 같다. 가게의 결과는 `[24, 6, 6]`이고 정산은 주함수에서 7, 차액에 3과 7을 넣으면 -4가 나와야 한다.

```powershell
.\refactor.ps1 examples/refactor/가게/가게.omni move 가격 별도 --workspace examples/refactor --app-case 정산/가게.omni 주함수 --app-case 정산/가게.omni 차액 3 7
```

**입력 일부만 묶으려면** `--fields` 뒤에 두 개 이상 적는다. 아래 예제는 신청 함수에서 금액과 수량을 묶고 번호와 한도는 따로 받는다. 인자 계산 순서를 지키기 위해 기존 함수를 거쳐야 하는 호출은 따로 센다.

```powershell
.\refactor.ps1 examples/data/주문보상.omni bundle 신청 신청양식 --fields 금액 수량 --show
```

두 명령 모두 미리보기다. `--out`과 새 폴더 이름을 지정하면 검사한 사본을 남긴다. [직접 연결된 앱을 찾는 범위와 예외](docs/implementation/REFACTOR.md)를 참고한다.

### 3-9. 글자로 보관하던 나이를 정수로 옮기기

3-7에서 만든 저장 도구를 사용한다. [실습 표](examples/data/migration/기존.tsv)와 [새 구조](examples/data/migration/변경.tsv)는 이체 장부와 별개다. 새 파일 이름을 사용한다. 각 단계가 성공한 뒤에 다음 단계로 진행한다.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$표 = '.\build\store\omnis-migrate.exe'
$도우미 = '.\src\tools\구조이전.ps1'
$예제 = '.\examples\data\migration'
$명단 = '.\build\회원.odb'
$첫판 = & $표 init $명단 "$예제\기존.tsv" | ConvertFrom-Json
& $표 write $명단 "$예제\기존.tsv" $첫판.token 첫등록 "$예제\회원.tsv"
$변경 = @{ 새구조="$예제\변경.tsv"; 삭제보존=$true; 보존일=7 }
$계획 = & $도우미 -장부 $명단 -동작 계획 @변경
$계획 | Select-Object job,copyRows,convertedIds,dropIds,retentionDays
```

나이 2번을 바꾸고 메모 3번을 새 표에서 뺀다. 원본은 전환 뒤 최소 7일간 보관한다. `-삭제보존`을 빼면 메모 삭제가 거절된다. 아래 명령은 두 행씩 처리하고 검증에서 멈춘다.

```powershell
$작업 = @{ 장부=$명단; 작업번호=$계획.job }
& $도우미 @작업 -동작 준비 @변경 -묶음크기 2
```

`state`가 `verified`일 때만 전환한다. 옴니스로 집계하면 3명, 나이 합계 75다. 마지막 줄은 실습을 마치며 기존 표로 되돌린다.

```powershell
& $도우미 @작업 -동작 전환
& $표 view $명단 "$예제\변경.tsv" .\build\명단.tsv
.\build\first\omnis.exe fold-rows .\build\store\명단.obc 명단시작 명단추가 명단완료 --read-file .\build\명단.tsv --tsv --require-ok
& $도우미 @작업 -동작 되돌림
```

도중에 멈추면 `& $도우미 @작업 -동작 조회`로 확인한다. 복사나 검증 중이면 `& $도우미 @작업 -동작 재개`로 이어 간다. [중단·복원 조건과 저장 형식](docs/implementation/MIGRATIONS.md) · [구조 이전 검사](tests/check_migration.py)

### 3-10. 주문과 재고의 처리 결과를 구조 변경 전후로 비교하기

빌드한 옴니스 실행기와 같은 Zig로 별도 실험 도구를 만든다. 아래 검사는 컴퓨터 한 대 안에서만 통신하며 임시 폴더의 예제 자료만 사용한다. 빌드 폴더에는 같은 이름의 실행 파일이 없어야 한다.

```powershell
.\build-replica.ps1 -ZigPath 'C:\zig\zig.exe' -FaultTests
.\build\first\omnis.exe run .\build\replica\주문보상.obc
python -B -X utf8 -u tests/check_replica.py
```

[주문 예제](examples/data/주문보상.omni)의 주함수에서 환불에 한 번 실패한 후 재시도하면 잔액은 100이고 상태는 환불완료다. 자동 검사는 원본과 구조를 바꾼 사본 모두에서 주문과 재고를 별도 복제 그룹에 기록한다. [실험 범위와 명령](docs/implementation/REPLICATION.md)을 참조한다.

## 4. 전체 저장소의 기본 검사

빌드한 뒤 아래 한 줄로 새 작업 폴더의 기본 동작을 확인한다. Windows x64와 Python 3.11 이상을 사용하며 외부 패키지가 필요 없다. 로컬 모델을 호출하지 않는다.

```powershell
python -B -X utf8 .\tests\check_checkout.py
```

다른 이름으로 빌드했다면 마지막에 실행기 경로를 붙인다. 이 명령은 [일곱 기본 예제](첫걸음.cmd)에 다음 다섯 개를 더한 12개 프로그램을 원문과 빌드한 파일로 각각 실행한다.

| 예제 | 확인하는 동작 | 결과 |
|---|---|---|
| [라면과 파스타](examples/tasks/저녁준비.omni) | 두 작업을 시작하고 필요한 순간에 각 값을 받는다 | 성공(성공(13)) |
| [한 칸 전달](examples/tasks/한칸전달.omni) | 한 칸을 거쳐 값을 보낸다 | 성공(7) |
| [게임 입력](examples/tasks/게임입력전달.omni) | 좌표가 있으며 누름 상태는 모름이고 압력은 없다 | 가로 −12, 세로 34, 모름, 없음 |
| [한 자리 덧셈 회로](examples/circuits/한자리덧셈.omni) | 1과 1을 더해 두 비트로 표현한다 | 0b10 |
| [연속 득점](examples/rv64/연속득점.omni) | 분기와 반복이 포함된 예제를 실행한다 | 140 |

[검사 코드](tests/check_checkout.py)는 첫걸음의 경로 선택, 표 결합·결제 집계·쪽 조회·행 삭제·이체와 SQLite 대조, 식당 사본 비교, 요금 실습과 147·148·149·150차 요약 집계도 점검한다. 이 검사는 소프트웨어 실행기를 사용한다. 실제 회로나 보드에서의 실행과 새 모델로 다시 실험하는 절차는 별도다. 실행기를 빌드하기 전에도 `python -B -X utf8 .\tests\verify_shared.py`로 147·148차의 시도별 비용을, `python -B -X utf8 .\tests\check_guard_public.py`로 149차의 비용·예제 원문 지문·비교 화면을 대조할 수 있다. 150차는 `python -B -X utf8 .\tests\check_retry_costs.py`로 과제별 입력과 출력, 도구 호출, 실행 시간과 성공당 비용을 검산한다. 이 검사들은 요약 자료의 일관성을 확인한다. 모델 응답을 재생하려면 별도 원자료가 필요하다.

## 5. 무엇이 보관되나

- 이력에는 실행에 필요한 코드, 빌드 스크립트, 테스트, 개발 문서, 선택한 실험 요약과 검증 지문을 남긴다. 옴니스 원문과 제작 코드의 바이트 단위 대조를 위해 Git의 자동 줄바꿈 변환을 사용하지 않는다.
- [현재 안내](README.md)와 [누적 연구 기록](HISTORY.md)을 나눴다. 과거 실행 파일, 대용량 배포 묶음, 모델 원시 대화, 개별 실험의 임시 사본, 개인 경로가 포함된 설계 원자료는 로컬에서 관리한다. 이 파일을 가리키는 누적 기록의 일부 링크와 이력 재생용 검증기는 새로 받은 저장소만으로 열거나 재실행할 수 없다.
- 새로 맡을 때는 [언어 개발 계획](docs/implementation/LANGUAGE-FOUNDATION.md)의 ‘현재 판단’, ‘개발과 인수인계 기준’, ‘다음 우선순위’를 해당 구현과 재현 검사에 대조한다. 설계 이유, 지켜야 할 규칙, 확인한 범위·남은 한계와 다음 과제를 대화 없이 찾을 수 있게 관련 안내에 갱신한다.
- 중요한 변경은 목적별로 되돌릴 수 있게 커밋한다. 작업 브랜치에서 변경 범위를 확인하고 관련 검사부터 실행한다. 실행기·컴파일러 변경은 새 폴더에서 [전체 검사](build-check.ps1)를 [공개 검사 조건](.github/workflows/windows.yml)으로 통과한 판본을 기본 브랜치에 반영한다. 로컬의 반영 전 확인과 GitHub의 반영 후 결과를 구분한다.
- 복구할 때는 마지막으로 해당 검사를 통과한 커밋과 실행기 지문을 확인한다. 그 커밋의 파일만 별도 폴더에 풀어 1절의 제작·자체 진단과 4절의 기본 검사, 문제가 된 동작을 재현한다. 이미 공개한 변경은 원인 커밋의 효과를 취소하는 새 커밋으로 되돌리고 후속 변경과 함께 다시 검사한다. 실행기 복구와 사용자 자료 복구는 별개다. 원본 작업 폴더를 덮어쓰거나 기본 브랜치를 강제 갱신하지 않는다. 작업 폴더 전체를 자동으로 동기화하지 않는다.
