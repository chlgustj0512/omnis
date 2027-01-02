# 옴니스 · OMNIS

한글과 영어를 섞어 쓰고, 분수와 큰 정수를 정확히 계산하며, 같은 프로그램을 여러 표기로 읽을 수 있는 개발 중인 언어입니다. 현재 소스에서 빌드하는 실행기는 Windows x64용입니다.

**[언어의 현재 수준과 우선순위](docs/implementation/LANGUAGE-FOUNDATION.md) · [빌드 안내](BUILD.md) · [내 코드의 실행 대상 검사](docs/implementation/CHECK-TARGET.md) · [문장 수와 패키지 규모](docs/implementation/DOCUMENT-SCALE.md) · [패키지 연결 검사](docs/implementation/LINKED-UNITS.md) · [운영체제와 실시간 처리 목표](docs/implementation/SYSTEMS.md) · [주문 정산](src/tools/정산.ps1) · [AI 편집 검토와 실험](docs/implementation/REVIEW-150.md) · [누적 개발 기록](HISTORY.md)**

## 처음 실행하기

Windows x64와 PowerShell 7.3 이상, Zig 0.17.0을 준비합니다. 프로젝트 폴더에서 아래 Zig 경로를 설치 위치에 맞게 지정하세요. 빌드할 폴더는 새 이름이어야 합니다.

```powershell
.\build-sources.ps1 -ZigPath 'C:\zig\zig.exe' -Destination .\build\first
.\build\first\omnis.exe run .\examples\01-혼용-더하기.omni
```

[첫 예제](examples/01-혼용-더하기.omni)는 다음과 같이 2와 3을 더해 `5`를 출력합니다. 맨 앞 숫자는 문장의 위치와 부모·자식 관계를 나타냅니다.

```text
1 function 이름:"더하기"
1-1 input 이름:a type:정수
1-2 입력 name:b 종류:integer
1-3 output 종류:정수
1-4 return 값:(a + b)

2 함수 name:"주함수"
2-1 출력 type:integer
2-2 반환 value:더하기(a:2, b:3)
```

[첫걸음](첫걸음.cmd)을 열면 열 가지 예제를 이어서 실행합니다.

## 사용해 보기

| 하고 싶은 일 | 실행할 수 있는 범위 |
|---|---|
| [정확한 계산](examples/02-정확한-계산.omni)과 [상태 구별](examples/values/연락처.omni) | 큰 정수와 분수를 계산하고 값 없음, 미확인, 실패를 구별합니다. |
| [반복문 한 개로 최대진폭과 이동 결과 계산](docs/implementation/LINKED-SOURCES.md#10-3-4-56-11--반복할-함수-연결하기) | 한 앱에서 같은 반복문에 서로 다른 자료형과 갱신 함수를 연결합니다. |
| [고객과 주문 연결](docs/implementation/RELATIONS.md), [합계](docs/implementation/AGGREGATE.md), [페이지 조회](docs/implementation/PAGINATION.md) | 메모리에서 정수 키와 정렬값을 다룹니다. |
| [시간순 입력 복원](docs/implementation/STREAM-BYTES.md#10-3-4-64-12--뒤섞인-입력을-시간순으로-복원하기) | 뒤섞여 도착한 CSV·TSV 기록을 지정한 건수만큼 보관하며 정리합니다. 같은 시각에는 입력 순서를 지킵니다. |
| [주문 장부](examples/data/주문장부.omni)와 [삭제 규칙](docs/implementation/ROWS.md) | 고객 10번과 상품 10번을 구분합니다. 주문에 쓰인 상품 삭제는 막고 회원 탈퇴 때는 구매자 연결만 풉니다. |
| [이체 실습](examples/data/이체.omni)과 [거래 처리](docs/implementation/TRANSACTIONS.md) | 출금·입금·알림 등록을 함께 확정합니다. 중간에 실패하거나 확정 전에 취소하면 전부 되돌립니다. 한 실행 안에서 동작합니다. |
| [이체 저장과 복구](docs/implementation/STORAGE.md) | Windows용 별도 저장 도구가 이체 결과와 요청을 한 파일에 함께 저장합니다. 다시 열어 같은 거래번호로 재시도할 수 있습니다. |
| [장부 복제와 주문 보상 실험](docs/implementation/REPLICATION.md) | 같은 컴퓨터에 복제본 여러 개를 띄웁니다. 연결이 끊긴 동안의 주문과 환불 재시도를 코드 구조 변경 전후로 검사합니다. |
| [저장된 표의 구조 바꾸기](docs/implementation/MIGRATIONS.md) | 이름과 자료형을 바꾸고 행 단위로 변환을 이어 갑니다. 오류가 있으면 기존 표를 유지하고, 전환 뒤 새 기록이 있으면 되돌림을 막습니다. |
| [작업과 기다림](examples/tasks/저녁준비.omni), [게임 입력](examples/tasks/게임입력전달.omni), [덧셈 회로](examples/circuits/한자리덧셈.omni) | 소프트웨어로 예제를 실행합니다. 일부 프로그램은 기계어와 회로로 변환해 시험했습니다. 실물 칩 검증은 남아 있습니다. |
| [여러 곳을 함께 고치기](docs/implementation/REFACTOR.md) | `guide`로 [인화 예제](examples/refactor/05-값의출처.omni)의 여러 후보 중 실제로 옮길 계산을 고르고 사본을 저장합니다. `explore`로 함수와 분리 후보를 살펴보고 `assist --direct`로 옮길 계산과 남길 계산을 대조할 수 있습니다. 로컬 AI 제안에도 `--guard`로 이 검사를 적용할 수 있습니다. 함수 분리와 [합치기](docs/implementation/INLINE.md), 입력 묶기, [쓰지 않는 입력 제외와 순서 변경](docs/implementation/REFACTOR.md#9-3-1-15--쓰지-않는-입력을-빼고-순서-바꾸기), 패키지 간 모듈 이동을 한 요청으로 처리합니다. `--workspace`로 폴더가 다른 앱을 찾아 앱마다 지켜야 할 결과를 확인하고, 폴더 구조를 유지한 사본을 만듭니다. |
| [파일을 읽는 앱의 구조 바꾸기](docs/implementation/FOLD-REFACTOR.md) | `--fold-case`로 코드를 바꾸기 전후에 같은 파일을 읽습니다. 녹음과 지형 앱이 공유하는 코드를 옮길 때 정상 결과, 실패 단계, 오류 위치를 함께 확인합니다. |
| [표를 읽는 앱의 구조 바꾸기](docs/implementation/ROW-REFACTOR.md) | `--rows-case`로 주문표에서 어느 칸을 읽고 행마다 어떤 값을 넘겼는지 비교합니다. 최종 합계가 같아도 잘못된 열을 읽은 변경을 걸러냅니다. |
| [동시 작업을 쓰는 앱의 구조 바꾸기](docs/implementation/TASK-REFACTOR.md) | `--task-case`로 함수 분리 전후에 누가 어떤 값을 주고받았는지 확인합니다. 실행 순서가 달라진 독립 작업과 실제 연결이 바뀐 경우를 구별합니다. |
| [단가와 수량 구별하기](docs/implementation/VALUE-TYPES.md) | 같은 정수여도 섞어 쓰면 안 되는 값을 구분합니다. 입력이나 칸을 선택하면 관련 호출·생성·복사를 함께 고칩니다. |
| [한 번 구한 결과 함께 읽기](docs/implementation/VIRT-TICKETS.md) | [작업표 공유](examples/systems/작업표공유.omni)에서 두 작업이 같은 합계를 읽어 두 배와 세 배를 구합니다. 일반 실행기와 가상 기기 모두 2,502,500을 반환합니다. |
| [받는 도중 취소하기](docs/implementation/VIRT-CANCEL.md) | [첫 값만 받기](examples/systems/첫값만받기.omni)에서 37을 받고 다음 보내기를 취소합니다. 요청을 접수했는지, 실제로 중단됐는지 각각 확인합니다. |
| [작업 구역 닫기](docs/implementation/VIRT-SCOPES.md) | [화면 닫기](examples/tasks/화면닫기.omni)로 해당 화면의 작업만 멈추고, [정리 순서](examples/tasks/정리순서.omni)로 어떤 자원을 반납하다 실패했는지 확인합니다. |
| [문제 기록 재사용](docs/implementation/VIRT-HISTORY.md) | [실패 표본 600개](examples/systems/문제기록재사용.omni)를 256칸으로 하나씩 대조합니다. 별도 검사에서 보관한 원인이 사라지지 않는지 확인합니다. |
| [작업이 끝난 뒤 쓴 읽기표 찾기](docs/implementation/READER-SCOPES.md) | [작업 구역에서 돌려받은 표](examples/files/구역만료.omni)가 언제 만료되는지 확인합니다. 빌려온 표와 정상 인계한 표를 구별합니다. |
| [중단 뒤 옛 표를 써도 될까](docs/implementation/READER-STOPS.md) | [한글 예제](examples/files/인계중단.omni)로 인계 전 중단, 인계 직후 중단, 정상 반환을 비교합니다. |
| [이미 넘긴 읽기표 찾기](docs/implementation/READER-LIFETIME.md) | [목록에 넣었던 표](examples/files/목록인계.omni)를 꺼내 읽으면 어떤 일이 생기는지 실행 전 진단과 실제 인계·닫기 기록으로 비교합니다. |
| [제때 처리하지 못한 소리 조각 찾기](docs/implementation/PACED-INPUT.md) | [스테레오](examples/media/스테레오.omni)의 왼쪽과 오른쪽 신호를 계산합니다. 파일을 일정한 속도로 공급해 어느 조각이 늦었는지, 메모리 회수가 언제 겹쳤는지 확인합니다. |
| [입력을 멈출 수 없을 때](docs/implementation/PACED-REGIONS.md) | [음량 조절](examples/systems/결과목록.omni)과 [위치 계산](examples/systems/계산구간.omni)에 필요한 공간을 미리 확보합니다. 늦은 조각, 유실된 번호와 계산을 다시 시작한 지점을 구별합니다. |
| [두 작업이 같은 CPU를 쓸 때](docs/implementation/COOPERATION.md) | 다른 계산에 실행 기회를 양보하거나 우선순위를 낮춰 봅니다. 소리의 기한과 같은 시간에 실제로 끝낸 다른 작업의 양을 함께 봅니다. |
| [한 프로그램 안의 작업 전환](docs/implementation/TASK-TURNS.md) | 첫 값을 받은 뒤 보내기를 취소해 봅니다. 모두 멈췄다면 어느 작업이 어느 연결이나 작업표를 기다리는지 찾을 수 있습니다. |
| [녹음과 지형 파일 분석](docs/implementation/BINARY-STREAM.md) | [녹음](examples/media/녹음.omni)의 최대 진폭과 [지형](examples/media/지형.omni)의 평균 높이를 같은 패키지로 구합니다. 잘린 자료와 0을 구별합니다. [가장 오래 걸린 조각과 메모리 회수 시간](docs/implementation/EXECUTION-COST.md)도 확인할 수 있습니다. |
| [녹음 음량 측정과 사본 만들기](docs/implementation/STREAM-BYTES.md#10-3-4-64-7-1--넘치지-않는-최대-배율로-사본-만들기) | [녹음음량](녹음음량.omapp)으로 모노·스테레오 WAV의 최대 진폭을 구하고, 반올림해도 정수 범위를 넘지 않는 배율로 새 파일을 만듭니다. [JSON 계획](docs/implementation/STREAM-BYTES.md#10-3-4-64-7-2-1--json-계획으로-녹음-편집)으로 [구간별 음량을 바꿀 수 있습니다.](docs/implementation/STREAM-BYTES.md#10-3-4-64-7-2--녹음-구간별-음량-편집) 녹음음량에서는 [두 녹음을 섞고](docs/implementation/STREAM-BYTES.md#10-3-4-64-9--두-wav-녹음-합치기) [다른 녹음의 일부를 원하는 시간에 놓을 수 있습니다.](docs/implementation/STREAM-BYTES.md#10-3-4-64-9-1--다른-녹음의-일부를-원하는-시간에-놓기) |
| [파일에서 필요한 구간만 읽기](docs/implementation/FILE-RANGE.md) | 녹음이나 지형 파일에서 [한 번에 받을 길이](docs/implementation/BOUNDED-READ.md)를 정합니다. 표본을 절반만 읽었으면 그 바이트를 보관해 다음 작업에서 이어 갑니다. |
| [같은 파일을 두 환경에서 읽기](docs/implementation/VIRT-FILE.md) | [조각 전달](examples/files/조각전달.omni)을 그대로 실행합니다. 입력을 바꿔도 가상 기기용 프로그램을 다시 만들 필요가 없습니다. |
| [메모리보다 큰 파일 읽기](docs/implementation/VIRT-DISK.md) | 64 MiB 가상 기기에서 [파일 길이](examples/files/파일길이.omni)를 실행해 256 MiB와 마지막 1바이트를 읽었습니다. |
| [실행하면서 만든 목록 전달](docs/implementation/VIRT-LISTS.md) | [녹음 표본](examples/systems/파형전달.omni)을 넘긴 뒤에도 녹음을 이어 가고, [직렬 입력](examples/systems/목록응답.omni) 길이에 맞춰 값을 모아 처리합니다. |
| [작업을 시작하기 전에 목록 공간 확보하기](docs/implementation/VIRT-RESERVE.md) | [파형의 차이](examples/systems/파형차이.omni)를 별도 작업으로 계산합니다. 시작할 자리가 부족하면 같은 함수를 현재 작업에서 실행합니다. |
| [목록 공간을 회수하면서 다른 계산 이어 가기](docs/implementation/VIRT-SCAN.md) | 여러 함수가 데이터를 붙잡고 있어도 검사를 마친 작업은 계산을 이어 갈 수 있습니다. 최대 대기 구간이 늘어난 경우도 기록합니다. |
| [긴 목록과 다른 작업 번갈아 실행하기](docs/implementation/VIRT-LATENCY.md) | 복사나 비교 도중 다른 작업에 차례를 넘깁니다. 다른 작업이 가장 오래 기다린 구간과 전체 명령 수를 따로 측정합니다. |
| [녹음 번호와 좌우 표본 함께 전달하기](docs/implementation/VIRT-WIDE.md) | [녹음 조각](examples/systems/녹음조각전달.omni)에서 표본 두 쌍과 번호를 한 번에 보냅니다. 접수 전후에 작업을 취소하면 무엇이 남는지도 확인합니다. |
| [같은 순간의 값 함께 보내기](docs/implementation/VIRT-RECORDS.md) | [게임 입력](examples/tasks/게임입력전달.omni)의 좌표와 버튼 상태를 한 번에 전달합니다. [스테레오 전달](examples/systems/스테레오전달.omni)에서는 오른쪽 값만 바꾼 뒤에도 앞서 보낸 좌우 값이 보존되는지 확인합니다. |
| [입력을 기다리며 계산하기](docs/implementation/VIRT-INPUT.md) | [입력과 계산](examples/systems/입력과계산.omni)에서 세 바이트를 기다리는 동안 다른 작업이 1부터 1,000까지 더합니다. 직접 입력을 바꿔 볼 수 있습니다. |
| [입력에 바로 답하기](docs/implementation/VIRT-OUTPUT.md) | [누적값 응답](examples/systems/누적값응답.omni)에 12, 7, 5를 하나씩 보내면 12, 19, 24가 돌아옵니다. 프로그램의 응답과 기기의 진단 기록을 따로 확인합니다. |
| [가상 기기에서 시작하기](docs/implementation/VIRT.md) | [독립 실행 예제](examples/systems/독립실행.omni)를 RISC-V 기계어로 만들고 운영체제가 없는 QEMU 가상 기기에서 한 바이트씩 주고받습니다. [작업 전환과 메모리 보호](docs/implementation/VIRT-TASKS.md)로 여러 계산을 번갈아 실행하고 [작업 간 연결](docs/implementation/VIRT-CHANNELS.md)로 값을 건넵니다. [공간 재사용 예제](docs/implementation/VIRT-REUSE.md)에서는 작업을 매번 만들거나 계속 쓸 때의 차이를 확인합니다. [어떤 연결을 보존하는지](docs/implementation/VIRT-ROOTS.md)도 살펴볼 수 있습니다. |
| [계산 구간 검사](docs/implementation/REGIONS.md) | 하위 함수의 추가 할당·작업 대기·파일 사용 가능성을 찾습니다. [소리와 위치 계산](examples/systems/계산구간.omni)과 [파형·이동 경로 전체를 돌려주는 예제](docs/implementation/OUTPUTS.md)에서 미리 확보한 공간을 여러 호출에 재사용합니다. |
| [빌드와 실행 메모리](docs/implementation/MEMORY-BUDGET.md) | 두 단계의 메모리 한도를 따로 지정할 수 있습니다. [144MiB 예제](examples/systems/메모리예산.omni)로 한꺼번에 보관하는 경우와 나누어 처리하는 경우를 비교합니다. |
| [구조 변경의 실행 비용](docs/implementation/USAGE.md) | 실행 결과와 함께 명령 수, 관리 메모리, 회수 횟수와 시간을 확인합니다. [소리와 위치 예제](examples/refactor/09-주기계산.omni)로 반복 비용을 비교하고 [입력 포장 생략](docs/implementation/INPUTS.md)을 시험합니다. |
| [편집 실습](examples/review/자리요금.omni) | 원본을 보존하고 허용 위치와 예시를 검사해 사본을 만듭니다. 사용자의 의도와 일치하는지는 별도로 평가합니다. |

PowerShell 7.5 이상이면 [주문 예제 CSV](src/tools/주문금액.csv)를 정산할 수 있습니다. 다음 명령은 확정 주문 다섯 건의 합계 `13/10`과 상품별 결과를 새 파일에 저장합니다. 기존 파일은 덮어쓰지 않습니다.

```powershell
.\src\tools\정산.ps1 -결과 .\결과.json
```

다른 CSV나 TSV를 읽는 방법과 오류 처리, 지원하는 숫자 표기는 [실행 안내](BUILD.md)에 있습니다.

## 확인할 수 있는 것

- 빌드 후 Python 3.11 이상에서 `python -B -X utf8 tests/check_checkout.py`로 기본 실행과 편집 검사를 수행합니다. PowerShell 7.5 이상에서는 [빌드부터 정산까지 한 번에 검사](build-check.ps1)할 수 있습니다.
- AI 편집은 위치를 알려 주지 않은 요청의 정확한 완료율을 먼저 보고 실패와 재시도를 포함한 성공당 비용을 비교합니다. 🔴T3 [AI 생성] [150차 소규모 비교](docs/implementation/REVIEW-150.md)와 아래 기록은 내부 합성 과제 결과입니다.
- [2-3-1-149 유지 조건](output/guard-0.23/OMNIS_유지조건.html) · [2-3-1-148 조건 선택](output/where-0.23/OMNIS_조건선택.html) · [2-3-1-147 목표 탐색](output/aim-0.23/OMNIS_목표탐색.html) · [실험별 판정 기준](docs/implementation/AI-EDIT-REVIEW.md)
- 저장소에서는 공개한 집계의 일관성을 검산할 수 있습니다. 원시 응답 재생과 모델을 다시 실행하는 시험에는 추가 자료와 환경이 필요합니다.
- 두 세대 빌드의 일치와 일부 생성기·검사기의 자체 재생성을 확인했습니다. 초기 빌드와 실행에는 여전히 외부 도구와 운영체제가 필요합니다. 실행 중 메모리를 회수하는 기능만으로 모든 프로그램의 메모리 안전을 보장하지 않습니다.

과거 실행 파일과 원시 실험 자료는 따로 관리합니다. [이전 기록과 실패 사례](HISTORY.md)에서는 별도 보관 자료를 구분해 표시합니다.

## 라이선스

OMNIS 자체 코드는 [MIT 라이선스](LICENSE)로 제공합니다. 개인과 기업 누구나 사용료 없이 사용·수정·재배포할 수 있으며, 상업적 이용과 비공개 제품에의 포함도 허용됩니다. 배포 시 저작권 및 라이선스 고지를 유지해야 합니다. 자세한 조건은 LICENSE 파일을 확인하세요.

포함된 외부 코드와 자료에는 각각 명시된 라이선스가 적용됩니다. Unicode 데이터 및 관련 생성표의 기존 고지는 [문자 인식 모듈](src/bootstrap/lex/UNICODE-LICENSE.txt)과 [문자 처리 표준 라이브러리](src/stdlib/text16/UNICODE-LICENSE.txt)에 보존되어 있습니다.
