#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
function Invoke-TaskExample([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
$folder = Join-Path $PSScriptRoot ('작업결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
foreach ($name in '작업누락','작업확인') {
    $src = Join-Path $PSScriptRoot "$name.omni"
    $dst = Join-Path $folder "$name.obc"
    $null = Invoke-TaskExample @('build',$src,$dst)
    $null = Invoke-TaskExample @('check',$dst)
    $report = Invoke-TaskExample @('audit-tasks',$dst) | ConvertFrom-Json
    $expect = [int]($name -eq '작업누락')
    if ($report.unreadRootFailures -ne $expect -or $report.reads -ne (1-$expect) -or
        $report.outcomes.failed -ne 1) { throw '저장 실패 집계가 다릅니다.' }
    Write-Output "$name  $($report.value)  읽지 않은 실패 $($report.unreadFailures)건"
}
$lock = Join-Path $PSScriptRoot '작업.lock'
$library = Join-Path $PSScriptRoot '작업분기.ons'
$main = Join-Path $PSScriptRoot '작업연결.omni'
$sites = Invoke-TaskExample @('effects-linked','2',$lock,$main,$library,'--sites','task.wait','current') | ConvertFrom-Json
if ($sites.statements -ne 2) { throw '기다림 후보 수가 다릅니다.' }
Write-Output "실행 전  기다릴 수 있는 문장 $($sites.sites.statement.path -join ', ')"
$dst = Join-Path $folder '작업연결.obc'
$null = Invoke-TaskExample @('build',$main,$dst,'--lock',$lock,'--library',$library)
$events = (Invoke-TaskExample @('audit-tasks',$dst,'--events')) -split '\r?\n' | ConvertFrom-Json
$reads = @($events | Where-Object event -eq 'read')
$seen = @($events | Where-Object { $_.event -eq 'site' -and $_.site -eq $reads[0].site })
$match = @($sites.sites | Where-Object {
    $_.statement.id -ceq $seen[0].id -and $_.statement.path -ceq $seen[0].path -and $_.statement.unit -eq $seen[0].unit
})
if ($reads.Count -ne 1 -or $seen.Count -ne 1 -or $match.Count -ne 1 -or
    $events[0].artifactSha256 -ne (Get-FileHash -LiteralPath $dst).Hash -or $events[-1].event -ne 'result') {
    throw '실행 기록과 문장이 일치하지 않습니다.'
}
Write-Output "실행 후  실제로 결과를 읽은 문장 $($seen[0].path)  $($events[-1].value)"
Write-Output "결과 폴더  $folder"
