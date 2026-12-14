#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '센서재조회.ons'
$rev = '2a842815f5b90580152ddd3b10f30e9a03bd3f70b84dd256a010018e8b294dc2'
$site = '3933eadc-0c11-493a-8e48-75789b414c00'
$before = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$folder = Join-Path $PSScriptRoot ('센서결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Invoke-SensorTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Show-Sensor([string]$Label,[string]$Package,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-SensorTool @('build',$Package,$image)
    $null = Invoke-SensorTool @('check',$image)
    $result = Invoke-SensorTool @('run',$image)
    if ($Expected -cne $result) { throw "$Label 센서 기록이 다릅니다." }
    Write-Output "$Label  $result"
}
$table = Invoke-SensorTool @('find-reads',$base,$rev,'판독','input','설정','초','--into','간격','--branches') | ConvertFrom-Json
if ($table.count -ne 3 -or $table.controls.Count -ne 1 -or $table.controls[0].kind -cne 'match') { throw '갈래 확인 실패' }
$target = @($table.matches | Where-Object { $_.statement -ceq $site })
if ($target.Count -ne 1 -or $target[0].trail.Count -ne 1 -or
    (ConvertTo-Json -InputObject $target[0].trail[0].pattern -Compress) -cne '["ok",["unknown_value"]]') { throw '미확인 갈래가 아닙니다.' }
Write-Output '각 묶음의 첫 숫자는 상태입니다. 1은 측정 성공, 2는 값 없음, 3은 미확인, 4는 조회 실패입니다.'
Write-Output '마지막 숫자는 다시 조회하기까지의 초입니다. 측정 성공일 때 가운데 숫자가 실제 온도입니다.'
Show-Sensor '처음' $base '[[1, 0, 0], [2, 10], [3, 10], [4, 10]]'
$candidate = Join-Path $folder '미확인조정.ons'
$request = @($base,$rev,$candidate,'판독','input','설정','초','기본간격','int','25','--into','간격','--write','set','--site-id',$site)
$stamp = Invoke-SensorTool (@('edit-members') + $request)
$proof = Invoke-SensorTool (@('verify-members') + $request) | ConvertFrom-Json
if (!$proof.verified -or $stamp -cne $proof.revision -or $proof.count -ne 1) { throw '변경 검증 실패' }
Show-Sensor '미확인조정' $candidate '[[1, 0, 0], [2, 10], [3, 25], [4, 10]]'
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $before) { throw '원본 변경 감지' }
Write-Output "결과 폴더  $folder"
