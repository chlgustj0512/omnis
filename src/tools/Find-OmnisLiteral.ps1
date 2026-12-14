#requires -Version 7.3
# This optional adapter is shipped next to omnis.exe and the checked search helper.
# The source under inspection goes through layout only. Never execute its code.
param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][guid]$FunctionId,
    [Parameter(Mandatory)][object]$Literal
)
$ErrorActionPreference = 'Stop'
if ($Literal -isnot [string] -or $Literal -cnotmatch '\A[0-9b]+\z') {
    throw "E_LITERAL. Quote the exact spelling, e.g. -Literal '0b11' or -Literal '37'."
}
$tool = Join-Path $PSScriptRoot 'omnis.exe'
$helper = Join-Path $PSScriptRoot 'literal.obc'
$file = (Resolve-Path -LiteralPath $Source).ProviderPath
$originalEncoding = [Console]::OutputEncoding
$PSNativeCommandArgumentPassing = 'Standard'
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $menu = & $tool layout $file --signatures $FunctionId | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $menu.format -cne 'omnis-signatures/1') { throw 'E_INDEX' }
    if (!$menu.kept) { throw 'E_OMITTED' }
    $rows = foreach ($entry in $menu.types) {
        if ($entry[1] -cmatch '\Abits<([1-9][0-9]?)>\z') {
            $width = [int]$Matches[1]
            $id = [int]$entry[0]
            if ($width -le 64 -and $id -ge 6 -and $id -lt 4096) {
                "비트자료(번호:$id,폭:$width)"
            } else { throw 'E_TYPES' }
        }
    }
    $table = '[' + ($rows -join ',') + ']'
    $raw = ConvertTo-Json -InputObject $Literal -Compress
    $reply = & $tool run $helper 고정검색 --arg $raw --arg $table
    if ($LASTEXITCODE -ne 0 -or $reply -cnotmatch '\A성공\(([1-9][0-9]*)\)\z') { throw "E_CONDITION $reply" }
    $type = [int]$Matches[1]
    $result = & $tool layout $file --find $FunctionId $menu.session $type '[]' $Literal
    if ($LASTEXITCODE -ne 0) { throw 'E_LOOKUP' }
    $result
} finally {
    [Console]::OutputEncoding = $originalEncoding
}
