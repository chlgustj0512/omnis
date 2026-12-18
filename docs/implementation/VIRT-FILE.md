# 10-3-2-18 · 파일을 조각으로 건네기

**[조각 전달](../../examples/files/조각전달.omni) 한 파일을 그대로 두고 실행 장소를 바꿀 수 있다.** 일반 실행기에서는 읽을 파일을 지정한다. RISC-V 가상 기기에서는 같은 파일의 읽기 전용 사본을 기동할 때 따로 올린다. 입력을 바꿀 때 프로그램을 다시 빌드할 필요가 없다.

4,097바이트를 보내면 받는 작업에는 4,096바이트, 1바이트, 파일 끝의 순서로 봉투 세 개가 도착한다. 책 한 권을 함께 두고 읽을 쪽수만 건네는 방식이다. 기기에 **파일 전체가 들어갈 공간**은 필요하다. `--file-in`은 파일 하나, 최대 16 MiB(16,777,216바이트)다. 더 큰 입력에는 [읽기 전용 디스크](VIRT-DISK.md)를 사용할 수 있다.

## 10-3-2-18-1 · 같은 원문을 실행해 보기

[빌드](../../BUILD.md)와 [가상 기기 준비](VIRT.md)를 마친 뒤 저장소 루트의 PowerShell에서 실행한다. 새 폴더에 프로그램과 입력 사본을 남긴다. 사본에는 원본 데이터가 그대로 들어간다.

~~~powershell
$omnis = Resolve-Path build/first/omnis.exe
$qemu = Resolve-Path .tools/virt-check/xpack-qemu-riscv-9.2.4-1/bin/qemu-system-riscv64.exe
$source = Resolve-Path examples/files/조각전달.omni
$inputFile = Resolve-Path examples/files/인사.txt
$packer = Resolve-Path src/tools/virt_file.py
$dest = New-Item -ItemType Directory -Path (Join-Path build ([guid]::NewGuid().ToString()))
Push-Location $dest
try {
    & $omnis run $source --read-file $inputFile
    if ($LASTEXITCODE) { throw 'host' }
    $info = & $omnis build $source transfer.elf --rv64-virt --file-in 주함수 | ConvertFrom-Json
    if ($LASTEXITCODE) { throw 'build' }
    $info.fileIn
    python -B -X utf8 $packer $inputFile input.bin
    if ($LASTEXITCODE) { throw 'loader' }
    & $qemu -machine virt -accel tcg -m 64M -smp 1 -bios none -kernel transfer.elf -display none -monitor none -nic none -serial stdio -no-reboot -device 'loader,file=input.bin,addr=0x81000000,force-raw=on'
    if ($LASTEXITCODE) { throw 'guest' }
} finally { Pop-Location }
~~~

[인사.txt](../../examples/files/인사.txt) 6바이트를 사용하면 일반 실행기는 `성공(성공(42040))`, 기기는 `OMNIS TASK 01 OK 08 000000000000a438`을 출력한다. 마지막 값은 16진수로 쓴 42,040이다. 검사값은 바이트 하나를 읽을 때마다 앞선 값에 31을 곱하고 그 바이트를 더한 뒤 65,521로 나눈 나머지다.

<details>
<summary>10-3-2-18-2 · 읽기 권한과 이미 받은 조각</summary>

- `--file-in 주함수`는 입력이 `파일.읽기권한` 하나인 시작 작업을 지정한다. 한 번만 쓸 수 있다. 다른 시작 작업에는 [직렬 입력](VIRT-INPUT.md)이나 [출력](VIRT-OUTPUT.md)을 따로 연결할 수 있다.
- [기기 관리 코드](../../src/targets/virt/file.inc)는 파일 요청을 보낸 작업이 지정한 시작 작업에 속하는지 확인한다. [작업 구역](VIRT-SCOPES.md) 안에서 읽기표를 열고 그 구역의 일련번호로 유효 기간을 검사한다. 자식은 읽기표를 입력으로 받고 [기다린 작업에 돌려줄 수 있다](READER-DECISIONS.md). 돌려줘도 처음 연 구역의 사용 기한을 따른다. 시작 작업에서 외부로 내보내면 `E_VIRT_FILE`로 거절한다. 사용자 작업에는 파일 주소나 운영체제의 파일 핸들을 주지 않는다.
- 조각은 원본에서 시작 위치 24비트와 길이 13비트를 쓴다. 선택 칸에는 값의 유무를 구분하는 1비트를 더한다. [기존 묶음](VIRT-RECORDS.md)과 [작업표](VIRT-TICKETS.md)에 이 값을 담는다. 비교할 때는 길이와 각 바이트가 같아야 한다. 시작 위치가 달라도 내용은 같을 수 있다.
- 읽기표가 만료돼도 이미 받은 조각은 실행이 끝날 때까지 읽을 수 있다. 수신 작업이 취소됐을 때 이미 접수한 조각은 한 번만 회수된다. 원본 전체의 공간은 실행이 끝날 때까지 유지한다. [일반 실행기의 조각별 공간 회수](CHUNK-BUDGET.md)와 수명이 다르다.

| 상황 | 프로그램이 받는 값 |
|---|---|
| 구역 밖에서 열기 | `실패`와 `scope_required` |
| 유효하지 않은 읽기표 | `실패`와 `expired` |
| 소유 구역 밖에서 인계 시도 | `실패`와 `not_owner` |
| 인계받을 수 없는 구역 | `실패`와 `receiver_unavailable` |
| 인계가 있는 프로그램에서 읽기표 64칸을 모두 쓰는 중 추가 열기 | `실패`와 `capacity` |
| 음수 파일 위치 | `실패`와 `offset_range` |
| 기기에 올린 파일의 끝 또는 그 이후 | `성공(없음)` |
| 조각 바깥의 위치 | `없음` |
| 값이 0인 바이트 | `있음(0)` |

**현재 공통 규칙**　정상인 파일에서 마지막 바이트 뒤를 읽으면 파일 끝이다. 77d8c87에서는 위치 9,223,372,036,854,775,807에서 이 Windows 환경이 `read_failed`를 반환하고 기기가 파일 끝을 반환했다. [경계 수정과 다섯 경로 대조](FOUNDATION-CHECK.md) 이후에는 바이트와 조각 모두 파일 끝을 확인했다. 실제 읽기 또는 길이 확인이 실패하면 파일 오류를 유지한다. 기기의 파일 오류에는 Windows 오류 번호가 없다.

[소유 구역 이전](VIRT-HANDOFF.md)은 `파일.읽기넘기기`로 명시한다. 읽기표나 인수권 자체의 비교, 조각을 담은 선택이나 묶음 전체의 비교는 지원하지 않는다. 조각을 꺼내 직접 비교할 수 있다. 시작 작업의 결과는 [기기가 출력할 수 있는 형식](VIRT-TASKS.md)이어야 한다. 파일 크기 한도와 작업의 명령 예산은 별개다. 16 MiB 시험은 마지막 바이트의 접근을 확인했다. 같은 파일을 임의의 처리 프로그램이 끝까지 계산할 수 있다는 보장은 없다.

</details>

<details>
<summary>10-3-2-18-3 · 입력 준비와 손상 검사</summary>

[입력 준비 도구](../../src/tools/virt_file.py)는 새 파일에만 쓴다. [QEMU Generic Loader](https://www.qemu.org/docs/master/system/generic-loader.html)의 원시 파일 적재 기능으로 프로그램과 별개로 올린다. Python은 실행 전 준비에만 쓰인다. 기기의 코드와 일반 작업의 쓰기 가능한 실행 공간은 이 입력과 겹치지 않는다.

| `omfile/1` 위치 | 내용 |
|---|---|
| 0~7 | ASCII `OMFILE1`과 0 한 바이트 |
| 8~11 | 본문 바이트 수, 작은 자리부터 저장한 32비트 정수 |
| 12~15 | 본문 Adler-32(우발적인 손상을 검사하는 값), 같은 순서 |
| 16부터 | 본문과 끝 표시 한 바이트 `0xa5` |

기기는 사용자 코드에 들어가기 전에 표식, 크기 상한, 선언한 끝의 표시와 검사값을 확인한다. 입력이 없거나 검사가 실패하면 기동을 중단한다. 진단은 `OMNIS ERR FILE_INPUT`이고 종료 코드는 6이다. 직렬 출력을 데이터 전용으로 쓰면 [진단용 메모리](VIRT-OUTPUT.md)를 사용한다. 빈 파일은 정상 입력이다.

이 형식은 파일의 출처를 인증하지 않는다. 끝 표시 뒤의 바이트는 읽지 않는다. 신뢰하는 적재 도구와 옴니스가 빌드한 하나의 프로그램을 전제로 한다. 임의의 외부 기계어와 장치로부터 작업별 비밀을 보호하는 환경은 검증하지 않았다.

</details>

<details>
<summary>10-3-2-18-4 · 언제 조각으로 읽는 편이 유리했나</summary>

~~~powershell
python -B -X utf8 tests/check_virt_file.py --exe $omnis --qemu $qemu --measure
~~~

같은 위치를 같은 순서로 읽고 같은 검사값을 계산한다. 한 방법은 위치마다 `file.byte_at`을 호출하고, 다른 방법은 `file.read_chunk` 한 번으로 조각을 얻은 뒤 `file.chunk_at`으로 각 바이트를 읽는다. 두 방법 모두 작업 구역 하나를 사용한다. 다른 작업에 보내는 비용은 이 비교에 포함하지 않았다.

| 입력 | 방법 | 사용자 코드 | 기기 관리 코드 | 명령 합계 | 검사값 |
|---|---|---:|---:|---:|---:|
| 1바이트 | 한 바이트씩 | 327 | 13,896 | 14,223 | 0 |
| 1바이트 | 한 조각 | 364 | 14,090 | 14,454 | 0 |
| 96바이트 | 한 바이트씩 | 15,432 | 35,243 | 50,675 | 57,344 |
| 96바이트 | 한 조각 | 14,614 | 30,499 | 45,113 | 57,344 |

네 기계어 파일은 각각 20,480바이트다. QEMU에서 전환 간격을 1,000,000마이크로초로 두고 [기동부터 실행한 명령](VIRT-RECORDS.md)을 세 차례씩 기록한 중앙값이다. 1바이트에서는 조각 쪽이 231개 더 썼고 96바이트에서는 5,562개 덜 썼다. 조각 내부를 읽을 때도 기기 관리 코드가 범위를 검사한다. 실물 장치의 지연 시간과 처리량, 어느 길이에서 유불리가 바뀌는지는 확인하지 않았다.

</details>

<details>
<summary>10-3-2-18-5 · 회귀 검사와 다음 범위</summary>

~~~powershell
python -B -X utf8 tests/check_virt_file.py --exe $omnis --qemu $qemu
python -B -X utf8 tests/check_virt_file.py --exe $omnis --qemu $qemu --stress
~~~

- [직전 공개판](https://github.com/chlgustj0512/omnis/commit/c68711418b1b8499826d25ba154b0b0123d32a88)은 같은 예제의 `--task 주함수`를 `E_ENTRY`로 거부했고 `--file-in`은 지원하지 않았다. 이번 예제의 기계어 파일은 위 명령으로 빌드하면 28,672바이트다.
- [자동 검사](../../tests/check_virt_file.py)는 22개 프로그램을 두 번씩 빌드해 실행 파일과 공통 결과표를 대조한다. QEMU 부팅 43건 중 34건은 일반 실행과 같은 기대값으로 확인했다. 나머지는 별도 직렬 입력 2건, 입력 손상·누락 6건과 다른 작업의 읽기표 1건이다. 거부 13건은 이 중 7건과 기동 전의 빌드 및 입력 준비 거부 6건을 합한 수다.
- 한글 예제는 0, 1, 4,095, 4,096, 4,097, 8,193, 16,385바이트와 인사 파일을 같은 실행 파일로 읽었다. 검사값 외에 접수·수신 횟수도 확인했다. 0바이트와 0 한 바이트는 검사값이 같지만 봉투 수가 다르다.
- 4,096바이트가 같은 두 조각, 마지막 한 바이트가 다른 조각, 길이가 다른 조각을 비교했다. 작업 구역을 닫은 뒤에는 64비트 경계를 넘는 묶음에서 조각을 다시 꺼냈다.
- 추가 시험에서는 일정한 난수 초기값 20261216으로 24개 입력을 만들고, 직접 전달과 한 칸 보관, 작업 전환 간격 100과 1,000,000마이크로초를 조합했다. 96건 모두 검사값과 봉투 수가 일치했다.
- 로컬에서 이전판과 기존 기기 사례 32개, 작은 묶음 52개, 큰 묶음 49개의 기계어 파일과 빌드 결과표가 각각 일치했다. 두 세대로 다시 빌드한 Windows 실행기의 SHA-256(내용 지문)은 `452a607821e138e2caacac004dba1f7d4f531f38506d07692df0cf5b98a4c5fb`이다.

가상 기기에 미리 올리는 입력은 크기가 고정된다. 메모리보다 큰 입력은 [디스크에서 읽기](VIRT-DISK.md)로 다룬다. 다음 검토 대상은 실행 중 계속 생기는 자료다. 새 조각을 만들 때만 공간을 예약하고, 마지막 사용자가 놓은 뒤에 돌려주며, 취소 전후에 빠지거나 두 번 전달되는 조각이 없는지 검사해야 한다.

</details>
