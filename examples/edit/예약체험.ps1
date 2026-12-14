#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'

function Invoke-BookingTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Read-BookingReview([string]$Name, [int]$Count) {
    $inputPath = Join-Path $PSScriptRoot "$Name.ons"
    $revision = (Get-Content -LiteralPath $inputPath -Raw -Encoding utf8 | ConvertFrom-Json).revision
    $report = Invoke-BookingTool @('review-results',$inputPath,$revision) | ConvertFrom-Json
    if ($report.revision -cne $revision -or $report.temporaryCallComparisons.Count -ne $Count) { throw '비교 위치가 다릅니다.' }
    return $report.temporaryCallComparisons.Count
}
function Show-BookingRun([string]$Name,[string]$Expected) {
    $src = Join-Path $PSScriptRoot "$Name.ons"
    $dest = Join-Path $folder "$Name.obc"
    $null = Invoke-BookingTool @('build',$src,$dest)
    $null = Invoke-BookingTool @('check',$dest)
    $value = Invoke-BookingTool @('run',$dest)
    if ($value -cne $Expected) { throw "$Name 실행 결과가 다릅니다." }
    Write-Output "$Name  $value"
}
$base = Join-Path $PSScriptRoot '예약확인.ons'
$rev = 'fc0971576344133dd8cd1f163b50b04ddac8807be6fd286bb4cb6ef256ac2f5a'
$root = '1ba5a256-3e5a-426b-807c-3c53b233ee9e'
$report = Invoke-BookingTool @('uses-of',$base,$rev,'--copies',$root) | ConvertFrom-Json
if ($report.revision -cne $rev -or $report.writes[0].statement -cne $root -or $report.copies.Count -ne 2 -or
    $report.writes[0].uses[0].statement -cne $report.copies[0].statement -or
    $report.copies[0].uses[0].statement -cne $report.copies[1].statement -or
    !$report.copies[0].uses[0].unchangedCopy -or $report.copies[1].uses.Count -ne 2) { throw '예약의 전달 경로가 다릅니다.' }
$folder = Join-Path $PSScriptRoot ('예약결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
Write-Output "원본 → $($report.writes[0].uses[0].into) → $($report.copies[0].uses[0].into) → 결과 두 곳 확인"
Show-BookingRun '예약확인' '["잔액 부족", "B12"]'
$invalid = Join-Path $PSScriptRoot '예약누락.omni'
$never = Join-Path $folder '누락.obc'
$reason = (& $tool build $invalid $never 2>&1) -join ' '
if ($LASTEXITCODE -eq 0 -or $reason -notmatch 'E_UNHANDLED' -or (Test-Path -LiteralPath $never)) { throw '누락 검사 실패' }
Write-Output 'E_UNHANDLED  좌석만 꺼내고 결제 결과를 놓치면 빌드를 거절합니다.'
$count = Read-BookingReview '결제비교' 3
Write-Output "다음 세 입력은 잔액 부족, 금액 다름, 정상 결제 순입니다. 직접 비교 ${count}곳을 찾았습니다."
Show-BookingRun '결제비교' '[거짓, 거짓, 참]'
$null = Read-BookingReview '결제대조' 0
Show-BookingRun '결제대조' '["잔액 부족", "금액 다름", "정상 결제"]'
Write-Output "결과 폴더  $folder"
