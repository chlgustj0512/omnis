#Requires -Version 7.5
[CmdletBinding()]
param([string]$요청, [string]$현재, [string]$제안, [switch]$시연)
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$문자 = [Text.UTF8Encoding]::new($false,$true)
[Console]::OutputEncoding = $문자
$실행기 = Join-Path $PSScriptRoot 'omnis.exe'
$원화 = Join-Path $PSScriptRoot '금액요청.obc'
$원본 = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '검사표.json') -Encoding UTF8 | ConvertFrom-Json
foreach ($파일 in 'omnis.exe','금액요청.obc') {
    if ((Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $파일) -Algorithm SHA256).Hash -ne $원본.$파일) {
        throw "E_CONTENT 파일이 바뀌어 검사를 중단합니다. $파일"
    }
}
function Show-OmnisAmountReview([string]$문장,[string]$조회값,[string]$모델값) {
    foreach ($수 in $조회값,$모델값) {
        if ($수 -cnotmatch '\A(0|[1-9][0-9]{0,1023})\z') {
            throw 'E_INTEGER 현재 값과 제안은 쉼표 없이 0 이상의 정수로 입력하세요.'
        }
    }
    if ($문자.GetByteCount($문장) -gt 4096) {throw 'E_LONG 요청이 너무 깁니다.'}
    $인자 = ConvertTo-Json -Compress -InputObject $문장
    $결과 = & $실행기 run $원화 수읽기::원화대조 --arg $인자 --arg $조회값 --arg $모델값
    if ($LASTEXITCODE -ne 0) {throw 'E_READ 금액 대조에 실패했습니다.'}
    $표 = ConvertFrom-Json -NoEnumerate -InputObject $결과
    Write-Output ''
    Write-Output $문장
    Write-Output "조회한 실제 금액　$조회값 원　　제안한 금액　$모델값 원"
    $코드 = [int]$표[0]
    if ($코드 -eq 8 -and $표.Count -eq 1) {
        Write-Output '확인 필요　원문에서 금액과 변경 방향을 확정하지 못했습니다.'
        return
    }
    if ($코드 -lt 0 -or $코드 -gt 7 -or $표.Count -notin 4,7) {throw 'E_FORMAT 잘못된 검사 결과입니다.'}
    $바이트 = $문자.GetBytes($문장)
    $목표 = $문자.GetString($바이트,$표[2],($표[3]-$표[2]))
    if ($표.Count -eq 7) {
        $조건 = $문자.GetString($바이트,$표[5],($표[6]-$표[5]))
        Write-Output "원문에서 찾은 기존 값 조건　$조건 원"
    } else {
        Write-Output '원문에서 기존 값 조건을 찾지 못했습니다.'
    }
    Write-Output "원문에서 찾은 목표　$목표 원"
    if ($코드 -eq 0) {Write-Output '금액 대조 통과　수정할 위치와 변경 권한은 별도로 확인해야 합니다.'}
    if ($코드 -band 1) {Write-Output '중단　기존 값 조건과 실제 금액이 다릅니다.'}
    if ($코드 -band 2) {Write-Output '중단　제안한 금액과 목표가 다릅니다.'}
    if ($코드 -band 4) {Write-Output '중단　금액이 그대로이거나 요청한 방향과 다릅니다.'}
}
Write-Output '옴니스　｜　요청과 변경 제안의 금액 비교'
Write-Output '원문에서 금액을 확인하는 실습입니다. 프로그램을 변경하거나 저장하지 않습니다.'
if ($PSBoundParameters.ContainsKey('요청') -or $PSBoundParameters.ContainsKey('현재') -or $PSBoundParameters.ContainsKey('제안')) {
    if (-not $요청 -or -not $현재 -or -not $제안) {throw 'E_INPUT 요청, 현재, 제안을 함께 입력하세요.'}
    Show-OmnisAmountReview $요청 $현재 $제안
} else {
    $보기 = '현재 9,850원일 때만 운송비를 9,490원으로 내려 줘.'
    Show-OmnisAmountReview $보기 '9850' '9490'
    Show-OmnisAmountReview $보기 '9870' '9490'
    Show-OmnisAmountReview $보기 '9850' '9580'
    if (-not $시연) {
        $직접 = Read-Host '비교할 요청을 입력하세요. Enter를 누르면 종료합니다'
        if ($직접) {
            $기존 = Read-Host '실제 금액을 쉼표 없이 입력하세요'
            $변경 = Read-Host '제안할 금액을 쉼표 없이 입력하세요'
            Show-OmnisAmountReview $직접 $기존 $변경
        }
    }
}
