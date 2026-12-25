# 10-3-4-58 · 원문을 유지하며 앱 안의 계산 분리하기

[직전판 bbde99b](https://github.com/chlgustj0512/omnis/commit/bbde99b33127dec94ebad2cc75f4f8c64b4b0a13) · [입력 검토 키](SOURCE-KEYS.md) · [구조 편집](REFACTOR.md) · [자동 검사](../../tests/check_app_refactor.py)

**주문 정산의 마무리 계산을 별도 함수로 옮긴다.** 정산 앱의 세 파일 중 [열합계.omni](../../src/tools/열합계.omni)의 반환식만 바꾸고 그 파일 끝에 함수를 붙인다. 다른 두 파일과 숫자 읽기 패키지, 잠금은 원본과 바이트까지 같다. 새 폴더에서 사본을 검증하므로 같은 파일을 읽는 비용 검산 앱은 원본을 계속 사용할 수 있다.

## 10-3-4-58-1 · 먼저 미리보기

[제작](../../BUILD.md)을 마친 프로젝트 폴더에서 PowerShell로 실행한다. `--source`를 제작 순서대로 지정하면 `extract`는 기본적으로 앱에서 함수를 찾는다. [잠금에 있는 별명을 붙이면](#10-3-4-58-6--여러-원문에서-연결-패키지-함수-분리) 해당 패키지를 지정한다. `--app-file`은 이름이 겹치거나 변경할 파일을 한정하고 싶을 때 쓴다. 같은 파일 안에서도 여러 후보가 남으면 소속이나 기존 고정 ID로 구분한다.

```powershell
$ErrorActionPreference = 'Stop'
$exe = '.\build\first\omnis.exe'
$d = 'src/tools'
$edit = @(
    "$d/조건찾기.omni",
    'extract','합산완료','반환','결과만들기',
    '--source',"$d/표누적.omni",'--source',"$d/열합계.omni",
    '--app-file','열합계.omni',
    '--lock',"$d/정산.lock",'--library','src/stdlib/numbers/수읽기.ons',
    '--rows-case','합산시작','합산누적','합산완료','csv',"$d/주문금액.csv",
    '"단가"','있음("수량")','있음("상품")','[일치(열:"상태",내용:"확정")]','64',
    '--exe',$exe,'--run-memory','64KiB','--usage','--show','--json'
)
$review = & ./refactor.ps1 @edit | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -ne 0 -or !$review.basis) { throw '미리보기 실패' }
$review.views.'열합계.omni'.source
$review.change.movedValue
$review.changed
```

`열합계.omni`의 172행 `26-5`에서 `결과만들기(끝값:끝값, 총합:총합)`를 호출한다. 옮긴 계산은 178행 `27-4`에 있다. `--show`는 새 호출과 분리한 함수 본문을 보여 준다. `--run-memory`를 표 예시에 지정하면 기본 조건과 지정 한도를 모두 확인한다.

## 10-3-4-58-2 · 검토한 요청으로 사본을 만들어 다시 제작하기

위의 미리보기를 확인한 뒤 같은 창에서 실행한다. 저장할 때 `--expect` 뒤에 미리보기의 `basis`를 넣으면 원문 순서·내용, 선택한 파일, 의존 파일, 요청, 예시와 도구가 바뀌었을 때 중단한다. 제작할 때 `--expect-inputs`에 넣는 값은 사본의 입력 키다. 두 값의 용도가 다르다.

```powershell
$copy = Join-Path './build' ('정산사본-' + [guid]::NewGuid().ToString('N'))
$saved = & ./refactor.ps1 @edit --expect $review.basis --out $copy | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -ne 0 -or !$saved.after) { throw '사본 저장 실패' }
$image = "$copy.obc"
& $exe build "$copy/조건찾기.omni" $image --source "$copy/표누적.omni" --source "$copy/열합계.omni" `
    --lock "$copy/정산.lock" --library "$copy/수읽기.ons" --expect-inputs $saved.change.inputKeys.after
if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $image).Hash -ne $saved.usage.after.'조건찾기.omni'.imageSha256) {
    throw '검사한 사본과 제작 결과가 다릅니다.'
}
$image
```

[앱에서 나온 실행 파일](LINKED-SOURCES.md)과 같은 방식으로 실행한다. `--then extract …`로 여러 분리를 이어서 한 사본으로 저장할 수 있다. `--app-file`을 지정하면 모든 단계에 같은 제한을 적용한다. `--no-growth`는 최종본에서 예시별 명령 수, 관리 메모리·조각 공간 최고치 또는 회수 횟수가 늘면 저장을 거절한다. 시간 비교는 여기에 들어가지 않는다.

## 10-3-4-58-3 · 어떻게 확인하나

1. `check-target … --json --edit-view`는 [제작에 사용한 연결 정보](../../src/compiler/front/app_view.inc)에서 앱 문장과 자료형, 위치, 외부 작용을 읽는다. 다른 파일의 같은 구조번호가 겹치지 않도록 원문별로 나눈다. 고정 ID가 없으면 `$2/26-5`처럼 0부터 센 파일 순서와 구조번호로 이 조회 안에서만 구분한다. 임시 키는 저장하는 이름이나 다음 변경의 식별자로 쓸 수 없다.
2. [기존 함수 분리 규칙](../../src/tools/refactor_ops.py)이 계산에서 처음 읽는 순서대로 입력을 만들고, 변경을 거꾸로 되돌리면 원래 구조와 일치하는지 검사한다. [원문 편집](../../src/tools/refactor_app.py)은 감싼 따옴표나 비슷한 이름을 문자열로 검색하지 않는다. 컴파일러가 표시한 값과 고정 참조의 바이트 범위를 이용한다. 기존 ID를 유지하고 대상 함수에 고정한 문장이 있으면 새 선언과 문장에 새 ID를 준다. 이 경우 새 ID는 별도 실행마다 달라질 수 있어 사본을 제작할 때는 저장 결과의 키를 쓴다.
3. 사본 전체를 다시 연결한다. 자료형과 참조 대상, 호출 인자, 원래 문장의 파일·줄·구조번호, 파일 읽기 같은 외부 작용을 분리 계획과 대조한다. 실행 파일도 두 번의 확인 결과가 같아야 한다. 앱 원문에서 옮긴 식 자체의 오류 위치는 새 함수로 이동하며 `change.movedValue`가 원래 위치와 새 위치를 함께 기록한다.
4. [실행 예시 대조와 저장](../../src/tools/refactor.py)을 거친다. 검토 도중 바뀐 원본 또는 계획 밖의 변경을 감지하면 사본을 공개하지 않는다. 실행 예시는 입력 전체의 동등성을 증명하지 않는다.

## 10-3-4-58-4 · 무엇을 확인했나

Windows 로컬에서 [주문 표](../../src/tools/주문금액.csv)의 확정 주문 다섯 건을 집계했다. 아래는 실행기가 보고한 값이며 운영체제에서 본 프로세스 전체 메모리와 구분한다.

| 조건 | 분리 전 | 분리 후 |
|---|---:|---:|
| 합계와 품목별 합계 | 13/10 · 차 3/10 · 우유 1 · 물 0 | 동일 |
| 실행 파일 크기 | 18,615바이트 | 18,711바이트 |
| 실행 명령 수 | 7,110 | 7,118 |
| 기본 실행 시 관리 메모리 최고치 / 회수 | 91,274바이트 / 0회 | 91,762바이트 / 0회 |
| 64KiB 실행 시 관리 메모리 최고치 / 회수 | 37,573바이트 / 4회 | 37,573바이트 / 4회 |

- 선택한 주문이 없으면 `없음`이다. 두 번째 자료 행의 단가가 `1/0`이면 분리 전후 모두 오류 코드 `E_ZERO_DIVIDE`와 행 2, 열 `단가`를 돌려준다. 별도 나눗셈 프로그램의 실행 오류를 본문 4행에서 새 함수 9행까지 추적했다.
- [세 파일로 나눈 표 계산](../../tests/check_app_refactor.py)은 4KiB에서 분리 전후 모두 34였다. 1,280바이트에서 원본만 성공해 사본을 거절했다. 실행한 예시와 무관한 함수가 외부 패키지를 통해 파일을 읽을 때도 그 함수 분리를 거절했다.
- 같은 값을 반환하는 동명 함수는 파일로 구분했다. 실제로 실행해도 7이 나오는 다른 호출로 사본을 바꿔 끼웠을 때는 계획과의 불일치로 거절했다. 원본이 그대로인 비용 검산 앱을 다시 제작해 이전 실행 파일과 결과를 재현했다.
- 직전판과 현재판의 일반 제작에서 두 앱의 입력 키와 실행 파일이 같았다. [정산 9개·비용 검산 11개 입력](../../tests/check_linked_sources.py)의 결과도 일치했다. 정산과 비용 검산의 편집용 조회는 각각 384문장과 478문장을 담았다. 로컬 명령의 JSON 응답은 일반 조회 1,450 / 1,839바이트, 편집용 93,312 / 118,118바이트였다. AI에 보낸 토큰이나 작업 성공률을 측정한 값은 아니다.

```powershell
python -B -X utf8 tests/check_app_refactor.py --exe build/first/omnis.exe
```

**지원 범위**　Windows 일반 실행 파일에서 한 원문과 여러 원문을 검사한다. 잠금이 없는 단독 원문은 `--app-file 파일명`으로 선택할 수 있다. `check-target 원문 --json --edit-view`는 이때 별도 입력 키 없이 원문 지문을 제공한다. 파일 읽기와 동시 작업의 영향을 받는 함수에서는 [작업 예시](APP-TASKS.md)로 이력을 대조하고 외부 작용이 없는 계산만 분리한다. 이 경로는 바깥으로 실패를 전파하는 식, 여러 앱 원문을 동시에 고치는 작업을 거절한다. [공용 패키지 분리](#10-3-4-58-7--한-패키지를-쓰는-여러-앱-검사)에서는 여러 앱을 함께 검증할 수 있다. 단일 원문의 기존 패키지 편집과 [공용 함수 만들기](SHARE.md)는 기존 규칙을 유지한다. [여러 원문 조회](APP-EXPLORE.md)와 [입력 변경](APP-INPUTS.md)의 지원 범위는 각 문서에 있다. 기기 대상 검사는 남아 있다.

**잠금이 있는 한 원문**　`explore`만 쓰면 기존처럼 패키지를 나열한다. `explore --app-file 표본결합.omni`는 앱 함수만 보여 준다. 함수 이름이나 고정 ID로 앱을, `바이트::정수읽기`처럼 잠근 별명으로 패키지를 선택한다. `--app-file`로 한정한 뒤에는 패키지를 선택할 수 없다. 앱 안에서 `extract`를 이어 쓰거나 [입력 변경](APP-INPUTS.md#10-3-4-60-4--확인-범위) 한 단계를 함께 쓸 수 있다. `--workspace`와 `--siblings`의 대상 규칙은 유지한다.

```powershell
$app = 'examples/media/표본결합.omni'
$link = @('--lock','examples/media/정수변환.lock','--library','src/stdlib/binary/바이트.ons',
          '--library','src/stdlib/binary/바이트쓰기.ons','--exe','build/first/omnis.exe')
& ./refactor.ps1 $app explore 표본계산 --choices @link
```

[두 입력 검사](../../tests/check_aligned_streams.py)의 `local_edit`는 `extract 표본계산 합 소리합` 뒤에 지형 차이도 분리한다. [단일 원문 키](INPUT-KEY.md) `v1`을 유지한다. 원문 하나일 때만 작업 기록에서 생략한 파일명을 복원한다. [고정 ID 검사](../../tests/check_app_refactor.py)는 두 파일의 `main`과 한 파일의 `요금`을 구분한다. 처음 만든 검사는 시작 이름까지 같다고 가정해 실패했다. `main`이 `요금`을 호출하므로 각각의 이름을 확인하고 두 결과가 모두 정수 7이며 상태가 같은지 대조한다.

[직전판](https://github.com/chlgustj0512/omnis/commit/babebe18f6573b5a76cfb73b8aa0c031489a2b52)은 단일 원문 분리를 `E_ALIAS`로 거절했다. `samples(3, True)` 581쌍으로 직전판에 무관한 함수 하나를 다른 파일로 붙인 경우와 새 단일 원문을 각각 3회 비교했다. 첫 분리 후 앱 원문은 바이트까지 같았다. 두 방식 모두 컴파일러 호출 6회, 실행 명령 771,039 → 775,687회, 관리 메모리 최고치 1,694,406바이트였다. 다른 검사와 병행한 미리보기 시간 중앙값은 각각 2.288초와 2.281초였다. 개선된 점은 무관한 파일을 준비하고 관리할 필요가 사라진 것이다.

## 10-3-4-58-5 · 자동 검사에서 결과를 받은 시점

[로컬 전체 검사](../../build-check.ps1)를 새 폴더에서 실행했다. 시작부터 두 세대와 제작 입력 확인까지 1분 53초, 출력·호출·재배치까지 2분 30초, 앱별 판본까지 4분, 여러 파일의 구조 편집까지 4분 11초, 가상 기기를 포함한 종료까지 34분 47초였다. 모두 누적 시간이다. 사람이 실제로 대기한 시간과 변경에 따른 속도 차이는 확인할 수 없다.

두 세대의 실행기 지문은 `47a3bda9a71b966e90bb0fa4df61603730f545f15afffdc69ffb63047c723ee4`였다. [비용 검산](../../tests/check_edit_costs.py)은 기존 편집 기록 48건을 다시 계산했다. 이번 개발 사례는 처음 보는 과제의 AI 편집 성적에 넣지 않았다.

## 10-3-4-58-6 · 여러 원문에서 연결 패키지 함수 분리

이제 지형 앱의 `누적`에서 부른 `바이트::정수읽기`까지 따라가 `앞길이` 계산을 분리할 수 있다. 1절처럼 `$exe`를 설정하고 저장소 루트에서 실행한다. 임시 입력 파일을 한 개 만들고 변경을 미리 본다.

```powershell
$map = Join-Path ./build ("지형-" + [guid]::NewGuid() + ".pgm")
[IO.File]::WriteAllBytes($map, ([Text.Encoding]::ASCII.GetBytes('P5 2 1 65535 ') + [byte[]](0,255,128,1)))
$app = 'examples/media/높이내보내기.omni'
$links = @('--source','examples/media/지형.omni','--lock','examples/media/바이트.lock',
           '--library','src/stdlib/binary/바이트.ons','--exe',$exe)
$check = @('--stream-case','내보내기준비','높이내보내기','내보내기완료',$map,'--usage')
& ./refactor.ps1 $app explore '바이트::정수읽기' @links --callers --choices
if ($LASTEXITCODE) { throw '패키지 조회 실패' }
& ./refactor.ps1 $app extract '바이트::정수읽기' 앞길이 조각앞길이 @links @check
if ($LASTEXITCODE) { throw '패키지 분리 검사 실패' }
```

- `별명::함수`는 잠금에 연결된 모듈과 판본을 가리킨다. 앱 모듈과 별명이 겹치면 컴파일러가 거절한다. `--app-file`로 수정 범위를 한 파일에 한정하면 패키지를 수정할 수 없다. 이 경로는 패키지 함수의 조회와 식 분리를 지원한다.
- [편집기](../../src/tools/refactor_app.py)는 기존 패키지 편집으로 원래 ID를 보존하고, 새 판본에 맞게 잠금을 다시 만든다. 앱을 다시 분석해 문장·위치·참조·자료형·외부 작용이 그대로인지 대조한다. 사본을 저장할 때는 2절처럼 `--expect`와 새 폴더를 쓴다. 새 함수의 ID는 매번 발급하므로 제작 키는 **저장 결과**의 `change.inputKeys.after`를 쓴다.
- [지형 시험](../../tests/check_stream_refactor.py)에서 두 앱 원문은 같고 `바이트.ons`와 `바이트.lock`만 바뀌었다. 17바이트 입력의 출력은 `255 0 1 128`이다. 새 시험 초안은 이전 키에 `E_INPUT_SOURCE`를 기대했지만, 두 원문의 지문은 그대로이고 잠금만 달라진 경우다. [기존 키 규칙](SOURCE-KEYS.md)에 따라 두 지문을 각각 계산하고 `E_INPUT_LOCK`으로 거절되는지 검사한다. [패키지 두 개를 쓴 시험](../../tests/check_app_refactor.py)은 합계 14가 그대로여도 A 대신 B를 부르는 변경을 거절한다.
- 별도 측정에서 높이값 1,024개를 `(255 + 순번 × 32514) mod 65536`으로 만들었다. 순번은 0부터다. 1MiB 실행 한도에서 분리 전후 명령 수는 497,491 → 503,635, 관리 메모리 최고치는 527,376 → 527,408바이트였다. 16비트 값마다 낮은 자리부터 직접 만든 정답과 일치했다. 예시를 실행하지 않은 다른 앱은 [별도 검토](SOURCE-KEYS.md)가 필요하다.

새 폴더의 로컬 전체 검사는 여러 원문 구조 편집까지 4분 17초, 가상 기기 포함 종료까지 35분 57초였다. [직전판 417c6fb](https://github.com/chlgustj0512/omnis/commit/417c6fb3d91f09647516b2ef521a324b73899fbb)과 실행기 지문·구조 이전·편집·복제 기록이 일치했다.

## 10-3-4-58-7 · 한 패키지를 쓰는 여러 앱 검사

정산과 편집비용 앱은 앞의 세 파일을 공유한다. 첫 원문만으로 둘을 구별할 수 없어 추가 앱은 잠금 경로로 지정한다. 저장소 루트에서 1절의 `$exe`를 설정한다. 다음 예시는 시험용 표 한 개를 만들고 변경을 미리 본다.

```powershell
$data = Join-Path ./build ("비용-" + [guid]::NewGuid() + ".csv")
[IO.File]::WriteAllLines($data, [string[]]@('결과,재시도,o200k_base','수정성공,0,4','보류정답,0,3','실패,1,5'))
$jobs = @(
    'src/tools/조건찾기.omni','extract','수읽기::십진읽기','계수','계수계산',
    '--source','src/tools/표누적.omni','--source','src/tools/열합계.omni',
    '--lock','src/tools/정산.lock','--library','src/stdlib/numbers/수읽기.ons',
    '--workspace','src','--app-sources','tools/편집비용.lock',
    'tools/조건찾기.omni','tools/표누적.omni','tools/열합계.omni','tools/과제비용.omni',
    '--exe',$exe,'--json'
)
$cases = @(
    '--rows-case','합산시작','합산누적','합산완료','csv','src/tools/주문금액.csv',
    '"단가"','있음("수량")','있음("상품")','[일치(열:"상태",내용:"확정")]','64',
    '--app-rows-case','tools/편집비용.lock','비용시작','비용누적','비용완료','csv',$data,'"o200k_base"','[]',
    '--usage','--run-memory','64KiB'
)
$plan = & ./refactor.ps1 @jobs --list-apps | ConvertFrom-Json
if ($LASTEXITCODE) { throw '앱 목록 확인 실패' }
$plan.apps
$review = & ./refactor.ps1 @jobs @cases | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$review.basis) { throw '두 앱 검사 실패' }
$review.changed
```

- `--app-sources`에 **작업 폴더 기준** 잠금과 두 개 이상의 원문을 제작 순서대로 쓴다. 잠금마다 한 번씩 쓴다. 한 파일은 기존 `--pair`를 쓴다. `--list-apps`는 연결과 선택 범위만 보여 준다. 원문 묶음을 자동으로 추론하지 않는다.
- `--keep-app tools/편집비용.lock`을 검사와 저장 양쪽에 추가하면 편집비용 앱은 기존 판본으로 검사한다. 잠금을 공유하는 앱은 함께 유지하거나 먼저 분리한다. `--seen`은 조회한 기준 앱과 도구를, `--expect`는 추가 앱과 입력까지 포함한 미리보기를 확인한다. 저장은 2절처럼 `--expect $review.basis --out 새폴더`로 한다. `appBindings`에 원문 순서와 실제 패키지가 나온다. `change.consumerChecks`는 추가 앱별 [제작 키](SOURCE-KEYS.md)를 담는다. 연속 편집에서는 단계마다 확인한다.
- [두 앱 시험](../../tests/check_app_consumers.py)은 정산 `13/10`, 수정 성공당 `(4+3+5)/1 = 12`와 정답당 `12/2 = 6`을 확인한다. 추가 앱 한 곳만 결과가 틀린 변경, 미리보기 이후 원문 순서·내용·유지 대상 변경을 거절한다. 판본 유지 시 두 단계 뒤에도 해당 잠금·패키지·실행 파일이 같다. 지정한 예시 밖의 동작까지 보장하지 않는다.
- [직전판](https://github.com/chlgustj0512/omnis/commit/0db53d3c94d6321e963d8f8515a47f5de387a899)에서 각 앱에 따로 같은 분리를 미리 보면 실행기 호출은 총 40회, 한 사본으로 함께 검사하면 35회였다. 로컬에서 전체 검사와 병행해 최종 수정 후 각 3회 측정한 경과 시간 중앙값은 각각 4.975초와 4.446초였다. 두 방식에서 같은 앱의 단계별 실행 명령 수와 관리 메모리 최고치는 일치했다. 편집기 자체의 메모리나 일반적인 속도 개선을 입증한 결과는 아니다.

한 파일 앱 조회 뒤 여러 파일 앱을 추가하면 도구 목록의 차이로 `E_STALE`이 발생했다. 두 단계에서 같은 도구를 확인하도록 수정했다. 수정 시점과 겹쳐 입력 변경에서 멈춘 첫 전체 검사(4분 58초)는 제외하고, 기대값을 유지해 새 폴더에서 다시 검사했다. 두 앱까지 4분 35초, 입력 변경까지 5분 15초, 가상 기기 포함 36분 27초가 걸렸다. 실행기와 구조 이전·편집·복제 기록은 직전판과 같았다.
