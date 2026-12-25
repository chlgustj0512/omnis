#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,[switch]$RegionFaultTests,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'),
    [switch]$WithSourceTools,[switch]$BootstrapRules)

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$root=$PSScriptRoot
$source=Join-Path $root 'src'
$zig=(Get-Item -LiteralPath $ZigPath).FullName
if (!$Destination) { $Destination=Join-Path $root ('build/sources/'+[guid]::NewGuid().ToString('N')) }
$dest=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (Test-Path -LiteralPath $dest) { throw 'E_BUILD_EXISTS 새 출력 폴더를 지정하세요.' }
$null=New-Item -ItemType Directory -Path $dest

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
# A prepared host also supplies the source reader and OBC contracts.
# Only manifests with the current instruction dictionary can be reused.
# A valid old doctor report alone does not establish that compatibility.
# The approval list belongs to this checkout, never to the supplied cache.
$policy=Join-Path $source 'assembly/approved-bases.sha256'
$approvedBases=[Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
foreach ($id in [IO.File]::ReadAllLines($policy)) {
    if ($id -cnotmatch '\A[0-9a-f]{64}\z' -or !$approvedBases.Add($id)) {
        throw 'E_BOOTSTRAP_POLICY 초기 제작 판본 목록에 잘못된 지문 또는 중복이 있습니다.'
    }
}
if (!$approvedBases.Contains($bootstrap)) {
    throw "E_BOOTSTRAP_ID 등록되지 않은 초기 제작 판본입니다. 지문 $bootstrap. 이전 캐시라면 -Prepared 없이 새로 빌드하세요."
}

# Explicit import boundary. No -I path into the prepared tree. In particular
# its compiler.c, gates_front.inc, core_execute.inc and embedded.o are unused.
$bootstrapImports=@(
    'address_id.h','component_ids.h','gate_words.h','generated_fields.h',
    'generator.obc','profile.obc','contracts.obc','quantities.obc','spans.obc','contrast.obc',
    'logic.obc','relocation.obc','doctor.obc'
)
$units=@('compiler/compiler.c','bootstrap/portable/checker.c','bootstrap/portable/checker_number.c',
         'bootstrap/portable/generator_number.c','targets/current/address_vm.c','seed/number.c')
$dataUnit='assembly/data.c'
$includes=@('compiler','trace','stdlib/groups','stream','values','pages','dense','rom','states',
            'assembly','targets/current','bootstrap/portable','seed','bootstrap/lower','.')
$flags=@('cc','-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0')

function Write-OmnisRule($Tool,$Stage,$InputPath,$ImageName,$HeaderName,$Symbol,$Expected) {
    $image=Join-Path $Stage $ImageName
    $null=& $Tool build (Join-Path $source $InputPath) $image
    if ($LASTEXITCODE) { throw "E_RULE_BUILD $Symbol" }
    $hash=(Get-FileHash -LiteralPath $image).Hash.ToLowerInvariant()
    if ($hash -cne $Expected) { throw "E_RULE_HASH $Symbol" }
    $data=[IO.File]::ReadAllBytes($image)
    $header='#define OM_'+$Symbol.ToUpperInvariant()+'_DIGEST "'+$hash+'"'+[char]10+
        'static const unsigned char om_'+$Symbol+'_program[] = {'+($data -join ',')+'};'+[char]10
    [IO.File]::WriteAllText((Join-Path $Stage $HeaderName),$header)
    return $hash
}

function New-OmnisSourceRules($Tool,$Stage,$Parts) {
    # Only run a verified current host. The archived host cannot read separate
    # units. Never trust a recipe image found beside a prepared compiler.
    $receipt=& $Tool rebuild (Join-Path $source 'bootstrap') $Parts --sources | ConvertFrom-Json -AsHashtable
    if ($LASTEXITCODE -or $receipt.format -cne 'omnis-rebuild-sources/1' -or $receipt.passes -ne 2) {
        throw 'E_SOURCE_RULES'
    }
    foreach ($file in 'generator.obc','contracts.obc') {
        $target=Join-Path $Stage $file
        [IO.File]::Copy((Join-Path $Parts $file),$target)
        if ((Get-FileHash -LiteralPath $target).Hash -ne $receipt.files[$file]) { throw "E_RULE_HASH $file" }
    }
    $check=Join-Path $Stage 'doctor.obc'
    $null=& $Tool build --inputs (Join-Path $source 'assembly.omapp') $check
    if ($LASTEXITCODE) { throw 'E_RULE_BUILD doctor' }
    $seal=(Get-FileHash -LiteralPath $check).Hash.ToLowerInvariant()
    if ($seal -cne '08988bb34443cbdf16b0bd3a6931093754eb19a326aff5f65159914b82669201') { throw 'E_COMPONENT_RULE' }
    $rows=& $Tool run $check 구성목록 | ConvertFrom-Json -NoEnumerate
    if ($LASTEXITCODE) { throw 'E_COMPONENT_LIST' }
    Write-OmnisManifestHeader $Stage $rows $seal
    $manifest=[ordered]@{}
    foreach ($file in 'assembly.omapp','assembly/현재구성.omni','rom/구성검사.omni') {
        $manifest[$file]=(Get-FileHash -LiteralPath (Join-Path $source $file)).Hash
    }
    [ordered]@{receipt=$receipt;manifest=$manifest}
}

function Build-OmnisRunner([string]$Output,[string[]]$ExtraIncludes) {
    & $zig @runnerFlags '-s' @ExtraIncludes @runnerOptions @sources $object -municode -lnormaliz -lbcrypt -o $Output
    if ($LASTEXITCODE) { throw "E_COMPILE $Output" }
}

$oldLocal=$env:ZIG_LOCAL_CACHE_DIR
$oldGlobal=$env:ZIG_GLOBAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/local'
    $headers=foreach ($part in $includes) { '-I'+(Join-Path $source $part) }
    $runnerFlags=$flags+@('-std=c11')
    $sources=foreach ($file in $units) { Join-Path $source $file }
    $probeSource=Join-Path $source 'assembly/읽기검사.omni'
    foreach ($name in 'first','second') {
        $work=Join-Path $base $name
        foreach ($item in $keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $work $item)).Hash -ne $meta.verified[$item]) {
                throw "E_INPUT $name $item"
            }
        }
    }
    . (Join-Path $source 'assembly/compiler-inputs.ps1')
    $stages=@('first','second')
    if (!$BootstrapRules) {
        . (Join-Path $source 'rom/manifest.ps1')
        $stages=@('bridge')+$stages
    }
    $rebuilt=@('generator.obc','contracts.obc','doctor.obc','component_ids.h')
    $results=foreach ($name in $stages) {
        $work=Join-Path $base $(if ($name -eq 'bridge') { 'first' } else { $name })
        $stage=Join-Path $dest $name
        $null=New-Item -ItemType Directory -Path $stage
        $direct=!$BootstrapRules -and $name -ne 'bridge'
        $imports=@($bootstrapImports | Where-Object { !$direct -or $_ -cnotin $rebuilt })
        foreach ($item in $imports) {
            $target=Join-Path $stage $item
            $null=[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
            [IO.File]::Copy((Join-Path $work $item),$target)
        }
        if ($direct) {
            $rules=New-OmnisSourceRules $previous $stage (Join-Path $dest "$name-parts")
            if ($name -eq 'first') { $renew=$rules }
            elseif (![StringComparer]::Ordinal.Equals((ConvertTo-Json $renew -Depth 8 -Compress),
                                                      (ConvertTo-Json $rules -Depth 8 -Compress))) {
                throw 'E_RULE_GENERATION 두 세대의 원문 제작 순서, 입력 또는 결과가 다릅니다.'
            }
        }
        $tool=Join-Path $work 'omnis.exe'
        $groups=Write-OmnisRule $tool $stage 'stdlib/groups/모으기.omni' '모으기.obc' 'groups_data.h' 'groups' 'a3b76693558ceef5e6ca6bed53eb123cd3149face3050e0e80a939ec7fadde36'
        $scope=Write-OmnisRule $tool $stage 'values/관찰범위.omni' 'scope.obc' 'scope_rules.h' 'scope' 'cf9af99de711907e511c53d21d3c57d33d343c2c8948bfef2c634e1b396763d4'
        $object=Join-Path $stage 'embedded.o'
        $runnerOptions=@("-I$stage")+@($headers)+@('-DOMNIS_PORTABLE=1','-DOMNIS_SOURCE_COMPILER=1')
        $dataOptions=$flags+@('-std=c23',"--embed-dir=$stage","-I$source","-I$source/bootstrap/portable")
        $plans=@(
            @{units=$units;options=$runnerFlags+$runnerOptions}
            @{units=@($dataUnit);options=$dataOptions}
        )
        $scan=Get-OmnisCompilerInputs $zig $source $stage $plans ($bootstrapImports+@('groups_data.h','scope_rules.h'))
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
        readCheck=[ordered]@{source=(Get-FileHash -LiteralPath $probeSource).Hash;image=$firstProbe}
        host=$meta.verified['omnis.exe']
        bootstrap=$bootstrap
        imports=$imports
        units=$units+@($dataUnit)
        includes=$includes
        groups=$groups
        scope=$scope
    }
    if (!$BootstrapRules) {
        if ((ConvertTo-Json $bridgeInputs.current -Compress) -cne (ConvertTo-Json $inputs.current -Compress)) {
            throw 'E_BRIDGE_INPUT'
        }
        $summary.bridge=$bridge
        $summary.renew=$renew
    }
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
    $env:ZIG_GLOBAL_CACHE_DIR=$oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR=$oldLocal
}
