#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '세경기.ons'
$revision = '7e3bd754531c667f63bcadc5428241472f20b453cd80b5756e6b0bc7f0091e7f'
$site = '127bc85d-d3a0-4dbd-a42a-3b48479e260f'
$old = 'c07f3291-b339-47b4-9f12-a70df897f9ff'
$setting = '417a8184-2470-4493-b189-94cbe1aaafc4'
$changes = @($site,'0',$old,'int','70', '=','1','=','ref',$setting)

function Invoke-MatchDemo([string[]]$Command) {
    $result = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($result -join [Environment]::NewLine)
}
function Show-MatchScores([string]$InputFile,[string]$Label,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-MatchDemo @('build',$InputFile,$image)
    $null = Invoke-MatchDemo @('check',$image)
    $scores = Invoke-MatchDemo @('run',$image)
    if ($scores -cne $Expected) { throw "$Label 점수가 예상과 다릅니다." }
    Write-Output "$Label  $scores"
}
$original = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$folder = Join-Path $PSScriptRoot ('경기결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
$changed = Join-Path $folder '연습변경.ons'
$later = Join-Path $folder '연습조정.ons'
Write-Output '첫째와 둘째는 연습 경기입니다. 본편은 보너스 5점이 있습니다.'
Show-MatchScores $base '처음' '[100, 100, 105]'
$edited = Invoke-MatchDemo (@('edit-reads',$base,$revision,$changed) + $changes)
$check = Invoke-MatchDemo (@('verify-reads',$base,$revision,$changed) + $changes + @('--stats')) | ConvertFrom-Json
if (!$check.verified -or $check.count -ne 2 -or $edited -cne $check.revision) { throw '변경 내용이 일치하지 않습니다.' }
Write-Output '첫째는 70점으로 고정하고 둘째는 연습점수 설정에 연결했습니다.'
Show-MatchScores $changed '두곳수정' '[70, 70, 105]'
$null = Invoke-MatchDemo @('patch',$changed,$check.revision,$later,$setting,'value','50')
Show-MatchScores $later '연습점수를50으로' '[70, 50, 105]'
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $original) { throw '원본이 변경됐습니다.' }
Write-Output "원본을 보존했습니다. 후보에서 낱말을 새로 읽은 문장은 $($check.candidateWordReads)개입니다."
Write-Output "결과 폴더  $folder"
