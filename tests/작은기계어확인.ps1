#Requires -Version 7.0
param(
    [ValidateSet('주함수','큰수','소수합','큰중간값','나눔오류','큰분수')]
    [string]$시작='주함수'
)
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
if (-not (Test-Path -LiteralPath $tool)) { $tool = Join-Path $PSScriptRoot '../build/standalone/omnis-build.exe' }
$source = Join-Path $PSScriptRoot '정확한수.omni'
$work = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('결과-' + [guid]::NewGuid().ToString("N")))
$bytecode = Join-Path $work.FullName '일반.obc'
$machine = Join-Path $work.FullName '정확.elf'
& $tool build $source $bytecode | Out-Null
if ($LASTEXITCODE) { throw '일반 실행 파일을 만들지 못했습니다.' }
& $tool build $source $machine --rv64 $시작 --exact-small | Out-Null
if ($LASTEXITCODE) { throw '정확한 수 기계어 파일을 만들지 못했습니다.' }
$full = & $tool map-rv64 $source $시작 --exact | ConvertFrom-Json
if ($LASTEXITCODE -or $full.numeric -ne 'exact') { throw '기존 크기를 확인하지 못했습니다.' }
$map = & $tool map-rv64 $source $시작 --exact-small | ConvertFrom-Json
if ($LASTEXITCODE -or $full.bytes -ne ($map.bytes + $map.omittedBytes) -or $map.numeric -ne 'exact') { throw '명령 주소표가 일치하지 않습니다.' }
Write-Output "기계어 크기  |  전체 $($full.bytes)바이트  |  필요한 부분 $($map.bytes)바이트  |  줄어든 크기 $($map.omittedBytes)바이트"
$normal = & $tool run $bytecode $시작 2>&1
$normalExit = $LASTEXITCODE
$exact = & $tool verify-rv64 $machine $source $시작 --exact-small --stats 2>&1
$exactExit = $LASTEXITCODE
if ($시작 -eq '나눔오류') {
    if ($normalExit -ne 2 -or $exactExit -ne 2 -or "$normal" -notmatch '\[1-4\] E_ZERO_DIVIDE' -or
        "$exact" -notmatch '\[1-4\] E_ZERO_DIVIDE.*?(0x[0-9a-f]+)') {
        throw "예상한 오류와 다릅니다. $normal $exact"
    }
    Write-Output "나눔오류  |  두 실행기 모두 0으로 나누기를 거절  |  문장 1-4  |  E_ZERO_DIVIDE"
    Write-Output "나눈 곳은 조각 함수의 반환 문장입니다. 기계어 주소 $($Matches[1])"
    exit 0
}
if ($normalExit -or $exactExit) { throw "계산 중단. $normal $exact" }
$stats = $exact | ConvertFrom-Json
if ("$normal" -cne $stats.value) { throw "두 결과가 다릅니다. $normal $exact" }
Write-Output "$시작  |  일반 실행 $normal  |  기계어 $($stats.value)"
Write-Output "계산 보조 코드 $($map.arithmeticBytes)바이트  |  실행 명령 $($stats.instructions)개  |  최대 호출 공간 $($stats.stack_peak)바이트"
