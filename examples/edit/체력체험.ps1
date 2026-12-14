#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '게임체력.ons'
$rev = '8450c5591957f79b1159f5e05c9d003c70e334af3c2bcb28f553bb369d4a538c'
$hit = 'a5106ba5-c12d-4264-be9c-5aade4b65d9f'
$heal = '7c598220-861d-42e7-9d3a-f9f2ee0c0a95'
$before = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$folder = Join-Path $PSScriptRoot ('체력결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Invoke-HealthTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Show-Health([string]$Label,[string]$Package,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-HealthTool @('build',$Package,$image)
    $null = Invoke-HealthTool @('check',$image)
    $result = Invoke-HealthTool @('run',$image)
    if ($Expected -cne $result) { throw "$Label 체력 기록이 다릅니다." }
    Write-Output "$Label  $result"
}
function Test-HealthChange([string]$Name,[string]$Old,[string]$Value,[string]$Site,[string]$Expected,[string]$SourceFile=$base,[string]$Revision=$rev) {
    $candidate = Join-Path $folder "$Name.ons"
    $request = @($SourceFile,$Revision,$candidate,'한판','input','설정','수치',$Old,'int',$Value,'--into','체력','--write','set','--site-id',$Site)
    $stamp = Invoke-HealthTool (@('edit-members') + $request)
    $proof = Invoke-HealthTool (@('verify-members') + $request) | ConvertFrom-Json
    if (!$proof.verified -or $stamp -cne $proof.revision -or $proof.count -ne 1) { throw '변경 검증 실패' }
    Show-Health $Name $candidate $Expected
}
$places = Invoke-HealthTool @('find-reads',$base,$rev,'한판','input','설정','수치','--into','체력','--writes') | ConvertFrom-Json
if ($places.count -ne 4 -or $places.status -cne 'ambiguous') { throw '체력 위치 확인 실패' }
Write-Output '첫째 판은 피격, 둘째 판은 통과입니다. 각 판의 순서는 출발, 피격 또는 통과, 회복, 회복입니다.'
Show-Health '처음' $base '[[100, 40, 80, 80], [100, 60, 80, 80]]'
Write-Output '피격 문장만 바꾸면 통과한 판은 그대로입니다.'
Test-HealthChange '피격조정' '피격값' '25' $hit '[[100, 25, 80, 80], [100, 60, 80, 80]]'
Write-Output '다시 원본에서 회복 문장만 바꾸면 두 회복 시점 모두에 적용됩니다.'
Test-HealthChange '회복조정' '회복값' '90' $heal '[[100, 40, 90, 90], [100, 60, 90, 90]]'
$rounds = Join-Path $PSScriptRoot '회차별체력.ons'
$roundStamp = '7d721e2989e0619b4b06b0d6777c37b9d577dd3ae87743ecd903aaabc91b0189'
$second = '795f10b0-fa30-4746-ae5d-a793e79edefa'
Write-Output '회차를 세는 별도 예제에서는 두 번째 회복만 바꿀 수 있습니다.'
Test-HealthChange '두번째회복' '회복값' '90' $second '[[100, 40, 80, 90], [100, 60, 80, 90]]' $rounds $roundStamp
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $before) { throw '원본 변경 감지' }
Write-Output "결과 폴더  $folder"
