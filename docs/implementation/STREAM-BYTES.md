# 10-3-4-64 · 가공한 바이트를 새 파일로 저장하기

[제작 안내](../../BUILD.md) · [출력 자료형](../../src/stream/transform_contract.inc) · [저장 절차](../../src/stream/transform.inc) · [재현 시험](../../tests/check_stream_bytes.py)

옴니스에서 만든 소리·지형 자료를 Windows에서 파일로 저장한다. **옴니스 프로그램은 입력 조각을 받아 출력할 값을 정한다.** 실행하는 사람이 원본과 새 파일의 경로를 지정한다. 기존 파일을 덮어쓰지 않는다.

| 하려는 일 | 입력 | 출력 |
|---|---|---|
| [좌우 교환](../../examples/media/좌우교환.omni) | 머리말 없이 왼쪽과 오른쪽 표본이 번갈아 나오는 원시 음향 자료. 한쪽 표본당 1~4바이트를 지정한다. | 표본 안의 바이트 순서를 보존하고 좌우만 교환한다. WAV 파일이나 압축 음원을 그대로 주면 안 된다. |
| [지형 높이 내보내기](../../examples/media/높이내보내기.omni) | [기존 지형 프로그램](../../examples/media/지형.omni)에서 읽는 P5 그림 한 장 | 한 점당 2바이트씩 낮은 자리부터 저장한다. 8비트의 255는 그대로 255다. 높이값을 0~65,535 범위로 다시 환산하지 않는다. 가로와 세로, 상한 정보는 원본에서 따로 보관한다. |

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
