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
    $pins=if ($Bootstrap) {
        [ordered]@{
            'component_ids.h'='95880367f91f39a57103456a9b14c3f10e0b9059ad8a96109b49547e0d18d15c'
            'address_id.h'='c508317f036fd6c69b482341625ec7bd9422c33fc2bdc469473f098bd0e0571f'
            'gate_words.h'='790d5be19aa81ea852250d057387a87be499d9cb2942fd7fa6ef3d54376d9529'
            'generated_fields.h'='e198e3e8d0fcb041f32938fc0ef5bb551c0dd88e9398c7b6c19a0069a4168696'
        }
    } else {
        [ordered]@{
            'component_ids.h'='ce4ebf3679f812ad0ad3abd8b2ca688e0f4e8d64d5012e647b33eb9459f4cf36'
            'address_id.h'='7ab3fece3e2122916d52f522c53c747b76ab4c24076b07785915f9625b59e5b4'
            'gate_words.h'='1ebbca4ebace188eb4b0aaa5e025e823118640dd9d9d37bb141a83de33e530de'
            'generated_fields.h'='09bf767412071a136626cb86d0549e8a8d84a28c0bb8ba4c9f0ef2f0d86d07ab'
        }
    }
    if ($Rows -isnot [array]) { throw 'E_BOARD_TABLE' }
    if ($Rows.Count -eq 1 -and $Rows[0] -is [array] -and $Rows[0].Count -eq 1 -and
        $Rows[0][0] -is [string] -and $Rows[0][0] -cmatch '\AE_') { throw $Rows[0][0] }
    if ($Rows.Count -ne $pins.Count) { throw 'E_BOARD_TABLE' }
    $ready=@{}
    foreach ($name in $pins.Keys) {
        $row=$Rows[$ready.Count]
        if ($row -isnot [array] -or $row.Count -ne 2 -or $row[0] -isnot [string] -or
            ![StringComparer]::Ordinal.Equals($row[0],$name) -or $row[1] -isnot [string]) { throw "E_BOARD_TABLE $name" }
        $bytes=[Text.Encoding]::UTF8.GetBytes($row[1])
        $stream=[IO.MemoryStream]::new($bytes,$false)
        try { $digest=(Get-FileHash -InputStream $stream).Hash }
        finally { $stream.Dispose() }
        if ($digest -ne $pins[$name] -or (Test-Path -LiteralPath (Join-Path $Stage $name))) {
            throw "E_BOARD_TABLE $name"
        }
        $ready[$name]=$bytes
    }
    foreach ($name in $pins.Keys) {
        $file=[IO.File]::Open((Join-Path $Stage $name),'CreateNew','ReadWrite','None')
        try {
            $file.Write($ready[$name],0,$ready[$name].Length)
            $file.Position=0
            if ((Get-FileHash -InputStream $file).Hash -ne $pins[$name]) { throw "E_BOARD_TABLE $name" }
        } finally { $file.Dispose() }
    }
}
