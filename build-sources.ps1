#requires -Version 7.3
[CmdletBinding(DefaultParameterSetName='Bootstrap')]
param([string]$Destination,
    [Parameter(ParameterSetName='Bootstrap')][string]$Prepared,
    [Parameter(ParameterSetName='Bootstrap')][switch]$BootstrapRules,
    [Parameter(ParameterSetName='Compiler',Mandatory)][ValidateNotNullOrEmpty()][string]$FromCompiler,
    [switch]$RegionFaultTests,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'),
    [switch]$WithSourceTools)

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$root=$PSScriptRoot
$source=Join-Path $root 'src'
$zig=(Get-Item -LiteralPath $ZigPath).FullName
if (!$Destination) { $Destination=Join-Path $root ('build/sources/'+[guid]::NewGuid().ToString('N')) }
$dest=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (Test-Path -LiteralPath $dest) { throw 'E_BUILD_EXISTS 새 출력 폴더를 지정하세요.' }
$null=New-Item -ItemType Directory -Path $dest

function Assert-OmnisApproval([string]$List,[string]$Id) {
    $approved=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($line in [IO.File]::ReadAllLines((Join-Path $source "assembly/$List"))) {
        if ($line -cnotmatch '\A[0-9a-f]{64}\z' -or !$approved.Add($line)) {
            throw 'E_BOOTSTRAP_POLICY 초기 제작 판본 목록에 잘못된 지문 또는 중복이 있습니다.'
        }
    }
    if (!$approved.Contains($Id)) {
        throw "E_BOOTSTRAP_ID 등록되지 않은 초기 제작 판본입니다. 지문 $Id. 초기 입력을 지정하지 않고 새로 빌드하세요."
    }
}

$standalone=$PSBoundParameters.ContainsKey('FromCompiler')
if ($standalone) {
    # Check before copying. Run the checked bytes in the new folder, without
    # inheriting any other files or policies from the compiler's directory.
    $previous=Join-Path $dest 'start.exe'
    $candidate=[IO.File]::OpenRead((Get-Item -LiteralPath $FromCompiler).FullName)
    try {
        $hostId=(Get-FileHash -InputStream $candidate).Hash.ToLowerInvariant()
        Assert-OmnisApproval 'approved-compilers.sha256' $hostId
        $candidate.Position=0
        $copy=[IO.File]::Open($previous,'CreateNew','Write','None')
        try { $candidate.CopyTo($copy) } finally { $copy.Dispose() }
    } finally { $candidate.Dispose() }
} else {
    # The bootstrap builds the verified generator and rule images. Its historical
    # diagnostic, side and trace drivers are never evaluated by this build.
    if (!$Prepared) {
        $Prepared=Join-Path $dest 'base'
        $null=& (Join-Path $root 'build-pages.ps1') -Destination $Prepared -ZigPath $zig
    }
    $base=(Get-Item -LiteralPath $Prepared).FullName
    $meta=Get-Content -Raw -LiteralPath (Join-Path $base 'rebuild.json') | ConvertFrom-Json -AsHashtable
    if ($meta.format -cne 'omnis-source-build/1' -or $meta.generations -ne 2) { throw 'E_BOOTSTRAP_FORMAT' }
    # Bind paths as well as hashes before executing a cached compiler. The JSON
    # formatting, the local cache path and the COFF timestamp are not identities.
    [string[]]$keys=$meta.verified.Keys
    [Array]::Sort($keys,[StringComparer]::Ordinal)
    $pairs=foreach ($key in $keys) { $key+'='+$meta.verified[$key] }
    $bytes=[Text.Encoding]::UTF8.GetBytes(($pairs -join [char]10))
    $bootstrap=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
    Assert-OmnisApproval 'approved-bases.sha256' $bootstrap
    $hostId=$meta.verified['omnis.exe']
    foreach ($name in 'first','second') {
        $work=Join-Path $base $name
        foreach ($item in $keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $work $item)).Hash -ne $meta.verified[$item]) {
                throw "E_INPUT $name $item"
            }
        }
    }
}

# Explicit import boundary. No -I path into the prepared tree. In particular
# its compiler.c, gates_front.inc, core_execute.inc and embedded.o are unused.
$bootstrapImports=@(
    'address_id.h','component_ids.h','gate_words.h','generated_fields.h',
    'generator.obc','profile.obc','contracts.obc','quantities.obc','spans.obc','contrast.obc',
    'logic.obc','relocation.obc','doctor.obc'
)
$flags=@('cc','-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0')

function Get-OmnisRuleHash($Stage,$ImageName,$Symbol,$Expected) {
    $hash=(Get-FileHash -LiteralPath (Join-Path $Stage $ImageName)).Hash.ToLowerInvariant()
    if ($hash -cne $Expected) { throw "E_RULE_HASH $Symbol" }
    return $hash
}

function Build-OmnisRunner([string]$Output,[string[]]$ExtraIncludes) {
    & $zig @runnerFlags '-s' @ExtraIncludes @runnerOptions @sources $object -municode -lnormaliz -lbcrypt -o $Output
    if ($LASTEXITCODE) { throw "E_COMPILE $Output" }
}

$oldLocal=$env:ZIG_LOCAL_CACHE_DIR
$oldGlobal=$env:ZIG_GLOBAL_CACHE_DIR
$guard=$null
$probeGuard=$null
$planGuard=$null
$compiling=[Collections.Generic.List[IO.FileStream]]::new()
try {
    if ($standalone) {
        $guard=[IO.File]::OpenRead($previous)
        if ((Get-FileHash -InputStream $guard).Hash -ne $hostId) { throw 'E_INPUT start.exe' }
    }
    $env:ZIG_GLOBAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/local'
    $runnerFlags=$flags+@('-std=c23')
    $probeSource=Join-Path $source 'assembly/읽기검사.omni'
    . (Join-Path $source 'assembly/compiler-inputs.ps1')
    . (Join-Path $source 'assembly/source-rules.ps1')
    $probeGuard=[IO.File]::OpenRead($probeSource)
    $probeId=(Get-FileHash -InputStream $probeGuard).Hash
    $planFile='assembly/컴파일입력.omni'
    $planGuard=[IO.File]::OpenRead((Join-Path $source $planFile))
    $planRecord=[ordered]@{manifest=[ordered]@{};images=[ordered]@{}}
    $chosenPlan=$null
    $stages=@('first','second')
    if (!$BootstrapRules -and !$standalone) { $stages=@('bridge')+$stages }
    $results=foreach ($name in $stages) {
        $stage=Join-Path $dest $name
        $null=New-Item -ItemType Directory -Path $stage
        $direct=!$BootstrapRules -and $name -ne 'bridge'
        $imports=@()
        if ($direct) {
            $tool=$previous
            $groupsId='ac9c8b46066074c08c07ad3fb2686303f67ee777db91708e66e7045412ae7a55'
            $scopeId='c771ed874384138257dc24d2193c3e1e3303203a7bf9f34321e4a24ff51b5fd5'
            $rules=New-OmnisSourceRules $tool $stage (Join-Path $dest "$name-parts")
            if ($name -eq 'first') { $renew=$rules }
            elseif (![StringComparer]::Ordinal.Equals((ConvertTo-Json $renew -Depth 8 -Compress),
                                                      (ConvertTo-Json $rules -Depth 8 -Compress))) {
                throw 'E_RULE_GENERATION 두 세대의 원문 제작 순서, 입력 또는 결과가 다릅니다.'
            }
        } else {
            $work=Join-Path $base $(if ($name -eq 'bridge') { 'first' } else { $name })
            $imports=$bootstrapImports
            foreach ($item in $imports) {
                [IO.File]::Copy((Join-Path $work $item),(Join-Path $stage $item))
            }
            $tool=Join-Path $work 'omnis.exe'
            $groupsId='a3b76693558ceef5e6ca6bed53eb123cd3149face3050e0e80a939ec7fadde36'
            $scopeId='cf9af99de711907e511c53d21d3c57d33d343c2c8948bfef2c634e1b396763d4'
            # The historical bootstrap cannot read the current assembly plan.
            $null=& $tool build (Join-Path $source 'stdlib/groups/모으기.omni') (Join-Path $stage '모으기.obc')
            if ($LASTEXITCODE) { throw 'E_RULE_BUILD groups' }
            $null=& $tool build (Join-Path $source 'values/관찰범위.omni') (Join-Path $stage 'scope.obc')
            if ($LASTEXITCODE) { throw 'E_RULE_BUILD scope' }
        }
        $groups=Get-OmnisRuleHash $stage '모으기.obc' 'groups' $groupsId
        $scope=Get-OmnisRuleHash $stage 'scope.obc' 'scope' $scopeId
        $object=Join-Path $stage 'embedded.o'
        New-OmnisProgram $tool $stage $planRecord.manifest 'input-reader' $planFile
        $reader=Join-Path $stage 'input-reader.obc'
        $readerGuard=[IO.File]::OpenRead($reader)
        try {
            $planRecord.images[$name]=(Get-FileHash -InputStream $readerGuard).Hash
            $selection=Read-OmnisCompilerPlan $tool $reader
            $planJson=ConvertTo-Json $selection -Compress
            if ($null -ne $chosenPlan -and ![StringComparer]::Ordinal.Equals($chosenPlan,$planJson)) {
                throw 'E_INPUT_PLAN_GENERATION'
            }
            $chosenPlan=$planJson
            $units=$selection.units
            $dataUnit=$selection.data
            $includes=$selection.includes
            $headers=foreach ($part in $includes) { '-I'+(Join-Path $source $part) }
            $sources=foreach ($file in $units) { Join-Path $source $file }
            $runnerOptions=@("-I$stage")+@($headers)+@('-DOMNIS_PORTABLE=1','-DOMNIS_SOURCE_COMPILER=1',
                "--embed-dir=$stage",('-DOM_GROUPS_DIGEST="'+$groups+'"'),('-DOM_SCOPE_DIGEST="'+$scope+'"'))
            $dataOptions=$flags+@('-std=c23',"--embed-dir=$stage","-I$source","-I$source/bootstrap/portable")
            $plans=@(
                @{units=$units;options=$runnerFlags+$runnerOptions}
                @{units=@($dataUnit);options=$dataOptions}
            )
            $scan=Get-OmnisCompilerInputs $zig $source $stage $plans ($bootstrapImports+@('모으기.obc','scope.obc')) $tool $reader $compiling
        } finally { $readerGuard.Dispose() }
        if ($name -eq 'bridge') { $bridgeInputs=$scan }
        elseif ($name -eq 'first') { $inputs=$scan }
        elseif (![StringComparer]::Ordinal.Equals((ConvertTo-Json $scan -Depth 5 -Compress),
                                                  (ConvertTo-Json $inputs -Depth 5 -Compress))) {
            throw 'E_INPUT_GENERATION 두 세대의 컴파일 입력이 다릅니다.'
        }
        & $zig @dataOptions -c (Join-Path $source $dataUnit) -o $object
        if ($LASTEXITCODE) { throw "E_EMBED $name" }
        $exe=Join-Path $stage 'omnis.exe'
        Build-OmnisRunner $exe @()
        if ($RegionFaultTests -and $name -eq 'second') {
            Build-OmnisRunner (Join-Path $dest 'region-faults.exe') @("-I$root/tests/region-faults",'-DOMNIS_TEST_FILE_READS=1')
        }
        foreach ($handle in $compiling) { $handle.Dispose() }
        $compiling.Clear()
        $doctor=& $exe doctor --json | ConvertFrom-Json
        if ($LASTEXITCODE -or !$doctor.ok -or $doctor.engine -cne 'omnis') { throw "E_ENGINE $name" }
        # Exercise the parser, writer, decoder and runtime together. Even two
        # identical executables can carry the same out-of-date instruction table.
        $probe=Join-Path $stage 'read-check.obc'
        $null=& $exe build $probeSource $probe
        if ($LASTEXITCODE) { throw "E_ENGINE_BUILD $name" }
        $length=& $exe run $probe 주함수 --read-file $probe
        if ($LASTEXITCODE -or $length -cne '성공(성공(1))') { throw "E_ENGINE_READ $name" }
        $probeHash=(Get-FileHash -LiteralPath $probe).Hash
        $previous=$exe
        if ($name -eq 'bridge') {
            $bridge=[ordered]@{compiler=(Get-FileHash -LiteralPath $exe).Hash;imports=$imports;staged=$bridgeInputs.staged}
            continue
        }
        if ($direct) {
            $builtins=& $exe builtins | ConvertFrom-Json -AsHashtable
            if ($LASTEXITCODE -or $builtins['generator.obc'] -cne $rules.receipt.files['generator.obc'] -or
                $builtins['contracts.obc'] -cne $rules.receipt.files['contracts.obc']) { throw "E_BUILTINS $name" }
        }
        if ($name -eq 'first') { $firstProbe=$probeHash }
        elseif ($probeHash -cne $firstProbe) { throw 'E_ENGINE_PROBE' }
        (Get-FileHash -LiteralPath $exe).Hash
    }
    if ($results.Count -ne 2 -or $results[0] -cne $results[1]) { throw 'E_REPRODUCE' }
    $summary=[ordered]@{
        format='omnis-trace-build/1'
        compiler=$results
        readCheck=[ordered]@{source=$probeId;image=$firstProbe}
        inputPlan=$planRecord
        host=$hostId
        imports=$imports
        units=$units+@($dataUnit)
        includes=$includes
        groups=$groups
        scope=$scope
    }
    if (!$standalone) { $summary.bootstrap=$bootstrap }
    if (!$BootstrapRules -and !$standalone) {
        if ((ConvertTo-Json $bridgeInputs.current -Compress) -cne (ConvertTo-Json $inputs.current -Compress)) {
            throw 'E_BRIDGE_INPUT'
        }
        $summary.bridge=$bridge
    }
    if (!$BootstrapRules) { $summary.renew=$renew }
    foreach ($key in $inputs.Keys) { $summary[$key]=$inputs[$key] }
    # Preserve the published per-component hash names for external audits.
    $components=[ordered]@{
        virtBoot='targets/virt/boot.inc'
        virtEntryInputs='targets/virt/entry_inputs.inc'
        virtBuild='targets/virt/build.inc'
        virtOptions='targets/virt/options.inc'
        virtTasks='targets/virt/tasks.inc'
        virtChannelIR='targets/virt/channel_ir.inc'
        virtChannels='targets/virt/channels.inc'
        virtRecords='targets/virt/records.inc'
        virtRecordFrames='targets/virt/record_frames.inc'
        virtRecordBits='targets/virt/record_bits.inc'
        virtRecordTransfer='targets/virt/record_transfer.inc'
        virtFile='targets/virt/file.inc'
        virtDisk='targets/virt/disk.inc'
        virtListIR='targets/virt/list_ir.inc'
        virtListCode='targets/virt/list_code.inc'
        virtListMemory='targets/virt/list_memory.inc'
        virtListReserve='targets/virt/list_reserve.inc'
        virtListScan='targets/virt/list_scan.inc'
        virtLists='targets/virt/lists.inc'
        virtOutput='targets/virt/output.inc'
        virtInput='targets/virt/input.inc'
        virtHistory='targets/virt/history.inc'
        virtIssues='targets/virt/issues.inc'
        virtScopes='targets/virt/scopes.inc'
        virtTickets='targets/virt/tickets.inc'
        virtRoots='targets/virt/roots.inc'
        virtReuse='targets/virt/reuse.inc'
        region='trace/region.inc'
        frames='trace/region_frames.inc'
        output='trace/region_output.inc'
        memory='trace/memory_budget.inc'
        memoryCli='trace/memory_cli.inc'
        inputs='trace/value_inputs.inc'
        sources='trace/value_sources.inc'
        visits='trace/visits.inc'
        emit='trace/emit_visits.inc'
        groupHost='stdlib/groups/side.inc'
        stream='stream/transform.inc'
        streamContract='stream/transform_contract.inc'
        diagnostic='values/diagnostic.inc'
        state='values/diagnostic_state.h'
        roles='values/roles.inc'
        examples='compiler/examples.inc'
        comparison='values/compare.inc'
        revision='values/revision.inc'
        rule='compiler/scalar.inc'
    }
    foreach ($key in $components.Keys) {
        if (!$inputs.current.Contains($components[$key])) { throw "E_INPUT_COMPONENT $key" }
        $summary[$key]=$inputs.current[$components[$key]]
    }
    if ($WithSourceTools) {
        . (Join-Path $source 'stream/line-program.ps1')
        $summary.lineProgram=New-OmnisLineBundle (Join-Path $dest 'second/omnis.exe') $dest
    }
    $report=ConvertTo-Json -InputObject $summary -Depth 8
    [IO.File]::WriteAllText((Join-Path $dest 'rebuild.json'),$report)
    [IO.File]::Copy((Join-Path $dest 'second/omnis.exe'),(Join-Path $dest 'omnis.exe'))
    $report
} finally {
    foreach ($handle in $compiling) { $handle.Dispose() }
    if ($probeGuard) { $probeGuard.Dispose() }
    if ($planGuard) { $planGuard.Dispose() }
    if ($guard) { $guard.Dispose() }
    $env:ZIG_GLOBAL_CACHE_DIR=$oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR=$oldLocal
}
