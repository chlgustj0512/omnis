# Build inputs for the current compiler. The earlier compiler only supplies
# its executable. Nothing in its folder is used as source or as a recipe.
# Each call checks the bytes it actually runs. This plan uses only nested
# lists of strings, with no file grants or other effects in the program.
function Invoke-OmnisTables($Tool,$Program,$Id,[string[]]$Entries,[string[]]$Arguments=@()) {
    if ($Arguments.Count -and $Entries.Count -ne 1) { throw 'E_TABLE_RUN' }
    $cases=foreach ($entry in $Entries) { '--case'; $entry }
    $batch=& $Tool run-many $Program --expect $Id @cases @Arguments | ConvertFrom-Json
    if ($LASTEXITCODE -or $batch.format -cne 'omnis-batch/1' -or $batch.imageSha256 -cne $Id -or
        $batch.results.Count -ne $Entries.Count) { throw 'E_TABLE_RUN' }
    $values=@{}
    for ($i=0; $i -lt $Entries.Count; $i++) {
        $call=$batch.results[$i]
        if (![StringComparer]::Ordinal.Equals($call.entry,$Entries[$i])) { throw 'E_TABLE_RUN' }
        $rows=ConvertFrom-Json -InputObject $call.value -NoEnumerate
        if ($rows -isnot [array] -or !$rows.Count) { throw 'E_TABLE_RUN' }
        $values[$Entries[$i]]=$rows
    }
    $values
}

function Get-OmnisObservations($Stage,$Names) {
    foreach ($name in $Names) {
        if ($name -isnot [string] -or $name -cnotmatch '\A[a-z]+\.obc\z') { throw 'E_COMPONENT_RULE' }
        $file=[IO.File]::OpenRead((Join-Path $Stage $name))
        try { ,@($name,[string]$file.Length,(Get-FileHash -InputStream $file).Hash.ToLowerInvariant()) }
        finally { $file.Dispose() }
    }
}

function Write-OmnisHeaders($Stage,$Rows) {
    # Never let a returned path select a destination. Validate the entire
    # group before creating any header, including the final LF in each hash.
    $pins=[ordered]@{
        'component_ids.h'='ce4ebf3679f812ad0ad3abd8b2ca688e0f4e8d64d5012e647b33eb9459f4cf36'
        'address_id.h'='7ab3fece3e2122916d52f522c53c747b76ab4c24076b07785915f9625b59e5b4'
        'gate_words.h'='1ebbca4ebace188eb4b0aaa5e025e823118640dd9d9d37bb141a83de33e530de'
        'generated_fields.h'='09bf767412071a136626cb86d0549e8a8d84a28c0bb8ba4c9f0ef2f0d86d07ab'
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
        if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $pins[$name] -or
            (Test-Path -LiteralPath (Join-Path $Stage $name))) { throw "E_BOARD_TABLE $name" }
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

# Hash the open stream and keep its read share until the consumer finishes.
# Opening the path again after Get-FileHash alone lets an editor replace it.
function Get-OmnisInputHash($Path,$Handles) {
    $file=[IO.File]::OpenRead($Path)
    $Handles.Add($file)
    (Get-FileHash -InputStream $file).Hash
}

function New-OmnisProgram($Tool,$Stage,$Manifest,$Name,$File) {
    $path=Join-Path $source $File
    $handles=[Collections.Generic.List[IO.FileStream]]::new()
    $pending=[ordered]@{}
    try {
        $pending[$File]=Get-OmnisInputHash $path $handles
        $inputs=@($path)
        if ($File.EndsWith('.omapp')) {
            $inputs=@('--inputs',$path)
            $list=& $Tool read-source @inputs --dependencies | ConvertFrom-Json
            if ($LASTEXITCODE -or $list.format -cne 'omnis-source-paths/1') { throw "E_RULE_LIST $File" }
            $members=$list.sources
            if ($list.lock) { $members+=@($list.lock)+$list.libraries }
            foreach ($item in $members) {
                $key=[IO.Path]::GetRelativePath($source,$item.path).Replace('\','/')
                if ($key.StartsWith('../') -or [IO.Path]::IsPathRooted($key)) { throw "E_RULE_PATH $key" }
                $pending[$key]=Get-OmnisInputHash $item.path $handles
            }
        }
        foreach ($key in $pending.Keys) {
            if ($Manifest.Contains($key) -and $Manifest[$key] -cne $pending[$key]) { throw "E_RULE_INPUT $key" }
        }
        $null=& $Tool build @inputs (Join-Path $Stage "$Name.obc")
        if ($LASTEXITCODE) { throw "E_RULE_BUILD $File" }
        foreach ($key in $pending.Keys) { $Manifest[$key]=$pending[$key] }
    } finally {
        foreach ($fileHandle in $handles) { $fileHandle.Dispose() }
    }
}

function New-OmnisSourceRules($Tool,$Stage,$Parts) {
    $receipt=& $Tool rebuild (Join-Path $source 'bootstrap') $Parts --sources | ConvertFrom-Json -AsHashtable
    if ($LASTEXITCODE -or $receipt.format -cne 'omnis-rebuild-sources/1' -or $receipt.passes -ne 2) {
        throw 'E_SOURCE_RULES'
    }
    foreach ($file in 'generator.obc','contracts.obc') {
        $target=Join-Path $Stage $file
        [IO.File]::Copy((Join-Path $Parts $file),$target)
        if ((Get-FileHash -LiteralPath $target).Hash -ne $receipt.files[$file]) { throw "E_RULE_HASH $file" }
    }

    # Only the plan itself is a fixed entry point. Verify it before asking
    # for any build inputs, including the two rules used only by the CLI.
    $manifest=[ordered]@{}
    $programs=[ordered]@{tables='기기표.omapp'}
    New-OmnisProgram $Tool $Stage $manifest 'tables' $programs.tables
    $tables=Join-Path $Stage 'tables.obc'
    $tableId=(Get-FileHash -LiteralPath $tables).Hash.ToLowerInvariant()
    if ($tableId -cne '4a520ccb24bce8cf0e1ca264b0a17bcd22cbdafdd2acfcc885260ef72911decf') { throw 'E_BOARD_PROGRAM' }
    $plan=Invoke-OmnisTables $Tool $tables $tableId @('제작목록','구성입력','표재료')
    foreach ($row in $plan.제작목록) {
        if ($row.Count -ne 2 -or $row[0] -cnotmatch '\A[a-z가-힣]+\z' -or
            $row[1] -cnotmatch '\A(?:[a-z0-9가-힣_-]+/)*[a-z0-9가-힣_-]+\.om(?:ni|app)\z') {
            throw 'E_RULE_PATH'
        }
        $name,$file=$row
        if (Test-Path -LiteralPath (Join-Path $Stage "$name.obc")) { throw "E_RULE_DUPLICATE $name" }
        $programs[$name]=$file
        New-OmnisProgram $Tool $Stage $manifest $name $file
    }
    $names=foreach ($row in $plan.구성입력) {
        if ($row.Count -ne 4 -or $row[1] -cnotmatch '\A[가-힣]+\z') { throw 'E_COMPONENT_RULE' }
        $row[0]
    }
    $observed=@(Get-OmnisObservations $Stage $names)
    $extra=@(Get-OmnisObservations $Stage $plan.표재료)
    $arguments=@('--arg',(ConvertTo-Json -InputObject $observed -Depth 3 -Compress),
                 '--arg',(ConvertTo-Json -InputObject $extra -Depth 3 -Compress))
    $headers=Invoke-OmnisTables $Tool $tables $tableId @('제작표') $arguments
    Write-OmnisHeaders $Stage $headers.제작표
    [ordered]@{receipt=$receipt;manifest=$manifest;programs=$programs;tables=$tableId}
}
