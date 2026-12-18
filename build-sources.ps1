#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,[switch]$RegionFaultTests,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$root=$PSScriptRoot
$source=Join-Path $root 'src'
$live=Join-Path $source 'compiler'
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
# A prepared host also supplies the source reader, OBC contracts and task
# tracing implementation. Pre-expansion caches cannot address later rows.
# All approved manifests share the imported inputs. The host and its
# bootstrap-only rewrites may differ. Verify both generated rules below.
$approvedBases=@(
    '422e17444c6f1f5647f2b04ceae3d5ad14bf9720d7267ab6d8d9cc84317955be',
    'd4258cde04ee6522d6394a860e67da3c4e021c3971478b9372cb1673d9f21bcc',
    '21a95f2935c0fcfbe4436d2d0b89fdbe4055159749d3034e5e80f5ffbb5c5d07',
    '09a4f613e4cbbcc23ca28c69af870c4bd9cb5af5b17e63abce3c618c9f1527ee',
    'e8b7c08cc12783e9ebb9bd92a6b4b6a0c7347eb527a80424691331d1058d4846',
    '628db66c8075823505519a41e479488cdbcb1790648967724cfac55c934a5946',
    '5fcf457ac6b5945d9f98e760bb91b820c2b90a6b50fae7f01ec51349e54e903d',
    '4a2513c6c149b19f9174b416b55c616696e78526f73862a953fdc4ffeb702484',
    '1fc129c567dc089b68570ed7c8ab30c0f130b1f11214d58b1ce9180cd062e943',
    '60a089d3d57e84f4255ca859515e7c1047c81d9fff2315e1f6bea75497f6abd5',
    '4ebdb4a3765337112e6f07b8c578b3728a0eb564a747c658461f067cec2c973d',
    'a6c45115906f0b477750151dbaed393e0b173fbf880f0f8eea506067d6bf4ff1',
    '226a517d64023cdb5316b91561671b786e4e7ff24a2493b959517ae69d69986a'
)
if ($bootstrap -cnotin $approvedBases) {
    throw 'E_BOOTSTRAP_ID 현재 판독 규칙으로 만든 초기 제작 단계가 필요합니다. -Prepared 없이 새로 빌드하세요.'
}

# Explicit import boundary. No -I path into the prepared tree. In particular
# its compiler.c, gates_front.inc, core_execute.inc and embedded.o are unused.
$imports=@(
    'address_id.h','component_ids.h','gate_words.h','generated_fields.h',
    'generator.obc','profile.obc','contracts.obc','quantities.obc','spans.obc','contrast.obc',
    'logic.obc','relocation.obc','doctor.obc'
)
$units=@('compiler/compiler.c','bootstrap/portable/checker.c','bootstrap/portable/checker_number.c',
         'bootstrap/portable/generator_number.c')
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

function Build-OmnisRunner([string]$Output,[string[]]$ExtraIncludes) {
    & $zig @flags '-s' '-std=c11' @ExtraIncludes "-I$stage" @headers '-DOMNIS_PORTABLE=1' '-DOMNIS_SOURCE_COMPILER=1' @sources $object -municode -lnormaliz -lbcrypt -o $Output
    if ($LASTEXITCODE) { throw "E_COMPILE $Output" }
}

$oldLocal=$env:ZIG_LOCAL_CACHE_DIR
$oldGlobal=$env:ZIG_GLOBAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/local'
    $headers=foreach ($part in $includes) { '-I'+(Join-Path $source $part) }
    $results=foreach ($name in 'first','second') {
        $work=Join-Path $base $name
        $stage=Join-Path $dest $name
        $null=New-Item -ItemType Directory -Path $stage
        foreach ($item in $keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $work $item)).Hash -ne $meta.verified[$item]) {
                throw "E_INPUT $name $item"
            }
        }
        foreach ($item in $imports) {
            $target=Join-Path $stage $item
            $null=[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
            [IO.File]::Copy((Join-Path $work $item),$target)
        }
        $tool=Join-Path $work 'omnis.exe'
        $groups=Write-OmnisRule $tool $stage 'stdlib/groups/모으기.omni' '모으기.obc' 'groups_data.h' 'groups' 'a3b76693558ceef5e6ca6bed53eb123cd3149face3050e0e80a939ec7fadde36'
        $scope=Write-OmnisRule $tool $stage 'values/관찰범위.omni' 'scope.obc' 'scope_rules.h' 'scope' 'cf9af99de711907e511c53d21d3c57d33d343c2c8948bfef2c634e1b396763d4'
        $object=Join-Path $stage 'embedded.o'
        & $zig @flags '-std=c23' "--embed-dir=$stage" "-I$source" "-I$source/bootstrap/portable" -c (Join-Path $source 'assembly/data.c') -o $object
        if ($LASTEXITCODE) { throw "E_EMBED $name" }
        $sources=@(foreach ($file in $units) { Join-Path $source $file })+
            @((Join-Path $source 'targets/current/address_vm.c'),(Join-Path $source 'seed/number.c'))
        $exe=Join-Path $stage 'omnis.exe'
        Build-OmnisRunner $exe @()
        if ($RegionFaultTests -and $name -eq 'second') {
            Build-OmnisRunner (Join-Path $dest 'region-faults.exe') @("-I$root/tests/region-faults",'-DOMNIS_TEST_FILE_READS=1')
        }
        $doctor=& $exe doctor --json | ConvertFrom-Json
        if ($LASTEXITCODE -or !$doctor.ok -or $doctor.engine -cne 'omnis') { throw "E_ENGINE $name" }
        (Get-FileHash -LiteralPath $exe).Hash
    }
    if ($results.Count -ne 2 -or $results[0] -cne $results[1]) { throw 'E_REPRODUCE' }
    $summary=[ordered]@{
        format='omnis-trace-build/1'
        compiler=$results
        host=$meta.verified['omnis.exe']
        bootstrap=$bootstrap
        imports=$imports
        units=$units+@('targets/current/address_vm.c','seed/number.c','assembly/data.c')
        includes=$includes
        groups=$groups
        scope=$scope
    }
    $current=[ordered]@{}
    $shared=@(
        'bootstrap/portable/board.c','bootstrap/portable/board.inc','bootstrap/portable/gates_seed.h',
        'bootstrap/portable/wiring_host.inc','bootstrap/portable/gates.inc','seed/circuit.inc',
        'bootstrap/portable/renew.inc','bootstrap/portable/project_items.inc','bootstrap/portable/probes.inc',
        'bootstrap/portable/spans.inc','bootstrap/portable/contrast.inc','bootstrap/portable/wiring_generator.c',
        'bootstrap/portable/generator.c','bootstrap/lower/generator_vm.c','bootstrap/lower/word_vm.inc',
        'bootstrap/bind/layout_vm.inc','bootstrap/bind/local_vm.h','bootstrap/bind/source_vm.inc',
        'bootstrap/lower/flow_link.inc','bootstrap/lower/member_names.inc','bootstrap/lower/root_names.inc',
        'bootstrap/lower/source_rows.inc','bootstrap/portable/layout.inc','seed/bytecode.inc',
        'seed/core_revisions.inc','seed/package.inc','seed/records.inc',
        'targets/arithmetic/arithmetic_vm.inc','targets/constants/constant_vm.inc','targets/current/conversion_vm.inc','targets/current/address_vm.c',
        'targets/elf/header_vm.inc','targets/frames/frames_vm.inc','targets/profile/origin_vm.inc',
        'targets/widths/width_vm.inc','targets/blocks/graph_vm.inc','states/state_vm.inc','rom/rom_vm.inc',
        'targets/current/rv_board.inc','states/states.inc','states/state_read.inc','targets/profile/origins.inc',
        'rom/rom_image.inc','rom/rom_emit.inc',
        'dense/flat_list.inc','pages/page_tree.inc','seed/gc.inc','seed/core_execute.inc',
        'seed/tasks.inc','seed/task_audit.inc','seed/task_responsibility.inc','seed/result_at.inc','seed/tree_edit.inc','trace/emit_visits.inc',
        'trace/visits.inc','values/compare.inc',
        'bootstrap/lower/statement_words.inc','seed/imports.inc','bootstrap/portable/readback_words.inc','bootstrap/portable/readback_imports.inc',
        'seed/fold_file.inc','seed/fold_rows.inc','trace/memory_cli.inc','seed/file_resources.inc','seed/upgrade_review.inc','seed/reader_review.inc','seed/reader_scopes.inc','seed/reader_overlap.inc','seed/reader_loops.inc','bootstrap/portable/readback.inc','trace/memory_budget.inc'
    )
    foreach ($key in $shared) {
        $current[$key]=(Get-FileHash -LiteralPath (Join-Path $source $key)).Hash
    }
    foreach ($file in (Get-ChildItem -LiteralPath $live -Recurse -File | Sort-Object FullName)) {
        $key=[IO.Path]::GetRelativePath($source,$file.FullName).Split([IO.Path]::DirectorySeparatorChar) -join '/'
        $current[$key]=(Get-FileHash -LiteralPath $file.FullName).Hash
    }
    $summary.current=$current
    # Preserve the published per-component hash names for external audits.
    $components=[ordered]@{
        virtBoot='targets/virt/boot.inc'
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
        diagnostic='values/diagnostic.inc'
        state='values/diagnostic_state.h'
        roles='values/roles.inc'
        examples='compiler/examples.inc'
        comparison='values/compare.inc'
        revision='values/revision.inc'
        rule='compiler/scalar.inc'
    }
    foreach ($key in $components.Keys) {
        $summary[$key]=(Get-FileHash -LiteralPath (Join-Path $source $components[$key])).Hash
    }
    $report=ConvertTo-Json -InputObject $summary -Depth 5
    [IO.File]::WriteAllText((Join-Path $dest 'rebuild.json'),$report)
    [IO.File]::Copy((Join-Path $dest 'second/omnis.exe'),(Join-Path $dest 'omnis.exe'))
    $report
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR=$oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR=$oldLocal
}
