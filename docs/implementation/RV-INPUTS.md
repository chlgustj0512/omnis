# 10-3-4-12-2-7 · 초기 제작기의 기기 변환과 파일 출력

2026-12-18 · Windows x64 · [비교판 a8c1ffa](https://github.com/chlgustj0512/omnis/commit/a8c1ffaa55c3b576965938efbf8f5a6efd7198a2) · [언어 점검](LANGUAGE-FOUNDATION.md) · [빌드 환경](../../BUILD.md)

**초기 제작 때 같은 파일을 두 번 고쳐 쓰던 두 경로를 없앴다.** 예를 들어 예전에는 정해진 줄에 글자 지원 코드를 넣은 뒤 바뀐 줄 번호를 기준으로 읽기 명령을 추가했다. 이제는 제작할 판에서 지원하는 기능을 선택해 한 원문에서 읽는다. 사용자가 쓰는 문법은 그대로다.

## 1 · 바뀐 범위

| 직접 확인한 항목 | 변경 전 | 변경 후 |
|---|---:|---:|
| 첫 줄에 빈 줄을 추가하면 중단하는 조립 규칙 | [12](CIRCUIT-INPUTS-CHECK.json) | [7](RV-INPUTS-CHECK.json) |
| 이 규칙들이 줄 번호로 지정하는 교체 구간 | 78 | 49 |
| 그중 최종 컴파일러 입력 파일을 직접 만드는 규칙 | 0 | 0 |
| 초기 제작기 `pages`가 두 세대에서 대조하는 산출물 | 49 | 38 |
| 최종 컴파일러가 초기 제작본에서 받는 파일 | 13 | 13 |

[상태 조립](https://github.com/chlgustj0512/omnis/blob/a8c1ffaa55c3b576965938efbf8f5a6efd7198a2/src/states/상태조립.omni)의 상태표시 1곳과 상태번역 14곳, [읽기 조립](https://github.com/chlgustj0512/omnis/blob/a8c1ffaa55c3b576965938efbf8f5a6efd7198a2/src/rom/읽기조립.omni)의 명령읽기 11곳과 파일읽기 1곳, [호스트 조립](https://github.com/chlgustj0512/omnis/blob/a8c1ffaa55c3b576965938efbf8f5a6efd7198a2/src/assembly/호스트조립.omni)의 도움말 2곳을 없앴다. 없어지는 중간 파일에 대한 기록도 함께 빠졌다. 빌드 시간이나 유지보수 비용의 감소율은 측정하지 않았다.

- [초기 변환기](../../src/targets/current/rv64.inc)와 [정수 판별](../../src/targets/current/rv_fixed.inc)은 [주소 계산기](../../src/targets/current/address_vm.c)가 이미 쓰던 판 구분을 따른다. 가장 이른 판에는 기본 계산, 다음 판에는 상태값과 메모리 안의 글자, 그 뒤에는 읽기 전용 자료 구간까지 있다.
- [파일 출력](../../src/bootstrap/lower/expr_link.c)은 읽기 전용 자료가 있으면 그 구간까지 저장한다. 초기 실행기 전용 명령만 도움말에 추가한다. [현재 컴파일러의 기기 변환기](../../src/compiler/rv64.inc)는 별개다.
- 다섯 제작 스크립트가 [경로와 결과를 확인하는 절차](https://github.com/chlgustj0512/omnis/blob/e41c8e6cf2edc070656ff9d37eb3cac209efb073/src/assembly/views.ps1)를 공유한다. 조립 프로그램이 요청하는 입력·출력은 [미리 정한 목록](../../src/assembly/host.psd1)과 맞아야 한다. 이전 제작본의 실행 파일이 같아도 [제작 목록 전체의 지문](../../build-sources.ps1)과 각 파일의 내용이 맞아야 재사용한다.

## 2 · 결과가 같았는지

[직접 검증] 비교판에서 여섯 경로를 먼저 준비했다. 각 경로에서 변경 전후의 1세대·2세대·배포용 실행 파일과 두 세대의 호출 예제가 각각 바이트 단위로 일치했다. 아래 이름은 저장소의 제작 명령을 뜻한다. `current`도 초기 실험판의 이름이다.

| 제작 명령 | 두 세대 대조 항목 수 | 실행기 한 개당 기기 파일 실행 / 저장 전 거절 |
|---|---:|---:|
| [current](../../build-current.ps1) | 20 → 20 | 2 / 12 |
| [verified](../../build-verified.ps1) | 29 → 28 | 2 / 12 |
| [states](../../build-states.ps1) | 34 → 28 | 10 / 4 |
| [rom](../../build-rom.ps1) | 39 → 28 | 14 / 0 |
| [dense](../../build-dense.ps1) | 44 → 33 | 14 / 0 |
| [pages](../../build-pages.ps1) | 49 → 38 | 14 / 0 |

[대조 검사](../../tests/check_rv_inputs.py)는 [함수 호출](../../src/targets/frames/전달예제.omni), [0·없음·미확인·실패](../../src/states/센서.omni), [한글 바이트·글자 끝](../../src/rom/글자예제.omni)을 검사한다. 일곱 입력마다 일반 실행 결과를 기대값과 비교한다. 각 입력을 기계어만 담은 파일과 ELF(실행 구간을 표시하는 파일)로 만든다. 지원하는 경우 두 형식 모두 시험 보드에서 답을 확인하고 변경 전후의 파일도 대조했다. 지원하지 않는 경우 오류 종류와 출력 파일이 생기지 않았는지를 확인했다. 이 보드는 운영체제를 부팅하는 가상 기기와 다르다.

**실제로 잡힌 차이**　처음에는 앞 세 판에서 출력 버퍼를 연결하는 시점을 바꿨다. 첫 두 판은 도움말과 실행 파일 크기가 같아도 실행 파일에서 각각 1,287바이트가 달랐다. 기존 순서를 복원한 뒤 세 판 모두 일치했다. 이 관찰만으로 사용자 프로그램의 답이 달랐다고 판단하지 않는다.

## 3 · 현재판과 과거 제작본의 경계

- [배포용 원문 목록](../../tests/clean_pages.py)의 파일 321개만 새 폴더에 복사했다. 기존 실행기·빌드 캐시를 가져오지 않고 PowerShell과 Zig를 절대 경로로 지정했다. `pages`의 두 세대를 처음부터 만든 뒤 검증 기록 전체와 실행 파일이 일반 제작과 일치했다.
- 새 제작 목록에 비교판의 조립 지문 하나를 끼우자 `E_BOOTSTRAP_ID`로, 새 목록은 그대로 두고 첫 입력 파일의 내용을 바꾸자 `E_INPUT`으로 중단했다. 둘 다 최종 실행 파일을 만들지 않았다.
- 새 제작과 비교판 제작본 재사용에서 [입력 검사](../../tests/check_build_inputs.py)가 기록한 274개 경로·사용처·내용 지문이 모두 같았다. 원문 259개, 가져온 파일 13개, 새 헤더 2개다. 비교판 자체와 비교하면 [실험판의 식 연결을 선택하는 파일](../../src/bootstrap/portable/board.c) 한 개만 내용이 바뀌었다.
- [첫 줄 이동 실험](../../tests/probe_target_inputs.py)에서 초기 원문 3개와 현재 입력 38개에 각각 빈 줄을 하나 넣고 한 번에 다시 만들었다. 초기 제작기 두 세대의 검증 목록, 씨앗, 초기 실행기, 최종 두 세대와 배포용 실행 파일이 기준과 같았다.
- [과거 명령 중 누적 기능을 갖춘 추적판](../../build-trace.ps1)을 이전·새 제작본으로 각각 만들었다. 두 세대의 실행 파일, 명령 안내와 [예제 실행·추적](../../tests/check_build_variants.py)을 대조했다. 다른 판의 조립 정보가 섞인 경우와 목록 밖 옛 파일이 먼저 읽힐 수 있는 경우는 [컴파일 전에 거절](../../tests/test_bootstrap_views.py)한다. 아홉 실험판 전체를 이번에 다시 만든 것은 아니다.

| 실행 파일 | SHA-256(내용 지문) |
|---|---|
| 초기 제작기 | `c804ae33e8086ca77a440e68182139d231df369006862f043083f93aa4b419f3` |
| 최종 실행기 | `b59e4424d8a3bc42ba79c6bd9e036d27a1506f4e16277efc0e0e64f4660ae177` |

## 4 · 재현과 한계

[기본 검사](../../build-check.ps1)는 매번 남은 조립 규칙의 줄 의존성과 두 실행기의 일곱 예제를 확인한다. 다음은 별도 복사본을 만드는 추가 실험이다. `build/first`는 기본 검사로 생성한 폴더이고 `build/shift`는 새 경로다.

```powershell
python -B -X utf8 tests/probe_target_inputs.py build/first build/shift --readers --address --board --links --circuit --rv
python -B -X utf8 tests/check_rv_inputs.py build/first/base/omnis.exe build/first/omnis.exe --same-images
```

이전판과 같은 실험판을 대조할 때는 두 경로를 나란히 지정한다. `current`와 `verified`는 `--profile core`, `states`는 `--profile states`, 나머지 세 판은 `--profile rom`이다. `--same-images`는 같은 기계어가 나와야 하는 비교에만 사용한다.

**이 판본에서 남은 문제**　[본체·실행·시동](https://github.com/chlgustj0512/omnis/blob/e41c8e6cf2edc070656ff9d37eb3cac209efb073/src/assembly/호스트조립.omni) 세 규칙과 [목록](https://github.com/chlgustj0512/omnis/blob/e41c8e6cf2edc070656ff9d37eb3cac209efb073/src/dense/목록조립.omni)·[묶음](https://github.com/chlgustj0512/omnis/blob/e41c8e6cf2edc070656ff9d37eb3cac209efb073/src/pages/묶음조립.omni) 각 두 규칙이 남았다. [다음 정리](SEED-INPUTS.md)에서 이 일곱 규칙을 제거했다. 이 단계가 실패하면 처음부터 만드는 전체 제작도 멈춘다. 옛 판을 재현하는 C 조건 분기도 유지해야 한다. 최초 제작에 쓰는 외부 도구는 그대로여서 옴니스가 자체 언어만으로 다음 컴파일러를 만들 수 있는 단계에는 이르지 않았다.
