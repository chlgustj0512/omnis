# 10-3-4-32 · 기기와 파일 처리기가 입력을 넘기는 순서

[파일 변환](STREAM-BYTES.md)에서는 `check-driver`가 두 번째 출력 칸의 실제 자료형을 알려 준다. `--json`에서는 `streamOutput`을 확인한다.

2026-12-19 · [비교 기준 af77671](https://github.com/chlgustj0512/omnis/commit/af77671fb11784c56e15e1110d549fde16ec69f5) · [전체 판단](LANGUAGE-FOUNDATION.md) · [시작 입력](ENTRY-CONTRACT.md) · [재현 시험](../../tests/check_driver_inputs.py)

**앱이 답을 맞혀도 기기가 같은 함수를 시작하지 못할 수 있다.** 앱은 ‘입력선’과 ‘출력선’을 이름으로 찾아 연결한다. UART(직렬 송수신 장치)는 첫 칸에 수신, 두 번째 칸에 송신을 연결한다. 이름표를 따라 선을 꽂는 사람과 정해진 자리에 선을 꽂는 기계의 차이다. 소스 안의 호출만 따라가면 기계 쪽이 보이지 않는다.

## 10-3-4-32-1 · 위치를 바꿔도 되나

[누적값 응답 예제](../../examples/systems/누적값응답.omni)를 [기본 빌드](../../BUILD.md)로 검사한다. 프로그램은 실행하지 않는다.

```powershell
$exe = '.\build\first\omnis.exe'
$src = '.\examples\systems\누적값응답.omni'
& $exe entry-contract $src 누적응답
& $exe check-target $src --rv64-virt --uart-io 누적응답 --json
```

1. `entry-contract`는 선언을 본다. `deviceBindings`는 외부에서 접근 가능한 주 프로그램 함수에 대해 [기기 입력 규칙](../../src/targets/virt/entry_inputs.inc)에 맞는 후보를 알려 준다. 여기서는 `--uart-io`의 `uart-receive`, `uart-send`다. 실행 중에만 얻는 값이 필요해도 기기가 줄 수 있다. 이때 `protectPosition`은 참이다.
2. [대상 검사](CHECK-TARGET.md)는 선택한 조건으로 본문까지 변환한다. 성공하면 `deviceEntries`에 시작 순번(1부터), 함수 이름, 가능한 경우 모듈과 고정 ID, 실제 입력 방식과 순서를 돌려준다. 예컨대 입력선이 맞아도 본문에 정수 9223372036854775808을 그대로 쓰는 예제는 이 대상에서 `E_RV_RANGE`다.
3. 실제 기기 동작은 별도로 실행해서 확인한다. 파일을 읽을 수 있는지, 장치가 응답하는지, 같은 출력이 나오는지까지는 빌드로 판정할 수 없다.

| 시작 방식 | 기기가 주는 입력 순서 |
|---|---|
| 단독 시작, `--task` | 없음 |
| `--file-in`, `--disk-in` | 각각 메모리 파일, 디스크 파일의 읽기 권한 한 개 |
| `--uart-in`, `--uart-out` | 각각 바이트 수신끝, 송신끝 한 개 |
| `--uart-io` | 바이트 수신끝, 송신끝 |
| `--uart-block` | 이번 바이트, 두 칸인 경우 직전 출력(처음에는 0). 반환값도 바이트 |

## 10-3-4-32-2 · 실제로 깨졌던 변경

[시험의 직렬 예제](../../tests/check_driver_inputs.py)는 `main`에서 37을 전달하고, 별도로 `exchange`를 기기에서 직접 시작한다. 각 판본의 실행기와 편집기를 함께 썼다. 두 편집 모두 `--order output0 input0 --task-case main --require-virt`를 붙였다.

| 요청 | 기준판 | 변경판 |
|---|---|---|
| `reorder exchange` | 편집을 허용했다. 수정본의 일반 실행은 `성공(참)`이고 기기 작업 `main`도 빌드된다. 원래 되던 `--uart-io exchange`는 `E_VIRT_UART`로 실패한다. | `E_ENTRY`로 거절한다. 이 보호는 `--require-virt`를 빼도 유지된다. |
| `signature exchange relay0` | 기존 함수는 보존한다. 미리보기에서 실행기를 20회 호출했고 직접 기기 입구 검사는 없었다. | 기존 함수와 ID를 유지하고 내부 함수만 재배치한다. 미리보기에서 22회 호출했다. 추가 2회는 직렬 입구의 변경 전후 변환이다. |

[편집기](../../src/tools/refactor_inputs.py)는 입력 변경에 `--require-virt`를 주면 지정한 작업 예시에 더해, 대상의 단독 패키지에서 발견한 직렬 연결과 파일 입구를 전후 대조한다. 같은 함수 이름과 결과를 내더라도 ID가 다르면 거절한다. `change.deviceChecks`에 대상과 제작 파일 지문·크기를 기록한다. 이때 `guestExecuted`는 거짓이다. 이전 실행기가 `deviceBindings`를 주지 않으면 해당 조회가 필요한 편집은 `E_ENTRY_POLICY`로 중단한다. 편집기와 실행기를 함께 갱신한다.

**경계**　자동 추가 검사는 위 표의 파일과 직렬 연결에 한한다. 바이트 수가 필요한 `--uart-block`, 여러 장치의 조합, 다른 패키지의 모든 시작 명령을 추측하지 않는다. 선언만 맞고 실제로 쓰지 않는 기기 입구도 선택 검사에서 거절될 수 있다. 미리보기의 실행기 호출 횟수는 [처음 보는 코드의 AI 변경 완료율과 성공당 총비용](AI-EDIT-PLAN.md)을 측정한 값이 아니다.

## 10-3-4-32-3 · 누가 파일 조각을 주는가

[파일 처리 검사](../../src/compiler/front/driver_contract.inc)는 프로그램을 읽고 실제 처리 명령과 공유하는 규칙으로 함수 선택, 입력·반환 자료형, 부작용 제한, 직접 준 값의 형식을 검사한다. 예제의 첫 명령은 새 프로그램 파일을 만든다. 두 번째 명령은 읽을 데이터나 출력 경로를 받지 않고 세 함수도 실행하지 않는다.

```powershell
& $exe build .\src\stream\줄표시.omni .\lines.obc
& $exe check-driver .\lines.obc plan-stream 준비 줄표시 완료 --json
```

일반형은 `check-driver 프로그램 명령 시작 처리 완료 [--arg 값 ...] [--json]`이다. `fold-file`은 원문·정규 패키지·컴파일 파일을 받는다. 나머지는 컴파일한 `.obc`를 사용한다. 완료 함수는 마지막 상태를 받는다.

| 명령 | 시작 입력 | 처리 함수의 입력 순서 |
|---|---|---|
| `fold-file` | 지정한 인자(0~16개) | 상태, 조각 |
| `fold-files` | 없음 | 상태, 조각, 파일 순번(1부터), 해당 파일의 마지막 여부 |
| `fold-rows` | 머리글, 지정한 추가 인자 | 상태, 한 행 |
| `plan-stream`, `save-stream`, `verify-stream` | 지정한 인자 | 상태, 조각, 마지막 여부 |

`omnis-driver-contract/1`에서 `accepted`는 호출 준비 검사 결과다. `executed`와 `dataOpened`는 거짓이다. 거절한 단계는 `program`(프로그램), `selection`(함수 선택), `signature`(입출력), `effects`(외부 동작), `arguments`(직접 입력)로 구별한다. 통과하면 `phase`는 `ready`이고 `programSha256`과 세 함수의 `entries`를 돌려준다. 각 입력은 `slot`(0부터), `type`, `provider`로 읽는다. 정규 패키지에는 판본이 있다. 컴파일 파일에 없는 입력 이름과 ID는 추측해서 채우지 않는다.

## 10-3-4-32-4 · 확인한 범위

- **직렬**　QEMU(가상 기기)에서 입력 0·37·255를 변경 전후 각각 보내고 같은 바이트가 돌아오는지 확인했다. 다른 함수를 검사한 것으로 바꾼 응답은 편집기가 거절했다.
- **파일**　769바이트를 Windows의 `fold-file`이 512와 257바이트로 나눠 넘겼다. 기기의 메모리 파일과 디스크에서는 별도 시작 함수가 한 번 읽어 같은 누적 함수를 불렀다. 세 경로에서 센 크기가 769였다. 누적 함수는 조각을 받으므로 읽기 권한을 주는 `--file-in`에 직접 넣으면 거절된다. 기기 예제는 한 번에 읽을 수 있는 이 입력만 비교한다.
- **경계와 실패**　513바이트 파일과 빈 파일에서 파일 번호와 마지막 여부가 (1, 거짓), (1, 참), (2, 참) 순서였다. 표 처리는 준비 검사를 통과해도 첫 열이 기대와 다르면 실제 시작 함수가 실패했다. 변환의 계획·저장·검증도 실제 명령과 비교했다.
- **제작**　[최종 입력](FOUNDATION-CHECK.md)은 275개에서 278개로 바뀌었다. 원문 263개, 초기 제작에서 가져온 파일 13개, 제작 중 준비한 파일 2개다. 이전과 새 초기 제작본의 검증 목록 25개 중 초기 실행기만 달랐다. 별도 씨앗 지문도 달라졌다. 최종 제작에 쓰는 13개는 모두 같았다. [등록한 두 초기 제작본](../../src/assembly/approved-bases.sha256)으로 각각 만든 최종 실행기의 SHA-256(내용 지문)이 같았다. 과거 `stream`, `side`, `trace` 명령 집합도 각각 두 세대로 만들어 [예제를 실행](../../tests/check_build_variants.py)했다.

```powershell
python -B -X utf8 tests/check_driver_inputs.py --exe $exe --qemu $qemu
```

`$qemu`는 [빌드 안내](../../BUILD.md)의 RISC-V 가상 기기 실행 파일이다. `--qemu`와 경로를 모두 생략하면 가상 기기 실행은 미검증으로 남는다.
