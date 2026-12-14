#Requires -Version 7.0
# Supply only reviewed conditions. The tool derives UUIDs and ordinals from
# one checked revision. Never accept --choice or an unreviewed fallback.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$Revision,
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][hashtable[]]$Requests
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'omnis-build.exe'
function Invoke-OmnisQuery([string[]]$Command) {
    $reply = & $tool @Command
    if ($LASTEXITCODE -ne 0) { throw "옴니스 명령 실패 $($Command[0])" }
    return ($reply -join [Environment]::NewLine)
}
$required = @('Caller','Kind','Owner','Member','From','Value')
$allowed = $required + @('CallerModule','OwnerModule','FromID')
$lookup = @('find-reads',$Package,$Revision)
if (!$Requests.Count) { throw '요청이 없습니다.' }
foreach ($request in $Requests) {
    foreach ($key in $required) {
        if (!$request.ContainsKey($key)) { throw "필수 조건이 빠졌습니다. $key" }
    }
    foreach ($key in $request.Keys) {
        if ($key -notin $allowed -or $request[$key] -isnot [string]) { throw "조건 이름이나 형식을 확인하세요. $key" }
        if ($key -ne 'Value' -and ($request[$key] -match '^-' -or [string]::IsNullOrWhiteSpace($request[$key]))) {
            throw "이름 또는 번호가 필요합니다. $key"
        }
    }
    if ($request.Kind -cnotin @('field','input') -or $request.Value -cnotmatch '\A(?:0|-?[1-9][0-9]*)\z') {
        throw '대상은 field 또는 input, 고정할 값은 십진 정수 문자열이어야 합니다.'
    }
    if ($lookup.Count -gt 3) { $lookup += '--and' }
    $lookup += @($request.Caller,$request.Kind,$request.Owner,$request.Member)
    if ($request.ContainsKey('CallerModule')) { $lookup += @('--module',$request.CallerModule) }
    if ($request.ContainsKey('OwnerModule')) { $lookup += @('--owner-module',$request.OwnerModule) }
}
$answer = Invoke-OmnisQuery $lookup | ConvertFrom-Json
if ($answer.revision -cne $Revision) { throw '조회 판본이 다릅니다.' }
$rows = @(if ($Requests.Count -eq 1) { $answer } else { $answer.queries })
if ($rows.Count -ne $Requests.Count) { throw '조회 응답 수가 일치하지 않습니다.' }
$changes = @()
$previous = ''
for ($i = 0; $i -lt $rows.Count; $i++) {
    $row = $rows[$i]
    $request = $Requests[$i]
    $reason = $row.status
    if ($reason -ceq 'unique') {
        if ($row.count -ne 1 -or $row.type -cne 'integer') { $reason = 'type' }
        elseif (![string]::Equals($row.from,$request.From.Normalize(),[StringComparison]::Ordinal)) { $reason = 'source' }
        elseif ($request.ContainsKey('FromID') -and $row.old -cne $request.FromID) { $reason = 'source-id' }
    }
    if ($reason -cne 'unique') {
        return [pscustomobject]@{status='hold'; request=$i+1; reason=$reason; revision=$Revision}
    }
    $site = if ($previous -ceq $row.statement) { '=' } else { $row.statement }
    $changes += @($site,[string]$row.index,$row.old,'int',$request.Value)
    $previous = $row.statement
}
$arguments = @($Package,$Revision,$Destination) + $changes
$candidate = Invoke-OmnisQuery (@('edit-reads') + $arguments)
$proof = Invoke-OmnisQuery (@('verify-reads') + $arguments) | ConvertFrom-Json
if (!$proof.verified -or $proof.count -ne $Requests.Count -or $proof.revision -cne $candidate) {
    throw '후보의 구조 또는 판본이 일치하지 않습니다.'
}
return [pscustomobject]@{status='verified'; count=$proof.count; revision=$candidate}
