# Build inputs for the current compiler. The earlier compiler only supplies
# its executable. Nothing in its folder is used as source or as a recipe.
function Write-OmnisTableHeader($Tool,$Stage,$Program,$Function,$Argument,$Name,$Expected) {
    $value=ConvertTo-Json -InputObject $Argument -Depth 3 -Compress
    $lines=& $Tool run $Program $Function --arg $value
    if ($LASTEXITCODE) { throw "E_TABLE_RUN $Name" }
    # A successful table ends in LF. run adds its own line terminator.
    if ($lines -is [string] -and $lines.StartsWith('E_')) { throw $lines }
    $path=Join-Path $Stage $Name
    $bytes=[Text.Encoding]::UTF8.GetBytes(($lines -join [char]10))
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $Expected) {
        throw "E_BOARD_TABLE $Name"
    }
    [IO.File]::WriteAllBytes($path,$bytes)
    if ((Get-FileHash -LiteralPath $path).Hash -ne $Expected) { throw "E_BOARD_TABLE $Name" }
}

function Get-OmnisComponentInputs($Tool,$Stage,$Program) {
    # The pinned program owns order, versions and names. Only read local
    # component files, and never run an observed image to determine its identity.
    $rows=& $Tool run $Program 구성입력 | ConvertFrom-Json -NoEnumerate
    if ($LASTEXITCODE) { throw 'E_COMPONENT_LIST' }
    foreach ($row in $rows) {
        if ($row.Count -ne 4 -or $row[0] -cnotmatch '\A[a-z]+\.obc\z' -or $row[1] -cnotmatch '\A[가-힣]+\z') {
            throw 'E_COMPONENT_RULE'
        }
        $path=Join-Path $Stage $row[0]
        ,@($row[0],[string](Get-Item -LiteralPath $path).Length,(Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant())
    }
}

function New-OmnisProgram($Tool,$Stage,$Manifest,$Name,$File) {
    $path=Join-Path $source $File
    $Manifest[$File]=(Get-FileHash -LiteralPath $path).Hash
    $inputs=@($path)
    if ($File.EndsWith('.omapp')) {
        $inputs=@('--inputs',$path)
        $list=& $Tool read-source @inputs | ConvertFrom-Json
        if ($LASTEXITCODE -or $list.format -cne 'omnis-source-paths/1') { throw "E_RULE_LIST $File" }
        foreach ($item in $list.sources) {
            $key=[IO.Path]::GetRelativePath($source,$item.path).Replace('\','/')
            if ($key.StartsWith('../') -or [IO.Path]::IsPathRooted($key)) { throw "E_RULE_PATH $key" }
            $Manifest[$key]=(Get-FileHash -LiteralPath $item.path).Hash
        }
    }
    $null=& $Tool build @inputs (Join-Path $Stage "$Name.obc")
    if ($LASTEXITCODE) { throw "E_RULE_BUILD $File" }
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
    if ($tableId -cne 'dafebbefaf146018915626a4ed0236d82aafbcefaff96fc7f74d6010190d0327') { throw 'E_BOARD_PROGRAM' }
    $plan=& $Tool run $tables 제작목록 | ConvertFrom-Json -NoEnumerate
    if ($LASTEXITCODE -or !$plan) { throw 'E_RULE_LIST' }
    foreach ($row in $plan) {
        if ($row.Count -ne 2 -or $row[0] -cnotmatch '\A[a-z가-힣]+\z' -or
            $row[1] -cnotmatch '\A(?:[a-z0-9가-힣_-]+/)*[a-z0-9가-힣_-]+\.om(?:ni|app)\z') {
            throw 'E_RULE_PATH'
        }
        $name,$file=$row
        if (Test-Path -LiteralPath (Join-Path $Stage "$name.obc")) { throw "E_RULE_DUPLICATE $name" }
        $programs[$name]=$file
        New-OmnisProgram $Tool $Stage $manifest $name $file
    }
    $observed=@(Get-OmnisComponentInputs $Tool $Stage $tables)
    Write-OmnisTableHeader $Tool $Stage $tables '구성표' $observed 'component_ids.h' '4b37d63aac4c7c4a9d747b669f7962b78176d601f7b294a17991d0a1d1f5743c'
    foreach ($table in @(
        @('주소표','relocation.obc','address_id.h','7ab3fece3e2122916d52f522c53c747b76ab4c24076b07785915f9625b59e5b4'),
        @('회로표','rules.obc','gate_words.h','1ebbca4ebace188eb4b0aaa5e025e823118640dd9d9d37bb141a83de33e530de'),
        @('명령표','fields.obc','generated_fields.h','09bf767412071a136626cb86d0549e8a8d84a28c0bb8ba4c9f0ef2f0d86d07ab')
    )) {
        $id=(Get-FileHash -LiteralPath (Join-Path $Stage $table[1])).Hash.ToLowerInvariant()
        Write-OmnisTableHeader $Tool $Stage $tables $table[0] $id $table[2] $table[3]
    }
    [ordered]@{receipt=$receipt;manifest=$manifest;programs=$programs;tables=$tableId}
}
