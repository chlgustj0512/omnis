#Requires -Version 7.0
param([ValidateSet("주함수","음수","최솟값","잘못된계산")][string]$시작="주함수")
$ErrorActionPreference = "Stop"
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
if (-not (Test-Path -LiteralPath $tool)) { $tool = Join-Path $PSScriptRoot '../../build/standalone/omnis-build.exe' }
$source = Join-Path $PSScriptRoot '나머지.omni'
$folder = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ("계산-" + [guid]::NewGuid().ToString("N")))
$elf = Join-Path $folder.FullName '계산.elf'
$obc = Join-Path $folder.FullName '계산.obc'
& $tool build $source $elf --rv64 $시작 | Out-Null
if ($LASTEXITCODE) { throw '기계어를 만들지 못했습니다.' }
& $tool build $source $obc | Out-Null
if ($LASTEXITCODE) { throw '일반 실행 파일을 만들지 못했습니다.' }
$table = & $tool map-rv64 $source $시작 | ConvertFrom-Json
if ($LASTEXITCODE -or $table.profile -ne 'OM-RV1') { throw '주소표를 읽지 못했습니다.' }
$vm = & $tool run $obc $시작 2>&1
$vmStatus = $LASTEXITCODE
$rv = & $tool verify-rv64 $elf $source $시작 --stats 2>&1
$rvStatus = $LASTEXITCODE
if ($시작 -eq '잘못된계산') {
    if ($vmStatus -ne 2 -or $rvStatus -ne 2 -or "$vm" -notmatch 'E_ZERO_DIVIDE' -or "$rv" -notmatch '\[5-2\] E_ZERO_DIVIDE.*0x[0-9a-f]+') {
        throw '두 실행기의 오류를 확인할 수 없습니다.'
    }
    Write-Output '두 실행기 모두 5-2에서 0으로 나누기를 거절했습니다.'
    Write-Output "$rv"
    exit 0
}
if ($vmStatus -or $rvStatus) { throw "계산 실패 $vm $rv" }
$stats = $rv | ConvertFrom-Json
if ("$vm" -cne $stats.value) { throw '두 결과가 다릅니다.' }
Write-Output "$시작  |  일반 실행 $vm  |  기계어 $($stats.value)"
Write-Output "기계어 $($table.bytes)바이트  |  실행한 명령 $($stats.instructions)개  |  최대 호출 공간 $($stats.stack_peak)바이트"
