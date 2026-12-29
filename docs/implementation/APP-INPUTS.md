# 10-3-4-60 · 연결한 앱에서 함수 입력 바꾸기

[직전판 ce7f49c](https://github.com/chlgustj0512/omnis/commit/ce7f49c4722cfb43b1e841f7312198c15a86b3a7) · [계산 찾기](APP-EXPLORE.md) · [변경 도구](../../src/tools/refactor_app_inputs.py) · [재현 검사](../../tests/check_app_inputs.py)

**먼저 누가 어떤 방법으로 값을 보내는지 확인한다.** 주문서에서 ‘출발지’와 ‘도착지’의 순서를 바꿔도 칸 이름을 찾아 적는 사람은 그대로 쓸 수 있다. 첫 칸에 출발지를 적어 온 사람에게는 옛 순서의 양식이 필요하다.

| 상황 | 선택 | 비용과 제한 |
|---|---|---|
| 컴파일러가 입력 위치를 보호하지 않는 내부 함수 | `reorder 함수 --order 새순서…` | 기존 입력을 모두 한 번씩 지정한다. 이름으로 부르는 원문은 그대로 두고 선언만 바꾼다. |
| 명령행 등에서 순서대로 값을 받거나, 입력 일부를 빼려는 함수 | `signature 함수 새함수 --order 새순서…` 또는 `--drop 뺄이름…` | 기존 입구는 값을 새 함수로 전달한다. 직접 바꿀 수 있는 앱 호출은 새 함수로 연결한다. |
| 파일이나 동시 작업의 이력을 확인해야 하는 변경 | [`--task-case`로 실제 실행 대조](APP-TASKS.md) | 지정한 예시에서 입력, 파일 인계, 송수신과 종료를 확인한다. 일반 예시만으로는 거절한다. |

**입력 목록 그대로 바꾸기**　[선별고객.omapp](../../선별고객.omapp)의 `검색` 소속은 목록에서 지정한다. 다음은 외부에서 쓰던 `검색::모두맞음`의 입력 순서(행, 검사표)를 유지하면서 내부 호출 네 곳을 `검색::검사표대조`로 옮긴다. 저장소 루트의 PowerShell 7.3 이상에서 미리보기의 세 경로와 `성공([1, 3])`을 확인한 뒤 마지막 줄로 사본을 만든다.

```powershell
$exe = '.\build\first\omnis.exe'
$view = .\refactor.ps1 선별고객.omapp explore 검색::모두맞음 --callers --exe $exe --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$view.seen) { throw '조회 실패' }
$editArgs = @('선별고객.omapp','signature','검색::모두맞음','검사표대조','--order','검사표','행',
              '--seen',$view.seen,'--exe',$exe,'--run-memory','64KiB',
              '--case','검색::주함수','["고객","결제"]','[["3","승인"],["2","대기"],["1","승인"]]',
              '[검색::정확히(개수:2,조건들:[검색::일치(열:"결제",내용:"승인")])]')
$trial = .\refactor.ps1 @editArgs --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$trial.basis) { throw '미리보기 실패' }
$trial.changed
$trial.results.value
.\refactor.ps1 @editArgs --expect $trial.basis --out .\build\검색변경
```

`--app-file 조건찾기.omni`로 제한하면 다른 두 파일의 호출이 범위 밖이어서 저장하지 않는다. `sourcePath`와 `locations[].sourcePath`는 목록 폴더 기준 경로다. `--expect`는 원본과 변경 요청을 확인한다. 고정 ID를 쓰는 원문에서는 새 선언에 부여하는 ID가 실행마다 달라질 수 있다. 연결 패키지와 잠금은 그대로 복사한다.

이 예시의 `검색::주함수`는 변경 전후 모두 명령 794개, 관리 메모리 최고 10,216바이트였다. 예전 입구로 한 행과 검사칸 하나를 보내면 전달 호출이 늘어 명령 32→40개, 최고 1,464→1,952바이트였다. Windows에서 64KiB 한도로 예열 후 두 판본 순서를 번갈아 22회씩 실행한 시간 중앙값은 각각 82.8→84.2µs와 2.2→2.65µs였다. 다른 빌드가 진행 중이었고 짧은 실행이므로 속도 차이를 일반화하지 않는다.

## 10-3-4-60-1 · 기존 명령행을 지키면서 호출 다섯 곳 바꾸기

[열검사](../../src/tools/열합계.omni)는 목록과 찾을 열 이름을 받아 열의 위치를 돌려준다. [비용 검산](../../src/tools/과제비용.omni) 두 곳과 정산 세 곳이 이 함수를 이름으로 부른다. 같은 함수가 외부에서 `["A","B"]`와 `"B"`를 순서대로 받기도 한다. 앱에 보이는 다섯 곳만 세어서는 외부 호출을 알 수 없다.

[실행기를 제작](../../BUILD.md)하고 저장소 맨 위의 PowerShell 7.3 이상에서 실행한다. 아래 명령은 미리보기다. 기존 입구에 정상·실패 예시를 준다.

```powershell
$ErrorActionPreference = 'Stop'
$exe = '.\build\first\omnis.exe'
$d = 'src/tools'
$first = "$d/조건찾기.omni"
$opts = @(
    '--source',"$d/표누적.omni",'--source',"$d/열합계.omni",
    '--source',"$d/과제비용.omni",'--lock',"$d/편집비용.lock",
    '--library','src/stdlib/numbers/수읽기.ons','--exe',$exe
)
$view = & ./refactor.ps1 $first explore 열검사 @opts --callers --json | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$view.seen) { throw '호출 확인 실패' }
$view.incoming
$edit = @($first,'signature',$view.target,'이름으로열검사') + $opts + @(
    '--order','열','열들','--seen',$view.seen,'--usage','--run-memory','64KiB',
    '--case','열검사','["A","B"]','"B"',
    '--case','열검사','["A","B"]','"C"','--json'
)
$preview = & ./refactor.ps1 @edit | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$preview.basis) { throw '입력 변경 검사 실패' }
$preview.changed
$preview.results.value
```

기존 `열검사`로 두 번째 열을 찾으면 `성공(2)`다. C 열은 없으므로 `E_QUERY_COLUMN`과 행 0, 열 C를 받는다. `이름으로열검사`는 이름을 먼저 받고 목록을 두 번째로 받는다. 원래 호출문의 값은 **쓰인 순서대로 계산**한다. 바뀐 사본을 보관하려면 같은 창에서 비어 있는 새 경로를 사용한다.

```powershell
$saved = & ./refactor.ps1 @edit --expect $preview.basis --out 'build/비용입력사본' | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$saved.after) { throw '사본 저장 실패' }
$saved.changed
```

`--seen`은 조회한 원문·순서·잠금·패키지와 도구를 대조한다. `--expect`는 요청과 실행 예시까지 확인한다. 고정 ID가 있는 앱에서 새로 발급하는 ID는 미리보기와 저장 시 달라질 수 있다. 원래 ID는 보존한다. `--app-file`로 한 파일만 허용했는데 다른 파일의 호출도 바꿔야 하면 저장을 거절한다. 앱 전체를 다시 검토해야 한다.

## 10-3-4-60-2 · 바꿔도 되는지 판정하는 방법

1. [시작 입력 검사](ENTRY-CONTRACT.md)의 `entry-contract`가 제작과 같은 `--inputs` 또는 `--source` 목록과 잠금을 받는다. `--inputs`에서는 원문별 지문과 모듈을 대조하고 판본 키가 있으면 `--expect-inputs`로 고정한다. 입력 순서에 의존하는 외부 입구를 직접 재배치하면 `E_ENTRY`로 거절한다. 변경 전후에 실제 선언을 다시 확인한다.
2. [기존 구조 편집 규칙](../../src/tools/refactor_ops.py)을 적용한다. `--drop`은 본문에서 사용하는 입력을 거절한다. 사용하지 않는 입력을 계산하다가 실패할 수 있으면 그 호출은 기존 입구를 거친다. 시험에서 `1%0`을 넘기는 호출은 이전처럼 실패했다.
3. [편집용 구조](../../src/compiler/front/app_view.inc)에 `--input-sites`를 요청한 경우만 컴파일러가 원문에서 확인한 호출·입력 위치를 추가한다. 겹친 번호와 동명 함수는 소속 파일과 실제 참조로 구별한다. 옮긴 본문에 매겨진 번호와 고정 ID를 구별해 확인한다.
4. 다시 읽은 사본에서 선언·연결·입력과 값의 대응·추론한 자료형·외부 작용을 계획과 대조한다. 실제 결과가 0으로 같은 `8-8`의 입력을 바꿔 끼운 사본도 거절했다. `moved`는 문장 번호가 바뀐 위치, `lineShifts`는 번호가 그대로인 문장의 줄 이동을 담는다. `1-4` 5행의 나눗셈 오류가 새 본문 `2-4` 10행을 가리키는지 실제로 확인했다.

## 10-3-4-60-3 · 어디서 비용이 늘었나

위 네 파일을 연결한 앱에서 측정했다. 관리 메모리 최고치는 실행기 내부 관리 대상의 바이트 수다. 전체 프로세스 메모리나 실행 시간과는 다른 값이다.

| 실행한 경로 | 명령 수 전 → 후 | 관리 메모리 최고치 전 → 후 |
|---|---:|---:|
| 기존 입구에서 B 열 조회, 64KiB | 73 → 81 | 1,840 → 2,328 |
| 기존 입구에서 C 열 조회, 64KiB | 82 → 90 | 2,160 → 2,648 |
| 새 함수를 직접 부르는 주문 정산, 기본 | 7,110 → 7,110 | 91,274 → 91,274 |
| 같은 주문 정산, 64KiB | 7,110 → 7,110 | 37,573 → 37,573 |

앱 명령 파일은 21,307바이트에서 21,407바이트가 됐다. `--no-growth`는 기존 입구의 명령 증가를 감지해 거절했다. 주문 정산은 `--case` 두 개를 다음 표 실행으로 바꿔 확인한다. 속도 개선이나 다른 프로그램의 비용은 이 숫자로 판단할 수 없다.

```powershell
$rows = $edit[0..($edit.IndexOf('--case')-1)] + @(
    '--rows-case','합산시작','합산누적','합산완료','csv',"$d/주문금액.csv",
    '"단가"','있음("수량")','있음("상품")','[일치(열:"상태",내용:"확정")]','64','--json'
)
$measured = & ./refactor.ps1 @rows | ConvertFrom-Json -Depth 100
$measured.usage | ConvertTo-Json -Depth 25
```

## 10-3-4-60-4 · 확인 범위

**잠근 패키지와 한 원문**　[표본결합](../../examples/media/표본결합.omni)에서 기존 함수는 첫값, 둘째값 순으로 받고 새 내부 함수는 둘째값, 첫값 순으로 받는다. 소리의 합은 입력을 바꿔도 같으므로 지형 높이 차이도 함께 확인한다. 기존 함수에 23, 2를 보내면 −21을 나타내는 `[235, 255, 255]`를 받는다. [두 녹음](STREAM-BYTES.md#10-3-4-64-8--여러-원본에서-같은-위치의-표본-합치기)의 합은 300과 −300이다.

```powershell
$app = 'examples/media/표본결합.omni'
$link = @('--lock','examples/media/정수변환.lock','--library','src/stdlib/binary/바이트.ons',
          '--library','src/stdlib/binary/바이트쓰기.ons','--exe','build/first/omnis.exe')
$state = '진행(너비:2,음향:거짓,기준:0,첫꼬리:[],둘째꼬리:[])'
$work = New-Item -ItemType Directory -Path (Join-Path build "검토-$([guid]::NewGuid())")
$a = Join-Path $work '첫째.pcm'
$b = Join-Path $work '둘째.pcm'
[IO.File]::WriteAllBytes($a, [byte[]](100,0,156,255))
[IO.File]::WriteAllBytes($b, [byte[]](200,0,56,255))
$change = @($app,'signature','표본계산','내부계산','--order','설정','둘째값','첫값') + $link
$check = @('--task-case','표본계산',$state,'23','2',
           '--multi-stream-case','음향준비','표본결합','결합완료','2',$a,$b,'2')
$edit = & ./refactor.ps1 @change @check --json | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$edit.basis) { throw '입력 변경 검사 실패' }
$edit.changed
$edit.results[0].value
$edit.results[2].result.plan.outputSha256
```

검토 후 `& ./refactor.ps1 @change @check --expect $edit.basis --out (Join-Path $work '사본')`로 코드 사본 하나를 얻는다. 두 경로는 같은 판본을 독립 실행한다. 파일 변환에서는 처리 단계와 원본별 읽은 양, 입출력 지문도 대조한다. 녹음을 복사하거나 합친 파일을 저장하지 않는다.

- [변경 전](https://github.com/chlgustj0512/omnis/commit/f823e47049fad2ab1127312f94b53743fbac5092)에는 두 검사를 함께 요청하면 `E_CASE`였다. 일반 출력으로 다중 변환만 검사해도 사본을 저장한 뒤 `inputBytes` 오류가 났다. 이제 원본별로 읽은 양을 표시하고, 표시할 결과를 만들지 못하면 저장 전에 중단한다.
- [같은 입력 581쌍](../../tests/check_aligned_streams.py)의 24비트 변환과 직접 호출을 `--usage --run-memory 4MiB`로 세 번씩 미리 봤다. 직전판 두 명령의 합은 중앙값 4.842초, 수정판 두 명령은 4.697초, 함께 실행하면 2.866초였다. 도구 호출은 각각 30+12회, 30+12회, 36회였다. 두 판의 단독 검사와 결합 검사의 변경 원문, 실행 파일, 결과 6건, 명령 수·회수 횟수·메모리 최고치가 일치했다. 외부 입구를 유지하는 변경 자체의 비용은 남는다. 직접 호출은 317→327명령, 4MiB 한도에서 최고 3,664→4,328바이트였다. 시간은 이 PC의 미리보기 관측값이다.

- [편집기](../../src/tools/refactor_app.py)는 한 파일과 여러 파일에 같은 선택 범위 검사를 쓴다. 패키지 입력 변경은 별명으로 별도 요청한다. [동명 함수 시험](../../tests/check_app_inputs.py)에서 선택기를 일부러 바꿔 `L::fee` 대신 `R::fee`를 수정해도 합계 14와 역변환 검사가 통과했다. 요청한 소속·이름 또는 고정 ID와 파일 범위를 컴파일러가 확인한 선언에 대조해 이 오답을 거절한다. 두 인자가 모두 실패할 때의 첫 오류와 제거할 인자에서 발생하는 오류도 보존한다.
- [두 원본 시험](../../tests/check_aligned_streams.py)은 앱 안의 이름 호출과 외부 순서 호출을 따로 확인한다. `reorder`로 외부 입력을 바꾸면 `E_ENTRY`다. [파일 인계](../../tests/check_app_tasks.py)에서 직접 변경이 허용되는 함수는 실제 권한과 수신자 연결도 검사한다.
- [직전판](https://github.com/chlgustj0512/omnis/commit/afd789baee658952fbb033775ca6a965ecfc4b79)에 무관한 함수 하나를 두 번째 파일로 추가한 경우와 새 단일 원문에서 `samples(3, True)` 581쌍으로 각각 세 번 미리 봤다. 변경된 앱 원문은 바이트까지 같았다. 다른 검사와 병행한 시간 중앙값은 각각 2.147초, 2.306초였다. 모두 컴파일러 8회 호출, 음향 처리 771,039명령, 관리 메모리 최고치 1,694,406바이트였다. 단일 원문의 실행 파일은 변경 전 13,130바이트, 후 13,226바이트다. 내부 호출은 새 함수로 바로 가고 기존 외부 입구를 거치면 전달 호출이 한 번 늘어난다.

**여러 원문으로 만든 두 앱**

- 정산 앱은 세 호출, 비용 검산 앱은 정산 코드를 포함한 다섯 호출을 바꿨다. 따로 만든 두 사본의 검사다. 공유하는 세 호출을 두 번 세어 독립적인 여덟 곳으로 계산하지 않는다. 정상 합계·선택 없음·단위 오류·열 누락과 기존 명령행 호출을 검사했다.
- 내부 재배치는 같은 모듈의 다른 파일에서 두 번 부르는 뺄셈으로 확인했다. 호출 파일은 바이트까지 같았다. 번호 사이 간격과 기존 고정 ID, 파일 맨 앞의 UTF-8 표식, 줄바꿈을 확인했다.
- 두 앱의 측정은 Windows 일반 실행, 파일 누계·표 예시가 대상이다. 다른 앱, 문자열로 만든 호출, 기기 실행, 모든 입력에서의 동등성은 보증하지 않는다. 이 문서의 개발 예시는 [AI 편집 평가](AI-EDIT-PLAN.md)에 사용할 새 과제에서 제외한다.

```powershell
python -B -X utf8 tests/check_app_inputs.py --exe $exe
```

## 10-3-4-60-5 · 제작 및 검사 기록

로컬에서 빈 폴더부터 두 세대를 제작했다. 입력 289개 중 직전판에서 바뀐 것은 `expr_link.c`, `front/app_view.inc`, `front/entry_contract.inc`, `standalone.inc` 네 개였다. 초기 제작본 13개와 외부 도구의 역할은 그대로다. 두 세대의 실행기 지문은 `b66b1ed655b295ddd350a5ba68990ea40e58629df77a04ad662427f8858da699`였다. 원본 두 앱의 기존 `check-target --json --edit-view` 응답은 실행 파일 지문과 입력 키를 포함해 직전판과 같았다.

[전체 검사](../../build-check.ps1) 시작부터 두 세대와 입력 확인까지 1분 48초, 출력·호출·재배치까지 2분 23초, 앱 판본까지 3분 59초, 구조 변경까지 4분 12초, 조회와 변경까지 4분 26초, 입력 변경까지 4분 52초, 가상 기기를 포함한 종료까지 35분 30초였다. 사람이 실제로 기다린 시간은 확인할 수 없다. [구조 이전](MIGRATIONS-CHECK.json)·[편집](REFACTOR-CHECK.json)·[복제](REPLICATION-CHECK.json) 기록은 다시 측정해 실행기 지문 외에 차이가 없음을 확인했다.

## 10-3-4-60-6 · 공용 원문을 바꿀 때

[키검색](../../키검색.omapp)의 두 검색 함수는 한 원문을 쓴다. 입력 목록 하나를 기준으로 `explore 함수 --callers`에서 같은 선언을 쓰는 모듈별 자료형과 호출자를 확인한다. 아래 예제는 각 모듈의 기존 입구를 유지하고 새 함수에서 찾을 값을 먼저 받는다.

```powershell
$exe = '.\build\first\omnis.exe'
$tool = @('-B','-X','utf8','src/tools/refactor.py','--exe',$exe,'키검색.omapp')
python @tool explore 숫자로::찾기 --callers
$change = @('signature','숫자로::찾기','공통찾기','--order','찾을값','자료',
    '--case','숫자로::찾기','[정수색인::자리(키:35,순번:4)]','35',
    '--case','글자로::찾기','[글자색인::자리(키:"가",순번:2)]','"가"','--usage')
python @tool @change --show
```

- `signature`와 `extract`는 해당 원문을 쓰는 모든 모듈의 변경안을 따로 계산한다. 물리 파일 하나에 적용할 변경이 일치해야 한다. 사본을 만들려면 마지막 명령에 `--expect`와 미리보기의 원본·요청 지문, `--out`과 새 폴더 경로를 덧붙인다. `--app-file`로 한 모듈에 한정한 요청을 공유 원문 전체로 확대하지 않는다.
- [컴파일러가 읽은 범위](../../src/compiler/front/app_view.inc)로 자료형 표기와 식 내부의 자료형, 칸 선택을 보존한다. 새 입출력에 사용할 자료형을 명시한 경우에만 구체화한 원문에서 분리한다. 본문과 함께 이동한 명시적 반복 대상 번호는 원래 반복 선언을 따라간다. 여러 모듈의 작업 시작이나 외부 작용을 함께 옮기는 변경은 거절한다. 목록 밖의 다른 앱은 확인하지 않는다.
- 직전판 `f91cc75`와 같은 원문을 제작하면 키검색·선별고객의 명령 파일은 각각 5,220·51,797바이트로 일치했다. 키검색의 편집용 응답(`--edit-view --input-sites`)은 56,221→56,389바이트였다. 위 변경을 적용하면 두 예시에서 기존 입구를 거칠 때 각각 22→30명령, 실행 관리 메모리 최고 1,096→1,584바이트가 들었다. 명령 파일은 5,392바이트다. 비용 증가를 허용하지 않는 `--no-growth`는 거절한다.

## 10-3-4-60-7 · 여러 원문에서 배포판의 고정 ID를 이어받기

이미 배포한 `.ons`와 **편집하기 전** 원문이 있을 때 [anchor](../../src/tools/refactor_anchor.py)를 쓴다. `unpack`은 원문이 없어도 파일 하나로 펼친다. `anchor`는 기존 파일 구분과 한영 표기, 빈 줄을 유지하며 ID를 붙인다. 여러 파일은 첫 원문 뒤에 `anchor 기준.ons --source 둘째.omni --source 셋째.omni`처럼 쓴다. 추가 변경이 없으면 다시 포장한 전체 바이트를 대조하고 프로그램을 실행하지 않는다.

아래는 [행관리](../../src/stdlib/rows/행관리.omni)의 내부 비교식을 분리하는 예다. 현재판을 [처음부터 제작](../../README.md)한 뒤 PowerShell에서 실행한다. 공개 함수로 행이 있는 경우, 행이 없는 경우, 표가 없어 실패하는 경우를 확인한다.

```powershell
$exe = '.\build\first\omnis.exe'
$tool = @('-B','-X','utf8','src/tools/refactor.py','--exe',$exe,
    'src/stdlib/rows/행관리.omni','anchor','src/stdlib/rows/행관리.ons')
$rev = '행관리::판본(장부명:"가게",구조판:1,자료판:0)'
$key = '행관리::행키(표번호:1,행번호:2)'
$book = "행관리::장부(기준:$rev,표들:[행관리::표(표번호:1,칸들:[])],행들:[행관리::행(키:$key,값들:[])],폐기:[])"
$change = @('--then','extract','행관리::같은키','반환','키비교',
    '--case','행관리::조회',$book,$rev,$key,
    '--case','행관리::조회',$book,$rev,'행관리::행키(표번호:1,행번호:3)',
    '--case','행관리::조회',$book,$rev,'행관리::행키(표번호:9,행번호:2)')
$plan = python @tool @change --show --json | ConvertFrom-Json
if ($LASTEXITCODE -or !$plan.basis) { throw '미리보기 실패' }
$plan.edit.views | ConvertTo-Json -Depth 8
$plan.edit.results.value
```

변경안과 결과를 검토한 뒤 같은 창에서 `python @tool @change --expect $plan.basis --out '.\행관리-사본'`으로 새 폴더에 저장한다. 원본과 도구, 요청이나 실행 예시가 바뀌면 다시 검토해야 한다. 새 문장은 저장할 때 새 ID를 받으므로 미리보기의 `revisionTemporary`가 참이면 저장 보고의 판본을 사용한다.

- 선언의 종류·모듈·이름과 하위 문장의 위치로 후보를 찾는다. 기존 ID가 다르거나 사용하지 않은 함수까지 포함해 다시 포장한 바이트가 기준과 다르면 거절한다. 이미 수정한 원문에서 예전 ID를 추측하지 않는다.
- `--then`은 기존 `extract`, `signature`, `reorder`를 사용한다. 원문 편집을 역으로 검증하고 전후 패키지 각각을 같은 시점의 원문과 실행 대조한다. 작업이 있는 경우 `--task-case`로 지정한다. 사례 통과가 모든 입력의 동등성을 보장하지 않는다.
- 파일명이 서로 달라야 한다. 입력 목록 구체화, 파일 권한이 필요한 실행 예시나 소비 앱의 잠금 갱신은 포함하지 않는다. [판본 교체 검토](UPGRADE-CONTRACTS.md)와 소비 앱 실행은 별도로 한다. 검사와 저장에는 현재 Windows 편집 환경과 파일 크기 제한이 적용된다.
