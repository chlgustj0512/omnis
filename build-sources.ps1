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
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
