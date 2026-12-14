#Requires -Version 7.0
param([ValidateSet('1','2')][string]$호출, [string]$확인)
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '두호출.ons'
if (-not (Test-Path -LiteralPath $tool)) {
    $tool = Join-Path $PSScriptRoot '../../build/standalone/omnis-build.exe'
    $base = Join-Path $PSScriptRoot '../../output/build-rem-0.23/두호출.ons'
}
# This demo accepts only the packaged example. A location alone is never a general edit address.
$stamp = 'f5a9c9ddfbfd33a11fec8599592e9a04d56164dd9dfa589ebe279a66bf44232f'
if ((Get-FileHash -LiteralPath $base).Hash -ne $stamp) { throw '예제 원본이 달라졌습니다.' }
$doc = Get-Content -Raw -LiteralPath $base | ConvertFrom-Json -AsHashtable
$statement = '433fd4c3-748a-412d-8134-c5083f335791'
$target = 'b2f36638-a559-47a5-ae32-7a2b4940eb96'
$inputId = 'edd9a503-37e4-4a6a-98d6-639cd7be53b0'
Write-Output '2-2  |  ① wrap(b:3,a:3)     ② wrap(a:3,b:3)'
if (-not $호출) { Write-Output '보류  |  한 문장에 호출이 둘입니다. -호출 1 또는 -호출 2로 고르세요.'; exit 0 }
$pc = @(9,17)[[int]$호출 - 1]
$expected = @('d986d6cc7a009ddedbccae488c866c90a550ba3e79182bca92393d3b59d6344a',
              'a7b64f2198f71603f75c2b53486474ab4a1b10bebf4e2fdd988f5a24ca6ce9a2')[[int]$호출 - 1]
$token = "$호출/a/3/7"
Write-Output "미리 보기  |  호출 $호출  |  명령 $pc  |  a만 3에서 7로 변경  |  이 호출의 모든 실행"
if ($확인 -cne $token) { Write-Output "보류  |  이 변경을 확인한 경우에만 -확인 $token 추가"; exit 0 }
$folder = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ("후보-" + [guid]::NewGuid().ToString("N")))
$dest = Join-Path $folder.FullName '두호출.ons'
$image = Join-Path $folder.FullName '검사.obc'
& $tool replace-task-int $base $doc.revision $dest $statement $pc $target $inputId 3 7 | Out-Null
if ($LASTEXITCODE -or (Get-FileHash -LiteralPath $dest).Hash -ne $expected) { throw '선택한 호출의 예상 변경과 다릅니다.' }
$check = & $tool build $dest $image --review-tasks | ConvertFrom-Json
if ($LASTEXITCODE -or -not $check.taskFlow.scanComplete -or $check.taskFlow.sites.Count -ne 2 -or
    $check.taskFlow.sites[[int]$호출 - 1].start.pc -ne $pc -or (Get-FileHash -LiteralPath $base).Hash -ne $stamp) {
    throw '원본 또는 후보 검사 실패'
}
Write-Output "검사 통과  |  원본 유지  |  새 후보 $dest"
