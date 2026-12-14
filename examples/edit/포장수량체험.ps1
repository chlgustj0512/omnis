#Requires -Version 7.0
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('포장체험-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Get-PackReview([string]$Source,[string]$Name) {
    $dst = Join-Path $folder "$Name.obc"
    $text = & $tool build $Source $dst --review-tasks
    if ($LASTEXITCODE -ne 0) { throw "$Name 빌드 실패" }
    $flow = ($text | ConvertFrom-Json).taskFlow
    if (!$flow.scanComplete -or $flow.artifactSha256 -ne (Get-FileHash -LiteralPath $dst).Hash) {
        throw "$Name 검사 결과 불일치"
    }
    return $flow
}
function Get-PackValue([string]$Name) {
    $value = & $tool run (Join-Path $folder "$Name.obc")
    if ($LASTEXITCODE -ne 0) { throw "$Name 실행 실패" }
    return ($value -join '').Trim()
}
$stopped = Get-PackReview (Join-Path $PSScriptRoot '접수중단.omni') '접수중단'
$empty = Get-PackReview (Join-Path $PSScriptRoot '빈반복.omni') '빈반복'
if ($stopped.counts.refused -ne 1 -or $stopped.count -ne 1 -or $empty.count -ne 0) { throw '접수 위치가 일치하지 않습니다.' }
Write-Output "시작 거절 뒤에 남는 누락 후보 $($stopped.counts.drop)곳  |  0회 반복에서 시작하는 위치 $($empty.count)곳"
$p = Join-Path $PSScriptRoot 'send3.ons'
$base = Get-Content -Raw -LiteralPath $p | ConvertFrom-Json
$stamp = (Get-FileHash -LiteralPath $p).Hash
$flow = Get-PackReview $p '변경전'
$kind = @{ 'wait'='두 번 모두 기다림'; 'mixed'='한 번만 기다림'; 'drop'='두 번 모두 지나침' }
if ($flow.count -ne 3 -or $flow.counts.mixed -ne 1) { throw '세 문장을 구분할 수 없습니다.' }
foreach ($s in $flow.sites) {
    Write-Output "포장 요청 $($s.start.path)  $($kind[$s.status])"
}
$row = $flow.sites | Where-Object status -eq 'mixed'
$inputNode = @($base.nodes | Where-Object { $_.kind -eq 'input' -and $_.attributes.name -eq '수량' })
if ($inputNode.Count -ne 1 -or $row.target.function -cne '포장') { throw '수량 입력 확인 실패' }
$dst = Join-Path $folder '수량변경.ons'
$null = & $tool replace-task-int $p $base.revision $dst $row.start.id $row.start.pc $row.target.id $inputNode[0].id 3 4
if ($LASTEXITCODE -ne 0 -or $stamp -ne (Get-FileHash -LiteralPath $p).Hash) { throw '수정 검증 실패' }
$after = Get-PackReview $dst '변경후'
$beforeValue = Get-PackValue '변경전'
$afterValue = Get-PackValue '변경후'
if ($beforeValue -ne '성공(9)' -or $afterValue -ne '성공(10)' -or $after.count -ne 3) { throw '수량 집계 실패' }
Write-Output "한 번만 기다린 문장의 수량을 두 회차 모두 3에서 4로 변경했습니다."
Write-Output "확인한 수량 합계  $beforeValue → $afterValue"
Write-Output "원본은 유지하고 새 후보를 만들었습니다.  $folder"
