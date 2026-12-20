# 10-3-4-59 · 여러 파일에서 바꿀 계산 찾기

[직전판 705f091](https://github.com/chlgustj0512/omnis/commit/705f091ca3193da57629fd3f8f259f57b4e9d59c) · [함수 분리](APP-EXTRACT.md) · [선택 조회 구현](../../src/tools/refactor_app_explore.py) · [자동 검사](../../tests/check_app_explore.py)

[여러 파일의 함수 입력 바꾸기](APP-INPUTS.md)에서 정산과 비용 검산의 호출, 명령행 입구, 변경 전후의 비용을 함께 확인할 수 있다.

정산 앱에서 **“선택한 주문의 총합을 정하는 곳을 보여줘”**라고 요청하면 `총합`을 만들고 바꾸고 결과에 넣는 곳을 찾는다. 어떤 파일이나 함수를 열지 미리 지정할 필요가 없다. 앱을 구성하는 파일과 잠금은 제작할 때처럼 제공한다.

## 10-3-4-59-1 · 후보와 근거 보기

저장소 맨 위에서 PowerShell 7.3 이상을 사용한다. [제작한 실행기](../../BUILD.md) 경로만 환경에 맞춘다. 아래 세 블록은 같은 창에서 이어진다.

```powershell
$ErrorActionPreference = 'Stop'
$exe = '.\build\first\omnis.exe'
$d = 'src/tools'
$first = "$d/조건찾기.omni"
$opts = @(
    '--source',"$d/표누적.omni",'--source',"$d/열합계.omni",
    '--lock',"$d/정산.lock",'--library','src/stdlib/numbers/수읽기.ons',
    '--exe',$exe
)
$query = & ./refactor.ps1 $first explore @opts --request '선택한 주문의 총합을 정하는 곳을 보여줘' --json | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or $query.total -ne 1) { throw '후보를 확인하세요' }
$item = $query.functions[0]
$item.matches
$detail = & ./refactor.ps1 $first explore $item.target @opts --app-file $item.file --seen $query.seen --choices --callers --json | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$detail.seen) { throw '다시 조회하세요' }
$detail.source
$detail.choices
```

이 앱에서는 [열합계.omni](../../src/tools/열합계.omni)의 `합산완료` 한 곳이다. `26-3`에서 총합을 없음으로 두고 `26-4-1-1`에서 선택한 주문이 있으면 누계로 바꾼다. `26-5`에서 결과를 만든다. 마지막 반환식을 옮길 때 `끝값`과 `총합` 두 입력이 필요하다.

앞의 `--request`를 빼면 20개씩 전체 목록이 나온다. 다음 쪽은 `--page 2 --seen $query.seen`으로 조회한다. `--json`을 빼면 사람이 읽는 형식으로 표시한다. `--callers`는 **선택한 함수를 부르는 곳**을 다른 파일에서도 찾는다. 한 문장에서 두 번 부르면 횟수도 보여 준다.

## 10-3-4-59-2 · 검토한 계산만 분리하기

위에서 본 반환식에 `결과만들기`라는 이름을 붙인다. 정산에 쓰는 실제 표로 기본 실행과 64KiB 한도에서 각각 변경 전후를 대조한다. 두 경우 모두 총합은 `13/10`이고 변경 파일은 `열합계.omni` 하나다.

```powershell
$choice = @($detail.choices | Where-Object kind -eq 'return')
if ($choice.Count -ne 1) { throw '반환 후보를 확인하세요' }
$edit = @($first,'extract',$detail.target,$choice[0].selector,'결과만들기') + $opts + @(
    '--app-file',$item.file,'--seen',$detail.seen,
    '--rows-case','합산시작','합산누적','합산완료','csv',"$d/주문금액.csv",
    '"단가"','있음("수량")','있음("상품")','[일치(열:"상태",내용:"확정")]','64',
    '--run-memory','64KiB','--json'
)
$review = & ./refactor.ps1 @edit | ConvertFrom-Json -Depth 100
if ($LASTEXITCODE -or !$review.basis) { throw '미리보기 실패' }
$review.changed
$review.change.path
$review.results | ForEach-Object { $_.result.root.payload.fields.'총합'.payload.value }
```

사본이 필요할 때만 다음 명령을 실행한다. 출력 폴더는 새 이름을 사용한다.

```powershell
& ./refactor.ps1 @edit --expect $review.basis --out 'build/정산분리사본'
```

- `--seen`은 살펴본 판본을 확인한다. 선택하지 않은 원문도 포함해 파일 이름·내용·나열 순서, 잠금, 연결한 패키지와 도구가 같아야 한다. 앱 전체에서 한 파일로 범위를 좁힐 수 있다. 한 파일에서 다른 파일로 바꾸거나 범위를 넓히면 다시 조회한다.
- `--expect`는 실제 변경과 실행 예시까지 묶은 미리보기 기준을 확인한다. 두 값은 역할이 다르다. 조회만으로 변경 대상이 확정되지는 않는다. 두 검사를 모두 쓰려면 예시처럼 각각 넘긴다.

## 10-3-4-59-3 · 어디까지 믿을 수 있나

[컴파일러의 앱 구조](../../src/compiler/front/app_view.inc)를 조회당 한 번 검사한다. 프로그램을 실행하거나 실행 파일을 저장하지 않는다. [기존 이름 판별](../../src/tools/refactor_intent.py)과 검사된 참조를 이용한다. 문자열 내용이나 임의의 동의어를 추측하지 않는다. 이름이 드물게 쓰인 후보를 앞에 두되 동점·동명 후보도 남긴다. 결과가 없거나 여러 개면 질문을 돌려준다. 한 후보만 남아도 직접 선택해야 한다.

[비용 검산 앱](../../src/tools/과제비용.omni)의 **“수정당 비용을 정하는 계산을 따로 떼고 싶어”**에는 후보가 세 개다. `비용완료`의 `33-5`에서 `수정당` 칸에 넣는 값은 `33-4`에서 계산한 `수정비용`이다. 이 식만 분리한 사본에서 수정 성공 4, 보류 정답 3, 실패 5인 연습 자료의 비용 합계는 12다. 수정 성공 한 건으로 나누면 12, 보류 정답까지 두 건으로 나누면 6이다. 수정 성공이 없으면 `수정당`은 없음이다. 이는 **검산 도구의 시험 자료**다.

`--choices`는 선택한 함수의 반환·상수·변수 중 앞 40개에 실제 분리 규칙을 적용한다. 나머지가 있으면 `truncated`로 표시한다. 모호한 반환, 실패 전파, 간접 파일 읽기 등 제외 사유를 보여 준다. 새 이름의 충돌 검사와 실행 검증은 분리 단계에서 한다. 임시 문장 번호는 판본을 넘겨 재사용할 고정 ID로 취급하지 않는다. 이 경로는 Windows 일반 앱을 대상으로 하며 여러 앱 동시 수정과 기기 대상은 지원하지 않는다.

## 10-3-4-59-4 · 전송할 자료와 실제 작업 비용

동일한 실행기로 전체 구조 한 번과 후보 조회 후 선택한 함수 조회를 비교했다. 명령의 JSON 응답 본문만 세었다. 마지막 줄바꿈 두 바이트가 포함된 [직전 측정](APP-EXTRACT.md)과 기준이 다르다.

| 앱 | 응답 | UTF-8 바이트 | o200k_base | cl100k_base | Qwen2.5-Coder |
|---|---|---:|---:|---:|---:|
| 정산 | 전체 구조 | 93,310 | 35,406 | 36,241 | 37,497 |
| 정산 | 후보 | 622 | 210 | 234 | 227 |
| 정산 | 선택 함수와 호출·분리 후보 | 1,054 | 370 | 452 | 412 |
| 비용 검산 | 전체 구조 | 118,116 | 44,851 | 45,587 | 47,424 |
| 비용 검산 | 후보 | 1,334 | 415 | 433 | 409 |
| 비용 검산 | 선택 함수와 호출·분리 후보 | 1,355 | 469 | 528 | 475 |

선택 조회는 다른 함수 본문과 무관한 참조를 전송하지 않는다. 내부에서는 두 번 검사한다. 전체 구조와 정보량이 다르고, 요청·도구 호출·재시도·저장·최종 검증 비용도 이 표에 없다. 두 앱 모두 개발 중 사용했으므로 [처음 보는 과제의 AI 완료율과 성공당 비용](AI-EDIT-PLAN.md)은 이번 결과로 산출할 수 없다.

[전체 검사](../../build-check.ps1)는 아래 첫 명령을 포함한다. 두 번째는 [표현 실험](../../tests/review_representation.py)의 로컬 사전과 토큰 계산 도구가 준비된 경우에만 사용한다.

```powershell
python -B -X utf8 tests/check_app_explore.py --exe build/first/omnis.exe
python -B -X utf8 tests/check_app_explore.py --exe build/first/omnis.exe --measure
```

## 10-3-4-59-5 · 언제 결과를 받았나

새 폴더에서 시작한 로컬 전체 검사의 누적 시간이다. 두 세대와 입력 확인까지 1분 49초, 출력·호출·재배치까지 2분 24초, 앱별 판본까지 3분 53초, 여러 파일의 구조 변경까지 4분 5초, 이번 조회와 변경까지 4분 19초, 가상 기기를 포함한 종료까지 34분 44초였다. 한 번의 관찰로 속도 개선이나 사람이 실제로 대기한 시간을 판단할 수 없다.

두 세대에서 만든 실행기와 직전판의 실행기 지문은 모두 `47a3bda9a71b966e90bb0fa4df61603730f545f15afffdc69ffb63047c723ee4`였다. 이번 변경은 Python 편집 도구에 있으며 초기 제작본 13개와 외부 제작 도구의 역할은 유지했다.
