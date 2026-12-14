#Requires -Version 7.0
param(
    [string]$항목,
    [switch]$미리보기
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$before = Join-Path $PSScriptRoot '두주문.ons'
$current = Join-Path $PSScriptRoot '바꾼주문.ons'
$basis = @(
    $before, '44b8ac4b8dc953e646195c021c17ed24675b3f8a95f2361f39b19ca05f93c0d5',
    $current, 'ccb75a34603535ac4b08555bc79a99990d8e9e1b64e2ced4d699bb780f1f8d7a'
)
$panel = & $tool diff-args @basis | ConvertFrom-Json
if ($LASTEXITCODE -or $panel.key -cne '6e51df984cb21df5ee4c609ee00ac385df9a7fff9e420479a2c60b1505354479') {
    throw '예제 두 파일의 판본이나 변경 목록이 다릅니다.'
}
function Show-OrderValue([object[]]$Literal) {
    if ($Literal[0] -eq 'boolean') { if ($Literal[1]) { return '포장함' } else { return '포장 안 함' } }
    return [string]$Literal[1]
}
Write-Output '두 주문 중 오른쪽 한 건만 바뀌었습니다. 왼쪽 주문은 그대로입니다.'
Write-Output '되돌리면 이 자리가 실행될 때마다 이전 값을 씁니다.'
foreach ($row in $panel.menu.changes) {
    Write-Output ("{0}번  {1}   {2} → {3}" -f $row.number, $row.input.name, (Show-OrderValue $row.input.value), (Show-OrderValue $row.restore))
}
if (-not $PSBoundParameters.ContainsKey('항목')) {
    if ($미리보기) { Write-Output '목록만 확인했습니다.'; exit 0 }
    $항목 = Read-Host '되돌릴 번호를 공백으로 구분해 입력하세요. 예를 들어 1 2 또는 빈칸으로 취소'
}
if ([string]::IsNullOrWhiteSpace($항목)) { Write-Output '취소했습니다.'; exit 0 }
$numbers = @($항목.Trim() -split '\s+')
if (@($numbers | Where-Object { $_ -cnotmatch '^[123]$' }).Count -or
    @($numbers | Sort-Object -Unique).Count -ne $numbers.Count) {
    throw '목록에 있는 번호를 한 번씩만 적으세요. 두 번호 사이에는 공백이 필요합니다.'
}
$numbers = @($numbers | Sort-Object)
$plan = & $tool plan-undo @basis $panel.key @numbers | ConvertFrom-Json
if ($LASTEXITCODE -or $plan.plan.key -cne $panel.key -or
    ($plan.plan.selected -join ' ') -cne ($numbers -join ' ')) { throw '선택과 검토 결과가 다릅니다.' }
Write-Output '오른쪽 주문의 최종 내용'
foreach ($row in $panel.menu.changes) {
    $restore = $numbers -contains [string]$row.number
    $v = if ($restore) { Show-OrderValue $row.restore } else { Show-OrderValue $row.input.value }
    $action = if ($restore) { '복구' } else { '유지' }
    Write-Output ("{0}   {1}   [{2}]" -f $row.input.name, $v, $action)
}
if ($미리보기) { Write-Output '미리 보기만 했습니다.'; exit 0 }
if ((Read-Host '새 파일에 저장하고 계산할까요? 1은 저장, 그 밖의 답은 취소') -cne '1') {
    Write-Output '취소했습니다.'; exit 0
}
$folder = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot ('복구-' + [guid]::NewGuid().ToString('N')))
$candidate = Join-Path $folder.FullName '복구주문.ons'
$program = Join-Path $folder.FullName '복구주문.obc'
$tokens = @($panel.key, $candidate, $plan.ticket) + $numbers
$revision = & $tool undo-args @basis @tokens
if ($LASTEXITCODE -or $revision -cne $plan.plan.revision) { throw '검토한 파일을 만들 수 없습니다.' }
$checked = & $tool verify-undo @basis @tokens | ConvertFrom-Json
if ($LASTEXITCODE -or !$checked.verified -or $checked.revision -cne $revision -or $checked.count -ne $numbers.Count) {
    throw '저장한 파일 전체가 검토 결과와 다릅니다.'
}
& $tool build $candidate $program | Out-Null
if ($LASTEXITCODE) { throw '빌드할 수 없습니다.' }
& $tool run $program
if ($LASTEXITCODE) { throw '옴니스 계산이 실패했습니다.' }
Write-Output "새 폴더   $($folder.Name)"
