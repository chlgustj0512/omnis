# 10-3-4-5 · 빌드와 실행 결과를 다시 확인하는 법

[언어 재점검](LANGUAGE-FOUNDATION.md) · [빌드 환경](../../BUILD.md) · [검사 진입점](../../build-check.ps1)

2026-12-16 Windows x64, PowerShell 7.7.0, Zig 0.17.0, Python 3.14.4, QEMU RISC-V 9.2.4 환경의 프로젝트 자체 검증 기록이다. 외부 자료는 시험 방법과 운영체제 규약에만 사용했다. 이 결과가 다른 컴퓨터의 시간이나 실제 장치의 동작까지 보증하지 않는다.

## 10-3-4-5-1 · 현재 컴파일러가 만들어지는 순서

1. [이전 판](https://github.com/chlgustj0512/omnis/blob/77d8c876bd0b879e47ce8b4dce25ca35580a875c/build-sources.ps1)은 trace, side, diagnostics 빌드의 일부를 읽어 메모리에서 다시 썼다. 스크립트와 최종 C 구현이 함께 변했다.
2. [현재 진입점](../../build-sources.ps1)은 [초기 제작](../../build-pages.ps1)을 호출하거나 이미 준비한 두 세대의 폴더를 받는다. 경로와 내용 지문을 정렬한 목록의 지문을 먼저 확인하고, 각 세대에서 실제 파일 지문을 다시 대조한다. 목록에 포함된 초기 실행기와 조립 전용 파일은 판본에 따라 다르다. [복사 목록은 40개에서 30개로](DIRECT-INPUTS.md), [24개](PORTABLE-INPUTS.md)를 거쳐 [23개로 줄었다](ADDRESS-INPUTS.md). 초기 제작기가 쓰는 뷰 생성과 [원문 조립](SELF-ASSEMBLY.md)은 남겨 뒀다.
3. 검증 목록 중 선언된 파일만 새 폴더에 복사한다. 이전 폴더 전체를 헤더 검색 경로에 넣지 않는다. 기존 개체 파일은 가져오지 않는다. [내장 자료](../../src/assembly/data.c)를 검증한 입력에서 다시 만들고 모으기·관찰범위 규칙의 지문을 확인한다. 상대 경로를 쓰는 초기 제작용 부품 때문에 [식 연결](../../src/compiler/expr_link.c)은 현재 원문 그대로 복사한다.
4. [명령 처리](../../src/compiler/compiler.c)와 [내부 생성기](../../src/bootstrap/lower/generator_vm.c)는 [공통 원문 처리](../../src/compiler/gates_front.inc)와 [중간 명령 실행](../../src/compiler/core_execute.inc)을 사용한다. 생성기 전용 경계는 C 컴파일 조건 `OMNIS_GENERATOR_EXPORT`로 표시한다. 두 실행 상태의 메모리를 합치지 않았다. 기기용 명령은 [현재 변환기](../../src/compiler/rv64.inc)에서 연결한다.
5. 두 세대에서 실행기를 각각 만들고 자체 점검과 지문 대조를 마친 뒤 최종 파일을 낸다. `rebuild.json`에 `units`(직접 컴파일하는 파일), `includes`(준비된 폴더 뒤에서 찾는 순서), `imports`(초기 제작기에서 받는 파일), `current`(현재 컴파일러 폴더와 파일 읽기 구현의 지문)를 남긴다. `stage:`는 각 세대의 출력 폴더를 가리킨다. 이 목록은 모든 시스템 헤더의 의존 관계를 전개한 결과가 아니다. [빌드 입력 검사](../../tests/check_build_inputs.py)가 사본과 입력 지문, 빠진 항목과 예상 밖의 파일을 검사한다.
6. 기본 검사에서 Zig 전처리기(컴파일 전 원문을 펼치는 도구)로 직접 컴파일하는 7개 파일을 두 세대에서 각각 다시 읽는다. `compiler-includes.json`은 각 파일이 불러온 프로젝트 원문의 깊이와 경로를 순서대로 담는다. 두 세대의 목록 일치, 현재판 소스 도달 여부, 내부 생성기와 명령 실행기의 공통 파일 선택을 확인한다. 시스템 헤더와 내장 바이트는 이 목록 밖이다. 최초 분리 당시 Windows 검사에서는 서로 다른 프로젝트 경로 243개를 확인했다.

| 직접 확인한 조건 | 결과 |
|---|---|
| 77d8c87 실행기와 파일 수정 전 새 빌드 두 세대 | 모두 3,563,008바이트, SHA-256(내용 지문) `d33025c89d43709153908a78ef9096d7ac6b7ee539c67a52c158da0e100071c2` |
| 파일 수정 후 이전 캐시, 새 캐시, 캐시를 지정하지 않은 새 빌드 | 모두 3,563,520바이트, 지문 `d3b2854b16c7f282b9f2fd400a68308d3c5062fb2da90d831c3627dfde1b4038` |
| 별도 폴더에 src와 현재 빌드 스크립트만 복사하고 `if(checked>=0)`를 `if (checked >= 0)`로 변경 | 과거 세 드라이버 없이 준비된 입력으로 빌드. 수정 후 지문과 동일 |
| 캐시 검증 목록에서 실행기 항목 삭제 / 첫 입력의 내용 교체 | 각각 `E_BOOTSTRAP_ID` / `E_INPUT`. 최종 실행기 없음 |

이전 구현과의 동등성은 파일 읽기 변경 전 실행 파일 자체를 대조했다. 빌드 시간이나 유지보수 비용의 절감률은 측정하지 않았다. [재현 빌드의 정의](https://reproducible-builds.org/docs/definition/)와 비교해도, 동일 Windows 도구 조합 밖에서 독립적으로 재현한 범위는 제한적이다. 초기 제작기와 현재판 사이의 중복은 남았다. 공통화 후보는 같은 프로그램을 각각 통과시킨 뒤 한 부품씩 이전한다.

## 10-3-4-5-1-1 · 원문 공유 전의 줄 번호 의존성

[후속 실험](DIRECT-INPUTS.md)에서 8개 규칙을 제거한 뒤 기기 명령 생성에서 10개를 더 제거했다. 그때의 [줄 이동 대조](TARGET-INPUTS-CHECK.json)에서는 37개 중 36개가 멈췄다. [검색·검산과 내부 생성기 통합](PORTABLE-INPUTS.md) 뒤에는 [26개 중 25개](PORTABLE-INPUTS-CHECK.json), 주소 계산 통합 뒤에는 [23개 중 22개](ADDRESS-INPUTS-CHECK.json)가 멈췄다. 아래 표와 분석은 변경 전의 기록이다.

**실험**　2026-12-16에 [초기 제작](../../build-pages.ps1)의 다섯 조립 단계에서 실행 중에 사용하는 입력 목록을 직접 조회했다. [별도 검사](../../tests/probe_bootstrap_views.py)는 각 조립 규칙을 원래 입력으로 실행해 출력 파일의 내용 지문을 확인했다. 그 다음 입력 사본 맨 앞에 빈 줄 하나를 추가해 같은 규칙을 실행했다. 오류 때 출력이 남지 않았는지, 성공 때는 빈 줄 이외의 내용까지 바뀌었는지 확인했다. 앞 단계에서 바꾼 입력을 다음 단계로 이어 보내지 않고 각 조립을 독립적으로 시험했다.

| 단계 | 원래 입력과 결과가 일치한 조립 수 | 빈 줄 추가 후 시작 줄 불일치 |
|---|---:|---:|
| [호스트](../../src/assembly/호스트조립.omni) | 10 | 9 |
| [상태](../../src/states/상태조립.omni) | 4 | 4 |
| [읽기](../../src/rom/읽기조립.omni) | 7 | 7 |
| [목록](../../src/dense/목록조립.omni) | 27 | 27 |
| [묶음](../../src/pages/묶음조립.omni) | 7 | 7 |
| 합계 | 55 | 54 |

[규칙별 결과](BOOTSTRAP-VIEWS-CHECK.json)는 한 세대 기준이다. 두 세대가 일치했다. [이전 공개판](https://github.com/chlgustj0512/omnis/commit/c8ee9294b1e8c23174910c6598c6fc3d527dc23c)에서도 같은 결과였다. 입력 경로는 54개이고 `seed/main.c`를 두 규칙이 서로 다르게 사용한다. 유일하게 통과한 `명령`은 `bootstrap/portable/board.c`의 앞에 추가된 빈 줄을 그대로 출력에 남겼다.

**해석**　실제 빌드에서 입력이 바뀌면 먼저 `E_VIEW_INPUT`으로 지문 차이를 알린다. 시험은 그 다음의 조립 연산을 별도로 호출했다. 54개에서 `E_VIEW_START`로 중지했으므로 입력 지문만 새로 등록해서는 통과하지 못한다. 잘못된 코드를 조용히 내보낸 사례는 없었다. 이 실험으로 일반 편집의 실패 확률이나 소요 시간을 산출할 수 없다.

**최종 컴파일러로 이어지는 경로**　`rebuild.json`에 명시한 복사 목록과 두 세대의 전처리기 기록 `compiler-includes.json`을 대조했다. 55개 중 32개의 출력을 현재 컴파일러가 직접 읽었다. 이 중 31개가 줄 이동에 민감했다. 그 32개를 만드는 과정에 앞 단계 출력 6개가 더 필요했고 이 6개도 모두 줄 이동에 민감했다. 나머지 17개는 이 파일 연결을 따라 최종 입력으로 들어오지 않았다. 초기 도구를 만들 때는 여전히 필요하다. [검사기 분리](READER-STOPS.md)는 중간 실행기의 불필요한 변경을 줄였고, 표의 54개는 그대로 남았다.

**후속 조치**　[이전판의 목록 조립](https://github.com/chlgustj0512/omnis/blob/3a0ba6b325d8c49d1663bd0a91ff8ef146203f2e/src/dense/목록조립.omni) 38·39·40번은 작업의 40행, 작업 이력의 12행, 책임 추적의 105행을 바꿨다. [원문 공유와 재검사](DIRECT-INPUTS.md)에서 세 규칙과 같은 원인으로 생긴 다섯 규칙을 제거했다. 아래 명령은 실행한 판본의 수치를 출력한다.

전체 검사까지 마친 로컬 빌드를 사용한다. 현재 기본 검사에서는 빌드가 끝난 뒤 새 줄 의존성을 검사한다. 아래 명령은 같은 실험의 관측 결과만 출력한다.

```powershell
python -B -X utf8 tests/probe_bootstrap_views.py ./build/first
```

**2026-12-17 추가 검증**　[검사기](../../tests/check_build_inputs.py)가 Zig 전처리기의 두 출력을 대조한다. `-H`에는 어떤 원문이 무엇을 불렀는지가 보인다. `-MMD`에는 C의 `#embed`로 넣은 실행용 자료도 나온다. 앞의 목록에 승인된 내장 자료를 더한 결과가 뒤의 목록과 컴파일 단위마다 같아야 한다. 두 세대의 경로, 입력별 SHA-256(내용 지문), 그 파일을 쓰는 컴파일 단위가 일치해야 한다.

`compiler-inputs.json`은 파일에서 사용처로 찾는 목록이다. [파일 누적 공개판](https://github.com/chlgustj0512/omnis/tree/bef1f0f80f694a0752165df972158723188899de)의 Windows 빌드에서 확인한 프로젝트 입력은 다음과 같다.

| 기원 | 경로 수 | 포함 범위 |
|---|---:|---|
| `source` | 227 | `src` 아래에서 읽은 원문. 예를 들어 `seed/fold_file.inc`가 어느 컴파일 단위에 들어갔는지 `units`에서 확인한다. |
| `bootstrap` | 30 | 초기 제작본에서 받아 그대로 사용한 21개와 실행기에 내장한 `.obc` 9개. |
| `staged` | 3 | 현재 판본의 식 연결 사본 한 개와 두 규칙에서 만든 헤더. |
| 합계 | 260 | 전처리 단계에서 확인한 서로 다른 프로젝트 경로. 두 세대를 두 번 세지 않았다. |

[실행 비용 대조](EXECUTION-COST.md)에서 [시간 측정 원문](../../src/compiler/front/fold_usage.inc)이 추가돼 원문 228개, 전체 261개가 됐다. 초기 제작본에서 받는 30개는 그대로다. 두 판본의 초기 실행기와 초기 제작본 목록은 바이트 단위로 일치했다.

[주기 입력](PACED-INPUT.md)에서는 [공급 작업](../../src/compiler/front/fold_pace.inc) 한 파일이 추가돼 원문 229개, 전체 262개다. 준비된 실행기를 담당하는 `stage:address_vm.c`에만 포함되는지 확인한다. 초기 제작본에서 읽는 입력은 여전히 30개다.

[계산 구간에 주기 입력 전달](PACED-REGIONS.md)에서 원문 232개, 전체 265개가 됐다. [공통 시계 계산](../../src/compiler/front/pace_clock.inc)은 명령 실행기와 파일 공급 경로가 공유한다. [주기 계산](../../src/compiler/front/blocks.inc)과 [대기](../../src/compiler/front/block_timer.inc)는 명령 실행기에서만 사용한다. 초기에 가져오는 30개와 줄 위치 의존 36개는 유지했다.

[두 작업 비교](COOPERATION.md)에서는 [실행 양보와 우선순위 조절](../../src/compiler/front/cooperate.inc)을 두 실행 경로가 공유해 원문 233개, 전체 266개가 됐다. 명령 실행기와 파일 공급 경로가 이 한 파일을 사용하며 내부 검사기에는 포함되지 않는다. 초기 제작본에서 가져온 30개와 줄 위치에 의존하는 36개는 유지했다.

[프로그램 내부 작업 전환](TASK-TURNS.md)에서 [전환 간격과 멈춘 위치의 공통 처리](../../src/compiler/front/turns.inc)가 추가돼 원문 234개, 전체 267개다. 원본을 바로 실행하는 명령 실행기와 바이트코드 실행기가 공유한다. 초기 제작본에서 가져오는 파일 30개와 줄 위치 의존 36개는 그대로다.

[표를 읽는 구조 편집](ROW-REFACTOR.md)에서 [칸과 상태 비교](../../src/compiler/front/row_review.inc)를 원문으로 추가했다. 실행용 파일을 읽는 내부 실행기 한 곳에서만 불러오는지 두 세대의 실제 입력으로 검사한다. 원문 235개, 초기 제작 입력 30개, 각 세대에서 준비한 파일 3개로 전체 268개다. 줄 위치 의존은 직접 16개, 선행 5개, 그 밖의 조립 15개다.

2026-12-17 갱신 · [동시 작업의 구조 편집](TASK-REFACTOR.md)에 필요한 [작업과 전달값 비교](../../src/compiler/front/task_review.inc)를 원문으로 추가했다. 두 세대에서 `compiler/compiler.c` 한 곳에서만 불러온다. [실제 입력 검사](../../tests/check_build_inputs.py)로 확인한 당시 목록은 원문 236개, 초기 제작 입력 30개, 준비한 파일 3개로 모두 269개다. 줄 위치 의존은 직접 16개, 선행 5개, 그 밖의 조립 15개로 유지된다.

[검색·검산과 내부 생성기](PORTABLE-INPUTS.md)의 중복 조립을 없앴다. 두 세대에서 확인한 당시 입력은 원문 243개, 초기 제작 입력 24개, 준비한 파일 3개로 모두 270개다. [줄 이동에 멈춘 25개](PORTABLE-INPUTS-CHECK.json)는 직접 10개, 선행 3개, 그 밖의 조립 12개로 나뉜다.

[주소 계산](ADDRESS-INPUTS.md)에서는 `stage:address_vm.c`를 [현재 원문](../../src/targets/current/address_vm.c)으로 대체했다. 현행 입력은 원문 244개, 초기 제작 입력 23개, 준비한 파일 3개로 전체 270개다. [첫 줄 이동에 멈춘 22개](ADDRESS-INPUTS-CHECK.json)는 직접 9개, 선행 1개, 그 밖의 초기 조립 12개다. 위 문단들의 경로와 수치는 각 판본을 검사한 기록이다.

이 수치는 7개 컴파일 단위의 전처리를 같은 옵션으로 다시 수행해 확인했다. 운영체제 헤더, 제작 도구 자체, 초기 제작기의 모든 선행 단계, 연결 과정 전체는 집계에서 제외했다. 여전히 실행기 제작에 외부 도구가 필요하다. 임시 사본에서 내장 자료와 파일 누적 원문을 각각 목록에서 빼거나 저장된 지문을 바꾸면 검사가 실패했다. 기존 목록은 덮어쓰지 않는다.

## 10-3-4-5-2 · 파일 위치의 경계

`M = 2⁶³−1`로 두고 같은 일반 파일을 사용했다. 문법상 위치가 유효해도 시작 위치에 요청 길이를 더하면 끝 다음 위치를 표현하지 못할 수 있다. 이전 Windows 실행기의 한 바이트 읽기에서는 M에서, 조각 읽기에서는 M, M−1, M−2, M−4095에서 실패를 재현했다. M−4096의 조각은 이미 파일 끝이었다. 이것은 관찰한 경계다. Windows 내부에서 오류를 결정한 코드까지 확인한 것은 아니다.

[파일 읽기 구현](../../src/seed/file_resources.inc)은 읽기표와 정수 범위를 먼저 검사한다. 요청 길이가 M−위치보다 클 때만 같은 손잡이로 현재 길이를 조회한다. 이미 끝났으면 없음, 남았으면 그 길이만 읽는다. 원래 확보한 공간과 읽기 요청량은 따로 관리한다. 경로 이름으로 다시 열거나 처음 길이를 저장해 재사용하지 않는다. 다른 작업이 파일을 변경할 때의 원자적 스냅숏은 제공하지 않는다.

Microsoft의 [ReadFile](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-readfile), [GetFileSizeEx](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfilesizeex), [LARGE_INTEGER](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-large_integer-r1) 규약을 참조했다. 특정 운영체제의 오류 번호 87을 일괄적으로 파일 끝으로 바꾸면 실제 읽기 실패를 숨기게 된다.

| 같은 조건에서 확인한 판정 | 시험 방식 |
|---|---|
| 입력 두 바이트 0과 255, 마지막 바이트, 파일 끝, 조각의 없는 항목, 음수, 2³², M 부근 | 파일 사례 11종을 Windows 원문·정규 저장본·바이트코드와 기기 메모리 파일·디스크에서 대조. 기기 디스크의 끝과 음수는 자료 쪽 읽기 0건도 검사 |
| 정상 위치 읽기에 오류 87, 최대 위치의 바이트와 조각 길이 조회에 오류 30 주입 | 세 경우 모두 `read_failed`와 운영체제 코드 보존 |
| 길이 M인 파일을 가정해 M−1에서 조각 요청 | 요청이 정확히 한 바이트일 때만 검사용 가상 값 123을 제공하고 결과를 확인. 실제 거대 파일 실험과 구분 |
| 정수 최솟값·최댓값과 논리 모름 | 일반 실행과 기기에서 같은 값. 거짓이나 0으로 바뀌는 경우 거부 |
| 2⁶³ 상수, 해당 위치의 바이트, 유리수 1/3 | Windows는 각각 정확한 수, 위치 범위 실패, 정확한 분수. 기기 빌드는 처음 두 경우 `E_RV_RANGE`, 마지막 `E_RV_TYPE`으로 거부하고 실행 파일 없음 |
| M + 1 | Windows 값 2⁶³. 가상 기기 작업은 실행 중 `ERR 03`과 명령 주소를 보고하고 상태 6으로 종료 |

[공통 검사](../../tests/check_common_semantics.py)의 기기 부팅 26건은 파일 22건과 숫자·상태 4건이다. [오류 주입 부품](../../tests/region-faults/file_read_probe.inc)은 별도 검사판에서만 사용한다. [기존 파일 검사](../../tests/check_virt_file.py)에서도 최대 위치의 두 답을 허용하던 예외를 제거했다. [디스크 검사](../../tests/check_virt_disk.py)의 손상 입력과 실제 기기 오류 검사는 유지한다. 🟢T1 Yang 외, [PLDI 2011 컴파일러 대조 시험](https://www.flux.utah.edu/paper/yang-pldi11)은 의미가 정해진 프로그램의 실행 결과를 비교하는 방법의 참고 자료다. 이 프로젝트에서는 정해 둔 기대값도 개별적으로 대조한다.

## 10-3-4-5-3 · 실행기만으로 확인한 규모 한계

[실험 원문 생성](../../tests/probe_language_limits.py)은 같은 구조에서 함수 입력을 16개에서 17개로 늘리거나 함수 1,365개 중 시작 함수에 문장만 추가한다. 앞의 경우 결과 0에서 `E_RESOURCE`로 바뀌었다. 뒤의 경우 4,095문장(74,741바이트)과 4,096문장(74,761바이트)은 결과 1, 4,097문장(74,781바이트)은 `E_RESOURCE`였다. 한도 상향 시 올바른 결과로 성공하는 경우도 허용한다. 호출 깊이, 전체 작업 공간의 크기나 여러 패키지의 총량을 측정한 결과는 아니다.

Windows PowerShell 7.5 이상에서 [도구 준비](../../BUILD.md)를 마치고 프로젝트 루트에서 재현할 수 있다. QEMU 실행 파일 경로는 로컬 설치에 맞춰 지정한다. 첫 명령은 새 출력 폴더가 필요하다.

```powershell
.\build-check.ps1 -Destination .\build\foundation -QemuPath .\.tools\virt-check\xpack-qemu-riscv-9.2.4-1\bin\qemu-system-riscv64.exe
python -B -X utf8 tests/check_build_inputs.py build/foundation --zig .tools/zig-x86_64-windows-0.17.0/zig.exe
python -B -X utf8 tests/check_common_semantics.py --exe build/foundation/omnis.exe --fault-exe build/foundation/region-faults.exe --qemu .tools/virt-check/xpack-qemu-riscv-9.2.4-1/bin/qemu-system-riscv64.exe
python -B -X utf8 tests/probe_language_limits.py --exe build/foundation/omnis.exe
```
