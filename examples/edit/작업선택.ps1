#Requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet("문장전체","특정회차","미정")] [string]$범위="미정",
    [ValidateRange(0,3)] [int]$선택=0,
    [string]$확인,
    [switch]$계산
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if (!$계산 -and $범위 -ne '문장전체') {
    Write-Output '보류  |  한 회차만 수정할 수 없습니다. 전체 실행에 적용할 때만 -범위 문장전체 를 지정하세요.'
    return
}
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('작업선택-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Get-CheckedFlow([string]$Source,[string]$Image) {
    $result = & $tool build $Source $Image --review-tasks
    if ($LASTEXITCODE -ne 0) { throw '예제 빌드 실패' }
    $flow = ($result | ConvertFrom-Json).taskFlow
    if ($flow.artifactSha256 -ne (Get-FileHash -LiteralPath $Image).Hash) { throw '실행 파일 불일치' }
    return $flow
}
if ($계산) {
    $source = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '누적확인.omni')
    foreach ($op in '=','<') {
        $title = if ($op -eq '=') { '같을때' } else { '작을때' }
        $p = Join-Path $folder ($title + '.omni')
        Set-Content -LiteralPath $p -NoNewline -Encoding utf8NoBOM -Value ($source.Replace('합 = 16384',"합 $op 16384"))
        $b = Join-Path $folder ($title + '.obc')
        $flow = Get-CheckedFlow $p $b
        $v = & $tool run $b
        if ($LASTEXITCODE -ne 0 -or !$flow.scanComplete -or $flow.integerRounds -ne 16384) { throw '계산 검사 실패' }
        $action = if ($flow.counts.wait -eq 1) { '기다림' } elseif ($flow.counts.drop -eq 1) { '기다리지 않음' } else { throw '보류' }
        Write-Output "합 $op 16384  |  $action  |  실행 결과 $v"
    }
    return
}
$p = Join-Path $PSScriptRoot 'send3.ons'
$stamp = (Get-FileHash -LiteralPath $p).Hash
if ($stamp -ne '77de187f2570191060ebf52eb178d0480da32b8533902d7f0b03aa4031edb279') { throw '체험용 원본이 바뀌었습니다.' }
$base = Get-Content -Raw -LiteralPath $p | ConvertFrom-Json
$image = Join-Path $folder '변경전.obc'
$flow = Get-CheckedFlow $p $image
if (!$flow.scanComplete -or $flow.count -ne 3) { throw '포장 검사 미완료' }
$events = & $tool audit-tasks $image --events --responsibility
if ($LASTEXITCODE -ne 0) { throw '기록 확인 실패' }
$events = @($events | ForEach-Object { $_ | ConvertFrom-Json })
if ($events[0].artifactSha256 -ne $flow.artifactSha256 -or $events[-1].denied -ne 0 -or $events[-1].value -ne '성공(9)') { throw '실행 결과 불일치' }
$table = @{}
$index = 0
Write-Output '포장 수량 3개 → 4개  |  문장 전체에 적용합니다. 이 기록에서는 각 문장이 두 번 실행됐습니다.'
Write-Output '번호   문장       읽음 / 발급    구분     확인값'
foreach ($site in $flow.sites) {
    $s = @($events | Where-Object { $_.event -eq 'site' -and $_.id -ceq $site.start.id })
    if ($s.Count -ne 1 -or $site.target.function -cne '포장') { throw '위치 확인 실패' }
    $ids = @($events | Where-Object { $_.event -eq 'admit' -and $_.site -eq $s[0].site -and $_.pc -eq $site.start.pc } | ForEach-Object { $_.ticket })
    $seen = @($events | Where-Object { $_.event -eq 'read' -and $_.first -and $_.ticket -in $ids }).Count
    if ($ids.Count -ne 2 -or $seen -gt 2 -or @($ids | Sort-Object -Unique).Count -ne 2) { throw '표 발급 수가 다릅니다.' }
    $key = @('없음','일부','전부')[$seen]
    if ($table.ContainsKey($key)) { throw '문장을 구분할 수 없습니다.' }
    $index += 1
    $confirm = "$($site.start.path)/$seen/$($ids.Count)"
    $table[$key] = @{Site=$site; Index=$index; Confirm=$confirm}
    Write-Output "  $index    $($site.start.path)       $seen / $($ids.Count)       $key     $confirm"
}
if (!$선택 -or !$확인) {
    Write-Output '미리 보기  |  예시    ./작업선택.ps1 -범위 문장전체 -선택 1 -확인 3-3-1/1/2'
    return
}
$matched = @($table.Keys | Where-Object { $table[$_].Index -eq $선택 -and $table[$_].Confirm -ceq $확인 })
if ($matched.Count -ne 1) { Write-Output '보류  |  번호와 확인값이 다릅니다. 원본을 유지합니다.'; return }
$열람 = $matched[0]
$row = $table[$열람].Site
$paramNode = @($base.nodes | Where-Object { $_.kind -eq 'input' -and $_.attributes.name -eq '수량' })
if ($paramNode.Count -ne 1 -or $stamp -ne (Get-FileHash -LiteralPath $p).Hash) { throw '확인한 원본과 다릅니다.' }
$dst = Join-Path $folder 'send3.ons'
$null = & $tool replace-task-int $p $base.revision $dst $row.start.id $row.start.pc $row.target.id $paramNode[0].id 3 4
if ($LASTEXITCODE -ne 0 -or $stamp -ne (Get-FileHash -LiteralPath $p).Hash) { throw '변경 검증 실패' }
$after = Join-Path $folder '변경후.obc'
$check = Get-CheckedFlow $dst $after
if (!$check.scanComplete -or $check.count -ne 3) { throw '후보 검사 미완료' }
$v = & $tool run $after
$want = @{'일부'='성공(10)';'전부'='성공(11)';'없음'='성공(9)'}
if ($LASTEXITCODE -ne 0 -or $v -ne $want[$열람]) { throw '후보 합계 불일치' }
Write-Output "결과를 확인한 수량 합계  성공(9) → $v"
Write-Output "원본은 유지했습니다. 새 후보  $dst"
