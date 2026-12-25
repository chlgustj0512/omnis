# Build inputs for the current compiler. The earlier compiler only supplies
# its executable. Nothing in its folder is used as source or as a recipe.
function Write-OmnisBoardHeader($Tool,$Stage,$Program,$Function,$Image,$Name,$Expected) {
    $id=(Get-FileHash -LiteralPath (Join-Path $Stage $Image)).Hash.ToLowerInvariant()
    $lines=& $Tool run $Program $Function --arg ('"'+$id+'"')
    if ($LASTEXITCODE) { throw "E_TABLE_RUN $Name" }
    # run prints a text value followed by a newline. The value itself
    # ends in LF, so joining the lines preserves its final empty line.
    $path=Join-Path $Stage $Name
    [IO.File]::WriteAllText($path,($lines -join [char]10))
    if ((Get-FileHash -LiteralPath $path).Hash -ne $Expected) { throw "E_BOARD_TABLE $Name" }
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

    $programs=[ordered]@{
        profile='bootstrap/lower/실행규격.omni'
        spans='bootstrap/원문구간.omni'
        quantities='tools/수량근거.omni'
        contrast='bootstrap/구별입력.omni'
        logic='bootstrap/wiring/회로출력.omni'
        relocation='주소.omapp'
        doctor='assembly.omapp'
        rules='bootstrap/gates/회로규칙.omni'
        fields='targets/rv64/명령배치.omni'
        tables='기기표.omapp'
    }
    $manifest=[ordered]@{}
    foreach ($name in $programs.Keys) {
        $file=$programs[$name]
        $path=Join-Path $source $file
        $manifest[$file]=(Get-FileHash -LiteralPath $path).Hash
        $inputs=@($path)
        if ($file.EndsWith('.omapp')) {
            $inputs=@('--inputs',$path)
            $list=& $Tool read-source @inputs | ConvertFrom-Json
            if ($LASTEXITCODE -or $list.format -cne 'omnis-source-paths/1') { throw "E_RULE_LIST $file" }
            foreach ($item in $list.sources) {
                $key=[IO.Path]::GetRelativePath($source,$item.path).Replace('\','/')
                if ($key.StartsWith('../') -or [IO.Path]::IsPathRooted($key)) { throw "E_RULE_PATH $key" }
                $manifest[$key]=(Get-FileHash -LiteralPath $item.path).Hash
            }
        }
        $null=& $Tool build @inputs (Join-Path $Stage "$name.obc")
        if ($LASTEXITCODE) { throw "E_RULE_BUILD $file" }
    }
    $check=Join-Path $Stage 'doctor.obc'
    $seal=(Get-FileHash -LiteralPath $check).Hash.ToLowerInvariant()
    if ($seal -cne '714c977a5ed8c9fefb1d7703f738eabcfe68f981ec63f2eb7b71e9617cf4003c') { throw 'E_COMPONENT_RULE' }
    $rows=& $Tool run $check 구성목록 | ConvertFrom-Json -NoEnumerate
    if ($LASTEXITCODE) { throw 'E_COMPONENT_LIST' }
    Write-OmnisManifestHeader $Stage $rows $seal

    $address=(Get-FileHash -LiteralPath (Join-Path $Stage 'relocation.obc')).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path $Stage 'address_id.h'),'#define RV_ADDRESS_ID "'+$address+'"'+[char]10)
    $tables=Join-Path $Stage 'tables.obc'
    $tableId=(Get-FileHash -LiteralPath $tables).Hash.ToLowerInvariant()
    if ($tableId -cne 'e97aba43896866a049ac138bf926d3da67ad1a8134fdfc3e64d48505360bffb6') { throw 'E_BOARD_PROGRAM' }
    Write-OmnisBoardHeader $Tool $Stage $tables '회로표' 'rules.obc' 'gate_words.h' '1ebbca4ebace188eb4b0aaa5e025e823118640dd9d9d37bb141a83de33e530de'
    Write-OmnisBoardHeader $Tool $Stage $tables '명령표' 'fields.obc' 'generated_fields.h' '09bf767412071a136626cb86d0549e8a8d84a28c0bb8ba4c9f0ef2f0d86d07ab'
    foreach ($file in 'stdlib/groups/모으기.omni','values/관찰범위.omni') {
        $manifest[$file]=(Get-FileHash -LiteralPath (Join-Path $source $file)).Hash
    }
    [ordered]@{receipt=$receipt;manifest=$manifest;programs=$programs;tables=$tableId}
}
