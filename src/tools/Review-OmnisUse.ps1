#requires -Version 7.3
# Caller supplies the scope independently. A model may supply only Proposed.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Lock,
    [Parameter(Mandatory)][string[]]$Library,
    [Parameter(Mandatory)][string[]]$UsedBy,
    [string[]]$Keep = @(),
    [string]$Session,
    [switch]$Preview,
    [object]$Proposed,
    [object]$Old,
    [object]$New,
    [object]$At
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$PSNativeCommandUseErrorActionPreference = $false
if ($Preview) {
    if ($Session -cnotmatch '\A[a-f0-9]{64}\z') { throw 'E_SESSION' }
    if ($Proposed -isnot [string] -or !$Proposed) { throw 'E_PROPOSAL' }
} else {
    foreach ($name in 'Old','New','At','Proposed') {
        if ($PSBoundParameters.ContainsKey($name)) { throw 'E_MODE' }
    }
    if ($PSBoundParameters.ContainsKey('Session') -and $Session -cnotmatch '\A[a-f0-9]{64}\z') { throw 'E_SESSION' }
}
$tool = Join-Path $PSScriptRoot 'omnis.exe'
$program = Join-Path $PSScriptRoot 'scope.obc'
$sourceFile = (Resolve-Path -LiteralPath $Source).ProviderPath
$lockFile = (Resolve-Path -LiteralPath $Lock).ProviderPath
$libs = @($Library | ForEach-Object { (Resolve-Path -LiteralPath $_).ProviderPath })
$base = @($sourceFile,'--lock',$lockFile)
foreach ($file in $libs) { $base += @('--library',$file) }
$targets = [System.Collections.Generic.List[string]]::new()
$uses = [System.Collections.Generic.List[object]]::new()
$rows = [System.Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
$encoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $first = 1
    do {
        $flags = $base + @('--context',[string]$first,'128')
        if ($Session) { $flags += @('--session',$Session) }
        $raw = & $tool items @flags
        if ($LASTEXITCODE -ne 0) { throw 'E_LOOKUP' }
        $view = $raw | ConvertFrom-Json -Depth 40
        if ($view.format -cne 'omnis-item-context/1' -or $view.session -cnotmatch '\A[a-f0-9]{64}\z' -or
            ($Session -and $Session -cne $view.session) -or $view.first -ne $first) { throw 'E_SNAPSHOT' }
        if ($first -eq 1) { $total = $view.total; $Session = $view.session }
        if ($view.total -ne $total -or ($view.moreSites -and !$view.rows.Count)) { throw 'E_PAGE' }
        foreach ($row in $view.rows) {
            if ($row.site -ne $first) { throw 'E_PAGE' }
            $address = $row.alias + '::' + $row.function
            if (!$rows.TryAdd($address,$row)) { throw 'E_DUPLICATE_NAME' }
            $targets.Add($address)
            $names = [System.Collections.Generic.List[string]]::new()
            foreach ($entry in $row.consumers) {
                if ($entry.unit -ne 0 -or !$entry.name) { throw 'E_CONSUMER' }
                $names.Add($entry.module + '::' + $entry.name)
            }
            $uses.Add($names.ToArray())
            $first++
        }
    } while ($view.moreSites)
    if ($targets.Count -ne $total) { throw 'E_PAGE' }
    # Candidate membership uses the complete dependency graph, never truncated literal values.
    $invoke = @('run',$program,'사용범위::조회',
        '--arg',(ConvertTo-Json -InputObject $targets.ToArray() -Compress),
        '--arg',(ConvertTo-Json -InputObject $uses.ToArray() -Compress -Depth 8),
        '--arg',(ConvertTo-Json -InputObject $UsedBy -Compress),
        '--arg',(ConvertTo-Json -InputObject $Keep -Compress))
    $wire = $invoke -join ' '
    if ($wire.Length+$tool.Length+([regex]::Matches($wire,'["\\]')).Count -gt 32000) { throw 'E_ARGUMENT_SIZE' }
    $answer = & $tool @invoke
    if ($LASTEXITCODE -ne 0) { throw 'E_SCOPE_ENGINE' }
    $items = ConvertFrom-Json -InputObject $answer -NoEnumerate
    if ($items -isnot [array] -or !$items.Count) { throw 'E_SCOPE_REPLY' }
    if ($items[0] -cne 'OK') {
        if ($items.Count -eq 1 -and $items[0] -cmatch '\AE_[A-Z_]+\z') { throw $items[0] }
        throw 'E_SCOPE_REPLY'
    }
    $found = @($items | Select-Object -Skip 1)
    foreach ($address in $found) {
        if (!$rows.ContainsKey($address)) { throw 'E_SCOPE_REPLY' }
    }
    if (!$Preview) {
        $state = if (!$found.Count) { 'none' } elseif ($found.Count -eq 1) { 'unique' } else { 'many' }
        [ordered]@{ status=$state; session=$Session; candidates=$found; total=$total; saved=$false } |
            ConvertTo-Json -Compress
        return
    }
    if (!$found.Count) { throw 'E_NO_MATCH' }
    if ($found.Count -ne 1) { throw 'E_AMBIGUOUS' }
    if (![string]::Equals($found[0],$Proposed,[StringComparison]::Ordinal)) { throw 'E_SCOPE' }
    $selected = $rows[$found[0]]
    $params = @{ Source=$sourceFile; Lock=$lockFile; Library=$libs; Session=$Session;
        ModuleAlias=$selected.alias; FunctionName=$selected.function; Proposed=$Proposed;
        Preview=$true; Old=$Old; New=$New }
    if ($PSBoundParameters.ContainsKey('At')) { $params.At=$At }
    $plan = & (Join-Path $PSScriptRoot 'Review-OmnisItems.ps1') @params | ConvertFrom-Json
    if (![string]::Equals($plan.target,$Proposed,[StringComparison]::Ordinal) -or
        $plan.site -ne $selected.site -or ($params.ContainsKey('At') -and [string]$plan.position -cne $At)) {
        throw 'E_PLAN'
    }
    [ordered]@{ status='review'; saved=$false; session=$Session; usedBy=$UsedBy; keep=$Keep;
        consumers=$uses[$selected.site-1]; proposal=$plan } | ConvertTo-Json -Compress -Depth 8
} finally {
    [Console]::OutputEncoding = $encoding
}
