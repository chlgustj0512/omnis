#Requires -Version 7.0
[CmdletBinding(DefaultParameterSetName="포장")]
param(
    [Parameter(ParameterSetName="한도")] [switch]$분리검사,
    [Parameter(ParameterSetName="포장")] [ValidateSet("문장전체","특정회차","미정")] [string]$범위="미정",
    [Parameter(ParameterSetName="포장")] [ValidateSet("전부","일부","없음")] [string]$열람,
    [Parameter(ParameterSetName="포장")] [string]$확인
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if (!$분리검사 -and $범위 -ne '문장전체') {
    if ($범위 -eq '특정회차') { Write-Output '보류  |  한 회차만 바꿀 수 없습니다. 원본을 유지합니다.' }
    else { Write-Output '보류  |  문장 전체를 고치면 실행할 때마다 4개씩 포장합니다. 미리 보려면 ./범위선택.ps1 -범위 문장전체' }
    return
}
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('범위체험-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Get-CheckedFlow([string]$Source,[string]$Image) {
    $result = & $tool build $Source $Image --review-tasks
    if ($LASTEXITCODE -ne 0) { throw '예제 빌드 실패' }
    $flow = ($result | ConvertFrom-Json).taskFlow
    if ($flow.artifactSha256 -ne (Get-FileHash -LiteralPath $Image).Hash) { throw '실행 파일 불일치' }
    return $flow
}
if ($분리검사) {
    $flow = Get-CheckedFlow (Join-Path $PSScriptRoot '분리검사.omni') (Join-Path $folder '분리검사.obc')
    if ($flow.scanComplete -or $flow.counts.wait -ne 1 -or $flow.counts.drop -ne 1) { throw '검사 예제 불일치' }
    Write-Output "큰 반복문에서 검사가 중단됐습니다.  |  검사한 상태 $($flow.scanStates)개"
    Write-Output "주함수 3-2에서 시작한 일은 기다립니다. 3-4에서 받은 작업표는 확인하지 않습니다."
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
foreach ($site in $flow.sites) {
    $s = @($events | Where-Object { $_.event -eq 'site' -and $_.id -ceq $site.start.id })
    if ($s.Count -ne 1 -or $site.target.function -cne '포장') { throw '위치 확인 실패' }
    $ids = @($events | Where-Object { $_.event -eq 'admit' -and $_.site -eq $s[0].site -and $_.pc -eq $site.start.pc } | ForEach-Object { $_.ticket })
    $seen = @($events | Where-Object { $_.event -eq 'read' -and $_.first -and $_.ticket -in $ids }).Count
    if ($ids.Count -ne 2 -or $seen -gt 2) { throw '표 발급 수가 다릅니다.' }
    $key = @('없음','일부','전부')[$seen]
    if ($table.ContainsKey($key)) { throw '문장을 구분할 수 없습니다.' }
    $table[$key] = $site
    Write-Output "$($site.start.path)  |  열람 $key  |  두 장 중 ${seen}장 읽음  |  선택하면 두 번 모두 3개에서 4개로 변경"
}
if (!$열람 -or !$확인) {
    Write-Output '미리 보기  |  예를 들어 일부를 선택하려면 ./범위선택.ps1 -범위 문장전체 -열람 일부 -확인 3-3-1'
    return
}
$row = $table[$열람]
if ($row.start.path -cne $확인) { Write-Output '보류  |  선택한 조건과 확인한 위치가 다릅니다.'; return }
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
