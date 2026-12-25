# 10-3-4-57 · 여러 파일을 함께 검토하고 그대로 제작하기

[직전판 76f39d5](https://github.com/chlgustj0512/omnis/commit/76f39d5f9b655320555148e74b94e6cb22ee0e09) · [두 앱과 숫자 읽기](LINKED-SOURCES.md) · [단일 원문용 키](INPUT-KEY.md) · [회귀 검사](../../tests/check_source_keys.py)

**목적**　세 장짜리 주문서를 검토했다면 인쇄할 때도 세 장 모두 같은 순서와 내용이어야 한다. 검토 키는 그때 읽은 원문들과 의존 패키지의 잠금 정보를 다시 대조할 수 있게 한다. 이전에는 원문을 여러 개 지정해 제작할 수 있었지만 `review-upgrade`는 추가 원문을 패키지로 세어 정산 앱의 검토를 `E_IMPORT`로 거절했다.

## 10-3-4-57-1 · 두 앱을 검토하고 정산만 제작하기

[기본 제작](../../BUILD.md)을 마친 프로젝트 폴더에서 실행한다. 이 예제는 두 앱이 이미 사용하는 판본을 그대로 후보로 지정한다. 검토할 변경이 있으면 자동 제작을 멈춘다. 실제로 새 판본을 쓰려면 검토 후 그 판본으로 만든 잠금과 새 패키지를 `--lock`과 `--library`에 지정한다.

```powershell
$ErrorActionPreference = 'Stop'
$exe = '.\build\first\omnis.exe'
$app = 'src/tools/조건찾기.omni'
$more = @('--source','src/tools/표누적.omni','--source','src/tools/열합계.omni')
$lib = 'src/stdlib/numbers/수읽기.ons'
$bill = 'src/tools/정산.lock'
$cost = 'src/tools/편집비용.lock'
$apps = @('--consumer','정산',$bill,$app) + $more + @($lib) +
        @('--consumer','검산',$cost,$app) + $more + @('--source','src/tools/과제비용.omni',$lib)
$review = & $exe review-upgrade $lib @apps | ConvertFrom-Json -Depth 64
if ($LASTEXITCODE -ne 0 -or $review.needsReview) { throw '변경 내용을 먼저 확인하세요.' }
$row = $review.consumers | Where-Object label -eq '정산'
if (!$row.candidateInputKey) { throw '정산 검토 키가 없습니다.' }
$row.sources | Format-Table
$guard = $more + @('--lock',$bill,'--library',$lib,'--expect-inputs',$row.candidateInputKey)
$check = & $exe check-target $app @guard --json | ConvertFrom-Json -Depth 64
if ($LASTEXITCODE -ne 0 -or !$check.buildable) { throw '사전 검사 실패' }
$out = Join-Path './build' ('정산-' + [guid]::NewGuid().ToString('N') + '.obc')
& $exe build $app $out @guard
if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $out).Hash -ne $check.sha256) {
    throw '검토한 실행 파일을 확인할 수 없습니다.'
}
$out
```

- **패키지 변경 검토**에서는 `--consumer 이름 잠금 첫원문 [--source 추가원문 ...] 기존패키지 ...`를 앱마다 반복한다. 각 앱의 모든 파일을 읽어 둔 뒤 그 내용으로 기준과 후보를 각각 검사한다. 검토표에 앱별 `candidateInputKey`가 나온다. 기준이나 후보가 실패하거나 해당 패키지를 가져오지 않는 앱에는 키가 없다.
- **일반 제작 전 확인**에서는 `check-target 첫원문 --source 추가원문 ... --json` 성공 시 `inputKey`를 얻는다. 이 키로 잠금 없는 앱도 보호할 수 있다. 이전 판본과의 차이를 검토하려면 위의 `review-upgrade`를 먼저 사용한다.
- **검토 뒤 변경 방지**에는 보관한 키를 빌드의 `--expect-inputs`에 전달한다. 옵션을 생략하면 종전처럼 현재 파일로 만든다. 입력이 달라졌을 때 자동으로 다른 키를 받아 재시도하면 검토의 의미가 사라진다.

## 10-3-4-57-2 · 키가 확인하는 범위

[공통 입력 처리](../../src/compiler/front/app_inputs.inc)는 폴더를 뺀 파일 이름, 순서, 각 원문의 내용 지문을 묶는다. 같은 이름과 내용으로 폴더만 옮겨도 키는 같다. 원문 맨 앞의 UTF-8 표식은 제외한다. 빈 줄, 줄바꿈 방식과 한영 표기 변경은 반영한다. 단일 원문은 기존 `v1` 규칙과 파일명 변경 허용을 유지한다.

여러 원문은 `v2.<sourceSetSha256>.<잠금 지문>`이다. 잠금이 없으면 마지막 부분은 `none`이다. 독립 구현에서는 `omnis-app-sources/1` 뒤에 LF를 붙인 다음 문서마다 **이름의 UTF-8 바이트 길이를 십진수로 쓴 값, 콜론 한 바이트, 이름, 원문 SHA-256의 소문자 16진수 64자리, LF**를 순서대로 이어 SHA-256을 구한다. [독립 계산](../../tests/check_source_keys.py)과 프로그램이 반환한 값의 일치를 확인했다.

입력 목록에서 [모듈](LINKED-SOURCES.md#10-3-4-56-6--앱-입력-목록)을 지정하면 바깥 키는 그대로 `v2`이고 내부 첫 줄은 `omnis-app-sources/2`다. **모든 파일**의 이름과 원문 지문 사이에 정규화한 모듈의 UTF-8 바이트 길이, 콜론, 모듈 이름을 넣는다. 소속을 지정하지 않은 파일은 `0:`을 넣는다. [실행 대조](../../tests/check_linked_sources.py)에서 독립적으로 계산한다.

키는 입력의 일치만 보장한다. 계약이나 구현이 바뀌어도 연결에 성공하면 키가 나올 수 있다. 판정과 영향 범위는 따로 확인한다. 실행 환경, 도구 판본, 실행 시 읽는 데이터 및 변경 승인 여부는 포함하지 않는다. 문서별로 읽은 내용을 재사용하며 전체 파일 시스템을 한 시점에 동결하지 않는다. 여러 원문 기능은 현재 Windows 일반 실행 파일을 대상으로 한다.

## 10-3-4-57-3 · 검증 결과

| 확인한 조건 | 실제 결과 |
|---|---|
| 세 번째 원문의 계산을 2에서 3으로 변경 | 기존 키로 새 파일을 만들지 못했다. 같은 이름의 기존 실행 파일은 10을 반환했다. 재검토한 키로 제작한 파일은 11을 반환했다. |
| 첫 파일·중간 파일·끝 파일의 빈 줄, 파일명·순서·추가·제거 | `E_INPUT_SOURCE`로 거절했다. 첫 파일에 잘못을 돌리지 않고 전체 묶음을 가리킨다. JSON의 `error.sources`에서 현재 순서와 각 파일 지문을 검토표의 `sources`와 대조할 수 있다. |
| 앱 원문 수가 한 개로 바뀌거나 다른 버전의 키 사용 | 단일·여러 원문 규칙을 섞으면 `E_ARGUMENT`으로 거절했다. |
| 다른 유효한 잠금과 패키지 쌍, 같은 잠금에 다른 판본 | 각각 `E_INPUT_LOCK`과 `E_REVISION`으로 거절했다. |
| 같은 파일 이름과 내용으로 다른 폴더에 복사하고 UTF-8 표식 추가 | 원래 키로 통과했다. [작업 기록 검사](../../tests/check_linked_sources.py)에서 폴더를 옮겨 다시 만든 실행 파일과 작업 이력이 같다. |
| 두 파일의 같은 구조번호와 같은 바이트 위치에서 호출 | [참조 변경](../../src/seed/upgrade_review.inc)과 [파일 읽기 추가](../../src/seed/effects.inc)를 파일별로 구분했다. [출력 자료형 변경으로 거절](../../src/compiler/front/type_origins.inc)된 경우 물리적인 줄과 구조번호 순서가 달라도 두 이전 호출의 파일·줄·고정 ID가 맞았다. |
| [주문 정산](../../src/tools/정산.ps1)과 [편집 비용 검산](../../tests/check_edit_costs.py) | 원문 3개와 4개는 서로 다른 키를 받았다. 임시 후보로 정산만 갱신했다. 비용 검산은 정산 키로 제작할 수 없었고 기존 실행 파일과 결과를 재현했다. |
| 파일 열기 횟수 | 검사용 실행기에서 기준·후보 비교 한 번에 앱 원문 3개와 잠금, 두 판본을 각각 한 번 읽었다. 사전 검사와 제작은 각 명령마다 원문·잠금·선택한 패키지를 한 번씩 읽었다. 패키지 재검사 옵션을 켜도 같았다. |

```powershell
python -B -X utf8 tests/check_source_keys.py --exe build/first/omnis.exe --fault-exe build/first/region-faults.exe
python -B -X utf8 tests/check_linked_sources.py --exe build/first/omnis.exe
```

첫 검사에 `--previous` 뒤 직전판 실행기 경로를 주면 세 원문으로 제작한 실행 파일도 직접 비교한다. [단일 원문 검사](../../tests/check_input_key.py)에서는 일반 실행, 시험 보드, 가상 기기 일반·작업, 회로의 다섯 출력이 직전판과 같았다. 후속 [여러 원문의 함수 분리](APP-EXTRACT.md)는 이 키로 원본과 사본을 각각 대조한다.

## 10-3-4-57-4 · 이번 검사에서 결과를 받은 시점

Windows의 새 제작 폴더에서 [전체 검사](../../build-check.ps1)를 한 번 실행했다. 시작부터 두 세대와 실제 입력 확인까지 2분 3초, 출력·호출·재배치까지 2분 38초, 여러 원문과 앱별 판본까지 4분 6초, 가상 기기를 포함한 종료까지 34분 52초였다. 각 검사의 소요 시간은 서로 더하지 않는다. 사람이 대기한 시간과 [직전 검사](LINKED-SOURCES.md#10-3-4-56-4--결과를-받기까지-걸린-시간)와의 차이가 어디서 생겼는지는 확인할 수 없다.

두 세대의 실행 파일 지문은 모두 `1a1cd177df224714426e489cd842191319bd73b18930d358ddbabcf78549b457`였다. [기존 비용 검산](../../tests/check_edit_costs.py)은 과거 기록 48건을 다시 계산했다. 처음 보는 코드의 새 편집 성공률이나 성공당 비용은 이번 검사에서 측정하지 않았다.
