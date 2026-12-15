# 10-3-2-19 · 메모리보다 큰 파일 읽기

**기기 안의 책상보다 큰 책도 필요한 쪽만 펼쳐서 읽는다.** [파일 길이](../../examples/files/파일길이.omni)는 64 MiB 메모리의 RISC-V 가상 기기에서 268,435,457바이트를 끝까지 읽었다. 마지막 한 바이트까지 합한 길이가 일반 실행기와 일치했다. 기기용 실행 파일에 원본을 넣지 않는다.

| 상황 | 입력 선택 | 어디에 두나 |
| --- | --- | --- |
| 일반 실행기 | `run … --read-file 경로` | 운영체제가 제공하는 파일 |
| 작은 고정 입력 | [`--file-in 주함수`](VIRT-FILE.md) | 시작할 때 최대 16 MiB 전체를 기기 메모리에 올림 |
| 큰 고정 입력 | `--disk-in 주함수` | 읽기 전용 디스크 한 개에서 필요할 때마다 가져옴 |

세 방식에서 [조각 전달](../../examples/files/조각전달.omni) 원문은 같다. 기기에서는 두 입력 방식 중 하나만 고른다. 디스크 연결에는 장치가 응답하는 동안의 대기와 부가 저장 공간이 든다. 작은 파일을 이미 메모리에 올려 둬도 된다면 기존 방식이 간단하다.

## 10-3-2-19-1 · 같은 프로그램을 두 곳에서 실행하기

[빌드](../../BUILD.md)와 [가상 기기 준비](VIRT.md)를 마친 뒤 저장소 루트의 PowerShell에서 실행한다. 아래 예시는 새 폴더에 기기용 프로그램과 디스크 사본을 만든다. 사본에는 원본의 내용이 그대로 남는다. 준비하는 동안 원본을 바꾸지 말고, 기기가 멈출 때까지 디스크 사본을 그대로 유지한다.

~~~powershell
$omnis = Resolve-Path build/first/omnis.exe
$qemu = Resolve-Path .tools/virt-check/xpack-qemu-riscv-9.2.4-1/bin/qemu-system-riscv64.exe
$source = Resolve-Path examples/files/조각전달.omni
$inputFile = Resolve-Path examples/files/인사.txt
$packer = Resolve-Path src/tools/virt_disk.py
$dest = New-Item -ItemType Directory -Path (Join-Path build ([guid]::NewGuid().ToString()))
Push-Location $dest
try {
    & $omnis run $source --read-file $inputFile
    if ($LASTEXITCODE) { throw 'host' }
    $info = & $omnis build $source transfer.elf --rv64-virt --disk-in 주함수 --trace-switches | ConvertFrom-Json
    if ($LASTEXITCODE) { throw 'build' }
    $info.diskIn
    python -B -X utf8 $packer $inputFile input.raw
    if ($LASTEXITCODE) { throw 'pack' }
    & $qemu -machine virt -accel tcg -m 64M -smp 1 -bios none -kernel transfer.elf -display none -monitor none -nic none -serial stdio -no-reboot -global virtio-mmio.force-legacy=false -drive 'if=none,id=omdisk,format=raw,readonly=on,file=input.raw' -device 'virtio-blk-device,drive=omdisk'
    if ($LASTEXITCODE) { throw 'guest' }
} finally { Pop-Location }
~~~

[인사.txt](../../examples/files/인사.txt) 6바이트를 보내면 일반 실행기는 `성공(성공(42040))`, 기기는 `OMNIS TASK 01 OK 08 000000000000a438`을 출력한다. 끝의 `a438`은 42,040을 16진수로 쓴 값이다. 이 값은 전달한 바이트의 순서와 내용을 확인하는 예제의 계산 결과다. 파일 길이를 보려면 위의 `조각전달.omni`를 `파일길이.omni`로 바꿔 실행한다.

<details>
<summary>10-3-2-19-2 · 작업 사이에 무엇을 건네나</summary>

- 시작 작업 하나가 `파일.읽기권한`을 받는다. 읽기표의 유효 범위, 전송할 수 있는 값, 파일 끝과 오류의 구별은 [기존 규칙](VIRT-FILE.md)을 따른다. 새 언어 문법은 없다.
- 한 조각은 최대 4,096바이트다. 기기에서는 위치 51비트와 길이 13비트로 그 조각을 가리킨다. 조각의 유무까지 담은 봉투는 65비트다. [묶음](VIRT-RECORDS.md) 안의 위치를 따라가므로 같은 원문도 대상에 따라 필요한 비트 수가 다르다.
- 디스크 전용 공간은 `0x81000000`부터 제어용 4,096바이트와 캐시(최근에 읽은 내용을 잠시 두는 공간) 262,144바이트다. 합계 260 KiB는 이 기능이 추가로 예약하는 크기다. 프로그램과 작업 공간, 가상 기기 실행기의 메모리는 별도다.
- 16개 작업 자리마다 4쪽씩 둔다. 경계에 걸친 조각 두 개를 비교할 때 각각 최대 2쪽이 필요하다. 다른 자리에 이미 확인한 쪽이 있으면 복사하고, 모두 밀려났으면 디스크에서 다시 읽는다. 길이가 같아도 내용은 바이트 단위로 확인한다.
- 디스크에는 한 번에 요청 하나만 보낸다. 읽기를 기다릴 때 다른 작업을 실행할 수 있다. 응답이 늦게 와도 요청 당시 작업 번호와 현재 작업 번호를 대조한다. 취소한 작업의 응답으로 같은 자리에 새로 들어온 작업을 깨우지 않는다. 실행할 작업이 없으면 완료를 반복 확인한다. 요청이 미완료인 채 가상 시간 30초를 넘기면 기기 오류로 중단한다.

</details>

<details>
<summary>10-3-2-19-3 · 장치 형식과 손상 처리</summary>

[입력 준비 도구](../../src/tools/virt_disk.py)는 일반 파일을 한 쪽씩 읽어 새 `omdisk/1` 사본에 쓴다. 기존 파일을 덮어쓰지 않는다. 도중에 멈춰도 처음부터 유효한 사본으로 보이지 않게 머리 부분은 끝에 기록한다.

- 첫 512바이트는 `OMDISK1` 뒤에 0 한 바이트, 원본 길이, 길이의 비트를 모두 뒤집은 값으로 시작한다. 이어서 쪽마다 512바이트의 검사 정보와 4,096바이트의 본문을 둔다. 마지막 쪽의 빈 부분은 0으로 채운다. 검사 정보는 1부터 시작하는 쪽 번호와 채운 본문의 Adler-32(손상 검사값)다. 수치는 모두 8바이트로 낮은 자리부터 쓴다. 검사 정보에는 쪽당 본문 크기의 12.5%가 든다.
- [기기 코드](../../src/targets/virt/disk.inc)는 현대식 VirtIO MMIO(메모리 주소로 제어하는 가상 장치)에서 읽기 전용 블록 장치 하나를 찾는다. 장치가 없거나 둘 이상인 경우, 쓰기 가능한 경우, 머리와 장치 용량이 맞지 않는 경우에는 `OMNIS ERR DISK_INPUT`으로 중단한다.
- 처음 읽을 때 장치 상태나 길이, 쪽 번호, 검사값이 잘못되면 `read_failed`를 돌려준다. 파일 끝은 `성공(없음)`이다. 이미 건네준 조각의 내용을 다시 가져올 수 없으면 값을 지어내지 않고 `OMNIS ERR DISK_VALUE`와 명령 위치를 출력한 뒤 중단한다. 두 기기 중단 경로의 종료 코드는 6이다.
- 디스크를 붙여 둔 동안 내용이 고정돼 있어야 한다. 이 형식은 의도적인 변조를 인증할 수 없다. 위치 표현의 상한은 2 PiB다. 그 크기의 파일을 처리해 본 것은 아니다. 실제 처리 범위는 기기와 프로그램의 명령 예산에도 좌우된다.

장치 규격은 OASIS의 [MMIO](https://raw.githubusercontent.com/oasis-tcs/virtio-spec/master/transport-mmio.tex), [요청·완료 목록](https://raw.githubusercontent.com/oasis-tcs/virtio-spec/master/split-ring.tex), [블록 장치](https://raw.githubusercontent.com/oasis-tcs/virtio-spec/master/device-types/blk/description.tex)를 참고했다. 기기 구성은 [QEMU virt](https://www.qemu.org/docs/master/system/riscv/virt.html)와 [9.2.4의 장치 배치](https://gitlab.com/qemu-project/qemu/-/raw/v9.2.4/hw/riscv/virt.c)를 기준으로 했다.

</details>

<details>
<summary>10-3-2-19-4 · 재현 명령과 확인 범위</summary>

위 예제를 실행한 PowerShell에서 이어서 실행한다. 두 번째 검사는 원본과 디스크 사본을 함께 두므로 임시 저장 공간이 544 MiB보다 더 필요하다.

~~~powershell
python -B -X utf8 tests/check_virt_disk.py --exe $omnis --qemu $qemu
python -B -X utf8 tests/check_virt_disk.py --exe $omnis --qemu $qemu --stress
~~~

- [직전 공개판](https://github.com/chlgustj0512/omnis/commit/346921e6fc4efcae29cd5fff41a716280661f85b)은 `--disk-in`을 `E_ARGUMENT`로 거부했다. 새 [기본 검사](../../tests/check_virt_disk.py)는 실행 파일 18개를 두 번씩 만들고 일반 실행 24건과 기기 부팅 41건을 확인한다. 거부 18건은 기동 전 5건, 손상된 쪽 3건, 이전 조각 다시 읽기 실패 1건, 장치와 머리 검사 9건이다. 부팅 수와 일부 겹친다.
- 같은 작업 자리를 재사용하더라도 늦은 응답이 섞이지 않도록 작업의 발급 순서를 따로 기록한다. 장치를 초당 10회로 제한해 응답 대기 중 다른 작업의 실행과 취소를 검사했다. 임시 공간을 여러 차례 다시 채운 뒤 과거 조각을 읽는 경우, 두 쪽에 걸치는 조각의 마지막 바이트만 다른 경우도 검사했다.
- [QEMU의 장치 오류 시험 도구](https://www.qemu.org/docs/master/devel/testing/blkdebug.html)로 이미 받은 조각의 첫 쪽을 다시 요청할 때만 읽기를 실패시켰다. 첫 쪽부터 17쪽을 거친 뒤 첫 쪽을 다시 요청한 기록, 종료 코드 6, 오류에 나온 명령 위치와 `file.chunk_at`의 원문 연결을 확인한다.
- 64 MiB 기기에서 기본 입력 67,108,865바이트, 추가 입력 268,435,457바이트의 본문 읽기 16,385회와 65,537회를 QEMU의 `virtio_blk_handle_read` 기록과 순서대로 대조했다. 후자는 16비트 완료 번호가 한 바퀴 돌아간 뒤까지 포함한다. 별도로 마지막 한 바이트를 요청하면 머리와 끝 쪽만 읽었다. 파일 길이 예제는 매번 읽은 조각의 길이를 더하며 본문의 검사값은 기기 코드가 확인한다.
- 추가 검사에서는 [기존 시험](../../tests/check_virt_file.py)의 같은 입력 24개, 직접 전달과 한 칸 보관, 전환 간격 100과 1,000,000마이크로초를 조합했다. 디스크와 메모리 입력 각각 96건에서 내용 검사값과 봉투 수가 일치했다.
- 이전 공개판으로 만든 기존 프로그램 32개, 작은 묶음 52개, 큰 묶음 49개, 메모리 파일 입력 22개의 실행 파일과 빌드 결과표가 각각 이번 판과 일치했다. 두 세대로 다시 빌드한 Windows 실행기 SHA-256(내용 지문)은 `bad568854dc805d5bf73137883c9928bf344f78c700d654d7030b862d7c50dfc`이다.

`--trace-switches`의 `OMNIS DISK` 뒤에는 본문 읽기 요청 수, 실패한 읽기 수, 작업을 대기시킨 횟수, 응답 대기 중 작업을 실행시킨 횟수, 검증된 쪽을 다른 칸에서 복사한 횟수가 16진수로 나온다. 첫 512바이트 읽기는 제외한다. 대기 횟수는 지연 시간이 아니다.

**같은 입력에서 중복 읽기 확인** · 로컬 개발 중 [조각 전달](../../examples/files/조각전달.omni)에 시험 함수 `inputs(16401)`을 넣고 두 전환 간격에서 각각 세 번씩 비교했다. QEMU에 `-icount shift=6,align=off,sleep=off`를 적용했다. 아래는 본문 읽기를 시작한 512바이트 단위의 위치다.

| 방식 | 시작 위치 | 본문 요청 | 예제 검사값 |
| --- | --- | ---: | ---: |
| 개발 중 각 작업이 별도 요청 | 1, 10, 1, 19, 10, 28, 19, 37, 28 | 9 | 53,014 |
| 이번 판에서 확인한 쪽 재사용 | 1, 10, 19, 28, 37 | 5 | 53,014 |

두 경우 기기용 실행 파일은 32,768바이트였다. 이 비교가 보여 주는 것은 해당 입력의 장치 요청 횟수다. 복사 비용과 실제 처리 시간은 별도로 측정해야 한다.

</details>

## 10-3-2-19-5 · 남은 범위

지금은 가상 기기 한 코어에서 고정된 파일 하나를 읽는다. 실행 중에 생기는 자료는 [목록으로 모아 처리](VIRT-LISTS.md)할 수 있다. 디렉터리, 파일 쓰기, 여러 요청의 동시 처리와 실물 장치의 지연 시간 검증은 남아 있다. 실시간 오디오나 게임을 위해서는 느린 장치와 계산을 함께 돌리면서 마감 시각을 넘긴 횟수와 가장 긴 중단을 확인해야 한다.
