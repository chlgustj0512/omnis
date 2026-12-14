#Requires -Version 7.0
param([Parameter(Mandatory)][ValidateSet('포장','배달','매장')][string]$Order)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
$base = Join-Path $PSScriptRoot '주문시간.ons'
$rev = '49d14b4d6a4c895c74c9403984615ef437e6cf45511e95f76e8d2b118daedf14'
$approved = @{
    '포장' = @('f84b3f6a-7aaf-4d51-9a27-fb89e9a1b6df','1b895709-a86d-47d5-9a08-46b12f26789f','[25, 10, 10]')
    '배달' = @('f5ebf943-fcf9-4b67-90c3-144ef723c604','1cdf2f48-9622-4154-add9-be8caf8cbaf3','[10, 25, 10]')
    '매장' = @('c9afad00-876d-4774-ac44-a8a94896f715','7812d287-159c-47cb-9de9-34a468e674ae','[10, 10, 25]')
}
function Invoke-OrderTool([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
function Show-OrderResult([string]$Label,[string]$Package,[string]$Expected) {
    $image = Join-Path $folder "$Label.obc"
    $null = Invoke-OrderTool @('build',$Package,$image)
    $null = Invoke-OrderTool @('check',$image)
    $result = Invoke-OrderTool @('run',$image)
    if ($Expected -cne $result) { throw "$Label 실행 결과가 예상과 다릅니다." }
    Write-Output "$Label  $result"
}

$before = (Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash
$site,$reader,$expected = $approved[$Order]
$view = Invoke-OrderTool @('uses-of',$base,$rev,$site) | ConvertFrom-Json -AsHashtable
if ($view.revision -cne $rev -or $view.analysis -cne 'possible' -or $view.writes.Count -ne 1) {
    throw '기준 판본 또는 조회 범위가 다릅니다.'
}
$row = $view.writes[0]
if ($row.statement -cne $site -or !$row.onPath -or $row.uses.Count -ne 1) { throw '검토한 대입 위치가 다릅니다.' }
$use = $row.uses[0]
if (!$use.direct -or $use.kind -cne 'const' -or $use.into -cne $Order -or $use.statement -cne $reader -or $use.destination -cne $reader) {
    throw '검토한 사용 위치가 다릅니다.'
}
$folder = Join-Path $PSScriptRoot ('주문결과-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $folder
Write-Output '포장, 배달, 매장 순서로 준비 시간(분)을 표시합니다.'
Show-OrderResult '원본' $base '[10, 10, 10]'
$candidate = Join-Path $folder "$Order.ons"
$req = @($base,$rev,$candidate,'주함수','input','준비','시간','기본시간','int','25','--write','set','--site-id',$site,'--into','분')
$stamp = Invoke-OrderTool (@('edit-members') + $req)
$proof = Invoke-OrderTool (@('verify-members') + $req) | ConvertFrom-Json
if (!$proof.verified -or $stamp -cne $proof.revision -or $proof.count -ne 1) { throw '수정 검증 실패' }
Show-OrderResult $Order $candidate $expected
$invalid = Join-Path $PSScriptRoot '접수누락.omni'
$never = Join-Path $folder '거절대상.obc'
$reason = (& $tool build $invalid $never 2>&1) -join ' '
if ($LASTEXITCODE -eq 0 -or $reason -notmatch 'E_UNHANDLED' -or (Test-Path -LiteralPath $never)) { throw '누락 검사 실패' }
Write-Output 'E_UNHANDLED  기존 실패를 확인하지 않고 교체하는 예제는 빌드를 거절했습니다.'
Show-OrderResult '기록후교체' (Join-Path $PSScriptRoot '접수처리.omni') '["재료 부족", "접수", "접수", "접수"]'
if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -cne $before) { throw '원본 변경 감지' }
Write-Output "결과 폴더  $folder"
