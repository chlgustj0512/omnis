#Requires -Version 7.5
[CmdletBinding()]
param([string]$요청, [switch]$자세히)
$ErrorActionPreference='Stop'
$PSNativeCommandArgumentPassing='Standard'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$engine=Join-Path $PSScriptRoot 'omnis.exe'
$image=Join-Path $PSScriptRoot '요청판독.obc'
$계산표=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '검사표.json') -Encoding UTF8 | ConvertFrom-Json
foreach ($이름 in 'omnis.exe','요청판독.obc') {
    if ((Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $이름) -Algorithm SHA256).Hash -ne $계산표.$이름) {
        throw "E_CONTENT 파일이 달라져 실행을 중단합니다. $이름"
    }
}
function Show-ConsentReading([string]$원문) {
    $인자=ConvertTo-Json -InputObject $원문 -Compress
    $출력=& $engine run $image 변경조건::요약 --arg $인자
    if ($LASTEXITCODE -ne 0) { throw 'E_READ 원문을 읽지 못했습니다.' }
    $표시=ConvertFrom-Json -InputObject $출력 -NoEnumerate
    Write-Output ''
    Write-Output $원문
    Write-Output "판독　$($표시[0])"
    if ($표시.Count -gt 1) { Write-Output ('근거　'+($표시[1..($표시.Count-1)] -join ' · ')) }
    if ($자세히) {
        & $engine run $image 변경조건::해설 --arg $인자
        if ($LASTEXITCODE -ne 0) { throw 'E_READ 원문 구간을 읽지 못했습니다.' }
    }
}
Write-Output '옴니스　｜　문장 속 조건을 읽는 개발판'
Write-Output '단서의 위치를 읽기만 합니다. 저장하거나 변경을 승인하지 않습니다.'
if ($PSBoundParameters.ContainsKey('요청')) {
    Show-ConsentReading $요청
} else {
    Show-ConsentReading '고객이 동의하면 청구되는 항목이야. 지금 요금을 고쳐 줘.'
    Show-ConsentReading '고객이 동의하면 그때 요금을 고쳐 줘.'
    $직접입력=Read-Host '비교할 요청을 입력하세요. 그냥 Enter를 누르면 종료합니다'
    if ($직접입력) { Show-ConsentReading $직접입력 }
}
