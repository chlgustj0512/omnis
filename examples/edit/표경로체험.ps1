#Requires -Version 7.0
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$folder = Join-Path $PSScriptRoot ('경로검사-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Show-TicketRoute([string]$Name,[string]$Expected) {
    $src = Join-Path $PSScriptRoot "$Name.omni"
    $dst = Join-Path $folder "$Name.obc"
    $data = & $tool build $src $dst --review-tasks
    if ($LASTEXITCODE -ne 0) { throw "$Name 빌드 실패" }
    $flow = ($data | ConvertFrom-Json).taskFlow
    $check = & $tool check-tasks $dst
    if ($LASTEXITCODE -ne 0) { throw "$Name 경로 확인 실패" }
    $saved = $check | ConvertFrom-Json
    if ($flow.count -ne 1 -or $flow.sites[0].status -cne $Expected -or $flow.format -cne 'omnis-task-flow/1' -or
        $flow.artifactSha256 -ne (Get-FileHash -LiteralPath $dst).Hash -or
        (ConvertTo-Json -InputObject $saved -Depth 30 -Compress) -cne (ConvertTo-Json -InputObject $flow -Depth 30 -Compress)) {
        throw "$Name 검사 결과가 일치하지 않습니다."
    }
    $row = $flow.sites[0]
    $from = $row.start.path
    $e = $row.evidence
    switch ($Expected) {
        'drop' { Write-Output "$Name  $from 접수 → $($e.drop.path) 결과를 기다리지 않고 종료" }
        'wait' { Write-Output "$Name  $from 접수 → $($e.wait.path) 기다림" }
        'mixed' {
            Write-Output "$Name  $from 접수 → 입력에 따라 두 갈래"
            Write-Output "  참이면 $($e.wait.path) 기다림, 거짓이면 $($e.drop.path) 기다리지 않고 종료"
        }
    }
    if ($Expected -ne 'mixed') {
        $raw = & $tool audit-tasks $dst --responsibility
        if ($LASTEXITCODE -ne 0) { throw "$Name 실행 실패" }
        $a = $raw | ConvertFrom-Json
        if ($a.artifactSha256 -ne $flow.artifactSha256 -or $a.unreadFailures -ne [int]($Expected -eq 'drop')) {
            throw "$Name 실행 기록 불일치"
        }
        Write-Output "  실행 결과 $($a.value)  |  아무도 읽지 않은 비정상 종료 $($a.unreadFailures)건"
    }
}
Show-TicketRoute '표전달' 'drop'
Show-TicketRoute '표확인' 'wait'
Show-TicketRoute '선택확인' 'mixed'
Write-Output "첫 두 예제만 실행했습니다. 결과 폴더  $folder"
