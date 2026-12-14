#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '결승점수.ons'
$revision = '55716f587fb93d35d47667bf3cd0617de188cd7d23c423af0dfb9d74a6c2b410'
$original = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$folder = Join-Path $PSScriptRoot ('결승결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
$changed = Join-Path $folder '결승변경.ons'
$later = Join-Path $folder '설정변경.ons'
$adapter = Join-Path $PSScriptRoot 'New-OmnisCandidate.ps1'
function Invoke-ScoreCommand([string[]]$Command) {
    $result = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($result -join [Environment]::NewLine)
}
function Show-FinalScores([string]$File,[string]$Label,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-ScoreCommand @('build',$File,$image)
    $null = Invoke-ScoreCommand @('check',$image)
    $scores = Invoke-ScoreCommand @('run',$image)
    if ($scores -cne $Expected) { throw "$Label 점수가 예상과 다릅니다." }
    Write-Output "$Label  $scores"
}
Write-Output '앞의 둘은 예선입니다. 마지막 결승에만 가산점이 있습니다.'
Show-FinalScores $base '처음' '[100, 100, 105]'
$score = @{Caller='주함수'; Kind='field'; Owner='기록'; Member='점수'; From='기본'; Value='90'}
$bonus = @{Caller='주함수'; Kind='input'; Owner='집계'; Member='가산'; OwnerModule='결승'; From='추가'; Value='7'}
$held = & $adapter -Package $base -Revision $revision -Destination $changed -Requests @($bonus,$score)
if ($held.status -ne 'hold' -or $held.reason -ne 'ambiguous' -or (Test-Path -LiteralPath $changed)) {
    throw '여러 후보가 있는데 변경을 보류하지 않았습니다.'
}
Write-Output '기록의 점수가 세 곳이어서 두 요청 모두 보류했습니다.'
$score.OwnerModule = '결승'
$proof = & $adapter -Package $base -Revision $revision -Destination $changed -Requests @($score,$bonus)
if ($proof.status -ne 'verified' -or $proof.count -ne 2) { throw '두 곳의 변경을 확인하지 못했습니다.' }
Write-Output '결승으로 좁혀 점수를 90, 가산점을 7로 고정했습니다.'
Show-FinalScores $changed '결승변경' '[100, 100, 97]'
$doc = Get-Content -LiteralPath $base -Raw -Encoding utf8 | ConvertFrom-Json
$settings = @('patch',$changed,$proof.revision,$later)
foreach ($pair in @(@('기본','80'),@('추가','3'))) {
    $node = @($doc.nodes | Where-Object { $_.kind -ceq 'const' -and $_.attributes.name -ceq $pair[0] })
    if ($node.Count -ne 1) { throw '설정이 한 곳으로 좁혀지지 않습니다.' }
    $settings += @($node[0].id,'value',$pair[1])
}
$null = Invoke-ScoreCommand $settings
Show-FinalScores $later '설정변경' '[80, 80, 97]'
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $original) { throw '원본이 변경됐습니다.' }
Write-Output "결과 폴더  $folder"
