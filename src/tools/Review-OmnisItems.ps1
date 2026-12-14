#requires -Version 7.3
# An editor may pass only Proposed from a model. All other fields belong to
# its explicit user selection. This helper has no storage or execution verb.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Lock,
    [Parameter(Mandatory)][string[]]$Library,
    [Parameter(Mandatory)][string]$ModuleAlias,
    [Parameter(Mandatory)][string]$FunctionName,
    [string]$Session,
    [switch]$Preview,
    [object]$Old,
    [object]$New,
    [object]$At,
    [object]$Proposed
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$PSNativeCommandUseErrorActionPreference = $false
$tool = Join-Path $PSScriptRoot 'omnis.exe'
if (!$ModuleAlias -or !$FunctionName -or $ModuleAlias.Contains(':') -or $FunctionName.Contains(':')) {
    throw 'E_SCOPE. Select a module alias and a simple name.'
}
$key = $ModuleAlias + '::' + $FunctionName
if ($PSBoundParameters.ContainsKey('Proposed') -and
    ($Proposed -isnot [string] -or ![string]::Equals($Proposed,$key,[StringComparison]::Ordinal))) {
    throw 'E_SCOPE. The proposed target differs from the selected one.'
}
if ($Preview) {
    foreach ($n in @($Old,$New)) {
        if ($n -isnot [string] -or $n -cnotmatch '\A(?:0|-?[1-9][0-9]*)\z') {
            throw 'E_INTEGER. Quote both signed decimal integers exactly.'
        }
    }
    if ($Session -cnotmatch '\A[a-f0-9]{64}\z') { throw 'E_SESSION. Select the current project first.' }
    if ($PSBoundParameters.ContainsKey('At') -and ($At -isnot [string] -or $At -cnotmatch '\A[1-9][0-9]*\z')) {
        throw 'E_INDEX. Quote a positive position.'
    }
} elseif ($PSBoundParameters.ContainsKey('Old') -or $PSBoundParameters.ContainsKey('New') -or
          $PSBoundParameters.ContainsKey('At')) { throw 'E_MODE. Lookup does not accept change fields.' }
$params = @((Resolve-Path -LiteralPath $Source).ProviderPath,'--lock',(Resolve-Path -LiteralPath $Lock).ProviderPath)
foreach ($file in $Library) { $params += @('--library',(Resolve-Path -LiteralPath $file).ProviderPath) }
$encoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $lookup = @($params) + @('--alias',$ModuleAlias)
    if ($PSBoundParameters.ContainsKey('Session')) {
        if ($Session -cnotmatch '\A[a-f0-9]{64}\z') { throw 'E_SESSION' }
        $lookup += @('--session',$Session)
    }
    $view = & $tool items @lookup | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $view.format -cne 'omnis-items/1') { throw 'E_LOOKUP' }
    $rows = @($view.rows | Where-Object {
        [string]::Equals($_.alias,$ModuleAlias,[StringComparison]::Ordinal) -and
        [string]::Equals($_.function,$FunctionName,[StringComparison]::Ordinal)
    })
    if (!$rows.Count) { throw 'E_MISSING. No matching list.' }
    if ($rows.Count -ne 1) { throw 'E_AMBIGUOUS. Select a statement in the full view.' }
    $row = $rows[0]
    if (!$Preview) {
        [ordered]@{ target=$key; site=$row.site; length=$row.length; session=$view.session } | ConvertTo-Json -Compress
        return
    }
    $request = @($params) + @('--session',$Session,'--set',[string]$row.site,$Old,$New)
    if ($PSBoundParameters.ContainsKey('At')) { $request += @('--at',$At) }
    $plan = & $tool preview-items @request | ConvertFrom-Json -Depth 40
    if ($LASTEXITCODE -ne 0 -or $plan.format -cne 'omnis-item-plan/1' -or
        $plan.session -cne $Session -or $plan.changes.Count -ne 1 -or
        $plan.changes[0].statement.id -cne $row.statement.id -or
        $plan.changes[0].old -cne $Old -or $plan.changes[0].new -cne $New) { throw 'E_PLAN' }
    $change = $plan.changes[0]
    [ordered]@{target=$key; site=$row.site; position=$change.position; old=$Old; new=$New;
               affected=$plan.affectedRoots.Count; ticket=$plan.ticket} | ConvertTo-Json -Compress
} finally {
    [Console]::OutputEncoding = $encoding
}
