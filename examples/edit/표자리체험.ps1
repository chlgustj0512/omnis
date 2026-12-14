#Requires -Version 7.0
param([ValidateRange(0,129)][int]$횟수=128)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$work = Join-Path $PSScriptRoot ('표자리-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $work
function Get-CheckedExample([string]$Program,[string]$Name) {
    $src = Join-Path $work "$Name.omni"
    $dst = Join-Path $work "$Name.obc"
    [IO.File]::WriteAllText($src,$Program,[Text.UTF8Encoding]::new($false,$true))
    $report = & $tool build $src $dst --review-tasks
    if ($LASTEXITCODE -ne 0) { throw '실행 파일을 만들 수 없습니다.' }
    $flow = ($report | ConvertFrom-Json).taskFlow
    if ($flow.artifactSha256 -ne (Get-FileHash -LiteralPath $dst).Hash) { throw '실행 파일 불일치' }
    $logs = & $tool audit-tasks $dst --events --responsibility
    if ($LASTEXITCODE -ne 0) { throw '실행 기록 확인 실패' }
    $rows = @($logs | ForEach-Object { $_ | ConvertFrom-Json })
    if ($rows[0].artifactSha256 -ne $flow.artifactSha256 -or $rows[-1].denied -ne 0 -or $rows[-1].distinctRead -ne 1) { throw '작업표 확인 실패' }
    $reads = @($rows | Where-Object event -eq 'read')
    return @{ Flow=$flow; Ticket=$reads[0].ticket; Value=$rows[-1].value }
}
$example = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '표자리.omni')
$swapped = Get-CheckedExample ($example.Replace('횟수:128',"횟수:$횟수")) '교환'
$ticket = 1+($횟수%2)
if ($swapped.Ticket -ne $ticket -or $swapped.Value -ne "성공($($ticket+2))") { throw '순서 확인 실패' }
Write-Output '포장표 두 장 중 앞에 있는 한 장만 읽습니다. 첫 표는 3개, 둘째 표는 4개입니다.'
Write-Output "$횟수 회 교환  |  실제로 읽은 표 $ticket  |  $($swapped.Value)"
if ($횟수 -gt 128) { Write-Output '정확히 추적하는 횟수 범위를 넘어, 실행 전에는 두 가능성을 모두 남깁니다.' }
$sample = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '반복후확인.omni')
$plain = Get-CheckedExample $sample '복사'
$math = Get-CheckedExample ($sample.Replace('단위 값:1','단위 값:1+0')) '계산'
if (!$plain.Flow.scanComplete -or $plain.Flow.counts.wait -ne 1 -or $plain.Flow.copyRounds -ne 16384) { throw '복사 반복 확인 실패' }
if ($math.Flow.scanComplete -or $math.Flow.counts.review -ne 1 -or $math.Value -ne $plain.Value) { throw '계산 반복 확인 실패' }
Write-Output "단순 복사  |  검사 상태 $($plain.Flow.scanStates)개  |  기다림 확인  |  실행 결과 $($plain.Value)"
Write-Output "덧셈 포함  |  검사 상태 $($math.Flow.scanStates)개  |  판정 보류  |  실행 결과 $($math.Value)"
Write-Output "검사할 때만 복사를 묶었습니다. 두 프로그램은 모두 16,384회를 실행합니다."
