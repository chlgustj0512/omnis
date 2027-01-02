# 10-3-4-64 · 가공한 바이트를 새 파일로 저장하기

[제작 안내](../../BUILD.md) · [출력 자료형](../../src/stream/transform_contract.inc) · [저장 절차](../../src/stream/transform.inc) · [재현 시험](../../tests/check_stream_bytes.py)

옴니스에서 만든 소리·지형·글자 자료를 Windows에서 파일로 저장한다. **옴니스 프로그램이 출력할 값을 정하고 실행하는 사람이 경로를 지정한다.** 기존 파일을 덮어쓰지 않는다.

원본을 열 수 없으면 `<원본 열기>`, 이미 있는 표나 바이트 사본을 거절하면 `<사본 준비>`를 표시한다. 확인표가 다르면 바이트 변환은 `<파일 저장>`, 표 변환은 `<표 저장>`, 입력 파일 없는 함수는 `<결과 저장>`으로 표시한다. 앱이 반환한 실패는 해당 문장을 가리키고 표 처리 중이면 기록 번호도 보여 준다. 바이트 변환의 요약을 담을 메모리가 부족하면 요약을 반환한 문장을 가리킨다.

| 하려는 일 | 입력 | 출력 |
|---|---|---|
| [계산한 결과만 저장하기](#계산한-결과만-저장하기) | 함수와 필요한 인자 | 반환한 글자나 바이트를 그대로 새 파일로 만든다. |
| [표를 한 행씩 변환하기](#표를-한-행씩-변환하기) | 머리글이 있는 CSV 또는 TSV 한 개 | 머리글과 각 행에서 나온 글자나 바이트를 순서대로 쓴다. |
| [WAV 녹음 좌우 교환](#10-3-4-64-5--wav-녹음의-좌우-바꾸기) | 스테레오 정수 PCM 녹음 | 소리만 좌우를 바꾸고 앞뒤 구간과 머리말을 보존한다. |
| [좌우 교환](../../examples/media/좌우교환.omni) | 머리말 없이 왼쪽과 오른쪽 표본이 번갈아 나오는 원시 음향 자료. 한쪽 표본당 1~4바이트를 지정한다. | 표본 안의 바이트 순서를 보존하고 좌우만 교환한다. WAV 파일이나 압축 음원을 그대로 주면 안 된다. |
| [지형 높이 내보내기](../../examples/media/높이내보내기.omni) | [기존 지형 프로그램](../../examples/media/지형.omni)에서 읽는 P5 그림 한 장 | 한 점당 2바이트씩 낮은 자리부터 저장한다. 8비트의 255는 그대로 255다. 높이값을 0~65,535 범위로 다시 환산하지 않는다. 가로와 세로, 상한 정보는 원본에서 따로 보관한다. |
| [음량 조절과 높이 변환](#10-3-4-64-7--정수를-다시-쓰는-두-앱) | 모노·스테레오 정수 PCM 녹음 또는 P5 그림 한 장 | 진폭을 조절한 WAV 또는 너비와 바이트 순서를 고른 높이 자료를 저장한다. |
| [여러 원본의 표본 합치기](#10-3-4-64-8--여러-원본에서-같은-위치의-표본-합치기) | 같은 길이의 원시 음향 또는 높이 자료 두 개 | 소리의 합 또는 지형 높이의 변화량을 저장한다. |
| [두 WAV 녹음 합치기](#10-3-4-64-9--두-wav-녹음-합치기) | 머리말과 전체 크기가 달라도 같은 형식과 프레임 수인 녹음 | 각각 배율을 정해 섞고 첫 파일의 소리 구간만 바꿔 저장한다. |
| [원문 발췌와 교체](#10-3-4-64-10--원문-발췌와-교체) | UTF-8 파일, 첫 글자 번호와 개수 | 선택한 부분만 저장하거나 그 부분을 바꾼 사본을 만든다. |

### 표를 한 행씩 변환하기

[주문표 실습](../../BUILD.md#3-3-고객별-결제-금액과-승인-대기-건수-확인하기)에서 `plan-stream 프로그램.obc --csv 시작 처리 완료 --read-file 원본 --out 새파일 [--arg 값 ...]`을 쓴다. 탭 구분은 `--tsv`다. 저장과 재대조는 `--out 새파일` 바로 뒤에 `--expect 확인표`를 넣는다. `check-driver 프로그램.obc plan-stream --csv 시작 처리 완료 [--arg 값 ...] --json`으로 자료를 열기 전에 호출 형식을 확인할 수 있다.

* `시작(머리글, …)`과 `처리(상태, 행)`은 같은 `결과<묶음,글자>`를 반환한다. 묶음 첫 칸은 다음 호출에 넘길 상태, 둘째 칸은 바로 쓸 글자 또는 무부호 8비트 정수 목록·배열이다. 줄바꿈과 따옴표 처리 등 출력 형식은 프로그램에서 정한다.
* [기존 표 읽기](../../src/seed/fold_rows.inc)가 `목록<글자>`로 머리글과 각 기록을 건넨다. 따옴표 안의 줄바꿈은 같은 기록에 속한다. 기록마다 최대 1MiB, 4,096열이다. 빈 파일은 거절하고 머리글만 있으면 시작 후 바로 완료한다.
* `완료(상태)`가 `결과<글자,글자>`를 돌려주면 성공 값은 확인표의 `summary`에만 들어간다. [고객표](../../examples/data/고객표.omni)처럼 마지막 그룹을 쓸 때는 `결과<묶음,글자>`도 쓸 수 있다. 첫 칸은 요약 글자, 둘째 칸은 앞서 출력한 값과 같은 자료형이다. 완료 시 한 번만 이어 쓰고 출력 크기·지문과 사본 대조에 포함한다. 입력 행 수에는 더하지 않는다. 머리글만 있어도 완료를 호출하며 완료가 실패하면 저장하지 않는다.
* 머리글이나 본문을 계산하다 중단되면 원래 코드 위치와 고정 ID가 있는 경우 그 ID를 유지하고 `[표의 4098번째 기록]`처럼 표시한다. 머리글이 1번째다. 마감이나 저장에는 직전 번호를 붙이지 않는다.
* 계산 한도는 호출마다, 실행 메모리 예산은 한 명령 전체에 적용한다. 상태에 모든 행을 모으면 메모리도 계속 필요하다.
* 세 명령은 각각 처음부터 읽는다. `omnis-rows/1`은 프로그램과 호출 조건, 구분자, 원본·출력의 절대 경로 표기와 실제 바이트 지문, 크기, 머리글을 뺀 행 수와 열 수, 요약을 묶는다. 저장 중 실패하거나 확인표가 달라지면 확정 전 임시 파일을 버린다. 확정 후 닫기·화면 출력이 실패하면 `verify-stream`으로 확인한다.

기록 내용은 진단에 싣지 않는다. 원본을 바꾸기 전에 [표기록](../../src/tools/표기록.omni)으로 원하는 번호의 칸을 직접 볼 수 있다. 저장소에서 `$exe`는 제작한 실행기다. 아래 예제의 3번째 기록에는 두 줄짜리 메모가 있다.

```powershell
& $exe build src/tools/표기록.omni build/표기록.obc
& $exe fold-rows build/표기록.obc 시작 갱신 완료 --read-file src/tools/주문현황.csv --arg 3
```

탭 구분 표에는 `--tsv`를 추가한다. 결과의 `some`은 요청한 칸 목록, `none`은 그 번호까지 기록이 없다는 뜻이다. 1 미만은 `E_RECORD_NUMBER`다. 파일을 끝까지 읽으므로 뒤에 깨진 기록이 있으면 내용을 반환하지 않는다.

### 계산한 결과만 저장하기

[결제표 실습](../../BUILD.md#3-3-고객별-결제-금액과-승인-대기-건수-확인하기)은 `plan-stream 프로그램.obc --result 함수 --out 새파일 [--arg 값 ...]`으로 시작한다. `save-stream`과 `verify-stream`은 같은 경로 뒤에 `--expect 확인표`를 넣고 그 뒤에 같은 인자를 준다. 각 명령은 함수를 한 번 실행한다. `check-driver 프로그램.obc save-stream --result 함수 [--arg 값 ...] --json`은 파일을 만들거나 함수를 실행하지 않고 호출 형식을 본다.

함수는 전달한 값으로 계산하고 파일이나 통신 권한을 받지 않는다. 글자는 UTF-8 그대로, 무부호정수 8비트의 목록·배열은 바이트 순서대로 쓴다. `결과`로 감싸면 성공 값만 쓰며 실패 원인은 진단에 남긴다. 전체 값이 실행 메모리와 한 번의 계산 한도 안에 들어야 한다. 큰 입력을 나눠 읽을 때는 아래의 조각 변환을 쓴다.

`omnis-output/1` 확인표는 프로그램 내용, 함수와 인자 표기, 절대 경로 표기, 출력 크기와 내용 지문을 묶는다. 4,096바이트 이하 글자에만 `preview`로 내용 전체를 싣는다. 저장할 때는 확인표를 대조한 뒤 임시 파일을 열고 다시 읽어 확인한 후 새 이름으로 확정한다. 경로는 폴더 자체의 신원을 보증하지 않는다. 신뢰하는 폴더를 사용한다. 확정 후에 닫기나 화면 출력이 실패하면 `verify-stream`으로 파일부터 확인한다.

## 10-3-4-64-1 · 바로 실행해 보기

저장소 루트의 PowerShell 7에서 `$exe`를 이번에 제작한 `omnis.exe` 경로로 설정한다. 두 예시는 각각 새 폴더에서 직접 만든 작은 입력을 처리한다.

**소리**　왼쪽 `0 1 255`와 오른쪽 `128 129 130`을 교환한다. 마지막 줄은 `128 129 130 0 1 255`다. 24비트는 한쪽당 3바이트이므로 `--arg 3`을 쓴다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "스테레오-$([guid]::NewGuid())")
$src = Join-Path $work '입력.pcm'
$dst = Join-Path $work '교환.pcm'
$program = Join-Path $work '교환.obc'
[IO.File]::WriteAllBytes($src, [byte[]](0,1,255,128,129,130))
& $exe build examples/media/좌우교환.omni $program
if ($LASTEXITCODE) { throw '제작 실패' }
$fn = @($program, '준비', '좌우교환', '완료')
& $exe check-driver $program save-stream 준비 좌우교환 완료 --arg 3
if ($LASTEXITCODE) { throw '출력 형식 확인 실패' }
$review = & $exe plan-stream @fn --read-file $src --arg 3 | ConvertFrom-Json
if ($LASTEXITCODE) { throw '미리보기 실패' }
$files = @('--read-file', $src, '--out', $dst, '--expect', $review.ticket, '--arg', 3)
& $exe save-stream @fn @files
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @fn @files
if ($LASTEXITCODE) { throw '재검사 실패' }
[IO.File]::ReadAllBytes($dst) -join ' '
```

**편집 중 결과 대조**　위 소리 예시의 `$src`를 그대로 쓰거나 새 입력을 지정한다. 이 예시는 `너비` 계산을 함수로 분리하고 변경 전후에 같은 소리를 넣어 본다. 소리 사본과 변경 원문을 저장하지 않는다.

```powershell
python -B -X utf8 src/tools/refactor.py --exe $exe examples/media/좌우교환.omni extract 좌우교환 너비 표본너비 --stream-case 준비 좌우교환 완료 $src 3 --run-memory 4MiB --usage
```

[편집 검사](../../tests/check_stream_refactor.py)는 `--stream-case 시작 변환 완료 입력파일 [시작인자 ...]`를 반복해 쓴다. 연결 앱에는 `--app-stream-case` 뒤에 앱의 상대 경로를 먼저 쓴다. `--run-memory`를 주면 기본 실행과 지정 한도를 모두 확인한다. `--no-growth`는 명령 수·관리 메모리 최고치·회수 횟수 등의 증가도 거절한다.

**지형**　높이 258과 65,280을 저장한다. 출력은 `2 1 0 255`다. 기존 머리말·높이 검사를 재사용해 높이값이 범위를 벗어나거나 자료가 잘린 경우를 구분한다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "지형-$([guid]::NewGuid())")
$src = Join-Path $work '입력.pgm'
$dst = Join-Path $work '높이.raw'
$program = Join-Path $work '변환.obc'
[byte[]]$head = [Text.Encoding]::ASCII.GetBytes("P5`n2 1`n65535`n")
[IO.File]::WriteAllBytes($src, ($head + [byte[]](1,2,255,0)))
& $exe build examples/media/높이내보내기.omni $program --source examples/media/지형.omni --lock examples/media/바이트.lock --library src/stdlib/binary/바이트.ons
if ($LASTEXITCODE) { throw '제작 실패' }
$fn = @($program, '내보내기준비', '높이내보내기', '내보내기완료')
$review = & $exe plan-stream @fn --read-file $src | ConvertFrom-Json
if ($LASTEXITCODE) { throw '미리보기 실패' }
$files = @('--read-file', $src, '--out', $dst, '--expect', $review.ticket)
& $exe save-stream @fn @files
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @fn @files
if ($LASTEXITCODE) { throw '재검사 실패' }
[IO.File]::ReadAllBytes($dst) -join ' '
```

## 10-3-4-64-2 · 출력 계약과 보호 범위

- `check-driver`는 데이터 파일을 열지 않고 시작·처리·완료 함수를 확인한다. `--json`을 지정하면 `streamOutput`에 실제 출력 자료형이 나온다. 처리 함수가 반환한 성공 묶음의 첫 칸은 다음 상태, 둘째 칸은 글자·파일 조각·무부호 8비트 정수 목록 또는 배열이다. 부호나 폭을 임의로 바꾸는 변환은 없다.
- `plan-stream`에서 입력과 프로그램, 인자, 결과를 반영한 확인표를 받는다. `save-stream`은 같은 변환을 수행하고 임시 파일을 다시 읽어 확인한 뒤 새 이름으로 확정한다. `verify-stream`은 원본에서 결과를 다시 만들어 사본과 비교한다. 세 단계 모두 자료를 읽고 계산하므로 실시간 재생 지연을 재는 절차로 쓸 수 없다.
- 글자 처리와 [기존 저장 방식](STREAM-EDIT.md)을 공유한다. 파일 조각은 길이를 기준으로 쓴다. 목록과 배열은 512바이트씩 나누어 내보낸다. 출력 목록 전체가 이미 메모리에 있을 수 있으므로 전체 프로그램이 512바이트로 실행된다는 뜻은 아니다. 입력이 비면 마지막 빈 조각을 한 번 전달한다.
- 좌우 한 쌍이 다른 입력 조각에 걸칠 수 있다. 다음 조각 처리에 필요한 왼쪽 표본과 현재 자리를 보관한다. 마지막 쌍이 불완전하면 완료 함수가 `E_PARTIAL_FRAME`을 돌려주고 새 파일은 남기지 않는다. 헤더 없는 파일의 실제 표본 폭과 채널 배치는 호출자가 알아야 한다.
- 지형 예제는 높이값만 내보낸다. 기존 검사에서 나온 오류 코드와 사유를 유지한다. 오류 출력에는 변환 단계와 조각 번호가 들어간다. 원본의 정확한 바이트 위치가 필요하면 [기존 읽기 검사](BINARY-STREAM.md)에서 확인한다.

## 10-3-4-64-3 · 검사 범위

[기준판 a390549](https://github.com/chlgustj0512/omnis/commit/a390549300dbbdfc89a903a5a812939aae939987)에서도 좌우 교환 프로그램은 같은 명령 파일로 제작됐다. 실행 전 검사에서는 `E_STREAM_TYPE`이 났다. 이번 판은 같은 명령 파일로 사본을 쓸 수 있다. 기존 줄바꿈 변환 프로그램은 두 판의 확인표가 같았고 새 실행기로 저장한 사본을 기존 실행기로 다시 대조했다.

| 시험 | 확인한 결과 |
|---|---|
| 출력 자료형 | 0·128·255, 원본 조각, 빈 목록, 배열, 1,025칸 목록이 기대한 바이트와 일치했다. 맞지 않는 자료형 5종을 데이터 파일을 열기 전에 거절했다. |
| 소리 | 1~4바이트 표본을 각각 바꾼 뒤 두 번째 교환에서 원본을 복원했다. 24비트는 별도로 3MiB, 6,144개 입력 조각을 독립적으로 계산한 결과와 대조했다. |
| 지형 | 기존 정상 자료 6개와 추가한 8비트 자료 1개의 높이값을 대조했다. 잘못된 자료 10개에서 기존 오류 코드와 처리 단계를 확인했다. |
| 사본 보호 | 확인표 또는 입력이 바뀐 경우, 기존 파일 덮어쓰기와 마지막에 1~5바이트가 남는 24비트 예제에서 원본과 기존 사본을 보존했다. 사본의 한 바이트 변경도 검출했다. |

```powershell
python -B -X utf8 tests/check_stream_bytes.py --exe $exe --large
```

기준판 실행기도 있으면 위 명령에 `--previous 이전실행기경로`를 붙여 양쪽을 대조한다. 실물 음향 장치, 가상 기기에서의 저장과 임의 경로에 대한 쓰기 권한은 이번 범위에 들어 있지 않다. [후속 개선](ARCHITECTURE.md)으로 미리보기·저장·대조 모두 명령 앞에 `--memory-stats`, `--run-memory`, `--build-memory`를 쓸 수 있다.

2026-12-21 Windows 로컬 전체 검사에서 두 세대와 배포용 실행기 지문이 같았다. 바이트 변환 확인까지 5분 18초, QEMU 가상 기기까지 전체 36분 46초였다. 구조 이전·편집·복제의 세 검사 기록은 읽기표 분석판과 실행기 지문만 달랐다. 3MiB 검사는 별도로 실행했다.

## 10-3-4-64-4 · 편집 후에도 같은 자료가 나오나

- `plan-stream`의 `--read-file 원본` 뒤에 `--review-stream [--usage]`를 붙이면 사본과 저장 확인표 없이 결과를 비교한다. 편집기는 각 실행 파일과 호출 조건, 입력을 확인하고 실제 출력의 길이와 SHA-256 지문, 완료 문구를 대조한다. 편집으로 달라지는 실행 파일 지문은 각자 제작본과 대조한다. 입력 파일 전체와 인자는 편집 확인 대상에 포함한다.
- 시작·변환·마무리에서 앱이 돌려준 실패도 단계와 문구가 같아야 한다. 읽은 부분과 실패 전까지 완성한 출력도 대조한다. 예를 들어 516바이트를 한쪽 4바이트씩 교환하면 512바이트까지 만든 뒤 마무리에서 실패한다. 이때 디스크에 공개한 바이트는 없다. 파일을 열지 못했거나 실행 한도가 부족하면 편집 검사를 중단한다. 일반 미리보기의 `E_STREAM_RESULT`와 저장 절차는 유지한다.
- [시험](../../tests/check_stream_refactor.py)은 소리의 좌우를 직접 잘라 바꾼 값과 지형의 16비트 정답을 대조한다. 3바이트 대신 2바이트씩 교환한 후보는 출력 길이와 완료 문구가 같아도 거절했다. 지정한 입력에서의 비교다. 모든 입력의 동등성이나 실제 저장 장치의 성공을 보장하지 않는다.

[직전판 86e7263](https://github.com/chlgustj0512/omnis/commit/86e72631600fee0cc4cccc544438076bd4850399)과 24KiB 좌우 교환을 비교했다. Windows에서 실행 한도 4MiB, 준비 실행 한 번 뒤 각 30회 순서를 바꿔 측정했다. 프로세스 시작부터 종료까지 중앙값은 직전 미리보기 42.36ms, 이번 미리보기 42.18ms, 이번 편집용 측정 42.21ms였다. 관리 메모리 최고치는 모두 2,202,920바이트였다. 빌드와 동시에 측정한 12회에서는 각각 48.92ms, 52.43ms, 49.33ms였다. 속도 우열은 판단하지 않는다. 직전 확인표로 저장한 자료를 직전판이 대조했다. [정적 분석](ARCHITECTURE.md)의 양방향 호출 쌍·최대 순환 집합·`steps` 변경 위치는 같았다. 새 폴더 전체 검사 35분 48초, 구조 이전·편집·복제 기록은 실행기 지문만 달라졌다.

## 10-3-4-64-5 · WAV 녹음의 좌우 바꾸기

[녹음 분석](../../examples/media/녹음.omni)은 형식과 구간 길이를 읽고 [녹음좌우](../../examples/media/녹음좌우.omni)는 조각 안에서 실제 소리가 차지하는 범위를 구한다. 같은 이름의 `진행`과 `완료`를 가진 두 프로그램을 그대로 합치면 `E_NAME`이 난다. 그래서 [원시 음향 프로그램](../../examples/media/좌우교환.omni)의 `채널::구간교환`만 [패키지](../../examples/media/좌우교환.ons)를 통해 호출한다. [잠금 파일](../../examples/media/녹음좌우.lock)이 채널과 바이트 패키지 판본을 함께 지정한다. 기존 실행기의 파일 읽기·한도·저장 절차를 그대로 쓴다.

- 입력은 [RIFF](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) 안에 `WAVE`, `fmt ` 한 개와 그 뒤의 `data` 한 개가 있는 정수 PCM 두 통로다. 8·16·24·32비트 표본을 통째로 옮긴다. `fmt ` 길이 16 또는 18의 형식 번호 1을 받으며, 18이면 추가 길이는 0이어야 한다. [Microsoft 기본 형식 설명](https://learn.microsoft.com/en-us/windows/win32/api/mmreg/ns-mmreg-waveformatex)보다 넓게, 이 구조로 저장된 24·32비트도 받아들인다. 기존 진폭 분석은 16바이트 형식 정보와 8·16비트 표본으로 유지한다.
- [확장 형식](https://learn.microsoft.com/en-us/windows/win32/api/mmreg/ns-mmreg-waveformatextensible)은 길이 40, 추가 길이 22, 앞쪽 좌우 배치 3, 유효 비트 수 1~표본 크기, PCM 식별자 전체를 검사한다. 나머지 채널 배치, 압축과 부동소수점은 거절한다. 머리말·채움·부가 정보는 원래 바이트를 유지한다. 부가 정보에 든 채널별 이름이나 최댓값은 다시 계산하지 않는다.
- 기존 `시작 누적 완료`와 `준비 좌우교환 완료` 및 `구간시작`·`머리읽기`의 입력은 유지했다. 두 앱이 `누적`과 `녹음끝검사`를 같이 쓴다. `머리.추적`을 비워 두면 기존 진폭을 계산한다. `교환준비`가 빈 구간을 넣으면 소리의 시작부터 끝 직전까지의 위치와 확장 형식의 유효 비트 수를 추적한다. 이 상태에서 진폭을 요청하면 `E_WAV_MODE`로 거절한다.

저장소 루트에서 `$exe`는 제작한 실행기, `$src`는 원본 WAV의 경로다. 새 폴더에 저장한 뒤 실제 사본을 다시 대조한다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "녹음-$([guid]::NewGuid())")
$program = Join-Path $work '녹음좌우.obc'
$dst = Join-Path $work '좌우를바꾼녹음.wav'
& $exe build examples/media/녹음좌우.omni $program `
    --source examples/media/녹음.omni --lock examples/media/녹음좌우.lock `
    --library src/stdlib/binary/바이트.ons --library examples/media/좌우교환.ons
if ($LASTEXITCODE) { throw '제작 실패' }
$fn = @($program, '교환준비', '녹음좌우', '교환완료', '--read-file', $src)
$review = & $exe plan-stream @fn | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
$copy = @('--out', $dst, '--expect', $review.ticket)
& $exe save-stream @fn @copy
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @fn @copy
if ($LASTEXITCODE) { throw '재검사 실패' }
$dst
```

[재현 시험](../../tests/check_wav_channels.py)은 좌우 표본을 각각 생성해 원본과 정답을 만들고, 앞뒤 부가 정보와 채움까지 파일 전체를 대조한다. 두 번 교환해 원본이 복원되는지, 잘린 입력·다른 채널 배치·오래된 확인표·한도 부족에 새 사본이 남지 않는지 확인한다. `--large`는 48kHz·24비트 12초를 더 검사한다. 이 입력의 별도 미리보기는 3,456,578바이트를 6,752조각으로 처리하고 실행 한도 1MiB에서 관리 메모리 최고 583,024바이트를 썼다. 전체 프로세스 최고 상주량은 22,073,344바이트였다. 실시간 녹음·재생 시험은 포함하지 않는다.

[직전판 3766195](https://github.com/chlgustj0512/omnis/commit/3766195ba748300737b64503446713a0168e4e1f)의 원문과 같은 실행기에서 비교했다. 48,000프레임의 24비트 원시 음향 미리보기에서 매 바이트마다 범위를 확인한 첫 시도는 26,867,404명령이었다. 조각 안에서 소리 앞뒤와 소리 구간을 나눠 처리한 결과 직전판 21,582,449 → 이번 판 21,689,597명령, 관리 메모리 최고 615,600 → 629,672바이트였다. 실행 한도 1MiB, 예열 후 순서를 교대해 6회씩 측정한 프로세스 시간 중앙값은 169.02 → 168.70ms였다. 전체 검사 중 다시 측정한 값은 214.45 → 234.36ms였다. 속도 개선으로 보지 않는다.

첫 전체 검사에서 기존 녹음 분석의 [입력 묶음 시험](../../tests/check_fold_inputs.py)이 11,600바이트 한도에서 실패했다. 머리말을 읽는 중간 함수를 거치던 호출을 `누적`에서 직접 하도록 돌렸다. 실행기와 합격선을 유지한 채 기본·생략 두 경로 모두 시험한 10,496~16,384바이트의 19개 한도에서 끝났다. 직전판과 분석 출력 38건이 일치했다. 16비트 두 통로 48,000프레임 분석은 같은 1MiB 한도에서 21,669,680 → 21,667,250명령, 관리 메모리 최고 528,312 → 528,256바이트였다.

두 번째 전체 검사는 [조각 편집 시험](../../tests/check_chunk_refactor.py)이 예제에 붙인 함수 번호 10·11이 새 선언과 겹쳐 중단됐다. 이 시험과 [실행 비용 시험](../../tests/check_execution_cost.py)은 [시험용 함수](../../tests/source_fixture.py)를 원문의 마지막 번호 뒤에 붙인다. 기존 번호로 복원한 시험 함수의 내용과 두 시험의 기대값은 그대로다.

## 10-3-4-64-6 · 같은 패키지를 두 곳에서 검사하기

`좌우교환.ons`는 원시 음향을 직접 처리하고 WAV 앱에도 함수를 제공한다. 별도 편집 두 번은 같은 요청으로도 서로 다른 패키지 지문을 만들었다. 이제 [편집기](../../src/tools/refactor.py)에서 `--workspace`의 추가 앱 예시에 변경 대상 `.ons`의 상대 경로를 주면 같은 후보를 단독으로도 검사한다. 아래는 위의 `$exe`와 `$src`, 양쪽 표본이 각각 3바이트인 원시 스테레오 파일 경로 `$pcm`을 쓴다.

```powershell
$folder = New-Item -ItemType Directory -Path (Join-Path build "채널편집-$([guid]::NewGuid())")
$work = New-Item -ItemType Directory -Path (Join-Path $folder '원본')
Copy-Item -LiteralPath examples/media/녹음좌우.omni, examples/media/녹음.omni, examples/media/녹음좌우.lock, examples/media/좌우교환.ons, src/stdlib/binary/바이트.ons -Destination $work
$check = @('-B','-X','utf8','src/tools/refactor.py','--exe',$exe,'--json',
    (Join-Path $work '녹음좌우.omni'),'extract','채널::구간교환','길이','구간길이',
    '--workspace',$work,'--source',(Join-Path $work '녹음.omni'),
    '--stream-case','교환준비','녹음좌우','교환완료',$src,
    '--app-stream-case','좌우교환.ons','준비','좌우교환','완료',$pcm,'3')
$review = python @check | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.basis) { throw '미리보기 실패' }
$copy = Join-Path $folder '검증한사본'
python @check --expect $review.basis --out $copy
if ($LASTEXITCODE) { throw '편집 실패' }
```

- `--app-case`와 `--app-`로 시작하는 파일·표·변환·작업 예시에 공통으로 적용한다. 잠금이 고른 변경 대상과 내용이 같은 복사본도 받는다. 다른 판본·참고용 패키지·작업 폴더 밖 경로는 받지 않는다. 지정하지 않은 패키지를 단독으로 실행하지 않는다. `--list-apps`는 연결 조회 전용이다.
- `results`는 앱, `consumers`의 `좌우교환.ons`는 단독 실행이다. `appBindings`에서 두 곳의 `packageId`와 `revision`을 확인한다. `consumerLocks`에는 실제 잠금이 있는 추가 앱만 나온다. 같은 실패도 비교에 통과할 수 있다. 저장하는 것은 편집한 프로그램이며 소리 파일을 쓰지는 않는다.
- [두 단계 분리](../../tests/check_wav_channels.py)에서 한쪽 출력만 달라진 두 후보와 잘린 파일의 실패 이유만 바뀐 후보를 거절했다. [파일 작업](../../tests/check_linked_inputs.py)에서는 앱과 단독 실행의 읽기표 인계를 따로 확인했다. 단독 예시가 읽기를 검증하지 못하면 중단했다.

[직전판](https://github.com/chlgustj0512/omnis/commit/bcbebb3e8e32dd48ea5a55abe88841ae51af3e49)에서 각각 편집할 때와 비교했다. WAV 4,778바이트와 원시 음향 1,200바이트 및 각각 마지막 바이트가 빠진 파일을 기본·1MiB 한도로 한 단계씩 미리 봤다. 전체 검사 중 Windows에서 예열 뒤 순서를 교대해 5회 측정했다. 따로 실행한 두 편집기의 합과 통합 한 번의 시간 중앙값은 4.84초와 4.28초, 실행기 호출은 41회와 36회였다. 편집기 프로세스만의 최고 상주량 중앙값은 순차 실행 중 큰 쪽 39,993,344바이트와 통합 40,599,552바이트였다. 자식 프로세스는 제외했다. 편집 후 각 예시의 출력·실패·실행 명령 수와 한도를 둔 관리 메모리 최고치는 같았다. 다른 작업이나 AI의 성공당 비용으로 일반화하지 않는다.

## 10-3-4-64-7 · 정수를 다시 쓰는 두 앱

[읽기](../../src/stdlib/binary/바이트.omni)와 [쓰기](../../src/stdlib/binary/바이트쓰기.omni)는 [새 잠금](../../examples/media/정수변환.lock)에서 함께 쓴다. 읽기만 쓰던 앱의 잠금과 두 기존 예제의 입구를 유지한다. `출력::정수쓰기(수치:-129,너비:2,큰쪽먼저:참,부호있음:참)`은 `성공([255, 127])`이다. 1~8바이트, 두 순서, 부호 없음 또는 2의 보수를 지원한다. 너비가 틀리면 `E_BYTE_WIDTH`, 값이 안 들어가면 `E_BYTE_RANGE`를 돌려준다. 조용히 자르거나 반올림하지 않는다.

- [높이변환](../../examples/media/높이변환.omni)은 P5의 높이를 그대로 저장한다. 표본마다 출력할 바이트 수와 큰 자리부터 쓸지를 정한다. 파일의 상한이 65535여도 실제 높이가 모두 255 이하면 한 바이트로 줄일 수 있다. 기존과 같이 머리말 없는 자료가 나온다.
- [녹음음량](../../examples/media/녹음음량.omni)은 9절과 같은 모노·스테레오 8·16·24·32비트 정수 PCM 파일을 받는다. 배율은 0~65536 중 정수로 지정한다. 0은 무음, 128은 진폭 절반, 256은 원음이다. [8비트의 중심은 128](https://learn.microsoft.com/en-us/windows/win32/multimedia/devices-and-data-types)이고 16·24·32비트는 0이다. 진폭에 배율/256을 곱해 유효 자리 단위로 가장 가깝게 반올림한다. 정확히 중간이면 0에서 먼 쪽을 고른다. 넘치면 사본을 만들지 않는다.
- [확장 형식](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ksmedia/ns-ksmedia-waveformatextensible)에서 실제 소리가 32비트 중 위 24비트라면 아래 8비트는 0으로 유지한다. 빈 자리에 값이 있으면 `E_PCM_PADDING`으로 거절한다. 소리 앞뒤의 바이트는 그대로 둔다. 별도 기록된 최댓값이나 검사값은 다시 계산하지 않는다.

저장소 루트에서 `$exe`와 `$src`를 실행기와 원본 WAV 경로로 둔다. 지형은 `$src`를 P5 경로로 바꾸고 `$audio = $false`로 고른다.

```powershell
$audio = $true
$work = New-Item -ItemType Directory -Path (Join-Path build "변환-$([guid]::NewGuid())")
$image = Join-Path $work '변환.obc'
if ($audio) {
    $app = '녹음음량'
    $reader = '녹음'
    $fn = @('음량준비', $app, '음량완료')
    $options = @('--arg', 128)
    $dst = Join-Path $work '절반.wav'
} else {
    $app = '높이변환'
    $reader = '지형'
    $fn = @('변환준비', $app, '변환완료')
    $options = @('--arg', 4, '--arg', '거짓')
    $dst = Join-Path $work '높이.bin'
}
& $exe build "examples/media/$app.omni" $image --source "examples/media/$reader.omni" `
    --lock examples/media/정수변환.lock --library src/stdlib/binary/바이트.ons `
    --library src/stdlib/binary/바이트쓰기.ons
if ($LASTEXITCODE) { throw '제작 실패' }
$review = & $exe plan-stream $image @fn --read-file $src @options | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
& $exe save-stream $image @fn --read-file $src --out $dst --expect $review.ticket @options
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream $image @fn --read-file $src --out $dst --expect $review.ticket @options
if ($LASTEXITCODE) { throw '재검사 실패' }
```

[정수 검사](../../tests/check_binary_stream.py)는 조각 경계 144건의 원래 바이트와 별도로 계산한 정수 범위·거절 356건을 대조한다. [파일 검사](../../tests/check_integer_output.py)는 파이썬의 정수 변환과 나눗셈의 나머지로 구한 사본, 입력 오류와 인자 변경 후 미저장을 확인한다. 잘린 지형은 2바이트로 시험한다. 1바이트로 줄이면 앞에 있는 258에서 이미 거절돼 끝의 잘림까지 도달하지 않는다.

Windows 실행 한도 1MiB에서 [직전판](https://github.com/chlgustj0512/omnis/commit/a2da46573e7cb5b7648e88957d36860453c912d0)과 같은 1초·48kHz·16비트 두 통로의 분석 결과와 관리 메모리 최고치 528,256바이트를 확인했다. `유효비트`를 소리 구간을 추적할 때만 보관한다. `maps()`의 머리말 511바이트인 지형을 16비트 작은 자리부터 내보내면 전용판과 선택판의 출력이 같았다. 미리보기 7회 중앙값은 예열 뒤 교대로 34.16ms와 36.91ms, 관리 메모리 최고치는 561,480바이트와 593,632바이트였다. 선택판은 검증한 조각을 다시 해석한다. 기존 전용판을 유지한다. 실시간 처리와 기기에서의 저장은 확인 범위 밖이다.

**목록에 바로 이어 쓰기**　`출력::정수이어쓰기(앞:기존,수치:-129,너비:2,큰쪽먼저:참,부호있음:참)`은 `기존`이 `[2, 5]`이면 `성공([2, 5, 255, 127])`을 돌려준다. 원래 목록은 유지된다. 파일을 직접 고치지 않는다. `정수쓰기`는 빈 목록에서 시작한다. 패키지와 기존 공개 함수의 고정 ID를 유지하고 [잠금](../../examples/media/정수변환.lock)에 새 판본을 지정했다. 기존 판본에 묶인 앱은 이전 패키지와 함께 쓰거나 변경을 검토한 뒤 잠금을 갱신한다.

[두 앱](../../tests/check_integer_output.py)에서 표본마다 잠시 만든 목록을 다시 옮기던 반복을 없앴다. `338c4e7`의 실행기로 1,536개 값을 처리했다. 지형은 0~255를 6회 반복해 작은 자리부터, 녹음은 −768~767을 두 통로에 교대로 담아 원음 배율로 썼다. 8·10·12·16·20·24·28·32·40·48·64·96KiB의 미리보기 60쌍에서 성공이 3건 늘고 줄어든 경우는 없었다. 아래 새 성공은 [저장과 대조](../../tests/check_stream_bytes.py)까지 확인했다.

| 입력과 출력 | 새로 성공한 실행 한도 | 실행 명령 | 관리 메모리 최고치, 바이트 | 전체 시간 중앙값, ms |
|---|---|---:|---:|---:|
| 지형 2바이트 | 10KiB | 1,442,338→1,376,287 | 71,552→72,144 | 42.68→42.24 |
| 지형 3바이트 | 12KiB | 1,543,769→1,440,841 | 73,672→73,344 | 43.55→43.17 |
| 지형 7바이트 | 변화 없음 | 1,949,493→1,699,057 | 74,848→74,768 | 45.83→44.44 |
| 녹음 16비트 | 변화 없음 | 1,136,094→1,073,118 | 73,324→73,024 | 42.92→41.45 |
| 녹음 24비트 | 12KiB | 1,503,747→1,403,907 | 73,684→73,584 | 45.23→44.17 |

오른쪽 세 열은 **128KiB**에서 사용량을 표시한 미리보기다. 전체 회귀가 끝난 뒤 한 쌍을 예열하고 Windows에서 시작과 출력을 포함해 교대로 20회씩 쟀다. 회귀와 병행한 측정은 시간 변화의 방향이 달랐다. 2바이트 지형의 최고치는 늘었고 16비트 녹음의 회수도 127→129회였다. 모든 한도에서의 개선이나 실시간 성능은 보장하지 않는다.

### 10-3-4-64-7-1 · 넘치지 않는 최대 배율로 사본 만들기

[녹음음량.omapp](../../녹음음량.omapp)은 같은 파일을 [측정](../../examples/media/녹음측정.omni)하고 [조절](../../examples/media/녹음음량.omni)한다. 원본을 읽기 전용으로 열어 둔 채 파일을 나누어 처리한다. 저장소 루트의 PowerShell 7에서 `$exe`와 `$src`에 실행기와 원본 WAV 경로를 지정한다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "음량-$([guid]::NewGuid())")
$image = Join-Path $work '음량.obc'
$dst = Join-Path $work '조절.wav'
& $exe build --inputs 녹음음량.omapp $image
if ($LASTEXITCODE) { throw '제작 실패' }
$inputFile = (Get-Item -LiteralPath $src).FullName
$guard = [IO.File]::OpenRead($inputFile)
try {
    $report = & $exe fold-file $image 측정시작 측정누적 측정완료 --read-file $inputFile --require-ok | ConvertFrom-Json
    if ($LASTEXITCODE -or $report.root.tag -ne 'ok') { throw ($report | ConvertTo-Json -Depth 10) }
    $fields = $report.root.payload.fields
    if ($fields.최대진폭.tag -eq 'none') { throw '표본이 없습니다' }
    if ($fields.한계배율.tag -ne 'some') { throw '무음은 증폭하지 않습니다' }
    $gain = $fields.한계배율.payload.value
    $call = @($image,'음량준비','녹음음량','음량완료','--read-file',$inputFile)
    $options = @('--arg',$gain)
    $plan = & $exe plan-stream @call @options | ConvertFrom-Json
    if ($LASTEXITCODE -or !$plan.ticket) { throw '미리보기 실패' }
    $copy = @('--out',$dst,'--expect',$plan.ticket)
    & $exe save-stream @call @copy @options
    if ($LASTEXITCODE) { throw '저장 실패' }
    & $exe verify-stream @call @copy @options
    if ($LASTEXITCODE) { throw '사본 불일치' }
    Write-Output "$gain/256 · $dst"
} finally {
    $guard.Dispose()
}
```

- `최대진폭`은 모든 통로에서 얻은 표본 절댓값의 최댓값을 전체 범위의 절반으로 나눈 분수다. 표본이 없으면 `없음`, 무음은 `있음(0)`이다. 두 경우 모두 `한계배율`은 `없음`이다. 측정만 할 때는 `fold-file`의 결과까지 읽으면 된다.
- 한계는 유효 비트 단위로 반올림한 **정수 표본** 기준이다. 가령 8비트에서 중심을 뺀 +64는 배율 509까지, −64는 513까지 들어간다. 양수는 +127, 음수는 −128까지 저장하기 때문이다. 두 통로가 있으면 둘 다 들어가는 한 배율을 적용한다. 사람이 느끼는 소리 크기나 재생 장치의 한계는 측정하지 않는다.
- [자연수::몫](../../src/stdlib/numbers/자연수.omni)은 전체가 0 이상이고 단위가 양수일 때 온전한 단위 개수를 반환한다. 잘못된 입력은 `E_COUNT_RANGE`로 거절한다. 프레임 수와 배율 한계에 함께 쓴다. 전체 비트 수가 b일 때 2의 (b−1)제곱을 `H`, 유효 비트의 한 칸을 `S`라고 할 때, 양수 크기 `P`에는 `(H×256−S×128−1) ÷ P`, 음수 크기 `N`에는 `(H×256+S×128−1) ÷ N`의 몫을 쓴다. 0인 쪽은 건너뛴다. 마지막 1은 반올림하면 처음으로 넘치는 경계를 제외한다. 두 값과 65536 중 가장 작은 값이 한계다.

### 10-3-4-64-7-2 · 녹음 구간별 음량 편집

[구간음량](../../examples/media/구간음량.omni)은 한 사본에 여러 편집을 적용한다. 프레임은 같은 순간에 녹음된 모든 통로의 표본 한 묶음이다. 첫 프레임은 0번이고 `시작`을 포함하며 `한계`는 포함하지 않는다. 배율 0은 무음, 128은 진폭 절반, 256은 원음이다.

PowerShell 7에서 `$exe`와 `$src`에 실행기와 원본 경로를 지정한다. 아래 예는 초당 48,000프레임인 1초짜리 정수 WAV를 네 등분한다. 처음에는 무음에서 원음까지 키우고, 두 번째는 그대로 두고, 세 번째는 절반으로 낮추고, 마지막에는 원음에서 무음까지 줄인다. 더 긴 녹음의 1초 이후는 유지한다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "구간-$([guid]::NewGuid())")
$image = Join-Path $work '편집.obc'
$dst = Join-Path $work '편집.wav'
& $exe build --inputs 녹음음량.omapp $image
if ($LASTEXITCODE) { throw '제작 실패' }
$edits = '[음량구간(시작:0,한계:12000,배율:0,끝배율:있음(256)),음량구간(시작:24000,한계:36000,배율:128),음량구간(시작:36000,한계:48000,배율:256,끝배율:있음(0))]'
$call = @($image,'구간준비','구간음량','구간완료','--read-file',$src)
$options = @('--arg',$edits)
$plan = & $exe plan-stream @call @options | ConvertFrom-Json
if ($LASTEXITCODE -or !$plan.ticket) { throw '미리보기 실패' }
$copy = @('--out',$dst,'--expect',$plan.ticket)
& $exe save-stream @call @copy @options
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy @options
if ($LASTEXITCODE) { throw '사본 불일치' }
Write-Output $dst
```

- `끝배율`을 생략하면 구간 내 배율이 일정하다. 지정하면 첫 프레임과 마지막 프레임이 각각 두 배율에 정확히 도달한다. 사이에서는 직선으로 변하는 배율을 정수로 미리 반올림하지 않는다. 결과는 유효 표본 한 칸 단위로 반올림하고, 정확히 절반이면 0에서 멀어지는 쪽을 택한다.
- 구간은 시간순으로 나열하며 맞닿아도 된다. 순서가 뒤집히거나 겹치면 `E_GAIN_ORDER`, 빈 구간·녹음 범위 초과·한 프레임에 서로 다른 두 배율은 `E_GAIN_SPAN`이다. 배율은 0~65536이고 표본이 넘치면 값을 잘라내지 않고 실패한다.
- `[]`은 그대로 복사한다. 편집에서 빠지거나 음소거되는 표본도 검사하며 머리말과 부가 자료를 유지한다. 입력이나 편집 목록을 바꾸면 미리보기부터 다시 실행한다.

#### 10-3-4-64-7-2-1 · JSON 계획으로 녹음 편집

[녹음계획](../../examples/media/녹음계획.omni)은 [위와 같은 세 구간](../../examples/media/음량.json)을 첫 파일에서 읽고 두 번째 파일인 WAV에 적용한다. 편집을 바꿀 때는 JSON만 고치고 미리보기부터 다시 시작한다. 두 파일 모두 읽기 허가가 필요하다. 아래 예는 PowerShell 7에서 `$exe`와 48,000프레임 이상의 정수 WAV 경로 `$src`를 지정한 뒤 실행한다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "계획-$([guid]::NewGuid())")
$image = Join-Path $work '편집.obc'
$dst = Join-Path $work '사본.wav'
& $exe build --inputs 녹음계획.omapp $image
if ($LASTEXITCODE) { throw '제작 실패' }
$call = @($image,'계획준비','계획편집','계획완료','--read-file','examples/media/음량.json','--read-file',$src)
$plan = & $exe plan-stream @call | ConvertFrom-Json
if ($LASTEXITCODE -or !$plan.ticket) { throw '계획과 원본을 확인하세요' }
$copy = @('--out',$dst,'--expect',$plan.ticket)
& $exe save-stream @call @copy
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy
if ($LASTEXITCODE) { throw '사본 불일치' }
Write-Output $dst
```

- 배열 안에 시간순으로 겹치지 않는 구간을 쓴다. 0부터 세며 `시작`은 포함하고 `한계`는 제외한다. `배율` 256은 원음, 128은 절반, 0은 무음이다. `끝배율`만 생략할 수 있다. 모두 정수 표기를 쓰며 중복 키, 모르는 키, 따옴표로 감싼 수, 소수, 지수와 `null`은 거절한다.
- [계획 읽기](../../examples/media/녹음계획.omni)는 조각마다 직전 구간과 새 구간을 [직접 입력과 같은 규칙](../../examples/media/구간음량.omni)으로 검사한다. 구간이 겹치거나 배율이 잘못돼도 첫 오류를 기억하고 JSON과 항목 형식을 끝까지 확인한다. 뒤에서 형식 오류가 나오면 먼저 보고한다. `@숫자`는 JSON의 0부터 센 바이트 위치다. 계획이 유효해야 WAV를 읽는다. 두 원본의 내용이나 경로, 명령 파일이 바뀌면 확인표도 다시 받아야 한다.
- 시작·한계·배율·끝 배율 지정 여부·끝 배율을 다섯 정수 목록에 담는다. 끝 배율의 생략과 명시한 0을 구별한다. 편집 중 현재 구간을 꺼내고 마지막 구간을 처리한 조각 뒤에는 표를 놓는다. 구간별 즉시 회수나 입력 크기와 무관한 메모리 사용을 보장하지 않는다.

[512구간 대조](../../tests/check_integer_output.py)에서 16비트 단일 통로 표본 +256과 −256을 번갈아 두고 배율 512개를 다르게 지정했다. 이어지는 512개 표본은 원음으로 남겼다. [205b2cf](https://github.com/chlgustj0512/omnis/commit/205b2cf89c729c9105b037dbbed66e5f9a0518af)에서 만든 실행기로 이전·새 명령 파일의 `plan-stream`을 한 번씩 예열하고 각각 10회 교대했다. 실행 한도 256KiB에서 이전판은 중단됐고 새 판은 관리 메모리 최고 202,108바이트로 끝났다. 4MiB에서는 같은 출력으로 실행 최고치 2,269,118→2,160,804바이트, 준비 최고치 2,452,792→2,565,273바이트, 프로세스 시작 포함 시간 중앙값 96.58→101.11ms였다. 실행 한도는 준비 메모리나 프로세스 전체의 한도가 아니다.

### 10-3-4-64-7-3 · 시간 위치와 정수 몫

[자연수::몫](../../src/stdlib/numbers/자연수.omni)은 나머지를 버리고 완전한 단위 수를 구한다. 분수를 돌려주는 `/`의 규칙은 유지한다. [녹음 위치 예제](../../tests/check_state_identity.py)는 0~4,095밀리초를 초당 44,100프레임인 녹음의 위치로 바꾼다. [직전판](https://github.com/chlgustj0512/omnis/commit/ddec1c15af08d6d98de1acfead977587e83dd6f1)은 32KiB에서 계산 한도에 도달했다. 같은 한도에서 원문과 바이트코드 모두 관리 메모리 최고 17,472바이트로 끝났다. 위치 합계 369,845,454는 Python의 정수 나눗셈, 시험 보드 실행기, 가상 기기 단독·작업 실행과 일치했다.

**계산 원리**　부호 있는 64비트에 들어오는 자연수를 밑 `B = 2²¹`로 나누어 몫의 세 자리를 큰 쪽부터 얻는다. 한 자리의 단위가 `D`이고 그 자리 숫자가 `k < D−1`이면 `k×D = k×(D−1)+k`이므로 `(k×D) % (D−1)`이 바로 그 숫자다. 먼저 나머지를 빼서 그 자리의 배수를 만든다.

- 단위 `d`가 B² 이상이면 몫이 B 미만이어서 바로 구한다. 나머지 경우 중간 단위는 `d×B`이고, `d < B`일 때만 윗단위 `d×B²`도 쓴다.
- 맨 아래에서 `d ≤ B`이면 숫자와 나머지를 혼동하지 않도록 배수와 단위를 모두 B배로 키운다. 최대 배수도 `(B−1)×B² < 2⁶³`이다. 1로 나누면 입력을 그대로 돌려준다.
- 더 큰 입력에는 두 배씩 늘리는 기존 방식을 쓴다. `정해진횟수`는 진입할 때 반복 수를 고정하므로 본문에서 `다음`을 다음 자리 계산에 재사용한다. 4,096자리의 9를 3으로 나누는 예는 여전히 계산 한도에 걸린다.

**측정**　Windows에서 16비트 스테레오 48,000프레임(−32768, 32767, 32, −1 반복)에 `plan-stream --review-stream --usage`를 적용했다. 실행 예산 128KiB, 한 차례 예열 후 순서를 교대해 각 6회 측정한 명령 전체 시간의 중앙값이다. [구간 편집](#10-3-4-64-7-2--녹음-구간별-음량-편집) 앱 크기는 47,555→48,555바이트다. 세 입력 모두 전후 출력이 독립 계산과 일치했다.

| 배율과 구간 | 실행 명령 수 전→후 | 시간 전→후 | 관리 메모리 최고치 전후 동일 |
|---|---:|---:|---:|
| 전체 128 | 73,193,149→73,192,291 | 0.840→0.837초 | 73,550바이트 |
| 0~15,999에서 0→256, 20,000~24,499 무음, 32,000~47,999에서 256→0 | 145,327,593→91,086,252 | 1.476→1.048초 | 74,856바이트 |
| 전체 0→256 | 181,896,112→100,533,359 | 1.854→1.256초 | 74,528바이트 |

## 10-3-4-64-8 · 여러 원본에서 같은 위치의 표본 합치기

[표본결합](../../examples/media/표본결합.omni)은 머리말 없는 두 파일을 받는다. 작은 자리부터 저장한 표본을 한 쌍씩 처리한다. 파일 길이가 같아도 표본 속도·통로 순서나 지형의 가로·세로가 같다는 보장은 없다. 사용 전에 두 입력의 배치가 맞는지 확인한다.

| 시작 함수 | 입력 한 칸 | 출력 한 칸 |
|---|---|---|
| `음향준비` | 부호 있는 2·3·4바이트 정수 PCM(소리 표본) | 두 값의 정확한 합. 같은 너비를 넘으면 `E_BYTE_RANGE`로 거절 |
| `지형준비` | 부호 없는 1~7바이트 높이 | 둘째 높이에서 첫째를 뺀 값. 음수까지 담도록 한 바이트 넓힌 부호 있는 정수 |

저장소 루트에서 `$exe`는 실행기 경로다. 아래 예제는 16비트 소리 표본 둘씩을 더한다. 결과는 300과 −300이다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "결합-$([guid]::NewGuid())")
$image = Join-Path $work '표본결합.obc'
$a = Join-Path $work '첫째.pcm'
$b = Join-Path $work '둘째.pcm'
$dst = Join-Path $work '합.pcm'
[IO.File]::WriteAllBytes($a, [byte[]](100,0,156,255))
[IO.File]::WriteAllBytes($b, [byte[]](200,0,56,255))
& $exe build examples/media/표본결합.omni $image --lock examples/media/정수변환.lock `
    --library src/stdlib/binary/바이트.ons --library src/stdlib/binary/바이트쓰기.ons
if ($LASTEXITCODE) { throw '제작 실패' }
$fn = @('음향준비','표본결합','결합완료')
& $exe check-driver $image plan-stream @fn --stream-inputs 2 --arg 2
if ($LASTEXITCODE) { throw '호출 형식 오류' }
$call = @($image) + $fn + @('--read-file',$a,'--read-file',$b)
$review = & $exe plan-stream @call --arg 2 | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
$copy = @('--out',$dst,'--expect',$review.ticket,'--arg',2)
& $exe save-stream @call @copy
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy
if ($LASTEXITCODE -or ([IO.File]::ReadAllBytes($dst) -join ',') -ne '44,1,212,254') { throw '사본 불일치' }
```

- [검사와 실행](../../src/stream/transform_contract.inc)은 같은 규칙을 쓴다. 처리 함수의 입력은 상태, 지정한 순서의 원본별 조각, 공통 끝 여부다. 현재 함수 입력 16칸 중 두 칸을 제외한 최대 14개 원본을 받는다. `check-driver`의 `--stream-inputs` 기본값은 1이다. [실행](../../src/stream/transform.inc)에서는 `--read-file`을 반복한다. 길이가 다르면 `E_STREAM_LENGTH`로 시작 전에 거절한다. 매번 파일당 최대 512바이트를 읽고 빈 파일들도 마지막 빈 조각을 한 번 받는다. 앱은 각 조각의 경계에 걸친 표본을 이어 붙인다. 끝에서 잘린 표본은 `E_PARTIAL_SAMPLE`로 거절한다.
- 한 파일의 계획과 확인표는 `omnis-stream/1`을 유지한다. 여러 파일의 `omnis-stream/2`는 `inputs`에 경로 지문·내용 지문·읽은 길이를 순서대로 담는다. `chunks`는 함께 처리한 횟수다. 대조할 사본은 모든 원본과 다른 파일이어야 한다.
- [편집기](../../src/tools/refactor_fold.py)에는 `--multi-stream-case 음향준비 표본결합 결합완료 2 첫째.pcm 둘째.pcm 2`를 준다. 앞의 2는 원본 수, 뒤의 2는 표본 너비다. 다른 앱은 `--app-multi-stream-case` 뒤에 앱 경로부터 준다. 실패 직전까지 읽은 각 원본의 지문과 별도로 전체 파일도 검증한다.
- [재현 검사](../../tests/check_aligned_streams.py)에 `--exe 새실행기 --previous 직전실행기`를 주면 [직전판](https://github.com/chlgustj0512/omnis/commit/d50cf38d22244ed062f1c1c08d59245a99929b98)의 글자·바이트 확인표로 새 실행기가 저장하고 직전판이 대조한다. [예산 검사](../../tests/check_memory_budget.py)는 원본 1개와 2개에서 30조각을 내보낸 뒤 최종 요약의 메모리 부족으로 실패할 때 사본이 남지 않는지 확인한다.

Windows에서 `samples(3, …)`를 반복해 원본당 48,000표본으로 맞췄다. 실행 한도 1MiB로 282회 처리해 저장하고 다시 읽은 결과가 독립 계산과 일치했다. 전체 검사 중 `--review-stream --usage`를 한 번 예열한 뒤 3회 측정했다. 프로세스 실행 시간 중앙값은 소리 합산 790ms, 지형 차이 803ms였고 관리 메모리 최고치는 564,776바이트와 676,944바이트였다. 실시간 음향 장치 처리와 가상 기기 저장은 검증하지 않았다.

## 10-3-4-64-9 · 두 WAV 녹음 합치기

두 앱의 원문 목록은 [표본 읽기](../../examples/media/표본읽기.omni)를 함께 사용한다. 원문 파일을 직접 열거해 녹음을 합칠 때는 기존 입력에 `--source examples/media/표본읽기.omni`를 더한다.

[녹음결합](../../examples/media/녹음결합.omni)은 파일의 첫 바이트 대신 첫 소리 표본끼리 맞춘다. 예를 들어 둘째 녹음에 긴 설명이 앞서면 첫째의 소리 조각을 보관하고 둘째에서 소리가 나올 때까지 읽는다. 각 파일의 머리말을 [공통 읽기 함수](../../examples/media/녹음.omni)로 해석한다.

저장소 루트의 PowerShell 7에서 `$exe`는 새 실행기, `$a`와 `$b`는 읽을 두 파일, `$dst`는 아직 없는 사본의 경로다.

```powershell
$image = Join-Path build "mix-$([guid]::NewGuid()).obc"
& $exe build --inputs 녹음음량.omapp $image
if ($LASTEXITCODE) { throw '제작 실패' }
$call = @($image,'배율결합준비','녹음결합','결합완료','--read-file',$a,'--read-file',$b)
$weights = @('--arg','128','--arg','128')
$review = & $exe plan-stream @call @weights | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
$copy = @('--out',$dst,'--expect',$review.ticket)
& $exe save-stream @call @copy @weights
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy @weights
if ($LASTEXITCODE) { throw '사본 불일치' }
```

- **배율**　예시는 두 소리의 진폭을 절반씩 섞는다. 각 입력은 0(무음)부터 65536까지의 정수이며 256이 원래 크기다. 범위를 벗어나면 `E_GAIN_RANGE`로 거절한다. 원래 크기끼리 더하려면 예전처럼 `결합준비`를 쓰고 `$weights = @()`로 둔다. 직접 `음원`을 구성하는 코드는 새 `배율` 칸을 채워야 한다.
- **반올림**　무음을 기준으로 두 값에 각 배율을 곱해 더한 뒤 256으로 나눈 값을 유효 비트에 맞춰 한 번만 반올림한다. 정확히 절반이면 0에서 멀어지는 쪽이다. 예를 들어 −32768과 32767을 절반씩 섞으면 −1이다. 두 파일의 음량을 먼저 따로 바꿔 저장한 뒤 더하면 0이 된다. 중간 사본은 필요 없다. 한쪽이 무음 배율이어도 두 입력 모두 검사한다.
- **입력과 합산**　8·16·24·32비트 정수 PCM에서 초당 프레임 수, 통로 수, 표본 너비, 유효 비트 수와 프레임 수가 모두 같아야 한다. 확장 형식은 [Microsoft의 배치와 유효 비트 정의](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ksmedia/ns-ksmedia-waveformatextensible) 중 전면 중앙 모노(4)와 좌우 스테레오(3)만 받는다. 두 입력의 비어 있어야 할 하위 비트를 각각 확인한다. 8비트의 무음은 128이다. 합이 범위를 넘으면 `E_BYTE_RANGE`로 중단한다. 자동 음량 조절이나 속도 변환은 없다.
- **보존 범위**　첫 파일의 소리 바깥은 그대로 복사한다. 둘째 파일의 부가 정보는 옮기지 않는다. 첫 파일에 기록된 음량 통계 등도 다시 계산하지 않는다. 두 파일 모두 끝까지 읽어야 저장할 수 있다. 둘째 파일의 부가 정보만 달라져도 확인표가 달라진다.
- **원본 선택**　[공통 호출 규칙](../../src/stream/transform_contract.inc)에서 원본 2~14개를 모두 `선택<파일.바이트조각>`으로 받으면 `check-driver`가 `streamOrder`에 `selected`를 표시한다. 1번부터 매번 한 원본만 최대 512바이트를 건네고 다른 칸은 `없음`이다. 끝 표시는 그 원본에만 해당한다. 빈 파일도 마지막 빈 조각 한 번을 받는다. 처리 결과는 다음 상태, 출력, 다음 원본 번호 순서다. 전부 읽은 뒤에는 0을 돌려준다. 조기 종료, 끝난 원본 재요청과 범위 밖 번호는 `E_STREAM_NEXT`로 거절한다.
- **검증**　`omnis-stream/3`은 원본별 `inputs`에 읽은 조각 수도 포함한다. 전체 `chunks`는 그 합이다. [편집](../../src/tools/refactor_fold.py)에는 `--multi-stream-case 결합준비 녹음결합 결합완료 2 첫째.wav 둘째.wav`를 준다. 일반 조각을 받는 기존 앱은 계속 같은 길이가 필요하며 기존 확인표를 쓴다.

Windows에서 [mix_pair](../../tests/check_integer_output.py)에 `(3, 2, None, 48000, 466, 442)`를 주고 둘째의 앞 구간만 256KiB 늘려 비교했다. 두 경우 모두 관리 메모리 최고치는 77,384바이트였다. 전체 검사와 함께 `--run-memory 128KiB --memory-stats plan-stream … --review-stream --usage`를 한 번씩 예열하고 세 번씩 측정한 프로세스 경과 시간 중앙값은 각각 1,313ms와 1,225ms였다. 시간 차이를 속도 개선으로 해석하지 않는다. 긴 쪽은 저장·재검증과 독립 계산한 사본 대조도 마쳤다. 메모리 수치는 실행 중 관리 영역에 한하며 실시간 처리를 보장하지 않는다.

### 10-3-4-64-9-1 · 다른 녹음의 일부를 원하는 시간에 놓기

[녹음 배치](../../examples/media/녹음배치.omni)는 첫째 녹음의 길이를 유지한다. 둘째에서 가져올 범위와 첫째에서 겹치기 시작할 위치를 프레임으로 지정한다. 프레임은 같은 시점의 모든 통로를 합친 단위다. 첫 프레임은 0이며 마지막 경계에 해당하는 프레임은 포함하지 않는다.

두 녹음이 초당 48,000프레임이면 아래 명령은 둘째의 0.5초부터 1.5초 직전까지를 첫째의 1초부터 2초 직전까지 겹친다. 그 구간만 두 소리를 절반씩 섞고 앞뒤는 첫째 원음 그대로 둔다. 위와 같이 실행기 `$exe`, 두 입력 `$a`와 `$b`, 새 사본 경로 `$dst`를 지정한다.

```powershell
$image = Join-Path build "place-$([guid]::NewGuid()).obc"
& $exe build --inputs 녹음음량.omapp $image
if ($LASTEXITCODE) { throw '제작 실패' }
$call = @($image,'구간배치준비','녹음배치','배치완료','--read-file',$a,'--read-file',$b)
$values = @('--arg','48000','--arg','24000','--arg','72000','--arg','128','--arg','128')
$review = & $exe plan-stream @call @values | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
$copy = @('--out',$dst,'--expect',$review.ticket)
& $exe save-stream @call @copy @values
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy @values
if ($LASTEXITCODE) { throw '사본 불일치' }
```

| 시작 함수 | 입력 순서 |
|---|---|
| `구간배치준비` | 첫째에 놓을 위치, 둘째에서 읽을 시작, 둘째에서 멈출 위치, 첫째 배율, 둘째 배율 |
| `배치준비` | 첫째에 놓을 위치, 첫째 배율, 둘째 배율. 둘째 전체를 사용한다. |

겹친 곳을 둘째 원음으로 교체하려면 배율을 0과 256으로 준다. 두 파일의 형식 조건과 한 번 반올림하는 규칙은 위 합산과 같다. 빈 구간을 직접 지정하거나 어느 한쪽의 범위를 넘으면 `E_MIX_SPAN`으로 중단한다. 둘째 전체가 0프레임이면 첫째 끝까지의 위치에서 원음 사본을 만든다. 선택 밖의 표본과 두 파일의 끝까지 검사한다. 위치나 원본을 바꾸면 새 확인표가 필요하다.

## 10-3-4-64-10 · 원문 발췌와 교체

[혼용 예제](../../examples/01-혼용-더하기.omni)의 16번째 글자부터 세 글자를 골라 `더하기`를 저장한다. 첫 글자는 1번이다. [파일 읽기](../../src/stdlib/text16/파일읽기.omni)가 조각에 걸친 UTF-8 부호와 글자 경계를 한 번 판정한다. [편집](../../src/stream/글자편집.omni)은 이 경계로 출력할 원본 바이트만 모은다. 예를 들어 `한`은 자모 세 개를 그대로 담은 한 글자다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "발췌-$([guid]::NewGuid())")
$image = Join-Path $work '편집.obc'
$dst = Join-Path $work '이름.txt'
$lib = 'src/stdlib/text16'
& $exe build "$lib/문자.omni" $image --source "$lib/문자표.omni" --source "$lib/이음표.omni" `
    --source "$lib/파일읽기.omni" --source src/stream/글자편집.omni
if ($LASTEXITCODE) { throw '제작 실패' }
$call = @($image,'문자::발췌준비','문자::발췌중','문자::편집완료','--read-file','examples/01-혼용-더하기.omni')
$range = @('--arg',16,'--arg',3)
$review = & $exe plan-stream @call @range | ConvertFrom-Json
if ($LASTEXITCODE -or !$review.ticket) { throw '미리보기 실패' }
$copy = @('--out',$dst,'--expect',$review.ticket)
& $exe save-stream @call @copy @range
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @call @copy @range
if ($LASTEXITCODE) { throw '사본 불일치' }
Get-Content -Encoding utf8 -Raw $dst
```

교체하려면 위 예제에서 `이름.txt`를 `변경.omni`로, `발췌준비`와 `발췌중`을 `편집준비`와 `편집중`으로 바꾸고 `$range = @('--arg',161,'--arg',3,'--arg','"a:7"')`로 다시 실행한다. 새 사본에서만 `a:2`가 `a:7`로 바뀐다. `& $exe run $dst 주함수`는 10, 원본은 5다. 개수 0은 삽입이다. 다른 호출부의 이름은 따라 바뀌지 않는다. 원본을 끝까지 검사하며 뒤의 잘린 부호·잘못된 바이트·NUL, 범위 초과, 확인표 불일치 때는 저장하지 않는다.

Windows에서 [직전판](https://github.com/chlgustj0512/omnis/commit/ab91bd1e6672fb6bba2c95af6c9d2d195e52e90d)의 `글자편집.omni` 5,751바이트를 입력해 첫 글자를 X로 교체했다. `--memory-stats --run-memory 131072 plan-stream … --review-stream --usage`에서 관리 메모리 최고치는 101,251→71,078바이트, 명령 수는 1,569,401→1,650,871이었다. 한 번 예열한 뒤 번갈아 7회씩 잰 프로세스 경과 시간 중앙값은 49.05→44.15ms였다. 출력할 바이트를 다시 읽는 비용이 있다. `한글입력`을 256번 이은 경우는 37.15→37.94ms였다. 두 입력 모두 8KiB에서 집계됐고, 16KiB에서 직전판이 못 끝낸 교체 미리보기가 완료됐다. 한도 최솟값이나 일반적인 속도 향상은 확인하지 않았다.

## 10-3-4-64-11 · 진단에 나온 줄 보기

[사용 예제](../../BUILD.md#1-실행기-만들기) · [옴니스 원문](../../src/stream/원문줄.omni) · [실행 도구](../../원문줄.ps1)

- **줄 기준**　[컴파일러](../../src/bootstrap/lower/source_rows.inc)처럼 LF에서만 줄 번호를 올린다. CRLF는 한 번 센다. [줄 종류 표시](../../src/stream/줄표시.omni)가 따로 표시하는 단독 CR은 그 줄의 내용이다. 첫 줄은 1번이다. 끝에 LF가 없어도 마지막 내용까지 읽고, 빈 파일과 마지막 LF 뒤에는 줄을 덧붙이지 않는다.
- **원본 보존**　`문자::줄준비`·`문자::줄발췌`·`문자::줄완료`는 위의 다섯 원문에 `--source src/stream/원문줄.omni`를 추가해 제작한다. 시작 줄과 줄 수를 각각 양수로 준다. 글자 발췌와 같은 출력 절차로 줄바꿈까지 그대로 담는다. 없는 줄은 `E_LINE_RANGE`, 잘린 부호는 `E_UTF8`, NUL은 `E_TEXT_NUL`이다. 선택 밖의 잘못된 입력도 거절한다.
- **검색한 줄의 내용**　[문구 찾기](../../src/stream/문구찾기.omni)의 `문자::범위준비`·`범위검색`·`범위완료`는 번호 검색과 같은 코드로 찾는다. `-내용`을 지정하면 일치한 줄마다 `줄번호 시작 끝직후`를 요약에 담는다. 위치는 0부터 세는 바이트로 LF가 있으면 포함한다. 출력 파일은 만들지 않는다. 도구와 원문 전체의 지문이 맞으면 열어 둔 파일에서 해당 구간을 읽고, 표시할 때만 끝의 LF·CRLF를 떼고 제어 문자와 글 방향 제어 부호를 이스케이프한다. 모든 파일이 성공할 때까지 표시할 내용을 메모리에 둔다.
- **표시 범위**　PowerShell은 원문을 읽기 전용으로 잡고 실행 결과에서 지정한 파일의 줄과 구조번호를 확인한다. `[-]`처럼 문장을 특정할 수 없으면 원래 오류만 보여준다. 옴니스가 정한 구간과 원본·발췌 지문을 확인한 뒤 단독 CR 등 일부 제어 문자는 화면에서 이스케이프한다. 표시할 분량은 PowerShell 메모리에 올라간다. 원문 줄을 읽지 못해도 실행의 종료 코드는 유지한다.

[컴파일러의 유니코드 표](../../src/bootstrap/lex/유니코드표.omni) 80,516바이트에서 425행을 골랐다. 기존 글자 발췌에 30,613번째부터 13글자를 지정한 결과와 같은 21바이트였다. 두 방식 모두 관리 메모리 16KiB에서 저장과 대조를 마쳤다. Windows에서 128KiB 한도로 `plan-stream`을 한 번 예열하고 세 번 잰 중앙값은 줄 274.00ms, 글자 249.53ms였다. 최고치는 각각 72,202바이트와 71,876바이트였다. 줄을 지정하면 사용자가 글자 번호를 계산할 필요가 없다. 두 방식 모두 파일 전체를 읽는다.

## 10-3-4-64-12 · 뒤섞인 입력을 시간순으로 복원하기

[경기 기록](../../examples/collections/경기입력.csv)을 [입력복원](../../입력복원.omapp)으로 정리한다. 시간 열 이름과 대기할 행 수를 정한다. 머리글을 포함해 모든 칸은 원래 순서와 값을 유지한다. CSV와 TSV를 읽고 모든 칸을 큰따옴표로 감싼 CSV를 새로 쓴다. 원래 따옴표와 줄바꿈 형식은 바뀔 수 있다.

**보관수 2의 예**　3, 2, 1 순으로 도착하면 처음 두 건을 들고 있다가 세 번째 입력까지 비교해 1을 먼저 내보낸다. 마지막에는 2와 3을 차례로 쓴다. 보관수가 1이면 두 번째에 2를 내보낸 뒤 1이 도착한다. 이때 `E_LATE`와 기록 번호를 알리고 사본을 남기지 않는다. 보관수를 늘려 원본에서 다시 시작할 수 있다. 시간 단위는 입력에서 통일해야 한다. 음수·소수·분수·지수 표기를 [정확한 수](../../src/tools/수읽기.omni)로 비교한다. 1/2, 0.5, 5e-1은 같은 시각이므로 먼저 읽은 순서와 각 표기를 유지한다. 빈 시각은 `E_TIME`으로 거절한다.

저장소 루트의 PowerShell 7에서 `$exe`는 [제작한 실행기](../../BUILD.md)다. 대기 수는 두 번째 `--arg`로 지정한다. 탭으로 나뉜 파일은 `--csv`를 `--tsv`로 바꾼다.

```powershell
$work = New-Item -ItemType Directory -Path (Join-Path build "입력복원-$([guid]::NewGuid())")
$program = Join-Path $work '입력복원.obc'
$out = Join-Path $work '시간순.csv'
& $exe build --inputs 입력복원.omapp $program
if ($LASTEXITCODE) { throw '제작 실패' }
$inputRows = @($program, '--csv', '복원시작', '복원처리', '복원완료',
               '--read-file', 'examples/collections/경기입력.csv', '--out', $out)
$order = @('--arg', '"시각"', '--arg', 2)
$review = & $exe plan-stream @inputRows @order | ConvertFrom-Json
if ($LASTEXITCODE) { throw '미리보기 실패' }
& $exe save-stream @inputRows --expect $review.ticket @order
if ($LASTEXITCODE) { throw '저장 실패' }
& $exe verify-stream @inputRows --expect $review.ticket @order
if ($LASTEXITCODE) { throw '재검사 실패' }
Get-Content -LiteralPath $out
```

**다른 프로그램에 쓰기**　[우선순위 대기열](../../src/stdlib/groups/우선순위.omni)은 `구체화 시간줄 항목=글자 src/stdlib/groups/우선순위.omni`로 연결한다. [두 종류를 함께 쓰는 예](../../tests/check_linked_sources.py)처럼 글자 대신 직접 선언한 묶음도 쓸 수 있다. `만들기`는 양수 한도를 요구한다. `넣기`는 가득 차면 `E_FULL`을 반환하고, `밀기`는 새 항목까지 포함해 가장 이른 것을 내보낸다. `맨앞`은 읽기만 한다. `꺼내기`가 반환하는 `현재`는 남은 대기열이고 `나간값`은 비어 있으면 없음이다. 이전 값은 그대로 쓸 수 있다. 뒤늦은 기록을 거절하는 규칙은 [앱](../../examples/collections/입력복원.omni)에 있다.

시각과 등록 순번으로 비교하는 이진 트리다. 왼쪽 항목 수는 오른쪽과 같거나 하나 많다. 넣을 때 오른쪽에 추가한 뒤 좌우를 바꾸고, 마지막 자리는 왼쪽에서 빼며 반대로 바꾼다. 경로 밖의 가지는 기존 값과 공유한다. 이전 상태를 계속 보관하면 해당 항목도 살아 있다.

**한도**　보관수는 행 수만 제한한다. 완료할 때 남은 행을 한 번에 합치므로 긴 행과 큰 보관수는 메모리와 계산 예산에 영향을 준다. Windows `9dae0c3`에서 512자 칸이 있는 512행 중 128행을 대기시켰다. 224KiB에서는 마지막 합치기가 실패해 원본만 남았고 240KiB에서는 저장됐다. 실시간 통신이나 처리 기한을 보장하는 기능은 아니다.

[저장과 검증](../../tests/check_stream_bytes.py)은 전체를 별도로 정렬해 계산한 CSV와 대조한다. 별도 측정에서 세 칸의 짧은 기록 4,096행을 66건씩 뒤섞고 65건을 보관했다. 실행 예산 256KiB에서 칸 목록을 보관하면 관리 최고치가 181,716바이트였고, 먼저 CSV 한 줄로 바꾸면 166,608바이트였다. 같은 방식으로 257건씩 뒤섞고 256건을 보관했을 때 칸 목록은 227번째 기록에서 중단됐고 한 줄 방식은 259,574바이트로 끝났다. 이는 해당 입력의 미리보기에서 측정한 값이다.
