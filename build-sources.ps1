#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$traceRoot=$PSScriptRoot
if (!$Destination) { $Destination=Join-Path $traceRoot ('build/sources/'+[guid]::NewGuid().ToString('N')) }

function Set-OmnisSourceHook([string]$Text,[string]$Search,[string]$Replacement) {
    $start=$Text.IndexOf($Search,[StringComparison]::Ordinal)
    if ($start -lt 0 -or $start -ne $Text.LastIndexOf($Search,[StringComparison]::Ordinal)) {
        throw "E_SOURCES_HOOK $Search"
    }
    $Text.Replace($Search,$Replacement)
}

# Keep the sealed trace release reproducible. Inherit its checks and extend
# the build instructions in memory before generating either compiler.
$bytes=[IO.File]::ReadAllBytes((Join-Path $traceRoot 'build-trace.ps1'))
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne 'DCBE60097AE24279494B49A2732C63EEE3FDDB975BEF103F04531D3749549212') {
    throw 'E_SOURCES_HOST'
}
$base=[Text.Encoding]::UTF8.GetString($bytes)
$begin=$base.IndexOf('function Write-OmnisVisitHeaders(', [StringComparison]::Ordinal)
$end=$base.LastIndexOf('& ([scriptblock]::Create($script))', [StringComparison]::Ordinal)
if ($begin -lt 0 -or $end -le $begin) { throw 'E_SOURCES_SCRIPT' }
. ([scriptblock]::Create($base.Substring($begin,$end-$begin)))

function Write-OmnisInputHeaders([string]$Stage) {
    # The original executor is a sealed input of the previous generation.
    # Extend just the stage-local copy after the visit hooks have been checked.
    $target=Join-Path $Stage 'core_execute.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='static int core_turn(CoreMachine *m,unsigned budget) {'
    $s=Set-OmnisSourceHook $s $where ('#include "value_inputs.inc"'+[char]10+$where)
    $where='case IR_MAKE_LIST: case IR_MAKE_RECORD: case IR_MAKE_COPY: {'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'                if(om_inputs_active && i->op==IR_MAKE_RECORD && sp>0 && om_input_pack(f,pc,i,&stack[sp-1])) break;')
    $where='case IR_FIELD: stack[sp-1]=stack[sp-1].storage->items[i->b]; break;'
    $s=Set-OmnisSourceHook $s $where 'case IR_FIELD: stack[sp-1]=om_input_field(stack[sp-1],i); break;'
    [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
}
$script=Set-OmnisSourceHook $script 'Write-OmnisVisitHeaders $work $stage' 'Write-OmnisVisitHeaders $work $stage; Write-OmnisInputHeaders $stage'
$script=Set-OmnisSourceHook $script '#include "transform.inc"''' '#include "transform.inc"''+[char]10+''#include "value_sources.inc"'''
$script=Set-OmnisSourceHook $script 'int transformed=stream_command' 'int sources=value_sources_command(argc,argv); if(sources>=0) return sources; int transformed=stream_command'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'sources=(Get-FileHash (Join-Path $source ''trace/value_sources.inc'')).Hash;')
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'inputs=(Get-FileHash (Join-Path $source ''trace/value_inputs.inc'')).Hash;')
function Write-OmnisMemoryHeaders([string]$Work,[string]$Stage) {
    # run .obc uses a separate C unit. Keep the original executor for this
    # unit and never change the inputs shared by the two compiler builds.
    $vm=Join-Path $Stage 'vm'
    $null=New-Item -ItemType Directory -Path $vm
    foreach ($part in 'address_vm.c','wiring_generator.c','core_execute.inc') {
        [IO.File]::Copy((Join-Path $Work $part),(Join-Path $vm $part))
    }
    $s=[IO.File]::ReadAllText((Join-Path $Work 'dense_vm.c'))
    $where='return generator_image_driver(argc,argv);'
    $s=Set-OmnisSourceHook $s $where ('if(om_memory.enabled) om_policy=&om_memory;'+[char]10+'    '+$where)
    [IO.File]::WriteAllText((Join-Path $vm 'dense_vm.c'),$s,[Text.UTF8Encoding]::new($false))

    # Keep append_bytes as one routine. After the heap checks changed, Zig
    # inlined this capacity check and copy at thousands of output sites.
    $json=[IO.File]::ReadAllText((Join-Path $traceRoot 'src/seed/ons_json.inc'))
    $json=Set-OmnisSourceHook $json 'static void append_bytes(' 'static __declspec(noinline) void append_bytes('
    [IO.File]::WriteAllText((Join-Path $Stage 'ons_json.inc'),$json,[Text.UTF8Encoding]::new($false))
    foreach ($front in $true,$false) {
        if ($front) {
            $target=Join-Path $Stage 'gates_front.inc'
            $s=[IO.File]::ReadAllText($target)
            $reserved='retained_code_bytes+readback_reserved'
        } else {
            $target=Join-Path $vm 'dense_main.c'
            $s=[IO.File]::ReadAllText((Join-Path $Work 'dense_main.c'))
            $reserved='retained_code_bytes'
        }
        $where='static size_t available_bytes(void) { return MEMORY_LIMIT-allocated-'+$reserved.Replace('+','-')+'; }'
        $s=Set-OmnisSourceHook $s $where ('#include "memory_budget.inc"'+[char]10+'static size_t available_bytes(void) { return om_available('+$reserved+'); }')
        $s=Set-OmnisSourceHook $s 'bytes>MEMORY_LIMIT-sizeof(Allocation)' 'bytes>SIZE_MAX-sizeof(Allocation)'
        $where='allocated+=p->bytes;'
        $s=Set-OmnisSourceHook $s $where ($where+' om_memory_sample();')
        $s=Set-OmnisSourceHook $s '    gc_begin();' ('    om_memory_begin();'+[char]10+'    gc_begin();')
        foreach ($guard in 'if(bytes>SIZE_MAX-sizeof(Allocation))','if(bytes+sizeof(Allocation)>room_for(bytes+sizeof(Allocation)))') {
            $legacy='"씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다."'
            $s=Set-OmnisSourceHook $s ($guard+[char]10+'        allocation_failure('+$legacy+');') ($guard+[char]10+'        allocation_failure(om_memory_reason('+$legacy+'));')
        }
        $s=Set-OmnisSourceHook $s 'if(required>limit) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");' 'if(required>limit) om_fail("E_RESOURCE","%s",om_memory_reason("목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));'
        [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
    }
    $s=[IO.File]::ReadAllText((Join-Path $Work 'flat_list.inc'))
    $s=Set-OmnisSourceHook $s 'om_fail("E_RESOURCE","정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산).");' 'om_fail("E_RESOURCE","%s",om_memory_reason("정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));'
    [IO.File]::WriteAllText((Join-Path $Stage 'flat_list.inc'),$s,[Text.UTF8Encoding]::new($false))
    $target=Join-Path $Stage 'dense_probes.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='discard_between(gc_base,gc_base_bytes,end,end_bytes);'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'        om_memory_finish_case();')
    [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
}
$script=Set-OmnisSourceHook $script 'Write-OmnisInputHeaders $stage' 'Write-OmnisInputHeaders $stage; Write-OmnisMemoryHeaders $work $stage'
$script=Set-OmnisSourceHook $script '(Join-Path $work ''address_vm.c'')' '(Join-Path $stage ''vm/address_vm.c'')'
$script=Set-OmnisSourceHook $script '#include "value_sources.inc"''' '#include "value_sources.inc"''+[char]10+''#include "memory_cli.inc"'''
$script=Set-OmnisSourceHook $script '$dispatch=$checked+' '$dispatch=$checked+[char]10+''    om_memory_cli(&argc,argv);''+'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'memory=(Get-FileHash (Join-Path $source ''trace/memory_budget.inc'')).Hash;memoryCli=(Get-FileHash (Join-Path $source ''trace/memory_cli.inc'')).Hash;')
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
