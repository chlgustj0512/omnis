# 10-3-4-12-2-4 · 보드에서 상태와 글자를 읽는 과정

2026-12-17 · Windows x64 · [기준판 1f2cf3e](https://github.com/chlgustj0512/omnis/commit/1f2cf3e64f18f2f2a6f27d23a9324255a8dac09d) · [언어 기반 점검](LANGUAGE-FOUNDATION.md) · [앞선 주소 계산 통합](ADDRESS-INPUTS.md)

**이번에 없앤 의존성**　[센서 예제](../../src/states/센서.omni)는 측정값 0과 측정값이 없는 경우를 구별한다. 이 값을 읽는 보드 실행기를 만들 때는 보드 원문의 82·89행을 바꾸고, 그 결과에서 다시 83행 등 여섯 곳을 고쳤다. 이제 그 원문을 그대로 컴파일한다. 글자 상수, 결과 해석, 실행 기록을 따로 고쳐 쓰던 단계도 없앴다.

## 1 · 무엇을 함께 유지해야 하는가

| 입력 예시 | 프로그램이 받는 값 | 사용자에게 보여 주는 안내 |
|---|---|---|
| 영점 | `성공(확인(있음(0)))` | 측정 완료 |
| 빈칸 | `성공(확인(없음))` | 등록된 측정값 없음 |
| 대기중 | `성공(미확인("응답 대기"))` | 응답 대기 |
| 끊김 | `실패("연결 끊김")` | 연결 끊김 |

[검사 코드](../../tests/check_board_inputs.py)는 위 여덟 함수와 빈 글자, `A가🪐`(8바이트), `밤` 400자(1,200바이트)를 사용한다. 기대값을 미리 지정하고 Windows 원문 실행, 시험 보드의 원본 대조 실행과 실행 기록, 일반 기계어 실행 결과를 확인한다. 머리 정보 없이 명령과 자료가 이어지는 파일과 ELF(실행 파일 형식) 파일을 각 11개씩 만든다. 두 형식에서 명령과 글자 데이터가 같은지 파일을 직접 읽어 확인하고, 실행 기록이 명령과 글자의 지문을 각각 정확하게 보고하는지 대조한다.

- **같은 명령, 다른 의미**　완성된 파일의 `응답 대기`를 길이가 같은 `점검 대기`로 바꿨다. 단독으로 실행하면 바뀐 이유를 반환한다. 원본을 함께 지정한 `verify-rv64`와 `profile-rv64`는 불일치 `E_RV_MISMATCH`를 냈다. 명령 부분만 비교하는 구현은 이 검사를 통과할 수 없다.
- **손상된 글자**　같은 위치의 시작 바이트를 잘못된 UTF-8 값으로 바꾸면 실행과 파일 검사 모두 `E_RV_FILE`로 거절했다.
- **예전 기기 파일**　읽기 전용 글자 구간이 없던 제작기로 만든 10개 예제의 두 형식, 총 20개 파일도 현재 실행기에서 읽었다. 1,200바이트 예제는 이 제작기의 1,024바이트 저장 영역을 초과하므로 `E_RV_TEXT_LIMIT`로 거절했고 파일을 남기지 않았다. 이 한도는 예전 형식의 제약이다.

여기서 시험 보드는 `--rv64`와 `run-rv64`다. 운영체제용 `--rv64-virt`를 QEMU에서 부팅하는 [공통 규칙 검사](../../tests/check_common_semantics.py)와 [상태 구별 검사](../../tests/check_state_identity.py)는 따로 수행한다. 위 11개 프로그램을 실물 하드웨어에서 실행했다는 의미는 없다.

## 2 · 원문이 선택되는 방식

| 제거한 조립 | 지금 읽는 구현 |
|---|---|
| 상태출력 → 보드읽기 | [보드](../../src/targets/current/rv_board.inc)가 명령과 글자 구간을 읽고 같은 프로그램에서 왔는지 확인한다. |
| 상수읽기 | [상태 수집](../../src/states/states.inc)에서 [초기 RAM](../../src/states/ram_emit.inc)과 [현재 읽기 전용 구간](../../src/rom/rom_emit.inc) 중 해당 형식을 사용한다. |
| 결과읽기 | [결과 판독](../../src/states/state_read.inc)이 상태를 풀어 글자를 읽는다. 주소와 길이를 확인하고, 별도 글자 구간이 없는 이전 형식도 처리한다. |
| 기록읽기 | [실행 기록](../../src/targets/profile/origins.inc)이 읽기 전용 구간을 사용했을 때 그 크기와 지문도 남긴다. |

어느 형식을 **만들 수 있는가**는 제작기에 포함된 구현으로 정한다. [글자 구간 형식](../../src/rom/rom_image.inc)을 포함하면 `OMNIS_RV_ROM`, 상태 처리를 포함하면 `OMNIS_RV_STATES`가 정의된다. 어느 형식을 **읽고 있는가**는 실제 파일을 열어 확인한다. 새 실행기도 옛 프로그램의 글자를 읽어야 하므로 RAM에서 읽는 경로를 보존했다. 현재 컴파일러와 별도 내부 생성기는 [입력 검사](../../tests/check_build_inputs.py)로 구분한다.

기존 원문에서 글자 등록 시 ‘등록 허용’을 나타내던 정수 인자를 현재 방식의 명령 위치 인자로 통일하자 옛 제작기 파일 지문이 바뀌었다. 등록 인자만 복원한 빌드는 원래 지문으로 돌아왔고, 읽기 구현만 복원한 빌드에서는 돌아오지 않았다. 이 차이는 실행 오류의 증거가 아니다. 과거 제작기 재현을 위해 옛 저장 방식 안에서만 정수 인자를 유지한다.

## 3 · 얼마나 남았나

| 대조 대상 | [직전 규칙](ADDRESS-INPUTS-CHECK.json) | [현재 규칙](BOARD-INPUTS-CHECK.json) |
|---|---:|---:|
| 조립 규칙 | 23 | 18 |
| 빈 줄 하나를 앞에 넣으면 중단 | 22 | 17 |
| 중단한 규칙 중 최종 컴파일에 직접 사용 | 9 | 5 |
| 직접 사용하는 조립물의 선행 규칙 중 중단 | 1 | 0 |
| 그 밖의 초기 제작에서 중단 | 12 | 12 |
| 초기 제작 두 세대에서 지문을 대조한 항목 | 60 | 55 |
| 최종 컴파일의 원문 / 초기 제작본 / 세대별 준비 파일 | 245 / 23 / 3 | 249 / 19 / 3 |
| 최종 프로젝트 입력 합계 | 271 | 271 |

초기 제작에서 사라진 다섯 파일 중 하나는 보드를 중간까지 고친 사본이었다. 최종 컴파일에서 바뀐 것은 네 파일의 출처다. 초기 제작기와 현재 실행기의 두 세대가 같은 파일을 만드는지, 직전 제작본을 다시 써도 이전 사본이 끼어들지 않는지 별도로 대조한다. 이 수치로 빌드 시간이나 언어 완성률을 판단할 수는 없다.

**재제작 대조**　`build-states`, `build-rom`, `build-dense`, `build-pages`에서 보관하는 검증 항목은 각각 41 → 40개, 50 → 45개, 55 → 50개, 60 → 55개다. 각 제작기에서 씨앗과 해당 실행기, 내장 주소 규칙, 기기 호출 예제는 이전과 바이트 단위로 같았다. 상태 처리 도입 전인 `build-verified`의 실행 파일도 유지됐다. [원문 이동 실험](../../tests/probe_target_inputs.py)에서는 기존 20개와 보드·글자·상태 관련 6개 사본에 동시에 빈 줄을 넣었다. 씨앗, 초기 제작기, 현재 실행기 두 세대와 최종본이 모두 원래 파일과 같았다.

**이 판본에 남은 위험**　[다음 판본](LINK-INPUTS.md)에서 낱말과 가져오기를 통합했다. 이 판본의 [초기 조립](https://github.com/chlgustj0512/omnis/blob/e41c8e6cf2edc070656ff9d37eb3cac209efb073/src/assembly/호스트조립.omni)의 회로·낱말·가져오기·연결·보드 규칙은 줄 위치가 달라지면 최종 입력을 만들지 못한다. 여기서 남은 보드는 제작기 명령을 연결하는 `bootstrap/portable/board.inc`다. 이번에 통합한 기기 실행 코드 `targets/current/rv_board.inc`와 역할이 다르다. 별도로 초기 제작에만 사용하는 12개가 깨져도 처음부터 만드는 빌드는 멈출 수 있다. 조립 규칙 이름과 입출력 경로를 기준으로 새 의존이 추가되는지 검사한다.

## 4 · 재현

[빌드 안내](../../BUILD.md)에 따라 작업판을 `build/first`, 기준판을 `build/previous`에 제작한 경우다. 첫 번째 검사는 기본 자동 검사에도 포함된다. 기준판 대조, 옛 형식 제작, 원문 이동과 이전 제작본 재사용은 별도 실험이다. 출력 폴더는 새 이름을 사용한다.

```powershell
python -B -X utf8 tests/check_board_inputs.py build/first/omnis.exe build/first/base/omnis.exe
./build-states.ps1 -Destination build/state-host
python -B -X utf8 tests/check_board_inputs.py build/first/omnis.exe build/first/base/omnis.exe build/previous/omnis.exe build/previous/base/omnis.exe --legacy build/state-host/omnis.exe
python -B -X utf8 tests/probe_bootstrap_views.py build/first --baseline docs/implementation/ADDRESS-INPUTS-CHECK.json
python -B -X utf8 tests/probe_target_inputs.py build/first build/shifted --readers --address --board
./build-sources.ps1 -Destination build/reuse -Prepared build/previous/base
python -B -X utf8 tests/check_build_inputs.py build/reuse --prepared build/previous/base --zig .tools/zig-x86_64-windows-0.17.0/zig.exe
```
