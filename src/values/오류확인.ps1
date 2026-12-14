#requires -Version 7.3
[CmdletBinding()]
param([string]$대상)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$PSNativeCommandArgumentPassing = 'Standard'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$program = Join-Path $PSScriptRoot 'omnis.exe'

function Get-OmnisInspection {
    param([string[]]$Parameters,[int]$Status=0)
    $output = & $program @Parameters
    if ($LASTEXITCODE -ne $Status) { throw "검사 중 예기치 않은 종료 코드 $LASTEXITCODE" }
    return $output | ConvertFrom-Json
}
if ($PSBoundParameters.ContainsKey('대상')) {
    $result = & $program diagnose $대상
    $status = $LASTEXITCODE
    if ($status -notin @(0,2,3) -or !$result) { throw '진단 결과를 읽지 못했습니다.' }
    $doc = $result | ConvertFrom-Json
    if ($doc.ok) {
        "검사 통과 · 문장 $($doc.statements)개 · 실행 결과는 검사하지 않았습니다."
    } else {
        "$($doc.code) · $($doc.message)"
        if ($doc.PSObject.Properties['line']) { "$($doc.line)행 · 문장 $($doc.path)" }
        if ($doc.PSObject.Properties['id']) { "고정 ID $($doc.id)" }
    }
    exit $status
}
$file = Join-Path $PSScriptRoot '전시요금.ons'
$before = (Get-FileHash -LiteralPath $file).Hash
$doc = Get-OmnisInspection -Parameters @('diagnose',$file)
$sites = (Get-OmnisInspection -Parameters @('value-roles',$file,$doc.revision)).sites
$items = foreach ($name in @('일반','특별')) {
    $found = @($sites | Where-Object { $_.owner.PSObject.Properties['module'] -and $_.owner.module -eq $name -and $_.owner.name -eq '기본요금' })
    if ($found.Count -ne 1 -or $found[0].kind -ne 'integer') { throw '예제의 요금 항목을 찾지 못했습니다.' }
    $found[0]
}
"기획전시와 상설전시 요금 두 곳을 함께 바꿔 봅니다."
"첫 제안   상설전시 300   기획전시 500원"
$params = @('diagnose-value',$file,$doc.revision,$items[0].statement.id,'1','integer','0','300',$items[1].statement.id,'1','integer','0','500원')
$issue = Get-OmnisInspection -Parameters $params -Status 2
if ($issue.reason -ne 'integer' -or $issue.field -ne 'new' -or $issue.item -ne 2 -or $issue.id -ne $items[1].statement.id) { throw '진단 위치가 다릅니다.' }
"거절   $($issue.item)번째 변경의 새 값 · 문장 $($issue.path)"
$issue.message
"수정   요금 숫자에서 단위 '원'을 뺍니다."
$params[-1]='500'
$proposal = Get-OmnisInspection -Parameters $params
$params[0]='plan-value'
$old = Get-OmnisInspection -Parameters $params
if ($proposal.ticket -ne $old.ticket -or $proposal.plan.changes.Count -ne 2) { throw '기존 변경 계획과 다릅니다.' }
if ((Get-FileHash -LiteralPath $file).Hash -ne $before) { throw '원본이 달라졌습니다.' }
"검사 통과   두 곳 모두 기존 검사와 같은 변경 확인표를 받았습니다."
"원본 유지   아직 파일에 적용하지 않았습니다."
