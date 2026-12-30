# Load once for both generations. Only fixed names in this script select
# destinations. The policy supplies expected digests, never paths.
$omnisTablePins=Import-PowerShellDataFile -LiteralPath (Join-Path $PSScriptRoot 'approved-tables.psd1')

# PowerShell string comparisons can ignore invisible characters. Accept
# only a single canonical digest at the point where the stage needs it.
function Assert-OmnisTableDigest($Pins,[string]$Name,[string]$Digest,[string]$Failure) {
    $expected=$Pins[$Name]
    if ($expected -isnot [string] -or $expected -cnotmatch '\A[0-9a-f]{64}\z') { throw "E_TABLE_POLICY $Name" }
    if ($Digest -ne $expected) { throw $Failure }
}

function Invoke-OmnisTableData([string]$Tool,[string[]]$Parameters) {
    # Pass nested lists as individual arguments. Legacy native argument
    # handling can drop the quotes around names and numeric strings.
    $start=[Diagnostics.ProcessStartInfo]::new($Tool)
    $start.UseShellExecute=$false
    $start.CreateNoWindow=$true
    $start.RedirectStandardOutput=$true
    $start.StandardOutputEncoding=[Text.UTF8Encoding]::new($false,$true)
    foreach ($item in $Parameters) { $start.ArgumentList.Add($item) }
    $process=[Diagnostics.Process]::Start($start)
    try {
        $text=$process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        if ($process.ExitCode) { throw 'E_TABLE_RUN' }
        $text
    } finally { $process.Dispose() }
}

function Get-OmnisObservations($Stage,$Names) {
    foreach ($name in $Names) {
        if ($name -isnot [string] -or $name -cnotmatch '\A[a-z]+\.obc\z') { throw 'E_COMPONENT_RULE' }
        $file=[IO.File]::OpenRead((Join-Path $Stage $name))
        try { ,@($name,[string]$file.Length,(Get-FileHash -InputStream $file).Hash.ToLowerInvariant()) }
        finally { $file.Dispose() }
    }
}

function Write-OmnisHeaders($Stage,$Rows,[switch]$Bootstrap) {
    # Never let a returned path select a destination. Validate the entire
    # group before creating any header, including the final LF in each hash.
    $pins=if ($Bootstrap) { $omnisTablePins.Bootstrap } else { $omnisTablePins.Current }
    $names='component_ids.h','address_id.h','gate_words.h','generated_fields.h'
    if ($Rows -isnot [array]) { throw 'E_BOARD_TABLE' }
    if ($Rows.Count -eq 1 -and $Rows[0] -is [array] -and $Rows[0].Count -eq 1 -and
        $Rows[0][0] -is [string] -and $Rows[0][0] -cmatch '\AE_') { throw $Rows[0][0] }
    if ($Rows.Count -ne $names.Count) { throw 'E_BOARD_TABLE' }
    $ready=@{}
    foreach ($name in $names) {
        $row=$Rows[$ready.Count]
        if ($row -isnot [array] -or $row.Count -ne 2 -or $row[0] -isnot [string] -or
            ![StringComparer]::Ordinal.Equals($row[0],$name) -or $row[1] -isnot [string]) { throw "E_BOARD_TABLE $name" }
        $bytes=[Text.Encoding]::UTF8.GetBytes($row[1])
        $stream=[IO.MemoryStream]::new($bytes,$false)
        try { $digest=(Get-FileHash -InputStream $stream).Hash }
        finally { $stream.Dispose() }
        Assert-OmnisTableDigest $pins $name $digest "E_BOARD_TABLE $name"
        if (Test-Path -LiteralPath (Join-Path $Stage $name)) { throw "E_BOARD_TABLE $name" }
        $ready[$name]=$bytes
    }
    foreach ($name in $names) {
        $file=[IO.File]::Open((Join-Path $Stage $name),'CreateNew','ReadWrite','None')
        try {
            $file.Write($ready[$name],0,$ready[$name].Length)
            $file.Position=0
            Assert-OmnisTableDigest $pins $name (Get-FileHash -InputStream $file).Hash "E_BOARD_TABLE $name"
        } finally { $file.Dispose() }
    }
}
