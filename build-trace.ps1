#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$traceRoot=$PSScriptRoot
if (!$Destination) { $Destination=Join-Path $traceRoot ('build/trace/'+[guid]::NewGuid().ToString('N')) }

function Write-OmnisVisitHeaders([string]$Work,[string]$Stage) {
    # Place copies in the new generation only. These five files resolve
    # adjacent quoted headers before looking at include directories.
    $files=[ordered]@{
        'gates_front.inc'='b1379b1d557c71504340551ef2655bfed7c1f5324df83c6e43ae1fa650a38f10'
        'core_execute.inc'='44f4771e5dba85ff57d833926a6f2b8c6213b9b14cf033f1066e1d5814142571'
        'renew.inc'='4c3582852fab0023075cf596cda59826f15b8d3d21d77fef8a24e0c01b0693dc'
        'dense_project.inc'='c25617356d85cf0beadbdbf5c949cef4f141d2900cb22a5cfcfa9434e134fe3a'
        'dense_probes.inc'='0568eb6e2472c6eb2769b4aaeada01507e8fed7a4e1bf5602eafec2141acd169'
    }
    $encoding=[Text.UTF8Encoding]::new($false)
    $nl=[char]10
    foreach ($item in $files.GetEnumerator()) {
        $data=[IO.File]::ReadAllBytes((Join-Path $Work $item.Key))
        if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($data)) -ne $item.Value) {throw "E_TRACE_BASE $($item.Key)"}
        $s=$encoding.GetString($data)
        if ($item.Key -eq 'core_execute.inc') {
            $s='#include "visits.inc"'+$nl+$s
            $where='CoreInst *i=&f->code[pc++]; Type t=i->type;'
            $s=Add-OmnisMarker $s $where ($where+$nl+'        if(om_visits && om_visits->sample) om_visit_record(frame->fn,i);')
        }
        if ($item.Key -eq 'dense_probes.inc') {
            $where='Value answer=run_prepared_entry(fn,1,r->argc?args:NULL,r->argc?slots:NULL);'
            $s=Add-OmnisMarker $s $where ('om_visit_begin(k);'+$nl+'        '+$where+$nl+'        om_visit_end();')
        }
        [IO.File]::WriteAllText((Join-Path $Stage $item.Key),$s,$encoding)
    }
    $target=Join-Path $Stage 'examples.inc'
    $s=[IO.File]::ReadAllText($target)
    $s=Add-OmnisMarker $s 'static int examples_command(' ('#include "emit_visits.inc"'+$nl+'static int examples_command(')
    $s=Add-OmnisMarker $s 'int run=argc>1&&!wcscmp(argv[1],L"run-examples");' ('int tracing=argc>1&&!wcscmp(argv[1],L"trace-examples");'+$nl+'    int run=tracing||(argc>1&&!wcscmp(argv[1],L"run-examples"));')
    $s=Add-OmnisMarker $s 'puts("omnis run-examples' ('puts("omnis trace-examples 원본.ons 판본 예시파일 예시지문");'+$nl+'            puts("omnis run-examples')
    $s=Add-OmnisMarker $s 'open_standalone_checker(NULL,NULL);' ('if(tracing) om_visits=om_alloc(sizeof(*om_visits));'+$nl+'    open_standalone_checker(NULL,NULL);')
    $s=Add-OmnisMarker $s 'if(grouped) example_groups' ('if(tracing) om_visit_emit(&out,a->calls.count);'+$nl+'    if(grouped) example_groups')
    [IO.File]::WriteAllText($target,$s,$encoding)
}

# Build on the exact, reproducible group-examples release. Both generations
# inherit the original input hashes and bytecode checks.
$baseBytes=[IO.File]::ReadAllBytes((Join-Path $traceRoot 'build-side.ps1'))
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($baseBytes)) -ne '4071ba0a05b5f884a6a91e7197ff2598cfb2c99b040fba10e1bd81e2dab59dbd') {throw 'E_TRACE_HOST'}
$baseSource=[Text.Encoding]::UTF8.GetString($baseBytes)
$baseSource=$baseSource.Substring($baseSource.IndexOf('$omnisProjectRoot=$PSScriptRoot'))
$baseSource=$baseSource.Replace('$omnisProjectRoot=$PSScriptRoot','$omnisProjectRoot=$traceRoot').Replace("Join-Path " + '$PSScriptRoot' + " 'build-diagnostics.ps1'", "Join-Path " + '$traceRoot' + " 'build-diagnostics.ps1'")
$suffix=$baseSource.LastIndexOf('& ([scriptblock]::Create($script))',[StringComparison]::Ordinal)
if ($suffix -lt 0) { throw 'E_TRACE_SCRIPT' }
. ([scriptblock]::Create($baseSource.Substring(0,$suffix)))
$script=$script.Replace('Write-OmnisGroupRules $work $stage','Write-OmnisGroupRules $work $stage; Write-OmnisVisitHeaders $work $stage')
$script=$script.Replace("in 'stdlib/groups','stream','values'","in 'trace','stdlib/groups','stream','values'")
$script=$script.Replace('#include "transform.inc"''','#include "transform.inc"''+[char]10+''#include "value_sources.inc"''')
$script=$script.Replace('int transformed=stream_command','int sources=value_sources_command(argc,argv); if(sources>=0) return sources; int transformed=stream_command')
$script=$script.Replace("format='omnis-group-build/1';","format='omnis-trace-build/1';"+'sources=(Get-FileHash (Join-Path $source ''trace/value_sources.inc'')).Hash;visits=(Get-FileHash (Join-Path $source ''trace/visits.inc'')).Hash;emit=(Get-FileHash (Join-Path $source ''trace/emit_visits.inc'')).Hash;')
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
