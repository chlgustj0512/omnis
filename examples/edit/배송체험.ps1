#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
function Invoke-ParcelTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Show-ParcelRun([string]$Source,[string]$Name,[string]$Expected) {
    $dest = Join-Path $folder "$Name.obc"
    $null = Invoke-ParcelTool @('build',$Source,$dest)
    $null = Invoke-ParcelTool @('check',$dest)
    $value = Invoke-ParcelTool @('run',$dest)
    if ($value -cne $Expected) { throw "$Name 실행 결과가 다릅니다. $value" }
    Write-Output "$Name  $value"
}
$base = Join-Path $PSScriptRoot '배송비사본.ons'
$rev = '47d31d5a44bbbfadaa8ecfa5e8e3105869901c0ac79b3869008798a9b1cf5e95'
$sid = 'b8c603b3-3463-400c-a705-9edbbdf00b8d'
$field = '28e2195a-3701-4680-bd8b-d9e5f84d0015'
$old = '4553cd33-d126-42df-8ad9-d7ea4eb74f05'
$report = Invoke-ParcelTool @('uses-of',$base,$rev,'--field',$field,$sid) | ConvertFrom-Json
if ($report.revision -cne $rev -or $report.field -cne $field -or $report.writes[0].statement -cne $sid -or
    $report.writes[0].uses[0].routes[0] -cne 'carry' -or $report.copies.Count -ne 2 -or
    ($report.copies[0].uses.routes -join ',') -cne 'replaced,carry,other' -or
    $report.copies[1].uses[0].routes[0] -cne 'read') { throw '배송비가 전달되는 경로가 다릅니다.' }
$folder = Join-Path $PSScriptRoot ('배송결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
Write-Output '순서  수량, 일반 배송비, 특급 배송비'
Show-ParcelRun $base '배송비사본' '[3, 3000, 6000]'
Write-Output '접수 → 묶음배송 → 일반요금까지 이어집니다. 특급배송은 6000원으로 다시 정했습니다.'
$dest = Join-Path $folder '일반요금변경.ons'
$edit = @($base,$rev,$dest,$sid,'0',$old,'int','3500')
$stamp = Invoke-ParcelTool (@('edit-reads') + $edit)
$proof = Invoke-ParcelTool (@('verify-reads') + $edit) | ConvertFrom-Json
if (!$proof.verified -or $proof.revision -cne $stamp) { throw '원본에서 다시 만든 결과와 다릅니다.' }
Show-ParcelRun $dest '일반요금변경' '[3, 3500, 6000]'
$invalid = Join-Path $PSScriptRoot '입력대기.omni'
$never = Join-Path $folder '누락.obc'
$reason = (& $tool build $invalid $never --explain-results 2>&1) -join ' '
if ($LASTEXITCODE -eq 0 -or $reason -notmatch "E_UNHANDLED.*'승인'.*'거리'" -or (Test-Path -LiteralPath $never)) { throw "입력 검사 실패 $reason" }
Write-Output ($reason.Substring($reason.IndexOf('E_UNHANDLED')))
Show-ParcelRun (Join-Path $PSScriptRoot '주소먼저.omni') '주소먼저' '실패("주소 없음")'
Write-Output "결과 폴더  $folder"
