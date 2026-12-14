#Requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet("문장전체","특정회차","미정")] [string]$범위="미정",
    [ValidateRange(0,2)] [int]$선택=0,
    [string]$위치,
    [string]$확인,
    [ValidatePattern('\A[01]{9}\z')] [string]$아홉입력,
    [switch]$조건
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$직접 = $PSBoundParameters.ContainsKey('위치')
if (($직접 -and (!$위치 -or $PSBoundParameters.ContainsKey('선택'))) -or
    ($아홉입력 -and $조건) -or (($아홉입력 -or $조건) -and ($직접 -or $선택 -or $확인))) {
    Write-Output '보류  |  위치, 번호, 실행 예제 중 한 가지만 지정하세요.'
    return
}
if (!$조건 -and !$아홉입력 -and $범위 -ne '문장전체') {
    Write-Output '보류  |  한 회차만 수정할 수 없습니다. 전체 실행에 적용할 때만 -범위 문장전체 를 지정하세요.'
    return
}
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('문장확인-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Get-CheckedFlow([string]$Source,[string]$Image) {
    $result = & $tool build $Source $Image --review-tasks
    if ($LASTEXITCODE -ne 0) { throw '예제 빌드 실패' }
    $flow = ($result | ConvertFrom-Json).taskFlow
    if ($flow.artifactSha256 -ne (Get-FileHash -LiteralPath $Image).Hash) { throw '실행 파일 불일치' }
    return $flow
}
if ($아홉입력) {
    $b = Join-Path $folder '아홉입력.obc'
    $flow = Get-CheckedFlow (Join-Path $PSScriptRoot '아홉입력.omni') $b
    if (!$flow.scanComplete -or $flow.count -ne 1 -or $flow.sites[0].status -ne 'mixed') { throw '흐름 검사 실패' }
    $values = foreach ($bit in $아홉입력.ToCharArray()) {
        '--arg'
        if ($bit -eq '1') { '참' } else { '거짓' }
    }
    $v = & $tool run $b 주함수 @values
    $want = if ($아홉입력[0] -eq $아홉입력[8]) { '성공(3)' } else { '성공(0)' }
    if ($LASTEXITCODE -ne 0 -or $v -ne $want) { throw '아홉 입력 결과 불일치' }
    Write-Output "첫째와 아홉째를 비교합니다. 입력 $아홉입력  |  검사 상태 $($flow.scanStates)개  |  $v"
    return
}
if ($조건) {
    $source = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '같은입력.omni')
    foreach ($op in '그리고','또는') {
        $p = Join-Path $folder ($op + '.omni')
        Set-Content -LiteralPath $p -NoNewline -Encoding utf8NoBOM -Value ($source.Replace('확인 그리고','확인 ' + $op))
        $b = Join-Path $folder ($op + '.obc')
        $flow = Get-CheckedFlow $p $b
        if (!$flow.scanComplete -or $flow.count -ne 1) { throw '조건 검사 미완료' }
        $action = if ($flow.counts.wait -eq 1) { '기다림' } elseif ($flow.counts.drop -eq 1) { '기다리지 않음' } else { throw '보류' }
        foreach ($bit in '거짓','참') {
            $v = & $tool run $b 주함수 --arg $bit
            if ($LASTEXITCODE -ne 0) { throw '실행 실패' }
            Write-Output "확인 $op (아님 확인)  |  입력 $bit  |  $action  |  실행 결과 $v"
        }
    }
    return
}
$p = Join-Path $PSScriptRoot 'two.ons'
$stamp = (Get-FileHash -LiteralPath $p).Hash
if ($stamp -ne '5cd4f8fd3fd02df614bd9da4ff8b85ddca082ada0e4665cc3a4ef285d433b186') { throw '체험용 원본이 바뀌었습니다.' }
$base = Get-Content -Raw -LiteralPath $p | ConvertFrom-Json
$image = Join-Path $folder '변경전.obc'
$flow = Get-CheckedFlow $p $image
if (!$flow.scanComplete -or $flow.count -ne 3) { throw '포장 검사 미완료' }
$events = & $tool audit-tasks $image --events --responsibility
if ($LASTEXITCODE -ne 0) { throw '기록 확인 실패' }
$events = @($events | ForEach-Object { $_ | ConvertFrom-Json })
if ($events[0].artifactSha256 -ne $flow.artifactSha256 -or $events[-1].denied -ne 0 -or $events[-1].value -ne '성공(12)') { throw '실행 결과 불일치' }
$table = @{}
$index = 0
if (!$직접) {
    Write-Output '포장 수량 3개 → 4개  |  문장 전체에 적용합니다. 이 기록에서는 결과를 일부만 읽은 두 문장입니다.'
    Write-Output '번호   문장       읽음 / 발급    구분     확인값'
}
foreach ($site in $flow.sites) {
    $s = @($events | Where-Object { $_.event -eq 'site' -and $_.id -ceq $site.start.id })
    if ($s.Count -ne 1 -or $site.target.function -cne '포장') { throw '위치 확인 실패' }
    $ids = @($events | Where-Object { $_.event -eq 'admit' -and $_.site -eq $s[0].site -and $_.pc -eq $site.start.pc } | ForEach-Object { $_.ticket })
    $seen = @($events | Where-Object { $_.event -eq 'read' -and $_.first -and $_.ticket -in $ids }).Count
    if ($ids.Count -ne 2 -or $seen -gt 2 -or @($ids | Sort-Object -Unique).Count -ne 2) { throw '표 발급 수가 다릅니다.' }
    $key = @('없음','일부','전부')[$seen]
    if ($key -ne '일부') { continue }
    $index += 1
    $confirm = "$($site.start.path)/$seen/$($ids.Count)"
    $table[$index] = @{Site=$site; Confirm=$confirm}
    if (!$직접) { Write-Output "  $index    $($site.start.path)       $seen / $($ids.Count)       $key     $confirm" }
}
if ($index -ne 2 -or $table[1].Confirm -ceq $table[2].Confirm) { throw '두 문장을 구분할 수 없습니다.' }
if ($직접) {
    # The pinned SHA-256 above fixes the complete fixture, including its revision and node IDs.
    $hits = @($table.Keys | Where-Object { $위치.Equals($table[$_].Site.start.path, [StringComparison]::Ordinal) })
    if ($hits.Count -ne 1) { Write-Output '보류  |  이 판본에서 해당 위치를 확인할 수 없습니다.'; return }
    $선택 = $hits[0]
    $focus = $table[$선택]
    Write-Output "문장 $위치 전체  |  포장 수량 3개 → 4개  |  발급 2장 중 1장 읽음  |  확인값 $($focus.Confirm)"
    Write-Output "문장 ID $($focus.Site.start.id)  |  명령 $($focus.Site.start.pc)"
    if (!$확인) { Write-Output '미리 보기  |  수정하려면 위 확인값을 -확인 뒤에 지정하세요.'; return }
}
if (!$선택 -and !$확인) {
    Write-Output "미리 보기  |  첫 문장 선택 예시    ./문장확인.ps1 -범위 문장전체 -선택 1 -확인 $($table[1].Confirm)"
    return
}
if (!$선택 -or !$확인 -or !$확인.Equals($table[$선택].Confirm, [StringComparison]::Ordinal)) {
    Write-Output '보류  |  번호와 확인값이 다릅니다. 원본을 유지합니다.'
    return
}
$row = $table[$선택].Site
$paramNode = @($base.nodes | Where-Object { $_.kind -eq 'input' -and $_.attributes.name -eq '수량' })
if ($paramNode.Count -ne 1 -or $stamp -ne (Get-FileHash -LiteralPath $p).Hash) { throw '확인한 원본과 다릅니다.' }
$dst = Join-Path $folder 'two.ons'
$null = & $tool replace-task-int $p $base.revision $dst $row.start.id $row.start.pc $row.target.id $paramNode[0].id 3 4
if ($LASTEXITCODE -ne 0 -or $stamp -ne (Get-FileHash -LiteralPath $p).Hash) { throw '변경 검증 실패' }
$after = Join-Path $folder '변경후.obc'
$check = Get-CheckedFlow $dst $after
if (!$check.scanComplete -or $check.count -ne 3) { throw '후보 검사 미완료' }
$v = & $tool run $after
if ($LASTEXITCODE -ne 0 -or $v -ne '성공(13)') { throw '후보 합계 불일치' }
Write-Output "수정 문장 $($row.start.path)  |  결과를 확인한 수량 합계  성공(12) → $v"
Write-Output "후보 SHA-256  $((Get-FileHash -LiteralPath $dst).Hash)"
Write-Output "원본은 유지했습니다. 새 후보  $dst"
