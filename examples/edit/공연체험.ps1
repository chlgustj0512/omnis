#Requires -Version 7.0
param([ValidateSet('오프닝','독주','피날레')][string]$Scene='독주')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '공연조명.ons'
$rev = '336f76b5ad71c3e27a5f81e33478c1b1662c799d116a9186fb707cbfd33497b5'
$approved = @{
    '오프닝' = @('766df425-3857-442b-aee6-92afc8986bcd','[[80, 25, 50, 10, 100, 10], []]')
    '독주' = @('efc7d647-31f2-45ee-ac8e-eb0d27367b60','[[80, 10, 50, 25, 100, 10], []]')
    '피날레' = @('3508a29c-6f4b-4e22-8d14-8d7cd05f36c5','[[80, 10, 50, 10, 100, 25], []]')
}
$before = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$folder = Join-Path $PSScriptRoot ('공연결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
function Invoke-ShowTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Show-Lights([string]$Label,[string]$Package,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-ShowTool @('build',$Package,$image)
    $null = Invoke-ShowTool @('check',$image)
    $result = Invoke-ShowTool @('run',$image)
    if ($Expected -cne $result) { throw "$Label 조명 기록이 다릅니다." }
    Write-Output "$Label  $result"
}
$table = Invoke-ShowTool @('find-reads',$base,$rev,'공연','input','설정','밝기','--into','조명','--write','set','--history') | ConvertFrom-Json -AsHashtable
if ($table.revision -cne $rev -or $table.matches.Count -ne 3 -or $table.analysis -cne 'possible') { throw '판본 또는 대입 목록 확인 실패' }
$choices = @{}
foreach ($row in $table.matches) {
    if (!$row.onPath -or $row.inLoop -or $row.previous.Count -ne 1) { throw '앞선 대입이 불확실합니다.' }
    $expr = $table.origins[$row.previous[0]].expression
    if ($expr[0] -cne 'ref') { throw '앞선 값이 이름 하나가 아닙니다.' }
    $name = $table.names[$expr[1]]
    if (!$approved.ContainsKey($name) -or $choices.ContainsKey($name) -or $approved[$name][0] -cne $row.statement) {
        throw '검토한 문장과 일치하지 않습니다.'
    }
    $choices[$name] = $row.statement
}
Write-Output '오프닝, 독주, 피날레 순서로 장면 밝기와 직후 대기 밝기를 표시합니다. 마지막 빈 목록은 공연을 취소한 경우입니다.'
Show-Lights '원본' $base '[[80, 10, 50, 10, 100, 10], []]'
$label = $Scene + '뒤'
$candidate = Join-Path $folder "$label.ons"
$request = @($base,$rev,$candidate,'공연','input','설정','밝기','기본밝기','int','25','--write','set','--site-id',$choices[$Scene],'--into','조명')
$stamp = Invoke-ShowTool (@('edit-members') + $request)
$proof = Invoke-ShowTool (@('verify-members') + $request) | ConvertFrom-Json
if (!$proof.verified -or $stamp -cne $proof.revision -or $proof.count -ne 1) { throw '변경 검증 실패' }
Show-Lights $label $candidate $approved[$Scene][1]
$invalid = Join-Path $PSScriptRoot '중단오류.omni'
$never = Join-Path $folder '거절대상.obc'
$reason = (& $tool build $invalid $never 2>&1) -join ' '
if ($LASTEXITCODE -eq 0 -or $reason -notmatch 'E_UNHANDLED' -or (Test-Path -LiteralPath $never)) { throw '중단 예제 검증 실패' }
Write-Output '오류 예제도 확인했습니다. 나머지 결과를 버리고 반복을 중단하려 하자 E_UNHANDLED로 빌드가 중단됐습니다.'
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $before) { throw '원본 변경 감지' }
Write-Output "결과 폴더  $folder"
