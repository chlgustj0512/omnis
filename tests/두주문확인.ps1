#Requires -Version 7.0
param(
    [ValidateSet('오른쪽','왼쪽')][string]$방향='오른쪽',
    [ValidateSet('차','커피','주스')][string]$상품='차',
    [ValidateRange(3,20)][int]$수량=3,
    [switch]$미리보기
)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '두주문.ons'
$statement = 'b6e9ceb1-94ac-4d01-9153-3d6d6c5f195f'
$revision = '44b8ac4b8dc953e646195c021c17ed24675b3f8a95f2361f39b19ca05f93c0d5'
$changes = @(
    $statement,$방향,'1','상품','글자','우유',$상품,
    $statement,$방향,'1','수량','정수','2',"$수량",
    $statement,$방향,'1','포장','판정','거짓','참'
)
$review = & $tool plan-args $base $revision @changes | ConvertFrom-Json
if ($LASTEXITCODE -or $review.plan.revision -cne $revision -or $review.plan.changes.Count -ne 3) {
    throw '검토표를 만들 수 없습니다. 원본과 도구를 확인해 주세요.'
}
$position = if ($방향 -eq '오른쪽') { 2 } else { 1 }
foreach ($item in $review.plan.changes) {
    if ($item.left -ne $position -or $item.statement.id -cne $statement -or $item.target.name -cne '주문') {
        throw '선택 위치가 요청과 다릅니다.'
    }
}
Write-Output "두 주문 모두 우유 2개, 포장 없음, 각 4,000원입니다."
Write-Output "$방향 첫 번째 주문만 바꿉니다. 이 문장이 실행될 때마다 적용됩니다."
foreach ($item in $review.plan.changes) {
    $oldValue = $item.input.value[1]
    $newValue = $item.after[1]
    if ($item.input.kind -eq 'boolean') {
        $oldValue = if ($oldValue) { '예' } else { '아니요' }
        $newValue = if ($newValue) { '예' } else { '아니요' }
    }
    Write-Output "  $($item.input.name)   $oldValue → $newValue"
}
Write-Output "예상 금액   $($수량*2000+500)원  (한 개 2,000원, 포장 500원)"
if ($미리보기) { Write-Output '미리 보기만 했습니다. 파일을 만들지 않았습니다.'; exit 0 }
$answer = Read-Host '원본을 보존하고 새 파일을 만들려면 1을 입력하세요. 나머지 입력은 취소합니다'
if ($answer -cne '1') { Write-Output '취소했습니다.'; exit 0 }
$folder = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('결과-' + [guid]::NewGuid().ToString('N')))
$file = Join-Path $folder.FullName '바꾼주문.ons'
$program = Join-Path $folder.FullName '바꾼주문.obc'
$next = & $tool edit-args $base $revision $file $review.ticket @changes
if ($LASTEXITCODE) { throw '새 주문 파일을 만들지 못했습니다.' }
$verified = & $tool verify-args $base $revision $file $review.ticket @changes | ConvertFrom-Json
if ($LASTEXITCODE -or !$verified.verified -or $verified.count -ne 3 -or $verified.revision -cne $next) {
    throw '검토한 변경과 다릅니다. 실행을 멈춥니다.'
}
& $tool build $file $program | Out-Null
if ($LASTEXITCODE) { throw '실행 파일을 만들지 못했습니다.' }
Write-Output '변경 세 곳과 전체 후보를 대조했습니다. 옴니스 실행 결과입니다.'
& $tool run $program
if ($LASTEXITCODE) { throw '계산 중 오류가 발생했습니다.' }
Write-Output "저장 위치   $($folder.Name)"
