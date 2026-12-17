# 10-3-4-6-6 · 기기 오류 주소에서 원문 찾기

[대상 사전 검사](CHECK-TARGET.md) · [호출에 따라 달라지는 중단 예고](CALL-VALUES.md) · [가상 기기 실행](VIRT.md) · [언어의 현재 수준](LANGUAGE-FOUNDATION.md)

**기기가 멈추면 어디를 봐야 할까?**　[나머지 예제](../../examples/rv64/나머지.omni)의 `잘못된계산`을 실행하면 기기는 `OMNIS ERR 0a 0000000080000280` 한 줄을 남긴다. 그 줄과 빌드할 때 받은 `faultKey`를 함께 주면 `check-target`이 25행 `5-2`의 `17 % 0`을 가리킨다. 여기서 `%`는 나눗셈의 나머지를 구하는 연산이다. 0으로 나누려 해서 멈췄다.

### 10-3-4-6-6-1 · 예제로 확인하기

[빌드 안내](../../BUILD.md)에 따라 Windows PowerShell 7.5 이상과 QEMU(가상 기기)를 준비한 뒤 프로젝트 폴더에서 실행한다. 새 출력 경로를 쓴다. 이 예제에서만 기기 종료 코드 10을 기대한다.

```powershell
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$qemu = Resolve-Path .tools/virt-check/xpack-qemu-riscv-9.2.4-1/bin/qemu-system-riscv64.exe
$omnis = Resolve-Path build/first/omnis.exe
$source = 'examples/rv64/나머지.omni'
$elf = 'build/zero.elf'
$target = '--rv64-virt','잘못된계산'
$record = & $omnis build $source $elf @target | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$record.faultKey) { throw '빌드 실패' }
$line = & $qemu -machine virt -accel tcg -m 64M -smp 1 -bios none -kernel $elf -display none -monitor none -serial stdio -nic none -no-reboot
if ($LASTEXITCODE -ne 10 -or $line -notmatch '^OMNIS ERR 0a ') { throw '기기 출력 확인 필요' }
$line
& $omnis check-target $source @target --fault $record.faultKey $line
```

출력 예시는 다음과 같다. 빌드의 경로와 판본에 따라 주소나 파일 표기는 달라질 수 있다.

```text
OMNIS ERR 0a 0000000080000280
기기 오류 0a · 명령 주소 0000000080000280 · 중간 명령 6
examples/rv64/나머지.omni:25 [5-2] 잘못된계산 · % · 0으로 나누기 · 이 계산에 도달하면 중단
```

실제 사용 때는 **처음 만든 실행 파일과 함께 빌드 결과와 옵션을 보관한다.** 앱 원문, 패키지, 잠금 파일, 제작 도구도 같은 판본을 사용한다. 조회할 때는 출력 파일을 제외하고 시작 함수·작업·장치·패키지 등 원래 옵션을 다시 지정한다. 검사기는 메모리에서 같은 변환을 해 보고 결과 파일을 쓰거나 기기를 다시 실행하지 않는다. 변환 시간과 메모리가 든다.

### 10-3-4-6-6-2 · 어떤 기록을 믿을 수 있나

같은 책도 판이 달라지면 같은 페이지가 다른 문장을 가리킨다. 기기 프로그램은 문장에 붙인 고정 ID만 고치면 실행 파일까지 같을 수 있다. [빌드](../../src/targets/virt/build.inc)와 [대상 검사](../../src/compiler/standalone.inc)는 세 가지를 함께 확인한다.

1. **판본**　`build --rv64-virt`의 결과와 `check-target --rv64-virt --json`에 `faultKey`가 있다. 규칙 이름 `omnis-virt-fault/1`, 읽은 앱 원문의 지문 또는 정규 저장본의 판본, 검증한 잠금 내용의 지문(없으면 `-`), 기기 실행 파일 지문을 이 순서로 콜론으로 이어 SHA-256(내용 지문)을 구한다. 별도의 경로명과 실행 도중 읽은 데이터는 추가하지 않는다. 원문 위치를 정하는 방식이 바뀌면 규칙의 판본도 올려야 한다.
2. **주소와 이유**　[기계어 생성기](../../src/compiler/rv64.inc)가 실제로 내보낸 오류 처리 위치로 가는 명령과 오류 번호를 대조한다. `--stats`의 문장 구간 안에 있는 이웃 주소는 채택하지 않는다. 한 줄에 덧셈이 두 개여도 [해당 연산](../../src/compiler/target_guards.inc)을 구별한다.
3. **작업**　여러 작업이 있는 프로그램은 보고된 시작 작업에서 오류 함수에 갈 수 있는지 확인한다. 함수 호출, 자식 작업, 작업 구역, 정리 작업을 따라가고 순환에서 같은 함수를 다시 방문하지 않는다.

**보장 범위**　사용자가 준 기록과 빌드가 맞아떨어지는지 확인한다. 로그 자체를 인증하거나 실제로 거친 분기와 호출 순서를 증명하지 않는다. 서로 다른 시작 작업이 같은 함수를 부를 수도 있다. 뒤늦게 현재 소스로 만든 키를 옛 기록에 붙이면 판본을 구분할 근거가 사라진다. 실제로 실행한 파일이 있으면 빌드의 `sha256`과도 대조한다.

### 10-3-4-6-6-3 · 자동화에서 쓰는 법

`check-target 원본 --rv64-virt [원래 옵션] --fault 빌드키 "오류 한 줄" --json`으로 조회한다. 키는 소문자 16진수 64자리다. 기기 출력에서 줄바꿈을 뺀 한 줄을 하나의 인자로 넘긴다. `OMNIS ERR 코드 주소` 또는 `OMNIS TASK 번호 ERR 코드 주소` 형식이다. 번호와 코드는 16진수 두 자리, 주소는 16자리다.

| 검사 결과 | 프로그램에서 읽을 내용 |
|---|---|
| 일치 | 종료 0. `phase=image`, `buildable=true`, `faultMatched=true`. `fault` 안에 `code`, `address`, 해당하면 `task`, 확인한 `site` 한 곳이 있다. 전체 주의 위치가 필요하면 `--fault`를 빼고 조회한다. |
| 변환 성공 후 기록 불일치 | 종료 2. `phase=fault`, `buildable=true`, `faultMatched=false`. `E_FAULT_KEY`는 빌드가 달라졌을 때, `E_FAULT_SITE`는 작업·주소·이유가 맞지 않을 때다. 추정한 문장이나 ID를 주지 않는다. |
| 변환 전 거절 | 형식 오류나 다른 대상은 `E_ARGUMENT`, 주소 폭·범위·정렬 위반은 `E_FAULT_SITE`로 옵션 단계에서 멈춘다. 원문이나 대상 변환이 실패하면 해당 원인을 먼저 표시한다. `buildable=true`만으로 조회 성공을 판정하지 않는다. |

[출력](../../src/compiler/target_report.inc)의 `site`에는 함수 안의 중간 명령 번호, 줄과 구조 번호, 연산, 이유, 사전 판정이 들어 있다. 파일·함수·모듈과 문장·함수의 고정 ID는 있을 때 표시한다. 사전 판정 `value-dependent`는 이 위치에서 중단할지가 입력에 따라 달라질 수 있다는 뜻이다. 이번 입력에서 실제로 멈췄다는 기록과 양립한다.

지원 범위는 정수 범위 초과(`03`), 음수 반복(`04`), 실행 예산·호출 깊이 한도(`05`), 0으로 나누기(`0a`) 중 원문 연산에 대응하는 검사 명령이다. 한도 검사에는 `budget-dependent`를 쓴다. `OK`, `FAIL`, `TRAP`, 초기화 중단, 직렬 장치 묶음 전송용 `--uart-block`은 이 조회의 대상에서 제외한다.

### 10-3-4-6-6-4 · 직접 대조한 범위

2026-12-17 · Windows x64와 QEMU에서 수행했다. 실물 기기와 임의의 프로그램에서의 성공률은 확인하지 않았다.

| 비교 | 관찰 |
|---|---|
| [직전판](https://github.com/chlgustj0512/omnis/commit/0acef9bcac81dc101f244e5ce602f3afcaa51473)과 기기 실행 파일 | [오류 위치 시험](../../tests/check_fault_sites.py)의 4쌍 모두 바이트 단위로 같았다. 기존 주소표에서 같은 문장으로 나오던 두 덧셈을 새 조회에서 구별했다. |
| 한 문장의 두 덧셈 | `(x + 9223372036854775807) + 1`에서 x가 1이면 첫 덧셈, 0이면 두 번째 덧셈에서 멈춘다. 고정 ID가 같고 중간 명령 번호가 다르다. |
| 동명 함수 | [두 패키지](../../examples/refactor/가게)의 `차감`이 각각 먼저 실패하도록 입력을 바꿨다. 의존 파일 순서를 뒤집고 본문을 다시 검사해도 각 패키지의 함수와 문장 ID가 맞았다. |
| 잘못된 기록 | 3회 부팅에서 실제 오류 8건을 대조했다. 별도 거부 시험 20건에 이웃 주소, 잘못된 작업·이유, 고정 ID만 바꾼 저장본, 빈 줄만 추가한 원문, 사용하지 않는 별명만 바꾼 잠금 파일이 포함된다. |
| [공통 실행 시험](../../tests/check_common_semantics.py) | 메모리 파일과 디스크의 첫 바이트가 1일 때 두 오류 모두 사전 검사의 덧셈과 일치했다. 두 빌드의 키를 뒤바꾸면 각각 거절했다. 이 시험은 위 8건·20건과 별도다. |

```powershell
python -B -X utf8 tests/check_fault_sites.py --exe build/first/omnis.exe --qemu .tools/virt-check/xpack-qemu-riscv-9.2.4-1/bin/qemu-system-riscv64.exe
```

직전판과 비교할 때는 `--previous` 뒤에 별도로 보관한 이전 실행기의 경로를 지정한다. [전체 검사](../../build-check.ps1)에 `-QemuPath`를 주면 실제 기기 오류 대조까지 실행한다. 가상 기기를 생략한 시험은 부팅 0건으로 표시한다.
