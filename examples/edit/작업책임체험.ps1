#Requires -Version 7.0
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('책임검사-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Show-TicketCheck([string]$Name,[int]$ExpectedStatus,[int]$ExpectedPasses) {
    $src = Join-Path $PSScriptRoot "$Name.omni"
    $dst = Join-Path $folder "$Name.obc"
    $null = & $tool build $src $dst
    if ($LASTEXITCODE -ne 0) { throw "$Name 빌드 실패" }
    $lines = & $tool audit-tasks $dst --events --require-read
    $status = $LASTEXITCODE
    if ($status -ne $ExpectedStatus) { throw "$Name 검사 종료 번호 $status" }
    $report = @($lines | ConvertFrom-Json)
    $end = $report[-1]
    if ($report[0].format -cne 'omnis-task-audit/2' -or $report[0].artifactSha256 -ne (Get-FileHash -LiteralPath $dst).Hash -or
        $end.event -cne 'result' -or !$end.requireRead -or !$end.passesComplete -or
        $end.passes -ne $ExpectedPasses -or $end.allTicketErrorsRead -ne ($status -eq 0)) { throw "$Name 검사 기록 오류" }
    $overlap = $end.unreadFailures - $end.unreadRootFailures
    $unique = $end.unreadFailures + $end.unsettledMemberFailures - $overlap
    Write-Output "$Name  반환값  $($end.value)"
    if ($ExpectedPasses) {
        $names = @{ 'return'='반환'; 'call'='입력' }
        $sites = @{}
        foreach ($s in $report | Where-Object event -eq 'site') { $sites[$s.site] = $s.path }
        $hops = foreach ($row in $report | Where-Object event -eq 'pass') {
            if ($row.ticket -ne 1) { throw '다른 작업표가 섞였습니다.' }
            "$($sites[$row.site]) $($names[$row.kind])"
        }
        Write-Output "작업표 1  $($hops -join ' → ')"
    }
    Write-Output "미열람 $($end.unreadFailures)건, 담당 구역 미확인 $($end.unsettledMemberFailures)건, 겹침 ${overlap}건, 서로 다른 표 ${unique}개"
    if ($end.byCause.scopeCancel) { Write-Output "구역 종료로 취소된 작업 $($end.byCause.scopeCancel)건" }
    if ($status -eq 3) { Write-Output '검사 3  읽지 않은 비정상 종료가 있습니다.' }
    else { Write-Output '검사 0  읽지 않은 비정상 종료가 없습니다.' }
}
Show-TicketCheck '표전달' 3 3
Show-TicketCheck '표확인' 0 3
Show-TicketCheck '화면닫기' 3 0
Write-Output "결과 폴더  $folder"
